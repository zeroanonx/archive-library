"""Local multi-source archive index, macOS and Windows. Optional loopback-only viewer."""

import datetime as dt
import json
import os
import plistlib
import re
import sqlite3
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

from archive_desk.db.schema import schema
from archive_desk.infrastructure import desktop
from archive_desk.infrastructure.worker import build_worker
from archive_desk.integrations import sources
from archive_desk.services import catalog, insights, project_names, retrieval

os.umask(0o077)
HOME = Path.home()
ROOT = Path(os.environ.get("CODEX_HOME", HOME / ".codex")).resolve()
ARCHIVE = ROOT / "archived_sessions"
SUPPORT = (
    desktop.LOCAL / "ArchiveDesk"
    if desktop.WINDOWS
    else HOME / "Library/Application Support/ArchiveDesk"
)
CONFIG = SUPPORT / "library.json"
LABEL = "local.archive-desk.sync"
AGENT = (
    SUPPORT / "schedule.plist"
    if desktop.WINDOWS
    else HOME / "Library/LaunchAgents" / (LABEL + ".plist")
)
DEFAULT = {"name": "归档知识库", "directory": str(HOME / "Documents/归档知识库")}
DB = "archive-desk.sqlite3"


def detection(*, submitted=None, local=False, directory=None):
    if directory is None and CONFIG.is_file():
        directory = Path(json.loads(CONFIG.read_text(encoding="utf-8"))["directory"])
    return sources.catalog.report(
        sources.HOME,
        ROOT,
        sources.CURSOR,
        sources.OPEN,
        directory,
        SUPPORT,
        submitted=submitted,
        local=local,
    )


def local_time(stamp):
    if stamp is None or stamp == "":
        return None
    if isinstance(stamp, str):
        stamp = re.sub(r"\.(\d+)", lambda m: "." + m[1][:6].ljust(6, "0"), stamp)
        date = dt.datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    else:
        date = dt.datetime.fromtimestamp(
            stamp / 1000 if stamp > 10**11 else stamp, tz=dt.timezone.utc
        )
    return date.astimezone().isoformat(timespec="seconds")


def records(stream):
    for line, raw in enumerate(stream, 1):
        if b"response_item" not in raw[:240]:
            continue
        event = json.loads(raw)
        item = event.get("payload") or {}
        kind = item.get("type")
        role = item.get("role")
        if kind == "message" and role in ("user", "assistant"):
            if item.get("phase") == "commentary":
                continue
            body = "\n".join(
                c["text"]
                for c in item["content"]
                if c["type"] in ("input_text", "output_text")
            ).strip()
            if not body or body.startswith(
                (
                    "# AGENTS.md instructions",
                    "<environment_context>",
                    "<turn_aborted>",
                    "<skill>",
                    "<subagent_notification>",
                )
            ):
                continue
        elif (
            kind in ("custom_tool_call", "function_call")
            and item.get("name") == "apply_patch"
        ):
            body = item.get("input") or item.get("arguments") or ""
            role = "patch_attempt"
        elif kind == "function_call" and item.get("name") == "exec":
            # Extract literal patch calls only. Never evaluate archived code.
            code = item.get("arguments", "")
            patches = re.findall(
                r"\*\*\* Begin Patch.*?\*\*\* End Patch", code, re.DOTALL
            )
            if not patches:
                continue
            body, role = "\n".join(patches), "patch_attempt"
        else:
            continue
        yield line, local_time(event["timestamp"]), role, body


