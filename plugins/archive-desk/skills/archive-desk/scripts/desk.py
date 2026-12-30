"""Local multi-source archive index, macOS. No network access."""

import argparse
import datetime as dt
import fcntl
import json
import os
import plistlib
import re
import shutil
import sqlite3
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

import sources

os.umask(0o077)
HOME = Path.home()
ROOT = Path(os.environ.get("CODEX_HOME", HOME / ".codex")).resolve()
ARCHIVE = ROOT / "archived_sessions"
SUPPORT = HOME / "Library/Application Support/ArchiveDesk"
CONFIG = SUPPORT / "library.json"
LABEL = "local.archive-desk.sync"
AGENT = HOME / "Library/LaunchAgents" / (LABEL + ".plist")
DEFAULT = {"name": "归档知识库", "directory": str(HOME / "Documents/归档知识库")}
DB = "archive-desk.sqlite3"


def output(value):
    print(json.dumps(value, ensure_ascii=False))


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


def sync_codex(db):
    state = ROOT / "state_5.sqlite"
    with sqlite3.connect(state.as_uri() + "?mode=ro", uri=True) as source:
        rows = source.execute("""SELECT id,cwd,title,created_at,archived_at,git_branch
            FROM threads WHERE archived=1 AND source NOT LIKE '%subagent%'""").fetchall()
    source.close()
    files = {}
    for path in ARCHIVE.iterdir():
        match = re.fullmatch(r"rollout-.*([0-9a-f-]{36})\.jsonl(?:\.zst)?", path.name)
        if match and not path.is_symlink() and path.is_file():
            uid = match[1]
            if uid not in files or path.suffix == ".jsonl":
                files[uid] = path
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
        for uid, cwd, title, start, archived, branch in rows:
            try:
                path = files[uid]
                stat = path.stat()
                meta = (
                    cwd,
                    title,
                    local_time(start),
                    local_time(archived),
                    branch,
                    str(path),
                    f"{stat.st_size}-{stat.st_mtime_ns}",
                )
                if old.get(uid) == meta:
                    continue
                with sources.stream(path) as stream:
                    data = list(records(stream))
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
            changed += 1
    return changed, errors, len(rows)


def remove(db, uid):
    db.execute("DELETE FROM entries WHERE id=?", (uid,))
    db.execute("DELETE FROM tasks WHERE id=?", (uid,))


def update_session(db, item, added):
    uid = item["id"]
    path = Path(item["file"])
    version = item["signature"] or sources.stamp(path)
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
    if not rows:
        raise ValueError("没有可识别的问答，保留旧索引")
    if not item["signature"] and version != sources.stamp(path):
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


