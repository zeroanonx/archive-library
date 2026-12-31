"""Edit only the exact local source selected in the archive."""

import json
import re
import shutil
import sqlite3
import tempfile
from contextlib import ExitStack, closing, contextmanager
from pathlib import Path

from archive_desk.core import desk
from archive_desk.infrastructure import desktop
from archive_desk.integrations import sources


def attach(db, path, name="origin"):
    if not path.is_file() or path.resolve() != path:
        raise ValueError("来源数据库不存在或路径异常")
    db.execute(f"ATTACH DATABASE ? AS {name}", (path.as_uri() + "?mode=rw",))


@contextmanager
def stage(path):
    """Keep a same-volume rollback copy until both SQLite updates commit."""
    with tempfile.TemporaryDirectory(dir=path.parent, prefix=".archive-desk-") as temp:
        saved = Path(temp) / path.name
        path.rename(saved)
        try:
            yield saved
        except BaseException:
            if path.exists():
                # Never overwrite a new record created concurrently by the client.
                saved.rename(path.parent / (path.name + ".recovery-" + Path(temp).name))
            else:
                saved.rename(path)
            raise


@contextmanager
def trim_index(uid):
    """Remove matching Codex title hints under its index lock, preserving other lines."""
    path = desk.ROOT / "session_index.jsonl"
    if not path.exists():
        yield
        return
    lock = path.with_suffix(".jsonl.lock")
    if path.is_symlink() or lock.is_symlink():
        raise ValueError("会话目录路径异常")
    with lock.open("a") as handle:
        desktop.lock_file(handle)
        original = path.read_bytes()
        lines = original.splitlines(keepends=True)
        updated = b"".join(
            line
            for line in lines
            if not line.strip() or json.loads(line).get("id") != uid
        )
        if updated == original:
            yield
            return
        with tempfile.TemporaryDirectory(dir=desk.ROOT) as tmp:
            copy = Path(tmp) / "index"
            copy.write_bytes(updated)
            if path.read_bytes() != original:
                raise ValueError("Codex 目录正在更新，请稍后重试")
            copy.replace(path)
            try:
                yield
            except BaseException:
                if path.read_bytes() == updated:
                    copy.write_bytes(original)
                    copy.replace(path)
                raise


def verify_codex(db, row, table="origin.threads"):
    uid = row["id"]
    path = Path(row["file"])
    match = re.fullmatch(
        r"rollout-(\d{4})-(\d{2})-(\d{2})T[0-9-]+-([0-9a-f-]{36})\.jsonl(?:\.zst)?",
        path.name,
    )
    record = db.execute(
        f"SELECT rollout_path FROM {table} WHERE id=? AND archived=1 AND source NOT LIKE '%subagent%'",
        (uid,),
    ).fetchone()
    if (
        not record
        or not match
        or match[4] != uid
        or path.parent != desk.ARCHIVE
        or path.resolve() != path
        or not path.is_file()
    ):
        raise ValueError("无法核实 Codex 归档文件或会话已取消归档")
    base = path.with_suffix("") if path.suffix == ".zst" else path
    variants = [base, Path(str(base) + ".zst")]
    if (
        Path(record[0]) not in variants
        or sum(p.exists() for p in variants) != 1
        or sources.stamp(path) != row["signature"]
    ):
        raise ValueError("归档版本变化或存在重复文件，请先同步")
    if db.execute(
        f"SELECT 1 FROM {table} WHERE id<>? AND rollout_path IN (?,?)",
        (uid, *map(str, variants)),
    ).fetchone():
        raise ValueError("来源文件被多个会话引用")
    return path, uid, match, base


def codex(db, row, delete, stack):
    path, uid, match, base = verify_codex(db, row)
    saved = stack.enter_context(stage(path))
    if sources.stamp(saved) != row["signature"]:
        raise ValueError("来源正在变化")
    if delete:
        stack.enter_context(trim_index(uid))
        db.execute("DELETE FROM origin.threads WHERE id=? AND archived=1", (uid,))
        if (
            db.execute("SELECT 1 FROM origin.threads WHERE id=?", (uid,)).fetchone()
            or path.exists()
        ):
            raise ValueError("来源删除未生效")
    else:
        target = desk.ROOT.joinpath("sessions", *match.groups()[:3], base.name)
        if target.resolve() != target:
            raise ValueError("目标目录异常")
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as out:
            stack.callback(remove_on_rollback, db, target)
            with sources.stream(saved) as stream:
                shutil.copyfileobj(stream, out)
        db.execute(
            "UPDATE origin.threads SET archived=0,archived_at=NULL,rollout_path=? WHERE id=?",
            (str(target), uid),
        )