def sync_codex(db, blocked, excluded, initial, selected):
    state = ROOT / "state_5.sqlite"
    with sqlite3.connect(state.as_uri() + "?mode=ro", uri=True) as source:
        rows = source.execute("""SELECT id,cwd,title,created_at,archived_at,git_branch,archived
            FROM threads WHERE source NOT LIKE '%subagent%'""").fetchall()
    source.close()
    # 未归档会话只在接入时选入，后续同步只跟踪已选 ID，不修改 Codex 状态库。
    rows = [row for row in rows if row[-1] or initial or row[0] in selected]
    files = {}
    locations = [(ARCHIVE, "rollout-*.jsonl*")]
    if any(not row[-1] for row in rows):
        locations.append((ROOT / "sessions", "**/rollout-*.jsonl*"))
    for folder, pattern in locations:
        for path in folder.glob(pattern):
            match = re.fullmatch(
                r"rollout-.*([0-9a-f-]{36})\.jsonl(?:\.zst)?", path.name
            )
            if match and path.resolve() == path and path.is_file():
                key = (match[1], folder == ARCHIVE)
                if key not in files or path.suffix == ".jsonl":
                    files[key] = path
    old = {
        r[0]: tuple(r[1:])
        for r in db.execute("SELECT * FROM tasks WHERE instr(id, ':')=0")
    }
    errors = []
    changed = 0
    with db:
        # Reconcile unarchives by id. Only replace a complete, readable snapshot.
        for uid in old.keys() - {row[0] for row in rows}:
            db.execute("DELETE FROM entries WHERE id=?", (uid,))
            db.execute("DELETE FROM tasks WHERE id=?", (uid,))
        for uid, cwd, title, start, archived, branch, native in rows:
            if uid in blocked or cwd in excluded:
                continue
            try:
                path = files[uid, bool(native)]
                added = selected.get(uid) or time.time()
                stat = path.stat()
                meta = (
                    cwd,
                    title,
                    local_time(start),
                    local_time(archived if native else added),
                    branch,
                    str(path),
                    f"{stat.st_size}-{stat.st_mtime_ns}",
                )
                if old.get(uid) == meta:
                    continue
                with sources.stream(path) as stream:
                    data = list(records(stream))
                if not native and not data:
                    raise ValueError("没有可识别的问答")
                if path.stat().st_mtime_ns != stat.st_mtime_ns:
                    raise ValueError("文件正在变化")
            except sources.ERRORS as exc:
                errors.append([uid, str(exc)[:140]])
                continue
            db.execute("REPLACE INTO tasks VALUES(?,?,?,?,?,?,?,?)", (uid, *meta))
            db.execute("DELETE FROM entries WHERE id=?", (uid,))
            db.executemany(
                "INSERT INTO entries VALUES(?,?,?,?,?)", ((uid, *r) for r in data)
            )
            if not native:
                db.execute("INSERT OR IGNORE INTO selected VALUES(?,?)", (uid, added))
            changed += 1
    return changed, errors, len(rows)


def remove(db, uid):
    db.execute("DELETE FROM entries WHERE id=?", (uid,))
    db.execute("DELETE FROM tasks WHERE id=?", (uid,))


def update_session(db, item, added, after=None, excluded=()):
    uid = item["id"]
    path = Path(item["file"])
    version = sources.archive_version(item)
    signature = json.dumps([version, item.get("updated"), item["archived"], added])
    old = db.execute(
        "SELECT signature,archived FROM tasks WHERE id=?", (uid,)
    ).fetchone()
    if old and old[0] == signature:
        return 0
    rows = []
    for line, when, role, body in sources.records(item):
        if role in ("user", "assistant") and body:
            rows.append((uid, line, local_time(when), role, body))
    # A title change, tool event or background write alone is not a new message.
    if item["project"] in excluded or (
        after is not None and not any(r[1] > after for r in rows)
    ):
        return 0
    if not rows:
        raise ValueError("没有可识别的问答，保留旧索引")
    if not item["signature"] and version != sources.archive_version(item):
        raise ValueError("文件正在变化")
    if not isinstance(item["project"], str) or not isinstance(item["title"], str):
        raise TypeError("项目和标题应为文本")
    started = local_time(item["started"]) or rows[0][2]
    archived = (
        local_time(item["archived"] or added)
        or (old and old[1])
        or local_time(time.time())
    )
    title = item["title"] or next((r[4][:80] for r in rows if r[3] == "user"), "")
    with db:
        db.execute(
            "REPLACE INTO tasks VALUES(?,?,?,?,?,?,?,?)",
            (
                uid,
                item["project"],
                title,
                started,
                archived,
                None,
                str(path),
                signature,
            ),
        )
        db.execute("DELETE FROM entries WHERE id=?", (uid,))
        db.executemany("INSERT INTO entries VALUES(?,?,?,?,?)", rows)
        if added:
            db.execute("REPLACE INTO selected VALUES(?,?)", (uid, added))
    return 1


