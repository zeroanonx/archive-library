"""Local Codex archive index, macOS. No network access."""
import argparse
import datetime as dt
import fcntl
import json
import os
from pathlib import Path
import plistlib
import re
import shutil
import sqlite3
import subprocess
import sys

os.umask(0o077)
HOME = Path.home()
ROOT = Path(os.environ.get("CODEX_HOME", HOME / ".codex")).resolve()
ARCHIVE = ROOT / "archived_sessions"
SUPPORT = HOME / "Library/Application Support/ArchiveDesk"
CONFIG = SUPPORT / "library.json"
LABEL = "local.archive-desk.sync"
AGENT = HOME / "Library/LaunchAgents" / (LABEL + ".plist")
DEFAULT = dict(name="开发档案", directory=str(HOME / "Documents/开发档案"))
DB = "archive-desk.sqlite3"


def output(value):
    print(json.dumps(value, ensure_ascii=False))


def local_time(stamp):
    if not stamp:
        return None
    if isinstance(stamp, str):
        stamp = re.sub(r"\.(\d+)", lambda m: "." + m[1][:6].ljust(6, "0"), stamp)
        date = dt.datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    else:
        date = dt.datetime.fromtimestamp(stamp)
    return date.astimezone().isoformat(timespec="seconds")


def records(stream):
    for line, raw in enumerate(stream, 1):
        if b'response_item' not in raw[:240]:
            continue
        event = json.loads(raw)
        item = event.get("payload") or {}
        kind = item.get("type")
        role = item.get("role")
        if kind == "message" and role in ("user", "assistant"):
            if item.get("phase") == "commentary":
                continue
            body = "\n".join(c["text"] for c in item["content"]
                             if c["type"] in ("input_text", "output_text")).strip()
            if not body or body.startswith(("# AGENTS.md instructions", "<environment_context>",
                                            "<turn_aborted>", "<skill>", "<subagent_notification>")):
                continue
        elif kind in ("custom_tool_call", "function_call") and item.get("name") == "apply_patch":
            body = item.get("input") or item.get("arguments") or ""
            role = "patch_attempt"
        elif kind == "function_call" and item.get("name") == "exec":
            # Extract literal patch calls only. Never evaluate archived code.
            code = item.get("arguments", "")
            patches = re.findall(r'\*\*\* Begin Patch.*?\*\*\* End Patch', code, re.S)
            if not patches:
                continue
            body, role = "\n".join(patches), "patch_attempt"
        else:
            continue
        yield line, local_time(event["timestamp"]), role, body


def read_file(path):
    if path.suffix != ".zst":
        with path.open("rb") as stream:
            return list(records(stream))
    binary = shutil.which("zstd")
    if not binary:
        raise RuntimeError("请先安装 zstd")
    with subprocess.Popen([binary, "-dc", str(path)], stdout=subprocess.PIPE) as proc:
        with proc.stdout:
            data = list(records(proc.stdout))
    if proc.returncode:
        raise ValueError("zstd 解压失败")
    return data


def sync(db):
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
    db.executescript("""
        CREATE TABLE IF NOT EXISTS tasks(id TEXT PRIMARY KEY, project, title, started,
            archived, branch, file, signature);
        CREATE TABLE IF NOT EXISTS entries(id, line, time, role, body, PRIMARY KEY(id,line));
    """)
    old = {r[0]:tuple(r[1:]) for r in db.execute("SELECT * FROM tasks")}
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
                meta = (cwd, title, local_time(start), local_time(archived), branch,
                        str(path), f"{stat.st_size}-{stat.st_mtime_ns}")
                if old.get(uid) == meta:
                    continue
                data = read_file(path)
                if path.stat().st_mtime_ns != stat.st_mtime_ns:
                    raise ValueError("文件正在变化")
            except (KeyError, OSError, ValueError, TypeError) as exc:
                errors.append([uid, str(exc)[:140]])
                continue
            db.execute("REPLACE INTO tasks VALUES(?,?,?,?,?,?,?,?)", (uid, *meta))
            db.execute("DELETE FROM entries WHERE id=?", (uid,))
            db.executemany("INSERT INTO entries VALUES(?,?,?,?,?)", ((uid, *r) for r in data))
            changed += 1
    return dict(archived=len(rows), refreshed=changed, pending=errors,
                indexed=db.execute("SELECT count(*) FROM tasks").fetchone()[0],
                messages=db.execute("SELECT count(*) FROM entries").fetchone()[0])