def sync(db, directory, args):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS tasks(id TEXT PRIMARY KEY, project, title, started,
            archived, branch, file, signature);
        CREATE TABLE IF NOT EXISTS entries(id, line, time, role, body, PRIMARY KEY(id,line));
        CREATE TABLE IF NOT EXISTS selected(id TEXT PRIMARY KEY, added REAL);
    """)
    selected = dict(db.execute("SELECT id,added FROM selected"))
    if args.cmd == "unarchive":
        if args.id not in selected:
            raise ValueError("仅可移除手动选入的完整 ID。原生归档请在来源工具取消。")
        with db:
            db.execute("DELETE FROM selected WHERE id=?", (args.id,))
            remove(db, args.id)
        selected.pop(args.id)
    errors = []
    if args.cmd in ("sessions", "archive"):
        source = args.source if args.cmd == "sessions" else args.id.split(":", 1)[0]
        items = list(sources.discover(directory, errors, source))
        if source not in sources.BUILTINS - {"codex"}:
            raise ValueError("请选择内置工具中的会话，外部导出请用 inbox")
        if args.cmd == "sessions":
            for item in items:
                item["selected"] = item["id"] in selected
                item.pop("signature")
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
        update_session(db, matches[0], selected.get(args.id) or time.time())
        return {"archived_id": args.id, "pending": errors}
    changed = codex = 0
    if (ROOT / "state_5.sqlite").exists():
        try:
            changed, errors, codex = sync_codex(db)
        except sources.ERRORS as exc:
            errors.append(["codex", str(exc)[:120]])
    elif db.execute("SELECT 1 FROM tasks WHERE instr(id, ':')=0").fetchone():
        errors.append(["codex", "未找到 Codex 状态库，保留旧索引"])
    # Keep manual selections separate from native archive flags.
    known = {r[0] for r in db.execute("SELECT id FROM tasks WHERE instr(id, ':')>0")}
    seen = set()
    for item in sources.discover(directory, errors, selected=selected):
        uid = item["id"]
        seen.add(uid)
        if not (item["archived"] or item.get("native") or uid in selected):
            if (
                uid in known
                and item["source"] in ("cursor", "opencode")
                and item.get("confirmed", True)
            ):
                with db:
                    remove(db, uid)
            continue
        try:
            changed += update_session(db, item, selected.get(uid))
        except sources.ERRORS as exc:
            errors.append([uid, str(exc)[:120]])
    for uid in sorted(known - seen):
        if (
            uid.split(":", 1)[0] not in sources.BUILTINS
            and (directory / "inbox").is_dir()
        ):
            with db:
                remove(db, uid)
            continue
        errors.append([uid, "来源缺失，保留旧索引"])
    counts = Counter(
        r[0].split(":", 1)[0] if ":" in r[0] else "codex"
        for r in db.execute("SELECT id FROM tasks")
    )
    return {
        "archived": codex + sum(counts.values()) - counts["codex"],
        "refreshed": changed,
        "pending": errors,
        "indexed": sum(counts.values()),
        "sources": dict(counts),
        "messages": db.execute("SELECT count(*) FROM entries").fetchone()[0],
    }


def search(db, args):
    words = [w.casefold() for w in args.words]
    hits = []
    for task in db.execute("SELECT * FROM tasks ORDER BY started DESC"):
        info = dict(task)
        uid = info["id"]
        info["source"] = uid.split(":", 1)[0] if ":" in uid else "codex"
        info["location"] = (
            "ordinal" if info["file"].endswith((".db", ".vscdb")) else "line"
        )
        if args.source and info["source"] != args.source:
            continue
        if (
            not uid.startswith(args.id)
            or args.project.casefold() not in info["project"].casefold()
        ):
            continue
        info.pop("signature")
        meta = " ".join(
            str(info[k] or "") for k in ("title", "project", "branch")
        ).casefold()
        missing = {w for w in words if w not in meta}
        results = []
        for entry in db.execute(
            "SELECT * FROM entries WHERE id=? ORDER BY line", (uid,)
        ):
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
    return {"total": len(hits), "tasks": [h[1] for h in hits[: args.limit]]}


def watch(enabled):
    domain = f"gui/{os.getuid()}"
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
    script = SUPPORT / "sync.py"
    shutil.copyfile(sources.__file__, SUPPORT / "sources.py")
    shutil.copyfile(__file__, script)
    spec = {
        "Label": LABEL,
        "ProgramArguments": [sys.executable, str(script), "sync"],
        "EnvironmentVariables": {
            "CODEX_HOME": str(ROOT),
            "PATH": "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin",
        },
        "StartCalendarInterval": {"Hour": 0, "Minute": 0},
        "StandardErrorPath": str(SUPPORT / "sync.err"),
    }
    AGENT.write_bytes(plistlib.dumps(spec))
    subprocess.run(["launchctl", "bootstrap", domain, str(AGENT)], check=True)


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="cmd", required=True)
    for cmd in ("status", "sync", "stop", "watch"):
        sub.add_parser(cmd)
    setup = sub.add_parser("setup")
    setup.add_argument("--name", required=True)
    setup.add_argument("--directory", required=True)
    query = sub.add_parser("search")
    query.add_argument("--source")
    listing = sub.add_parser("sessions")
    listing.add_argument(
        "--source", required=True, choices=sorted(sources.BUILTINS - {"codex"})
    )
    listing.add_argument("--project", default="")
    listing.add_argument("--limit", type=int, default=10)
    listing.add_argument("--skip", type=int, default=0)
    for action in ("archive", "unarchive"):
        sub.add_parser(action).add_argument("--id", required=True)
    query.add_argument("--recent", action="store_true")
    query.add_argument("words", nargs="*")
    for key, default in (
        ("id", ""),
        ("project", ""),
        ("start", "0000"),
        ("end", "9999"),
    ):
        query.add_argument("--" + key, default=default)
    for key, default in (
        ("line", 0),
        ("offset", 0),
        ("skip", 0),
        ("excerpts", 3),
        ("limit", 6),
    ):
        query.add_argument("--" + key, type=int, default=default)
    args = parser.parse_args()
    if args.cmd == "stop":
        watch(False)
        return output({"watch": False})
    if args.cmd == "setup":
        directory = Path(args.directory).expanduser()
        if (
            not args.name.strip()
            or not directory.is_absolute()
            or directory.resolve().is_relative_to(ROOT)
        ):
            parser.error("提供非空名称和 Codex 数据目录以外的绝对路径")
        config = {"name": args.name.strip(), "directory": str(directory.resolve())}
    elif CONFIG.exists():
        config = json.loads(CONFIG.read_text())
    else:
        return output({"setup_required": True, "preset": DEFAULT})
    if args.cmd == "status":
        return output(
            dict(
                **config,
                agent_file=AGENT.exists(),
                database=(Path(config["directory"]) / DB).exists(),
            )
        )
    if args.cmd == "watch":
        watch(True)
        return output({"watch": True})
    SUPPORT.mkdir(parents=True, exist_ok=True)
    with (SUPPORT / "sync.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        directory = Path(config["directory"])
        if args.cmd == "setup":
            directory.mkdir(mode=0o700, parents=True, exist_ok=True)
            (directory / "inbox").mkdir(mode=0o700, exist_ok=True)
        dest = directory / DB
        if dest.is_symlink():
            parser.error("索引文件不能为符号链接")
        db = sqlite3.connect(dest)
        db.row_factory = sqlite3.Row
        if db.execute("PRAGMA application_id").fetchone()[0] != 1095910212:
            if db.execute("SELECT count(*) FROM sqlite_master").fetchone()[0]:
                parser.error("目标存在其他数据库")
            db.execute("PRAGMA application_id=1095910212")
        try:
            # Scheduled searches use the last snapshot. On-demand mode refreshes first.
            if args.cmd == "search" and AGENT.exists():
                result = {"snapshot": True}
            else:
                result = sync(db, directory, args)
        except sources.ERRORS as exc:
            parser.error(str(exc))
        if args.cmd == "setup":
            tmp = CONFIG.with_suffix(".tmp")
            tmp.write_text(json.dumps(config, ensure_ascii=False))
            tmp.replace(CONFIG)
        if args.cmd == "search":
            result.update(search(db, args))
        db.close()
        output(dict(**config, **result))


if __name__ == "__main__":
    main()