def connect_clients(db, clients, pending=False):
    if not isinstance(clients, list) or any(
        not isinstance(c, str) or c not in sources.BUILTINS for c in clients
    ):
        raise ValueError("请选择支持的客户端")
    previous = sources.connections(db)[0]
    # Disconnect stops future reads without changing source files or indexed conversations.
    with db:
        for source in sources.BUILTINS - set(clients):
            db.execute("DELETE FROM auto_clients WHERE source=?", (source,))
            db.execute(
                "DELETE FROM baseline WHERE id LIKE ? AND position>=0", (source + ":%",)
            )
        db.execute(
            "REPLACE INTO client_access VALUES(1,?,?)",
            (json.dumps(sorted(set(clients))), pending),
        )
    return set(clients) - previous


def automatic(db, directory, source, enabled):
    if source not in sources.connections(db)[0]:
        raise ValueError("请先接入该客户端")
    if source not in sources.BUILTINS - {"codex"} or type(enabled) is not bool:
        raise ValueError("请选择支持的客户端")
    if enabled == bool(
        db.execute("SELECT 1 FROM auto_clients WHERE source=?", (source,)).fetchone()
    ):
        return
    # Capture positions before enabling. Never treat an incomplete scan as an empty history.
    errors = []
    marks = []
    if enabled:
        for item in sources.discover(directory, errors, only=source):
            marks.append(
                (item["id"], sources.position(item), Path(item["file"]).suffix)
            )
        if errors:
            raise ValueError("来源扫描不完整，请检查客户端目录后重试")
    with db:
        db.execute("DELETE FROM baseline WHERE id LIKE ?", (source + ":%",))
        if enabled:
            db.executemany("INSERT INTO baseline VALUES(?,?,?)", marks)
            db.execute("INSERT INTO auto_clients VALUES(?)", (source,))
        else:
            db.execute("DELETE FROM auto_clients WHERE source=?", (source,))