def search(db, args):
    words = [w.casefold() for w in args.words]
    hits = []
    for task in db.execute("SELECT * FROM tasks ORDER BY started DESC"):
        info = dict(task)
        uid = info["id"]
        if not uid.startswith(args.id) or args.project.casefold() not in info["project"].casefold():
            continue
        info.pop("signature")
        meta = " ".join(str(info[k] or "") for k in ("title","project","branch")).casefold()
        missing = {w for w in words if w not in meta}
        results = []
        for entry in db.execute("SELECT * FROM entries WHERE id=? ORDER BY line", (uid,)):
            if not args.start <= entry["time"][:10] <= args.end:
                continue
            if args.line and args.line != entry["line"]:
                continue
            body = entry["body"]
            folded = body.casefold()
            found = [w for w in words if w in folded]
            missing.difference_update(found)
            if words and not found and not all(w in meta for w in words):
                continue
            offset = args.offset if args.line else max(0, min((folded.find(w) for w in found), default=0)-100)
            length = 5000 if args.line else 480
            results.append((len(found), entry["line"], dict(line=entry["line"], time=entry["time"],
                role=entry["role"], text=body[offset:offset+length], offset=offset, size=len(body))))
        if missing or not results:
            continue
        results.sort(reverse=True)
        info["matches"] = len(results)
        info["evidence"] = [r[2] for r in results[args.skip:args.skip+args.excerpts]]
        hits.append(((results[0][0], sum(w in meta for w in words), (info["archived"] or info["started"]) if args.recent else info["started"]), info))
    hits.sort(key=lambda h:h[0], reverse=True)
    return dict(total=len(hits), tasks=[h[1] for h in hits[:args.limit]])


def watch(enabled):
    domain = f"gui/{os.getuid()}"
    if AGENT.exists():
        job = domain + "/" + LABEL
        if subprocess.run(["launchctl", "print", job], stdout=subprocess.DEVNULL).returncode == 0:
            subprocess.run(["launchctl", "bootout", job], check=True)
        AGENT.unlink()
    if not enabled:
        return
    AGENT.parent.mkdir(parents=True, exist_ok=True)
    script = SUPPORT / "sync.py"
    shutil.copyfile(__file__, script)
    spec = dict(Label=LABEL, ProgramArguments=[sys.executable, str(script), "sync"],
                EnvironmentVariables=dict(CODEX_HOME=str(ROOT), PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"),
                WatchPaths=[str(ARCHIVE)], StartInterval=300, RunAtLoad=True,
                StandardErrorPath=str(SUPPORT / "sync.err"))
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
    query.add_argument("--recent", action="store_true")
    query.add_argument("words", nargs="*")
    for key, default in (("id",""), ("project",""), ("start","0000"), ("end","9999")):
        query.add_argument("--"+key, default=default)
    for key, default in (("line",0), ("offset",0), ("skip",0), ("excerpts",3), ("limit",6)):
        query.add_argument("--"+key, type=int, default=default)
    args = parser.parse_args()
    if args.cmd == "stop":
        watch(False)
        return output({"watch":False})
    if args.cmd == "setup":
        directory = Path(args.directory).expanduser()
        if not args.name.strip() or not directory.is_absolute() or directory.resolve().is_relative_to(ROOT):
            parser.error("提供非空名称和 Codex 数据目录以外的绝对路径")
        config = dict(name=args.name.strip(), directory=str(directory.resolve()))
    elif CONFIG.exists():
        config = json.loads(CONFIG.read_text())
    else:
        return output(dict(setup_required=True, preset=DEFAULT))
    if args.cmd == "status":
        return output(dict(**config, agent_file=AGENT.exists(), database=(Path(config["directory"])/DB).exists()))
    if args.cmd == "watch":
        watch(True)
        return output({"watch":True})
    SUPPORT.mkdir(parents=True, exist_ok=True)
    with (SUPPORT / "sync.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        directory = Path(config["directory"])
        if args.cmd == "setup":
            directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        dest = directory / DB
        if dest.is_symlink():
            parser.error("索引文件不能为符号链接")
        db = sqlite3.connect(dest)
        db.row_factory = sqlite3.Row
        if db.execute("PRAGMA application_id").fetchone()[0] != 1095910212:
            if db.execute("SELECT count(*) FROM sqlite_master").fetchone()[0]:
                parser.error("目标存在其他数据库")
            db.execute("PRAGMA application_id=1095910212")
        result = sync(db)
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
