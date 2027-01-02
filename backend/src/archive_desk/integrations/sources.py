"""Read local session metadata first. Read conversation text only for selected sessions."""

import hashlib
import json
import re
import shutil
import sqlite3
import subprocess
from contextlib import closing, contextmanager
from itertools import chain
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import url2pathname

from archive_desk.infrastructure import desktop
from archive_desk.integrations import clients as catalog
from archive_desk.integrations import transcripts

HOME = Path.home()
CURSOR = (
    desktop.ROAMING / "Cursor/User"
    if desktop.WINDOWS
    else HOME / "Library/Application Support/Cursor/User"
)
OPEN = HOME / ".local/share/opencode/opencode.db"
ERRORS = (
    OSError,
    sqlite3.Error,
    ValueError,
    KeyError,
    TypeError,
    AttributeError,
    OverflowError,
    subprocess.SubprocessError,
)
LEGACY = {"cursor", "claude", "workbuddy", "dsh", "opencode", "codex"}
BUILTINS = LEGACY | catalog.EXTRA.keys()


def readonly(path):
    return sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=1)


def stamp(path):
    stat = path.stat()
    return f"{stat.st_size}-{stat.st_mtime_ns}"


@contextmanager
def stream(path):
    if path.suffix not in (".zstd", ".zst"):
        with path.open("rb") as f:
            yield f
        return
    binary = shutil.which("zstd")
    if not binary:
        raise ValueError("请先安装 zstd")
    with subprocess.Popen(
        [binary, "-dc", str(path)], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL
    ) as proc:
        with proc.stdout:
            yield proc.stdout
        if proc.wait():
            raise ValueError("zstd 解压失败")


def session(
    source, key, path, project="", started=None, archived=None, title="", signature=None
):
    return {
        "id": f"{source}:{key}",
        "source": source,
        "file": str(path),
        "project": project or "",
        "started": started,
        "archived": archived,
        "title": title or "",
        "signature": signature,
    }


def files(source, root, pattern, errors, selected=None):
    for path in root.glob(pattern):
        if not path.is_file() or path.resolve() != path:
            continue
        try:
            project = path.parent.name
            key = path.stem
            if source == "dsh":
                if selected is not None and "dsh:" + path.parent.name not in selected:
                    continue
                # DSH records delegation depth in the compressed session header.
                cmd = ["zstd", "-dc", str(path)]
                with subprocess.Popen(
                    cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL
                ) as proc:
                    try:
                        header = json.loads(proc.stdout.readline())
                    finally:
                        proc.stdout.close()
                if header.get("delegationDepth", 0) or header["type"] != "session":
                    continue
                yield session(
                    source, header["id"], path, header["cwd"], header["createdAt"]
                )
                continue
            if source == "cursor":
                project = path.relative_to(root).parts[0]
            if source == "claude" and key.startswith("agent-"):
                continue
            yield dict(session(source, key, path, project), confirmed=False)
        except ERRORS as exc:
            errors.append([source + ":" + path.parent.name, str(exc)[:120]])


def cursor_sessions(errors):
    # Workspace headers and transcript files can exist independently.
    items = {
        s["id"]: s
        for pattern in ("*/agent-transcripts/*/*.jsonl", "*/agent-transcripts/*.jsonl")
        for s in files("cursor", HOME / ".cursor/projects", pattern, errors)
    }
    global_db = CURSOR / "globalStorage/state.vscdb"
    for db in (CURSOR / "workspaceStorage").glob("*/state.vscdb"):
        try:
            with closing(readonly(db)) as conn:
                row = conn.execute(
                    "SELECT value FROM ItemTable WHERE key='composer.composerData'"
                ).fetchone()
            if not row:
                continue
            workspace = db.with_name("workspace.json")
            folder = (
                json.loads(workspace.read_text(encoding="utf-8")).get("folder", "")
                if workspace.exists()
                else ""
            )
            for x in json.loads(row[0]).get("allComposers", []):
                uid = x["composerId"]
                if x.get("isBestOfNSubcomposer") or x.get("isDraft"):
                    items.pop("cursor:" + uid, None)
                    continue
                old = items.get("cursor:" + uid, {})
                path = Path(old.get("file", global_db))
                archived = x.get("isArchived")
                item = session(
                    "cursor",
                    uid,
                    path,
                    url2pathname(urlparse(folder).path) or old.get("project"),
                    x.get("createdAt"),
                    x.get("archivedAt"),
                    x.get("name"),
                )
                item["native"] = archived is True or bool(
                    x.get("archivedAt") and archived is None
                )
                item["confirmed"] = archived is not None
                # Keep the trusted discovery path for batch actions, not a path supplied by the UI.
                item["workspace"] = str(db)
                item["ambiguous"] = bool(old.get("workspace"))
                item["updated"] = x.get("lastUpdatedAt")
                items[item["id"]] = item
        except ERRORS as exc:
            errors.append(["cursor:" + db.parent.name, str(exc)[:120]])
    yield from items.values()