def remove_on_rollback(db, target):
    if db.in_transaction:
        target.unlink(missing_ok=True)


def cursor_workspace(key):
    hits = []
    for path in (sources.CURSOR / "workspaceStorage").glob("*/state.vscdb"):
        with closing(sources.readonly(path)) as src:
            result = src.execute(
                "SELECT value FROM ItemTable WHERE key='composer.composerData'"
            ).fetchone()
            if result and any(
                x["composerId"] == key
                for x in json.loads(result[0]).get("allComposers", [])
            ):
                hits.append(path)
    if len(hits) > 1:
        raise ValueError("多个 Cursor 工作区引用同一会话")
    return hits[0] if hits else None


def cursor(db, key, delete, workspace, global_db, item):
    if workspace:
        raw = db.execute(
            "SELECT value FROM workspace.ItemTable WHERE key='composer.composerData'"
        ).fetchone()[0]
        data = json.loads(raw)
        items = data["allComposers"]
        matches = [x for x in items if x["composerId"] == key]
        if len(matches) != 1:
            raise ValueError("Cursor 工作区会话状态已改变")
        if matches[0].get("lastUpdatedAt") != item.get("updated"):
            raise ValueError("Cursor 会话已更新")
        if delete:
            items.remove(matches[0])
            for field in ("lastFocusedComposerIds", "selectedComposerIds"):
                if isinstance(data.get(field), list):
                    data[field] = [i for i in data[field] if i != key]
        else:
            matches[0].update(isArchived=False, archivedAt=None)
        if (
            db.execute(
                "UPDATE workspace.ItemTable SET value=? WHERE key='composer.composerData'",
                (json.dumps(data, ensure_ascii=False),),
            ).rowcount
            != 1
        ):
            raise ValueError("Cursor 工作区更新失败")
    if delete and global_db:
        # Adjacent ASCII bounds keep the exact bubble prefix and allow an indexed range lookup.
        prefix = f"bubbleId:{key}:"
        db.execute(
            "DELETE FROM origin.cursorDiskKV WHERE key=? OR (key>=? AND key<?)",
            ("composerData:" + key, prefix, f"bubbleId:{key};"),
        )
        if db.execute(
            "SELECT 1 FROM origin.cursorDiskKV WHERE key=? OR (key>=? AND key<?)",
            ("composerData:" + key, prefix, f"bubbleId:{key};"),
        ).fetchone():
            raise ValueError("Cursor 消息未删除")


