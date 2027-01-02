"""Version-bound queue of excerpts for host review. No inference or network I/O."""

import json

from archive_desk.services import insights


def pending(db, kind="cleanup"):
    if kind not in ("cleanup", "knowledge"):
        raise ValueError("无效的分析类型")
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='insights'").fetchone():
        return []
    rows = []
    column = "i.ai" if kind == "knowledge" else insights.cleanup_column(db)
    for uid, signature, note in db.execute(f"""SELECT t.id,t.signature,i.note
        FROM tasks t JOIN insights i USING(id,signature)
        WHERE {column} IS NULL ORDER BY t.archived DESC,t.id"""):
        chars = json.loads(note).get("chars")
        if chars is None:
            chars = db.execute(
                "SELECT coalesce(sum(length(body)),0) FROM entries WHERE id=?", (uid,)
            ).fetchone()[0]
        rows.append({"id": uid, "signature": signature, "chars": chars})
    return rows


def estimate_tokens(chars):
    # 增量和全量按相同的正文折算比例和每条指令开销估算。
    return chars // 2 + 650


def recheck_rows(db):
    """Use the same current-version scope for the count and recheck ticket."""
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='insights'").fetchone():
        return []
    return [
        {"id": uid, "signature": signature}
        for uid, signature in db.execute(f"""SELECT t.id,t.signature
            FROM tasks t JOIN insights i USING(id,signature)
            WHERE json_extract({insights.cleanup_column(db)},'$.decision')='复核'
            ORDER BY t.archived DESC,t.id""")
    ]


def full_tokens(db, remaining):
    """只统计本次尚未处理的锁定版本，缺少匹配索引时不展示部分估算。"""
    if not remaining:
        return 0
    versions = {(row["id"], row["signature"]) for row in remaining}
    total = 0
    for uid, signature, note in db.execute(
        "SELECT id,signature,note FROM tasks JOIN insights USING(id,signature)"
    ):
        if (uid, signature) not in versions:
            continue
        chars = json.loads(note).get("chars")
        if chars is None:
            return None
        total += estimate_tokens(chars)
        versions.remove((uid, signature))
    return None if versions else total


def status(db, kind="cleanup"):
    rows = pending(db, kind)
    indexed = (
        db.execute(
            "SELECT count(*) FROM tasks t JOIN insights i USING(id,signature)"
        ).fetchone()[0]
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='insights'").fetchone()
        else 0
    )
    result = {
        "total": indexed,
        "pending": len(rows),
        "tokens": sum(estimate_tokens(r["chars"]) for r in rows),
    }
    if kind == "cleanup":
        result["libraryTotal"] = db.execute("SELECT count(*) FROM tasks").fetchone()[0]
        result["recheckCount"] = len(recheck_rows(db))
    return result


def entry(db, item):
    """Do not inject other projects or preselect similar sessions for the host."""
    messages = []
    size = 0
    for line, role, body in db.execute(
        "SELECT line,role,body FROM entries WHERE id=? ORDER BY line", (item["id"],)
    ):
        size += len(body or "")
        if size > 24000 or len(messages) >= 300:
            return {**item, "messages": [], "paged": True}
        messages.append([line, role, insights.redact(body or "")])
    return {**item, "messages": messages, "paged": False}


def host_task(db, kind="cleanup", failures=()):
    skipped = {(r["id"], r["signature"]) for r in failures}
    rows = [r for r in pending(db, kind) if (r["id"], r["signature"]) not in skipped]
    if not rows:
        return {"remaining": 0}
    return {"remaining": len(rows), **entry(db, rows[0])}
