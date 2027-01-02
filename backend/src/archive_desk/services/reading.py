"""阅读版只保存版本和段落位置。原文取证、索引和导出始终读取原始记录。"""

import hashlib
import json
import re

from archive_desk.services import catalog


def parts(body):
    """空行分段，保留原始换行，围栏代码块内部不拆分。"""
    chunks = []
    start = pos = 0
    fence = ""
    for line in body.splitlines(keepends=True):
        if fence:
            if re.fullmatch(r" {0,3}" + fence + fence[0] + r"*\s*", line):
                fence = ""
        elif match := re.match(r" {0,3}(\x60{3,}|~{3,})", line):
            fence = match[1]
        elif not line.strip() and body[start:pos].strip():
            chunks.append(body[start:pos])
            start = pos
        pos += len(line)
    if body[start:].strip():
        chunks.append(body[start:])
    elif chunks:
        chunks[-1] += body[start:]
    return chunks


def positions(db, uid, rows):
    if not isinstance(rows, list) or not rows:
        raise ValueError("清理方案缺少段落")
    sizes = {}
    for row in rows:
        if not isinstance(row, dict) or any(
            type(row.get(k)) is not int or not 0 < row[k] <= 2**63 - 1
            for k in ("line", "part")
        ):
            raise ValueError("请核对原文行号和段号")
        line = row["line"]
        if line not in sizes:
            entry = db.execute(
                "SELECT body FROM entries WHERE id=? AND line=?", (uid, line)
            ).fetchone()
            sizes[line] = len(parts(entry[0])) if entry else 0
        if row["part"] > sizes[line]:
            raise ValueError("段落不存在，请核对原文")
    chosen = {(r["line"], r["part"]) for r in rows}
    if len(chosen) != len(rows):
        raise ValueError("清理方案包含重复段落")
    if len(chosen) == sum(sizes.values()) and not any(
        line not in sizes and body.strip()
        for line, body in db.execute("SELECT line,body FROM entries WHERE id=?", (uid,))
    ):
        raise ValueError("局部清理不能覆盖整条会话")
    return sorted(chosen)


def key(raw):
    return hashlib.sha256(raw.encode()).hexdigest()


def decisions(db):
    if not catalog.exists(db, "reading_plans"):
        return {}
    return {
        uid: (plan, mode)
        for uid, plan, mode in db.execute(
            "SELECT id,plan,mode FROM reading_plans JOIN tasks USING(id,signature)"
        )
    }


def change(db, body):
    """只接受对已展示方案的整体决策。重新分析后旧页面不能授权新方案。"""
    uid, signature, mode = body.get("id"), body.get("signature"), body.get("mode")
    if (
        set(body) != {"action", "id", "signature", "mode", "plan"}
        or not isinstance(uid, str)
        or not isinstance(signature, str)
        or mode not in ("accept", "reject", "undo")
    ):
        raise ValueError("请对完整方案作出决定")
    with db:
        return apply_plan(db, body, uid, signature, mode)


def apply_plan(db, body, uid, signature, mode):
    """事务由调用者持有，使段落决定与批次回执同时生效。"""
    current = db.execute(
        "SELECT plan,mode FROM reading_plans WHERE id=? AND signature=?",
        (uid, signature),
    ).fetchone()
    row = db.execute(
        "SELECT cleanup FROM tasks JOIN insights USING(id,signature) WHERE id=? AND signature=?",
        (uid, signature),
    ).fetchone()
    if mode == "undo":
        if (
            not current
            or current[0] != body["plan"]
            or not db.execute(
                "SELECT 1 FROM tasks WHERE id=? AND signature=?", (uid, signature)
            ).fetchone()
        ):
            raise ValueError("决定已变化，请刷新")
        db.execute(
            "DELETE FROM reading_plans WHERE id=? AND signature=?", (uid, signature)
        )
        return {"message": "已撤销决定，恢复原文"}
    if not row or not row[0] or key(row[0]) != body["plan"] or current:
        raise ValueError("会话或方案已变化，请刷新后重新核对")
    if db.execute(
        """SELECT 1 FROM cleanup_choices WHERE id=? AND (choice='never' OR signature=?)
        UNION SELECT 1 FROM labels WHERE id=? AND (starred OR pinned OR alias!='')
        UNION SELECT 1 FROM entries WHERE id=? AND role NOT IN ('user','assistant')""",
        (uid, signature, uid, uid),
    ).fetchone():
        raise ValueError("会话受保护，不能应用清理方案")
    chosen = positions(db, uid, json.loads(row[0]).get("paragraphs"))
    db.execute(
        "INSERT INTO reading_plans VALUES(?,?,?,?,?)",
        (uid, signature, body["plan"], mode, json.dumps(chosen)),
    )
    return {
        "message": f"阅读版已移除 {len(chosen)} 段，原文保留"
        if mode == "accept"
        else "已保留原文"
    }


def preview(db, uid, plan):
    row = db.execute(
        "SELECT cleanup FROM insights JOIN tasks USING(id,signature) WHERE id=?", (uid,)
    ).fetchone()
    if not row or not row[0] or key(row[0]) != plan:
        raise ValueError("方案已变化")
    hints = json.loads(row[0]).get("paragraphs", [])
    grouped = {}
    for hint in hints:
        grouped.setdefault(hint["line"], []).append(hint["part"])
    return [
        {
            "line": line,
            "role": role,
            "body": body,
            "parts": parts(body),
            "hidden": grouped[line],
        }
        for line, role, body in db.execute(
            "SELECT line,role,body FROM entries WHERE id=? ORDER BY line", (uid,)
        )
        if line in grouped
    ]


def messages(db, uid, result):
    """只有网页阅读版需要方案预览，MCP 取证和导出不受影响。"""
    hidden = {}
    if catalog.exists(db, "reading_plans"):
        row = db.execute(
            "SELECT positions,plan FROM reading_plans JOIN tasks USING(id,signature) WHERE id=? AND mode='accept'",
            (uid,),
        ).fetchone()
        if row:
            for line, part in json.loads(row[0]):
                hidden.setdefault(line, []).append(part)
    for m in result:
        if m["line"] in hidden:
            m["hidden"] = hidden[m["line"]]
            m["plan"] = row[1]
            m["parts"] = parts(m["body"])
    return result