def sync(db, directory, args, initial=frozenset()):
    schema(db)
    allowed, _ = sources.connections(db)
    if args.cmd == "connect":
        allowed = allowed & initial
    # Moving snapshots out of tasks also hides them from CLI and MCP searches.
    blocked = {
        r[0]
        for r in db.execute(
            "SELECT id FROM bin_tasks UNION SELECT id FROM deleted UNION SELECT id FROM dismissed"
        )
    }
    excluded = {r[0] for r in db.execute("SELECT project FROM excluded")}
    selected = dict(db.execute("SELECT id,added FROM selected"))
    if args.cmd == "unarchive":
        if args.id not in selected:
            raise ValueError("仅可移除手动选入的完整 ID。原生归档请在来源工具取消。")
        with db:
            db.execute("DELETE FROM selected WHERE id=?", (args.id,))
            db.execute("REPLACE INTO baseline VALUES(?,-1,'')", (args.id,))
            remove(db, args.id)
        selected.pop(args.id)
    errors = []
    if args.cmd in ("sessions", "archive"):
        source = args.source if args.cmd == "sessions" else args.id.split(":", 1)[0]
        if source not in allowed:
            raise ValueError("请先在选择收录中接入该客户端")
        items = list(sources.discover(directory, errors, source))
        if source not in sources.BUILTINS - {"codex"}:
            raise ValueError("请选择内置工具中的会话，外部导出请用 inbox")
        if args.cmd == "sessions":
            items = [item for item in items if item["id"] not in blocked]
            for item in items:
                item["selected"] = item["id"] in selected
                item.pop("signature")
                item.pop("workspace", None)
                item.pop("ambiguous", None)
                item["modified"] = local_time(
                    item.get("updated")
                    or (
                        Path(item["file"]).stat().st_mtime
                        if not item["file"].endswith((".vscdb", ".db"))
                        and Path(item["file"]).exists()
                        else item["started"]
                    )
                )
            items.sort(key=lambda i: i["modified"] or "", reverse=True)
            items = [
                i for i in items if args.project.casefold() in i["project"].casefold()
            ]
            return {
                "total": len(items),
                "sessions": items[args.skip : args.skip + args.limit],
                "pending": errors,
            }
        matches = [i for i in items if i["id"] == args.id]
        if len(matches) != 1:
            raise ValueError("未找到唯一会话，请用 sessions 核对完整来源和 ID")
        if args.id in blocked or matches[0]["project"] in excluded:
            raise ValueError("会话在回收站、已删除或项目已排除")
        update_session(db, matches[0], selected.get(args.id) or time.time())
        return {"archived_id": args.id, "pending": errors}
    previous = {r[0] for r in db.execute("SELECT id FROM tasks")}
    changed = codex = 0
    if (
        "codex" in allowed
        and (ROOT / "state_5.sqlite").exists()
        and (ARCHIVE.is_dir() or (ROOT / "sessions").is_dir())
    ):
        try:
            changed, errors, codex = sync_codex(
                db, blocked, excluded, "codex" in initial, selected
            )
        except sources.ERRORS as exc:
            errors.append(["codex", str(exc)[:120]])
    elif (
        "codex" in allowed
        and db.execute("SELECT 1 FROM tasks WHERE instr(id, ':')=0").fetchone()
    ):
        errors.append(["codex", "未找到 Codex 状态库，保留旧索引"])
    # Keep manual selections separate from native archive flags.
    known = {r[0] for r in db.execute("SELECT id FROM tasks WHERE instr(id, ':')>0")}
    seen = set()
    auto = {x[0] for x in db.execute("SELECT source FROM auto_clients")}
    marks = {
        uid: (pos, kind)
        for uid, pos, kind in db.execute("SELECT id,position,kind FROM baseline")
    }
    for item in sources.discover(
        directory,
        errors,
        selected=None if auto or initial else selected,
        allowed=allowed,
        include_inbox=args.cmd != "connect",
    ):
        uid = item["id"]
        seen.add(uid)
        if uid in blocked or item["project"] in excluded:
            continue
        if not (item["archived"] or item.get("native") or uid in selected):
            # 只在接入时回填当前可读的历史，复用手动收录的跟踪规则。
            if item["source"] in initial and uid not in known:
                if marks.get(uid, (0,))[0] < 0:
                    continue
                try:
                    changed += update_session(db, item, time.time(), excluded=excluded)
                except sources.ERRORS as exc:
                    errors.append([uid, str(exc)[:120]])
                continue
            if item["source"] in auto:
                pos, kind = marks.get(uid, (0, Path(item["file"]).suffix))
                if pos < 0:
                    continue
                try:
                    suffix = Path(item["file"]).suffix
                    current = sources.position(item)
                    if suffix != kind:
                        # Switching from a Cursor database to a transcript changes the line numbering.
                        with db:
                            db.execute(
                                "REPLACE INTO baseline VALUES(?,?,?)",
                                (uid, current, suffix),
                            )
                    elif current > pos:
                        changed += update_session(
                            db, item, time.time(), after=pos, excluded=excluded
                        )
                except sources.ERRORS as exc:
                    errors.append([uid, str(exc)[:120]])
                continue
            if (
                uid in known
                and item["source"] in ("cursor", "opencode")
                and item.get("confirmed", True)
            ):
                with db:
                    remove(db, uid)
            continue
        try:
            changed += update_session(db, item, selected.get(uid), excluded=excluded)
        except sources.ERRORS as exc:
            errors.append([uid, str(exc)[:120]])
    for uid in sorted(known - seen):
        if args.cmd == "connect" and uid.split(":", 1)[0] not in allowed:
            continue
        if uid.split(":", 1)[0] in sources.BUILTINS - allowed:
            continue
        if (
            uid.split(":", 1)[0] not in sources.BUILTINS
            and (directory / "inbox").is_dir()
        ):
            with db:
                remove(db, uid)
            continue
        errors.append([uid, "来源缺失，保留旧索引"])
    if (
        args.cmd == "sync"
        and db.execute(
            "SELECT 1 FROM archive_options WHERE key='document_folder' AND value='1'"
        ).fetchone()
    ):
        from archive_desk.services import documents, uploads

        with uploads.storage(directory, create=True) as queue:
            documents.ingest_folder(db, directory, errors, queue)
    added = sum(uid not in previous for (uid,) in db.execute("SELECT id FROM tasks"))
    with db:
        db.execute(
            "INSERT INTO sync_log VALUES(?,?,?,?,?)",
            (
                local_time(time.time()),
                changed,
                added,
                len(errors),
                json.dumps(errors[:20], ensure_ascii=False),
            ),
        )
        db.execute(
            "DELETE FROM sync_log WHERE rowid NOT IN (SELECT rowid FROM sync_log ORDER BY rowid DESC LIMIT 100)"
        )
    retrieval.refresh(db)
    if args.cmd == "sync":
        with db:
            db.execute("DELETE FROM sync_issues")
            db.executemany(
                "INSERT INTO sync_issues VALUES(?,?)",
                [(str(x[0]), str(x[1])[:200]) for x in errors],
            )
        insights.automatic(db, directory)
        from archive_desk.services import host_tasks

        host_tasks.schedule_reviews(db, directory / DB)
    counts = Counter(
        r[0].split(":", 1)[0] if ":" in r[0] else "codex"
        for r in db.execute("SELECT id FROM tasks")
    )
    return {
        "archived": codex + sum(counts.values()) - counts["codex"],
        "refreshed": changed,
        "added": added,
        "pending": errors,
        "indexed": sum(counts.values()),
        "sources": dict(counts),
        "messages": db.execute("SELECT count(*) FROM entries").fetchone()[0],
    }