def change(path, row, delete, directory, prefix, candidate=None, inventory=None):
    """Attach known client databases only. Never trust a supplied file path."""
    uid = row["id"]
    source, key = uid.split(":", 1) if ":" in uid else ("codex", uid)
    if delete and source in sources.catalog.EXTRA:
        raise ValueError("此来源只读，请使用移除候选、取消归档或回收站")
    if not key or (source == "cursor" and ":" in key):
        raise ValueError("来源标识为空")
    with closing(
        sqlite3.connect(path.as_uri() + "?mode=rw", uri=True, timeout=3)
    ) as db:
        db.execute("PRAGMA foreign_keys=ON")
        if source == "codex":
            attach(db, desk.ROOT / "state_5.sqlite")
        else:
            if candidate is not None:
                # Candidate metadata comes only from this lock-protected discovery pass.
                item = candidate
                file = Path(item["file"])
                version = item["signature"] or (
                    None if file.suffix == ".vscdb" else sources.stamp(file)
                )
            else:
                item = (inventory or Inventory(directory)).find(uid)
                if item["file"] != row["file"]:
                    raise ValueError("来源路径已改变")
                file = Path(item["file"])
                version, updated, *_ = json.loads(row["signature"])
                shared = source == "cursor" and file.suffix == ".vscdb"
                retry = (
                    "请先还原会话并同步后再试" if prefix else "请同步后重新检查并确认"
                )
                if item.get("updated") != updated or (
                    not shared and sources.archive_version(item) != version
                ):
                    raise ValueError("来源已变化，" + retry)
            if source == "opencode":
                attach(db, sources.OPEN)
            if source == "cursor":
                transcripts = [
                    p
                    for p in (sources.HOME / ".cursor/projects").glob(
                        "*/agent-transcripts/**/*.jsonl"
                    )
                    if p.stem == key
                ]
                if len(transcripts) > 1:
                    raise ValueError("存在多份同名 Cursor 记录，已停止删除")
                if candidate is not None and transcripts and file != transcripts[0]:
                    raise ValueError("Cursor 转录路径已改变")
                if candidate is None:
                    workspace = cursor_workspace(key)
                else:
                    if candidate.get("ambiguous"):
                        raise ValueError("多个 Cursor 工作区引用同一会话")
                    workspace = (
                        Path(candidate["workspace"])
                        if candidate.get("workspace")
                        else None
                    )
                if workspace:
                    attach(db, workspace, "workspace")
                global_db = sources.CURSOR / "globalStorage/state.vscdb"
                if global_db.exists():
                    attach(db, global_db)
                else:
                    global_db = None
        db.execute("BEGIN IMMEDIATE")
        with ExitStack() as stack:
            if candidate is not None:
                if db.execute(
                    "SELECT id FROM tasks WHERE id=? UNION SELECT id FROM bin_tasks WHERE id=? UNION SELECT id FROM deleted WHERE id=?",
                    (uid, uid, uid),
                ).fetchone():
                    raise ValueError("会话已收录或已移除")
                if file.suffix == ".vscdb" and not workspace:
                    raise ValueError("未找到 Cursor 工作区")
                if sources.candidate_stamp(candidate) != row["signature"]:
                    raise ValueError("候选来源已变化")
            if source == "codex":
                codex(db, row, delete, stack)
            elif source == "opencode":
                if (
                    delete
                    and db.execute(
                        "SELECT 1 FROM origin.session WHERE parent_id=?", (key,)
                    ).fetchone()
                ):
                    raise ValueError("存在关联子会话，请先在 OpenCode 处理")
                action = "DELETE FROM" if delete else "UPDATE"
                sql = (
                    action
                    + " origin.session"
                    + ("" if delete else " SET time_archived=NULL")
                )
                if (
                    db.execute(
                        sql + " WHERE id=? AND parent_id IS NULL AND time_updated=?",
                        (key, int(version)),
                    ).rowcount
                    != 1
                ):
                    raise ValueError("OpenCode 会话状态已变化")
                if delete:
                    for table in ("session", "message", "part"):
                        field = "id" if table == "session" else "session_id"
                        if db.execute(
                            f"SELECT 1 FROM origin.{table} WHERE {field}=?", (key,)
                        ).fetchone():
                            raise ValueError("OpenCode 关联数据仍存在，操作已回滚")
            else:
                if source == "cursor":
                    # Verify inside the same write transaction that removes the source keys.
                    if candidate is None and shared:
                        if not global_db or not workspace:
                            raise ValueError("Cursor 来源不完整")
                        if not version.startswith("cursor-v1:"):
                            raise ValueError("Cursor 旧索引需要更新，" + retry)
                        if sources.cursor_version(db, key, attached=True) != version:
                            raise ValueError("Cursor 会话内容已变化，" + retry)
                    cursor(db, key, delete, workspace, global_db, item)
                if delete and file.suffix != ".vscdb":
                    if (
                        file.resolve() != file
                        or not file.is_file()
                        or sources.stamp(file) != version
                    ):
                        raise ValueError("会话文件已改变")
                    saved = stack.enter_context(stage(file))
                    if sources.stamp(saved) != version or file.exists():
                        raise ValueError("来源正在写入")
                if not delete and source not in sources.BUILTINS:
                    raise ValueError("导入文件没有原生归档状态，请使用回收站")
            if candidate is None:
                db.execute(f"DELETE FROM {prefix}entries WHERE id=?", (uid,))
                if (
                    db.execute(
                        f"DELETE FROM {prefix}tasks WHERE id=? AND signature=?",
                        (uid, row["signature"]),
                    ).rowcount
                    != 1
                ):
                    raise ValueError("索引版本已改变")
            db.execute("DELETE FROM selected WHERE id=?", (uid,))
            db.execute("DELETE FROM labels WHERE id=?", (uid,))
            if not delete:
                db.execute("REPLACE INTO baseline VALUES(?,-1,'')", (uid,))
            else:
                db.execute("DELETE FROM baseline WHERE id=?", (uid,))
            if delete:
                db.execute("INSERT INTO deleted VALUES(?)", (uid,))
            db.commit()