def detect(root):
    return catalog.report(HOME, root, CURSOR, OPEN, None, None, local=True)["detected"]


def connections(db):
    # Legacy libraries keep their existing discovery policy until the first explicit save.
    if db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='client_access'"
    ).fetchone():
        row = db.execute(
            "SELECT clients, pending FROM client_access WHERE id=1"
        ).fetchone()
        if row:
            return set(json.loads(row[0])), bool(row[1])
    return LEGACY, False


def discover(
    directory, errors, only=None, selected=None, allowed=BUILTINS, include_inbox=True
):
    for source in catalog.EXTRA:
        if source not in allowed or only and only != source:
            continue
        if selected is not None and not any(
            uid.startswith(source + ":") for uid in selected
        ):
            continue
        for path in catalog.paths(HOME, directory, source):
            # Different editors and workspaces can reuse filenames.
            key = hashlib.sha256(str(path).encode()).hexdigest()[:24]
            if selected is not None and source + ":" + key not in selected:
                continue
            project = (
                path.parent.parent.name
                if path.parent.name in ("chats", "chatSessions")
                else path.parent.name
            )
            title = (
                path.parent.name
                if path.name in ("events.jsonl", "api_conversation_history.json")
                else path.stem
            )
            yield dict(
                session(source, key, path, project, title=title), reader="transcript"
            )
    if "cursor" in allowed and only in (None, "cursor"):
        yield from cursor_sessions(errors)
    for source, root, pattern in (
        ("claude", ".claude/projects", "*/*.jsonl"),
        ("workbuddy", ".workbuddy-ai/projects", "*/*.jsonl"),
        ("dsh", ".dsh/sessions", "*/*/session.*.jsonl.zstd"),
    ):
        if (
            source in allowed
            and only in (None, source)
            and (selected is None or any(k.startswith(source + ":") for k in selected))
        ):
            yield from files(source, HOME / root, pattern, errors, selected)
    if "opencode" in allowed and only in (None, "opencode") and OPEN.exists():
        try:
            with closing(readonly(OPEN)) as conn:
                for key, cwd, title, created, updated, archived in conn.execute(
                    "SELECT id,directory,title,time_created,time_updated,time_archived "
                    "FROM session WHERE parent_id IS NULL"
                ):
                    yield dict(
                        session(
                            "opencode",
                            key,
                            OPEN,
                            cwd,
                            created,
                            archived,
                            title,
                            str(updated),
                        ),
                        updated=updated,
                    )
        except ERRORS as exc:
            errors.append(["opencode", str(exc)[:120]])
    if not include_inbox:
        return
    for path in (directory / "inbox").glob("*/*.jsonl"):
        source = path.parent.name
        if only and only != source:
            continue
        if (
            source in LEGACY
            or not re.fullmatch(r"[a-z][a-z0-9_-]*", source)
            or path.resolve() != path
            or not path.is_file()
        ):
            errors.append([source, "导入目录无效或与内置来源重名"])
            continue
        try:
            yield session(source, path.stem, path, archived=path.stat().st_mtime)
        except OSError as exc:
            errors.append([source, str(exc)[:120]])


def text(content):
    if isinstance(content, str):
        return content.strip()
    return "\n".join(
        b["text"]
        for b in content or []
        if isinstance(b, dict)
        and b.get("type") in ("text", "input_text", "output_text")
        and isinstance(b.get("text"), str)
    ).strip()