def search(db, args):
    if getattr(args, "question", ""):
        return retrieval.search(db, args)
    args.project = retrieval.aliases(db).get(
        retrieval.normalize(args.project), args.project
    )
    names = project_names.read(db)
    paths = catalog.project_scope(db, args.project)
    category = getattr(args, "category", "")
    ids = retrieval.scope_ids(db, args, category)
    words = [w.casefold() for w in args.words]
    hits = []
    for task in db.execute("SELECT * FROM tasks ORDER BY started DESC"):
        info = dict(task)
        uid = info["id"]
        if ids is not None:
            if uid not in ids:
                continue
            if category:
                info["category"] = category
        info["source"] = uid.split(":", 1)[0] if ":" in uid else "codex"
        info["location"] = (
            "ordinal"
            if info["source"] in sources.catalog.EXTRA
            or info["file"].endswith((".db", ".vscdb"))
            else "line"
        )
        if args.source and info["source"] != args.source:
            continue
        if not uid.startswith(args.id) or (
            info["project"] not in paths
            if paths
            else args.project.casefold() not in info["project"].casefold()
        ):
            continue
        info.pop("signature")
        if info["project"] in names:
            info["chineseName"] = names[info["project"]]
        meta = " ".join(
            str(info.get(k) or "")
            for k in ("title", "project", "branch", "chineseName")
        ).casefold()
        missing = {w for w in words if w not in meta}
        results = []
        # Metadata-only queries and exact line lookups need no full transcript.
        if (
            not words
            and not args.excerpts
            and not args.line
            and args.start == "0000"
            and args.end == "9999"
        ):
            count = db.execute(
                "SELECT count(*) FROM entries WHERE id=?", (uid,)
            ).fetchone()[0]
            if count:
                info.update(matches=count, evidence=[])
                date = (
                    (info["archived"] or info["started"])
                    if args.recent
                    else info["started"]
                )
                hits.append(((0, 0, date or ""), info))
            continue
        entries = (
            db.execute("SELECT * FROM entries WHERE id=? AND line=?", (uid, args.line))
            if args.line
            else db.execute("SELECT * FROM entries WHERE id=? ORDER BY line", (uid,))
        )
        for entry in entries:
            if (args.start != "0000" or args.end != "9999") and (
                not entry["time"] or not args.start <= entry["time"][:10] <= args.end
            ):
                continue
            if args.line and args.line != entry["line"]:
                continue
            body = entry["body"]
            folded = body.casefold()
            found = [w for w in words if w in folded]
            missing.difference_update(found)
            if words and not found and not all(w in meta for w in words):
                continue
            offset = (
                args.offset
                if args.line
                else max(0, min((folded.find(w) for w in found), default=0) - 100)
            )
            length = 5000 if args.line else 480
            results.append(
                (
                    len(found),
                    entry["line"],
                    {
                        "line": entry["line"],
                        "time": entry["time"],
                        "role": entry["role"],
                        "text": body[offset : offset + length],
                        "offset": offset,
                        "size": len(body),
                    },
                )
            )
        if missing or not results:
            continue
        results.sort(reverse=True)
        info["matches"] = len(results)
        info["evidence"] = [
            r[2] for r in results[args.skip : args.skip + args.excerpts]
        ]
        date = (info["archived"] or info["started"]) if args.recent else info["started"]
        hits.append(((results[0][0], sum(w in meta for w in words), date or ""), info))
    hits.sort(key=lambda h: h[0], reverse=True)
    start = getattr(args, "result_skip", 0)
    return {
        "total": len(hits),
        "tasks": [h[1] for h in hits[start : start + args.limit]],
    }


