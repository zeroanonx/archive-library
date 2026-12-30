"""Local multi-source archive index, macOS and Windows. Optional loopback-only viewer."""

import argparse
import datetime as dt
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

import desktop
import retrieval
import sources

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


def output(value):
    print(json.dumps(value, ensure_ascii=False))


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


def schema(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS tasks(id TEXT PRIMARY KEY, project, title, started,
            archived, branch, file, signature);
        CREATE TABLE IF NOT EXISTS entries(id, line, time, role, body, PRIMARY KEY(id,line));
        CREATE TABLE IF NOT EXISTS selected(id TEXT PRIMARY KEY, added REAL);
    """)
    db.executescript("""
        CREATE TABLE IF NOT EXISTS bin_tasks AS SELECT * FROM tasks WHERE 0;
        CREATE UNIQUE INDEX IF NOT EXISTS bin_id ON bin_tasks(id);
        CREATE TABLE IF NOT EXISTS bin_entries AS SELECT * FROM entries WHERE 0;
        CREATE UNIQUE INDEX IF NOT EXISTS bin_line ON bin_entries(id,line);
        CREATE TABLE IF NOT EXISTS labels(id TEXT PRIMARY KEY, alias TEXT, starred INTEGER DEFAULT 0, pinned INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS removed_images(id TEXT, token TEXT, PRIMARY KEY(id,token));
        CREATE TABLE IF NOT EXISTS dismissed(id TEXT PRIMARY KEY);
        CREATE TABLE IF NOT EXISTS client_access(id INTEGER PRIMARY KEY CHECK(id=1), clients TEXT NOT NULL, pending INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS auto_clients(source TEXT PRIMARY KEY);
        CREATE TABLE IF NOT EXISTS baseline(id TEXT PRIMARY KEY, position INTEGER, kind TEXT);
        CREATE TABLE IF NOT EXISTS excluded(project TEXT PRIMARY KEY);
        CREATE TABLE IF NOT EXISTS deleted(id TEXT PRIMARY KEY);
        CREATE TABLE IF NOT EXISTS sync_log(at TEXT, refreshed INTEGER, added INTEGER, pending INTEGER, detail TEXT);
    """)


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
    words = [w.casefold() for w in args.words]
    hits = []
    for task in db.execute("SELECT * FROM tasks ORDER BY started DESC"):
        info = dict(task)
        uid = info["id"]
        info["source"] = uid.split(":", 1)[0] if ":" in uid else "codex"
        info["location"] = (
            "ordinal"
            if info["source"] in sources.catalog.EXTRA
            or info["file"].endswith((".db", ".vscdb"))
            else "line"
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


def watch(enabled, hour=0, minute=0):
    if enabled:
        SUPPORT.mkdir(parents=True, exist_ok=True)
        script = SUPPORT / "sync.py"
        for module in (
            desktop,
            sources.catalog,
            sources.transcripts,
            sources,
            retrieval,
        ):
            shutil.copyfile(module.__file__, SUPPORT / Path(module.__file__).name)
        shutil.copyfile(__file__, script)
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


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="cmd", required=True)
    for cmd in ("status", "sync", "stop", "watch"):
        sub.add_parser(cmd)
    sub.add_parser("web")
    detect = sub.add_parser("detect")
    mode = detect.add_mutually_exclusive_group()
    mode.add_argument(
        "--ai", action="store_true", help="从标准输入接收当前 AI 的检测结果"
    )
    mode.add_argument("--local", action="store_true", help="仅执行本地检测")
    mode.add_argument(
        "--plan", action="store_true", help="显示宿主检测规范，不执行扫描"
    )
    adapt = sub.add_parser("adapt")
    adapt.add_argument("--source", required=True)
    adapt.add_argument("--input", required=True, type=Path)
    adapt.add_argument("--mapping", type=Path)
    activation = adapt.add_mutually_exclusive_group()
    activation.add_argument("--enable", action="store_true")
    activation.add_argument("--inspect", action="store_true")

    setup = sub.add_parser("setup")
    setup.add_argument("--clients", nargs="*", choices=sorted(sources.BUILTINS))
    setup.add_argument("--name", required=True)
    setup.add_argument("--directory", required=True)
    query = sub.add_parser("search")
    sub.add_parser("index")
    history = sub.add_parser("source")
    history.add_argument("--repo", required=True)
    selector = history.add_mutually_exclusive_group(required=True)
    selector.add_argument("--keyword")
    selector.add_argument("--commit")
    history.add_argument("--start", default="0000")
    history.add_argument("--end", default="9999")
    alias = sub.add_parser("alias")
    alias.add_argument("project")
    alias.add_argument("names", nargs="*")
    query.add_argument("--source")
    query.add_argument("--question", default="")
    query.add_argument("--stage", choices=["summary", "evidence"], default="summary")
    query.add_argument("--turn", type=int, default=0)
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
    if (
        args.cmd == "search"
        and args.question
        and (args.words or args.line or args.recent)
    ):
        parser.error("--question 与关键词、--line、--recent 不能混用")
    if args.cmd == "detect":
        if args.plan:
            return output(
                {
                    "clients": sorted(sources.BUILTINS),
                    "root": str(ROOT),
                    "hints": sources.catalog.HINTS,
                    "locations": {
                        key: list(map(str, paths))
                        for key, paths in sources.catalog.legacy_paths(
                            sources.HOME, ROOT, sources.CURSOR, sources.OPEN
                        ).items()
                    },
                    "patterns": {
                        key: sources.catalog.patterns_for(key)
                        for key in sources.catalog.EXTRA
                    },
                    "exports": str(
                        Path(
                            json.loads(CONFIG.read_text(encoding="utf-8"))["directory"]
                        )
                        / "exports"
                    )
                    if CONFIG.exists()
                    else None,
                    "response": {"complete": True, "clients": [], "unknown": []},
                    "opaque": sources.catalog.OPAQUE,
                    "apps": sources.catalog.APPS,
                }
            )
        survey = None
        if args.ai:
            try:
                survey = json.load(sys.stdin)
            except (ValueError, OSError):
                survey = {}
            if survey is None:
                survey = {}
        return output(detection(submitted=survey, local=args.local))
    if args.cmd == "source":
        from history import history as lookup

        try:
            return output(lookup(args))
        except sources.ERRORS as exc:
            parser.error(str(exc))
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
        config = json.loads(CONFIG.read_text(encoding="utf-8"))
    else:
        return output(
            {
                "setup_required": True,
                "preset": DEFAULT,
                **detection(),
            }
        )
    if args.cmd == "status":
        return output(
            dict(
                **config,
                **detection(directory=Path(config["directory"])),
                agent_file=AGENT.exists(),
                database=(Path(config["directory"]) / DB).exists(),
            )
        )
    if args.cmd == "web":
        from viewer import serve

        return serve(Path(config["directory"]) / DB, config["name"])
    if args.cmd == "watch":
        watch(True)
        return output({"watch": True})
    SUPPORT.mkdir(parents=True, exist_ok=True)
    with (SUPPORT / "sync.lock").open("a") as lock:
        desktop.lock_file(lock, wait=True)
        directory = Path(config["directory"])
        if args.cmd == "setup":
            directory.mkdir(mode=0o700, parents=True, exist_ok=True)
            (directory / "inbox").mkdir(mode=0o700, exist_ok=True)
        if args.cmd == "adapt":
            from adapters import adapt

            try:
                return output(adapt(directory, args))
            except sources.ERRORS as exc:
                parser.error(str(exc))
        dest = directory / DB
        if dest.is_symlink():
            parser.error("索引文件不能为符号链接")
        db = sqlite3.connect(dest)
        db.row_factory = sqlite3.Row
        fresh = db.execute("PRAGMA application_id").fetchone()[0] != 1095910212
        if fresh:
            if db.execute("SELECT count(*) FROM sqlite_master").fetchone()[0]:
                parser.error("目标存在其他数据库")
            db.execute("PRAGMA application_id=1095910212")
        try:
            if args.cmd in ("index", "alias"):
                if fresh:
                    parser.error("请先初始化知识库")
                if args.cmd == "alias":
                    return output(retrieval.set_aliases(db, args.project, args.names))
                retrieval.refresh(db)
                return output(
                    {"turns": db.execute("SELECT count(*) FROM turns").fetchone()[0]}
                )
            initial = set()
            if args.cmd == "setup" and (fresh or args.clients is not None):
                schema(db)
                initial = connect_clients(
                    db, args.clients or [], pending=args.clients is None
                )
                if fresh:
                    initial = set(args.clients or [])
            # Scheduled searches use the last snapshot. On-demand mode refreshes first.
            if args.cmd == "search" and AGENT.exists():
                if args.question:
                    retrieval.refresh(db)
                result = {"snapshot": True}
            else:
                result = sync(db, directory, args, initial)
            if args.cmd == "search":
                result.update(search(db, args))
        except sources.ERRORS as exc:
            parser.error(str(exc))
        if args.cmd == "setup":
            connected, pending = sources.connections(db)
            result.update(
                **detection(directory=Path(config["directory"])),
                clients=sorted(connected),
                choose_clients=pending,
            )
            tmp = CONFIG.with_suffix(".tmp")
            tmp.write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")
            tmp.replace(CONFIG)
        db.close()
        output(dict(**config, **result))


if __name__ == "__main__":
    # Windows 计划任务独立于启动网页的终端，复用创建任务时选用的 Codex 目录。
    if desktop.WINDOWS and Path(__file__).name == "sync.py":
        sys.stderr = (SUPPORT / "sync.err").open("a", encoding="utf-8")
        ROOT = Path(plistlib.loads(AGENT.read_bytes())["root"])
        ARCHIVE = ROOT / "archived_sessions"
    main()
