"""Version-bound queue of excerpts for host review. No inference or network I/O."""

import json

from archive_desk.services import insights


def pending(db):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='insights'").fetchone():
        return []
    rows = []
    for uid, signature, note, ai in db.execute("""SELECT t.id,t.signature,i.note,i.ai
        FROM tasks t JOIN insights i USING(id,signature)
        ORDER BY t.archived DESC,t.id"""):
        if ai and json.loads(ai).get("review"):
            continue
        chars = json.loads(note).get("chars")
        if chars is None:
            chars = db.execute(
                "SELECT coalesce(sum(length(body)),0) FROM entries WHERE id=?", (uid,)
            ).fetchone()[0]
        rows.append({"id": uid, "signature": signature, "chars": chars})
    return rows


def status(db):
    rows = pending(db)
    indexed = (
        db.execute(
            "SELECT count(*) FROM tasks t JOIN insights i USING(id,signature)"
        ).fetchone()[0]
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='insights'").fetchone()
        else 0
    )
    return {
        "total": indexed,
        "pending": len(rows),
        "tokens": sum(r["chars"] // 2 + 650 for r in rows),
    }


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


def host_task(db):
    db.execute("BEGIN")
    rows = pending(db)
    if not rows:
        return {"remaining": 0}
    return {"remaining": len(rows), **entry(db, rows[0])}