def watch(enabled, hour=0, minute=0):
    if enabled:
        SUPPORT.mkdir(parents=True, exist_ok=True)
        script = SUPPORT / "sync.py"
        build_worker(Path(__file__).resolve().parents[1], script)
    if desktop.WINDOWS:
        if not enabled:
            if AGENT.exists():
                desktop.windows_task(AGENT, "Delete")
                AGENT.unlink()
            return
        spec = {
            "StartCalendarInterval": {"Hour": hour, "Minute": minute},
            "root": str(ROOT),
        }
        tmp = AGENT.with_suffix(".tmp")
        tmp.write_bytes(plistlib.dumps(spec))
        try:
            desktop.windows_task(AGENT, "Create", f"{hour:02d}:{minute:02d}")
            tmp.replace(AGENT)
        finally:
            tmp.unlink(missing_ok=True)
        return
    domain = f"gui/{os.getuid()}"
    previous = AGENT.read_bytes() if AGENT.exists() else None
    if AGENT.exists():
        job = domain + "/" + LABEL
        if (
            subprocess.run(
                ["launchctl", "print", job], stdout=subprocess.DEVNULL, check=False
            ).returncode
            == 0
        ):
            subprocess.run(["launchctl", "bootout", job], check=True)
        AGENT.unlink()
    if not enabled:
        return
    AGENT.parent.mkdir(parents=True, exist_ok=True)
    spec = {
        "Label": LABEL,
        "ProgramArguments": [sys.executable, str(script), "sync"],
        "EnvironmentVariables": {
            "CODEX_HOME": str(ROOT),
            "PATH": "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin",
        },
        "StartCalendarInterval": {"Hour": hour, "Minute": minute},
        "StandardErrorPath": str(SUPPORT / "sync.err"),
    }
    AGENT.write_bytes(plistlib.dumps(spec))
    try:
        subprocess.run(["launchctl", "bootstrap", domain, str(AGENT)], check=True)
    except (OSError, subprocess.CalledProcessError):
        # A rejected schedule should not silently replace the previous calendar.
        if previous:
            AGENT.write_bytes(previous)
            subprocess.run(["launchctl", "bootstrap", domain, str(AGENT)], check=False)
        else:
            AGENT.unlink(missing_ok=True)
        raise
