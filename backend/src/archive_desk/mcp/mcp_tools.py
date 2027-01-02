"""Typed Archive Desk tools. Reuse the local viewer services and CLI entry points."""

import base64
import json
import secrets
import sqlite3
import subprocess
import sys
import tempfile
import time
from contextlib import closing
from pathlib import Path

from archive_desk.core import desk
from archive_desk.integrations import sources
from archive_desk.mcp.schemas import GUARDED, TOOLS, validate
from archive_desk.paths import BIN
from archive_desk.services import (
    ai_queue,
    catalog,
    cleanup_batches,
    collection,
    explore,
    host_tasks,
    insights,
    maintenance,
    manage,
    pictures,
    retrieval,
    review_queue,
)
from archive_desk.services.library import query


def cli(cmd, *options):
    # Only dispatch fixed subcommands. The CLI owns setup, locks and platform launchers.
    result = subprocess.run(
        [
            sys.executable,
            "-X",
            "utf8",
            str(BIN / "archive-desk"),
            cmd,
            *options,
        ],
        stdin=subprocess.DEVNULL,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    if result.returncode:
        raise ValueError(
            result.stderr.strip().splitlines()[-1]
            if result.stderr.strip()
            else "操作失败"
        )
    if cmd in ("open", "close", "status"):
        return {"message": result.stdout.strip()}
    return json.loads(result.stdout)


def page(rows, args):
    skip = args.get("skip", 0)
    return {
        "total": len(rows),
        "rows": rows[skip : skip + args.get("limit", len(rows))],
    }


def read(db, path, config, key, args):
    if key == "token_usage":
        return host_tasks.token_usage(path, args["kind"], args["ticket"])
    if key == "cleanup_page":
        db.execute("BEGIN")
        return cleanup_batches.page(db, **args)
    if key == "jobs":
        result = host_tasks.jobs(db, path, include_reports=True)
        # MCP 概览只返回排队类型与名称，不签发票据或扩大外部宿主领取范围。
        result["queue"] = [
            {"kind": row["kind"], "title": row["title"]}
            for row in ai_queue.pending(db, path).values()
        ]
        return result
    if key == "facets":
        return catalog.facets(db)
    if key in ("context", "timeline", "related"):
        if key == "context":
            return explore.context(db, args)
        return explore.search(db, {**args, "timeline": key == "timeline"})
    if key in ("topics", "rules", "decisions", "preferences", "cards", "taxonomy"):
        # 旧快捷工具无参数时仍可查到历史条目，显式指定的领域类型优先。
        kind = {
            "topics": "专题",
            "rules": args.get("kind", "开发规范"),
            "decisions": args.get("kind", "技术决策"),
            "preferences": "个人偏好",
        }.get(key, args.get("kind", ""))
        rows = [
            card
            for card in catalog.cards(db, kind)
            if (key != "taxonomy" or card["kind"] in ("分类", "标签"))
            and (not args.get("status") or card["status"] == args["status"])
            and (args.get("status") != "当前有效" or catalog.current(db, card))
            and args.get("q", "").casefold()
            in " ".join(
                [card["kind"], card["title"], card["body"], *card["aliases"]]
            ).casefold()
        ]
        result = page(rows, {"limit": 20, **args})
        for card in result["rows"]:
            if catalog.expired(card):
                card["expired"] = True
            if card.get("evidence"):
                card["timeline"] = catalog.timeline(db, card)
        return result
    if key == "messages" and not args.get("q"):
        # Project only the requested page before reconstructing image references.
        db.execute("BEGIN")
        uid, role = args["id"], args.get("role")
        total = db.execute(
            "SELECT count(*) FROM entries WHERE id=? AND (? IS NULL OR role=?)",
            (uid, role, role),
        ).fetchone()[0]
        return {
            "total": total,
            "rows": pictures.messages(
                db,
                uid,
                role=role,
                limit=args.get("limit", -1),
                skip=args.get("skip", 0),
            ),
        }
    if key == "preflight":
        return manage.preflight(db, path.parent, args)
    if key == "insights":
        if "ticket" in args:
            if not args.get("deep") or len(args) != 2:
                raise ValueError("所选任务仅允许 deep=true 和 ticket")
            db.execute("BEGIN")
            return host_tasks.selected(db, path, args["ticket"])
        if args.get("deep"):
            if len(args) != 1:
                raise ValueError("deep 必须单独使用，按全库未检测顺序取证")
            db.execute("BEGIN")
            return review_queue.host_task(db)
        return insights.report(db, args)
    if key == "dashboard":
        return maintenance.dashboard(db, path)
    if key in ("health", "inspect") and "ticket" in args:
        if args.get("full"):
            raise ValueError("网页增量诊断不允许全量参数")
        versions = dict(db.execute("SELECT id,signature FROM tasks"))
        if key == "inspect":
            result = collection.inspect_archive(db, args["kind"])
            section = "groups" if args["kind"] == "duplicates" else "issues"
            result[section] = host_tasks.delta(
                path, "duplicates", args["ticket"], section, result[section], versions
            )
            result.pop("empty", None)
            return result
    if key == "health":
        result = maintenance.health(
            db,
            path.parent,
            args.get("sensitive", False),
            args.get("full") is True and not args.get("skip"),
        )
        if "ticket" in args:
            kind = "sensitive" if args.get("sensitive") else "health"
            result["rows"] = host_tasks.delta(
                path,
                kind,
                args["ticket"],
                kind,
                result["rows"],
                versions,
                args.get("skip", 0),
                args.get("limit", 50),
            )
        return {**result, **page(result["rows"], {"limit": 50, **args})}
    if key == "overview":
        return manage.overview(db, path)
    if key == "aliases":
        return {"aliases": retrieval.aliases(db)}
    if key == "candidates":
        data = collection.candidates(db, path.parent)
        rows = [
            r
            for r in data["rows"]
            if ("dismissed" not in args or args["dismissed"] == r["dismissed"])
        ]
    elif key in ("messages", "sessions", "review"):
        if key == "review":
            if "start" in args and "end" in args and args["start"] > args["end"]:
                raise ValueError("开始日期不能晚于结束日期")
            # Keep signatures and excerpts on the same read-only snapshot.
            db.execute("BEGIN")
        params = {**args, "trash": "1" if args.get("trash") else "0"}
        route = "/messages" if key == "messages" else "/sessions"
        rows = query(db, route, params, config["name"])
        if key == "messages":
            return page(
                [
                    r
                    for r in rows
                    if ("role" not in args or args["role"] == r["role"])
                    and args.get("q", "").casefold() in r["body"].casefold()
                ],
                args,
            )
        rows = [
            r
            for r in rows
            if all(
                args[k] == r[k] for k in ("branch", "starred", "pinned") if k in args
            )
            and ("start" not in args or (r["archived"] or "")[:10] >= args["start"])
            and (
                "end" not in args or r["archived"] and r["archived"][:10] <= args["end"]
            )
        ]
    elif key == "picture":
        if ("slot" in args) == ("src" in args):
            raise ValueError("slot 和 src 必须二选一")
        image, mime = pictures.get(db, args)
        return {
            "type": "image",
            "mimeType": mime,
            "data": base64.b64encode(image).decode(),
        }
    elif key == "export":
        if (args["format"] == "zip") == ("id" in args):
            raise ValueError("仅单会话导出需要 id")
        data, mime = collection.export(
            db,
            {
                **args,
                "redact": "1" if args.get("redact") else "0",
                "images": "1" if args.get("images", True) else "0",
            },
        )
        folder = path.parent / "downloads"
        if folder.is_symlink():
            raise ValueError("导出目录不能为符号链接")
        folder.mkdir(mode=0o700, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            dir=folder,
            prefix="archive-",
            suffix=".zip" if mime == "application/zip" else "." + args["format"],
            delete=False,
        ) as f:
            f.write(data)
        return {"path": f.name, "mimeType": mime, "bytes": len(data)}
    else:
        if key == "library" and "ticket" in args:
            db.execute("BEGIN")
            result = query(db, "/library", {}, config["name"])
            result.pop("searches", None)
            versions = {}
            for project, uid, signature in db.execute(
                "SELECT coalesce(project,''),id,signature FROM tasks ORDER BY id"
            ):
                versions.setdefault(project, []).append((uid, signature))
            changed = host_tasks.delta(
                path,
                "projects",
                args["ticket"],
                "projects",
                [{"id": p["path"], "n": p["n"]} for p in result["projects"]],
                versions,
            )
            paths = {r["id"] for r in changed}
            result["projects"] = [p for p in result["projects"] if p["path"] in paths]
            for field in ("names", "chineseNames"):
                if field in result:
                    result[field] = {
                        k: v for k, v in result[field].items() if k in paths
                    }
            return result
        result = query(db, "/" + key, args, config["name"])
        if key == "library":
            result.pop("searches", None)
        return {"pictures": result} if key == "pictures" else result
    if args.get("source"):
        rows = [
            r
            for r in rows
            if (r["id"].partition(":")[0] if ":" in r["id"] else "codex")
            == args["source"]
        ]
    if key == "review":
        return collection.review(db, rows, args)
    if key == "candidates":
        q = args.get("q", "").casefold()
        rows = [
            r
            for r in rows
            if q in " ".join((r["id"], r["project"], r["title"])).casefold()
        ]
        return {**page(rows, args), "errors": data["errors"]}
    return page(rows, args)


# Bind a single use preview to this stdio session, exact library and exact arguments.
_pending = {}


def preview(key, args):
    token = args.pop("token", None)
    confirm = args.pop("confirm", None)
    phrase = GUARDED[key]
    if "rows" in args:
        phrase += " " + str(len(args["rows"]))
    config = desk.CONFIG.read_bytes() if desk.CONFIG.exists() else None
    now = time.monotonic()
    for old, entry in list(_pending.items()):
        if entry[0] <= now:
            del _pending[old]
    binding = (key, config, args)
    if token is None and confirm is None:
        token = secrets.token_urlsafe(24)
        _pending[token] = (now + 300, binding)
        return {
            "confirmation_required": True,
            "operation": key,
            "arguments": args,
            "token": token,
            "confirm": phrase,
            "expires_in": 300,
            "message": "尚未执行。向用户展示影响范围，取得明确确认后再提交。",
        }
    entry = _pending.pop(token, (None, None))
    if entry[1] != binding or confirm != phrase:
        raise ValueError("预览已过期、参数变化或确认词不符，请重新预览")
    if key in ("delete", "purge", "restore"):
        args["confirm"] = phrase
        if len(entry) == 3:
            args["children"] = entry[2]
    return None


def call(name, arguments):
    validate(arguments, TOOLS[name]["inputSchema"])
    args = arguments.copy()
    key = name.removeprefix("archive_")
    if key in GUARDED:
        review = preview(key, args)
        if review:
            if key in ("delete", "purge"):
                try:
                    check = call(
                        "archive_preflight", {**args, "candidate": key == "purge"}
                    )
                    if check["blocked"]:
                        _pending.pop(review["token"], None)
                        return {
                            **check,
                            "confirmation_required": False,
                            "message": "未执行。请剔除阻塞项后重新预览。",
                        }
                    if check.get("children"):
                        # 子会话快照只取本次预检结果，不接受调用方扩充。
                        token = review["token"]
                        _pending[token] = (*_pending[token], check["children"])
                    review["preflight"] = check
                except Exception:
                    _pending.pop(review["token"], None)
                    raise
            return review
    if key == "info":
        return cli("info")
    if key == "detect_plan":
        return cli("detect", "--plan")
    if key == "detect":
        return desk.detection(local=args.get("local", False))
    if key == "survey":
        return desk.detection(submitted=args)
    if key == "setup":
        options = ["--clients", *args["clients"]] if "clients" in args else []
        return cli(
            "setup",
            "--name=" + args["name"],
            "--directory=" + args["directory"],
            *options,
        )
    if key.startswith("web_"):
        return cli(key.removeprefix("web_"))
    if key == "update":
        from archive_desk.infrastructure import upgrade

        return {"message": upgrade.update()}
    if key in ("source", "adapt", "import"):
        for field in ("repo", "input", "mapping"):
            if field in args and not Path(args[field]).is_absolute():
                raise ValueError("请指定本机绝对路径")
        fields = args.pop("fields", None)
        if fields and "mapping" in args:
            raise ValueError("fields 和 mapping 不能同时使用")
        options = ["--" + k + "=" + v for k, v in args.items() if k != "inspect"]
        if args.get("inspect"):
            options.append("--inspect")
        if key == "import":
            options.append("--enable")
        if fields:
            with tempfile.TemporaryDirectory() as folder:
                mapping = Path(folder) / "mapping.json"
                mapping.write_text(json.dumps(fields), encoding="utf-8")
                return cli("adapt", *options, "--mapping=" + str(mapping))
        return cli("source" if key == "source" else "adapt", *options)
    if key == "appearance":
        return manage.appearance()
    if not desk.CONFIG.is_file():
        raise ValueError("请先调用 archive_setup 初始化知识库")
    config = json.loads(desk.CONFIG.read_text(encoding="utf-8"))
    path = Path(config["directory"]) / desk.DB
    if path.is_symlink() or not path.is_file():
        raise ValueError("无法读取当前知识库")
    if key in ("sync", "index"):
        result = cli(key)
        if key == "sync":
            with closing(sources.readonly(path)) as db:
                result["ai_queue"] = insights.ai_queue(db)
        return result
    if key == "alias":
        return cli("alias", "--", args["project"], *args["names"])
    if key in ("select", "unselect"):
        return cli("archive" if key == "select" else "unarchive", "--id=" + args["id"])
    if key == "discover":
        return cli("sessions", *["--" + k + "=" + str(v) for k, v in args.items()])
    if key in (
        "context",
        "timeline",
        "related",
        "facets",
        "jobs",
        "cleanup_page",
        "topics",
        "rules",
        "decisions",
        "preferences",
        "cards",
        "taxonomy",
        "clients",
        "library",
        "overview",
        "preflight",
        "dashboard",
        "token_usage",
        "health",
        "insights",
        "sessions",
        "review",
        "messages",
        "candidates",
        "inspect",
        "picture",
        "pictures",
        "export",
        "aliases",
    ):
        with closing(sources.readonly(path)) as db:
            db.row_factory = sqlite3.Row
            if db.execute("PRAGMA application_id").fetchone()[0] != 1095910212:
                raise ValueError("无效索引")
            return read(db, path, config, key, args)
    if key == "recover":
        args["trash"] = True
    if key == "collect":
        ids = args["ids"]
        if len(ids) != len(set(ids)):
            raise ValueError("会话重复")
        failed = []
        for i in range(0, len(ids), 500):
            result = manage.execute(
                path, {"action": "collect", "ids": ids[i : i + 500]}
            )
            failed.extend(result["failed"])
        return {"collected": len(ids) - len(failed), "failed": failed}
    action = {
        "connect": "clients",
        "open_directory": "open-directory",
        "set_appearance": "appearance",
    }.get(key, key)
    return manage.execute(path, {"action": action, **args})