def records(item):
    if item.get("reader") == "transcript":
        yield from transcripts.records(item)
        return
    source, key = item["id"].split(":", 1)
    path = Path(item["file"])
    if source == "opencode":
        with closing(readonly(path)) as conn:
            rows = conn.execute(
                """SELECT m.data,p.data,p.time_created FROM message m JOIN part p
                ON p.message_id=m.id WHERE m.session_id=? AND p.session_id=?
                ORDER BY p.time_created,p.id""",
                (key, key),
            )
            for line, (msg, part, when) in enumerate(rows, 1):
                block = json.loads(part)
                if block.get("type") == "text" and not (
                    block.get("ignored") or block.get("synthetic")
                ):
                    yield line, when, json.loads(msg)["role"], text([block])
        return
    if source == "cursor" and path.suffix == ".vscdb":
        with closing(readonly(path)) as conn:

            def fetch(k):
                row = conn.execute(
                    "SELECT value FROM cursorDiskKV WHERE key=?", (k,)
                ).fetchone()
                if not row:
                    raise ValueError("缺失 Cursor 会话或消息")
                return json.loads(row[0])

            data = fetch("composerData:" + key)
            for line, header in enumerate(
                data.get("fullConversationHeadersOnly") or data.get("conversation", []),
                1,
            ):
                x = (
                    header
                    if "text" in header
                    else fetch("bubbleId:" + key + ":" + header["bubbleId"])
                )
                yield (
                    line,
                    x.get("createdAt"),
                    {1: "user", 2: "assistant"}.get(x.get("type")),
                    text(x.get("text")),
                )
        return
    with stream(path) as f:
        for line, raw in enumerate(f, 1):
            if not raw.strip():
                continue
            x = json.loads(raw)
            kind = x.get("type")
            if source == "dsh":
                if kind not in ("user/message", "assistant/message"):
                    continue
                msg = x["data"] if kind == "user/message" else x["data"]["message"]
                if (
                    kind == "user/message"
                    and msg.get("source", {}).get("kind") != "user"
                ):
                    continue
                yield line, x["time"], msg["role"], text(msg["content"])
                continue
            if source == "claude" and (
                kind not in ("user", "assistant")
                or x.get("isSidechain")
                or x.get("isMeta")
            ):
                continue
            if source == "workbuddy":
                if kind == "ai-title":
                    item["title"] = x.get("aiTitle") or ""
                if kind != "message":
                    continue
            msg = x.get("message") if source in ("cursor", "claude") else x
            if not isinstance(msg, dict):
                continue
            item["project"] = x.get("cwd") or x.get("project") or item["project"]
            if source == "documents" and x.get("type") == "document":
                item["title"] = x["title"]
            body = text(msg.get("content"))
            role = x.get("role") or msg.get("role")
            if source == "cursor" and role == "user" and "<user_query>" in body:
                body = (
                    body.split("<user_query>", 1)[1]
                    .split("</user_query>", 1)[0]
                    .strip()
                )
            yield line, x.get("timestamp"), role, body


def position(item):
    """Count source rows without fetching conversation bodies into the index."""
    path = Path(item["file"])
    key = item["id"].split(":", 1)[1]
    if item.get("reader") == "transcript":
        return max((r[0] for r in transcripts.records(item)), default=0)
    if item["source"] == "opencode":
        with closing(readonly(path)) as conn:
            return conn.execute(
                "SELECT count(*) FROM part WHERE session_id=?", (key,)
            ).fetchone()[0]
    if path.suffix == ".vscdb":
        with closing(readonly(path)) as conn:
            row = conn.execute(
                """
                SELECT max(coalesce(json_array_length(value,'$.fullConversationHeadersOnly'),0),
                           coalesce(json_array_length(value,'$.conversation'),0))
                FROM cursorDiskKV WHERE key=?""",
                ("composerData:" + key,),
            ).fetchone()
        return row[0] if row else 0
    with stream(path) as f:
        return sum(1 for _ in f)


def cursor_version(db, key, *, attached=False):
    """Fingerprint exactly the composer and bubbles affected by a Cursor deletion."""
    table = "origin.cursorDiskKV" if attached else "cursorDiskKV"
    digest = hashlib.sha256()
    composer = "composerData:" + key
    # Stream the indexed range separately so SQLite need not sort large message bodies.
    fields = f"SELECT key,typeof(value),CAST(value AS BLOB) FROM {table}"
    header = db.execute(fields + " WHERE key=?", (composer,)).fetchone()
    if not header or header[2] is None:
        raise ValueError("缺失 Cursor 会话")
    bubbles = db.execute(
        fields + " WHERE key>=? AND key<? ORDER BY key",
        (f"bubbleId:{key}:", f"bubbleId:{key};"),
    )
    for name, kind, value in chain((header,), bubbles):
        # Cursor can retain NULL bubble keys. Include the type to distinguish empty values.
        for raw in (name.encode(), kind.encode(), value or b""):
            digest.update(len(raw).to_bytes(8, "big"))
            digest.update(raw)
    return "cursor-v1:" + digest.hexdigest()


def archive_version(item):
    path = Path(item["file"])
    if item["source"] == "cursor" and path.suffix == ".vscdb":
        with closing(readonly(path)) as conn:
            return cursor_version(conn, item["id"].split(":", 1)[1])
    return item["signature"] or stamp(path)


def candidate_stamp(item):
    """Use per-session metadata for shared stores, not the mtime changed by other deletions."""
    path = Path(item["file"])
    if path.suffix == ".vscdb":
        version = position(item) if path.exists() else None
    else:
        version = item["signature"] or stamp(path)
    payload = [
        item["id"],
        str(path),
        item["project"],
        item["title"],
        item.get("updated"),
        item.get("archived"),
        item.get("native"),
        item.get("workspace"),
        version,
    ]
    return hashlib.sha256(json.dumps(payload).encode()).hexdigest()