class Inventory:
    """Reuse discovery within one operation only. Writes still verify files and shared rows."""

    def __init__(self, directory):
        self.directory = directory
        self.clients = {}

    def find(self, uid):
        source = uid.partition(":")[0]
        if source not in self.clients:
            errors = []
            items = {}
            for item in sources.discover(self.directory, errors, source):
                items.setdefault(item["id"], []).append(item)
            self.clients[source] = (items, errors)
        items, errors = self.clients[source]
        if errors:
            raise ValueError("来源扫描不完整，请检查客户端")
        if len(items.get(uid, [])) != 1:
            raise ValueError("来源缺失或重复，请先同步")
        return items[uid][0]

    def check(self, row, candidate=False, *, copying=False):
        uid = row["id"]
        source, key = uid.split(":", 1) if ":" in uid else ("codex", uid)
        if not copying and source in sources.catalog.EXTRA:
            raise ValueError("来源只读，可移入回收站")
        if source == "codex":
            if candidate:
                raise ValueError("不支持的候选来源")
            with closing(sources.readonly(desk.ROOT / "state_5.sqlite")) as conn:
                verify_codex(conn, row, "threads")
            return
        item = self.find(uid)
        if candidate:
            if (
                not row["signature"]
                or sources.candidate_stamp(item) != row["signature"]
            ):
                raise ValueError("候选来源已变化")
        else:
            snapshot = json.loads(row["signature"])
            if (
                not isinstance(snapshot, list)
                or len(snapshot) < 2
                or item["file"] != row["file"]
                or item.get("updated") != snapshot[1]
                or sources.archive_version(item) != snapshot[0]
            ):
                raise ValueError("来源已变化，请先同步")
        if source == "opencode":
            with closing(sources.readonly(sources.OPEN)) as conn:
                if conn.execute(
                    "SELECT 1 FROM session WHERE parent_id=?", (key,)
                ).fetchone():
                    raise ValueError("存在关联子会话")
        if source == "cursor" and (
            item.get("ambiguous")
            or (Path(item["file"]).suffix == ".vscdb" and not item.get("workspace"))
        ):
            raise ValueError("工作区缺失或重复")


def preflight(db, directory, body):
    rows = body["rows"]
    if not rows or len({r["id"] for r in rows}) != len(rows):
        raise ValueError("请选择不同的会话")
    candidate = body.get("candidate", False)
    table = "bin_tasks" if body.get("trash") else "tasks"
    inventory = Inventory(directory)
    blocked = []
    ready = []
    for r in rows:
        try:
            uid = r["id"]
            if candidate:
                if db.execute(
                    "SELECT 1 FROM tasks WHERE id=? UNION SELECT 1 FROM bin_tasks WHERE id=? UNION SELECT 1 FROM deleted WHERE id=? UNION SELECT 1 FROM selected WHERE id=? UNION SELECT 1 FROM dismissed WHERE id=?",
                    (uid,) * 5,
                ).fetchone():
                    raise ValueError("候选状态已变化")
                if (
                    uid.partition(":")[0] not in sources.connections(db)[0]
                    or db.execute(
                        "SELECT 1 FROM excluded WHERE project=?",
                        (inventory.find(uid)["project"],),
                    ).fetchone()
                ):
                    raise ValueError("来源未接入或项目已排除")
                row = r
            else:
                row = db.execute(
                    f"SELECT * FROM {table} WHERE id=? AND signature=?",
                    (uid, r["signature"]),
                ).fetchone()
                if not row:
                    raise ValueError("索引版本或状态已变化")
            inventory.check(row, candidate)
            ready.append(uid)
        except sources.ERRORS as exc:
            blocked.append({"id": r["id"], "reason": str(exc)[:160]})
    return {
        "ready": ready,
        "blocked": blocked,
        "message": f"可继续 {len(ready)} 条，需处理 {len(blocked)} 条",
    }
