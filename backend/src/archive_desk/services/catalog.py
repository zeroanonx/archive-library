"""Version-bound search fields, user taxonomy and evidence-backed knowledge."""

import json
import re

from archive_desk.services import project_names

KINDS = (
    "专题",
    "任务",
    "业务规则",
    "技术决策",
    "开发规范",
    "个人偏好",
    "图片文字",
    "逻辑项目",
    "分类",
    "标签",
)
STATES = (
    "未完成",
    "已完成",
    "已暂停",
    "当前有效",
    "待验证",
    "已废弃",
    "已被替代",
    "存在冲突",
    "仅供参考",
    "已停用",
)
PATTERNS = {
    "接口": r"(?:GET|POST|PUT|DELETE|PATCH)\s+/[\w./-]+|/(?:api|v\d+)/[\w./-]+",
    "提交": r"(?:commit|提交(?:号|哈希)?)[\s:：为]+[a-f\d]{7,40}\b",
    "符号": r"\b(?:function|class|def|const|let|var)\s+[$\w]+|\b[A-Za-z_$][\w$]*(?=\()",
    "错误": r"\b(?:[A-Z]\w*(?:Error|Exception)|ERR_[\w_]+|E[A-Z_]{3,}|[45]\d\d)\b",
    "工单": r"\b[A-Z]{2,15}-\d+\b|#\d+",
    "链接": r"https?://[^\s<>?#)\]]+",
    "附件": r"(?<![\w.-])[\w.-]+\.(?:png|jpe?g|gif|webp|pdf|docx?|xlsx?|zip|heic)\b",
}
MATCH = re.compile("|".join(f"(?P<{k}>{v})" for k, v in PATTERNS.items()))
FIELDS = {
    "summary": "摘要",
    "category": "分类",
    "tags": "标签",
    "keywords": "关键词",
    "files": "文件",
    "conclusion": "结论",
}
ROLES = {"user": "提问", "assistant": "回答", "patch_attempt": "补丁"}


def exists(db, table):
    return db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
    ).fetchone()


def schema(db):
    for sql in (
        "CREATE TABLE IF NOT EXISTS search_fields(id TEXT,signature TEXT,field TEXT,value TEXT,line INTEGER)",
        "CREATE INDEX IF NOT EXISTS by_session ON search_fields(id,signature)",
        "CREATE INDEX IF NOT EXISTS by_field ON search_fields(field,value)",
        "CREATE TABLE IF NOT EXISTS cards(key TEXT PRIMARY KEY, revision INTEGER, data TEXT)",
        "CREATE TABLE IF NOT EXISTS taxonomy(id TEXT PRIMARY KEY, category TEXT,tags TEXT)",
        """CREATE TRIGGER IF NOT EXISTS remove_fields AFTER DELETE ON insights BEGIN
           DELETE FROM search_fields WHERE id=old.id;
           DELETE FROM taxonomy WHERE id=old.id; END""",
        """CREATE TRIGGER IF NOT EXISTS expire_fields AFTER DELETE ON tasks BEGIN
           DELETE FROM search_fields WHERE id=old.id; END""",
    ):
        db.execute(sql)


def effective(note, override):
    if override:
        if override[0]:
            note["category"] = override[0]
        if override[1] is not None:
            note["tags"] = json.loads(override[1])
    return note


def index_one(db, uid, signature, raw, ai, bodies=False):
    note = json.loads(ai or raw)
    if not ai:
        note.update(category="待 AI 分类", tags=[], facts=[])
    effective(
        note,
        db.execute("SELECT category,tags FROM taxonomy WHERE id=?", (uid,)).fetchone(),
    )
    rows = set()
    if bodies:
        db.execute("DELETE FROM search_fields WHERE id=?", (uid,))
        for line, body in db.execute(
            "SELECT line,body FROM entries WHERE id=?", (uid,)
        ):
            for m in MATCH.finditer(body or ""):
                rows.add((m.lastgroup, m[0][:300], line))
    else:
        db.execute("DELETE FROM search_fields WHERE id=? AND line IS NULL", (uid,))
    for key, label in FIELDS.items():
        values = note.get(key, [])
        for value in values if isinstance(values, list) else [values]:
            if value:
                rows.add((label, value, None))
    for fact in note.get("facts", []):
        rows.add(("知识", f"{fact['kind']} · L{fact['line']} · {fact['text']}", None))
    db.executemany(
        "INSERT INTO search_fields VALUES(?,?,?,?,?)",
        ((uid, signature, *r) for r in rows),
    )


def refresh(db):
    schema(db)
    for row in db.execute("""SELECT i.id,i.signature,i.note,i.ai FROM insights i JOIN tasks t USING(id,signature)
        WHERE NOT EXISTS(SELECT 1 FROM search_fields f WHERE f.id=i.id AND f.signature=i.signature AND field='分类')""").fetchall():
        index_one(db, *row, bodies=True)


def cards(db, kind=""):
    if not exists(db, "cards"):
        return []
    return [
        card
        for (data,) in db.execute("SELECT data FROM cards ORDER BY rowid DESC")
        if (card := json.loads(data)) and (not kind or card["kind"] == kind)
    ]


def save(db, args):
    import uuid

    item = args["card"]
    if not isinstance(item, dict) or not all(
        isinstance(item.get(k), str) for k in ("kind", "title", "status", "body")
    ):
        raise ValueError("请检查知识条目格式")
    key = item.get("key") or uuid.uuid4().hex
    old = db.execute("SELECT revision FROM cards WHERE key=?", (key,)).fetchone()
    revision = old[0] if old else 0
    if bool(old) != bool(item.get("key")) or item.get("revision", 0) != revision:
        raise ValueError("内容已变化，请刷新后重新确认")
    if (
        item["kind"] not in KINDS
        or item["status"] not in STATES
        or not item["title"].strip()
    ):
        raise ValueError("请核对名称、类型和状态")
    if len(json.dumps(item, ensure_ascii=False)) > 32000:
        raise ValueError("知识条目过长")
    for field in ("paths", "ids", "aliases"):
        if not isinstance(item[field], list) or not all(
            isinstance(v, str) and v.strip() for v in item[field]
        ):
            raise ValueError("请检查关联范围")
    for uid in item["ids"]:
        if not db.execute("SELECT 1 FROM tasks WHERE id=?", (uid,)).fetchone():
            raise ValueError("关联会话已变化")
    if item["kind"] == "逻辑项目" and (
        not item["paths"]
        or any(
            not db.execute("SELECT 1 FROM tasks WHERE project=?", (path,)).fetchone()
            for path in item["paths"]
        )
    ):
        raise ValueError("请从项目目录选择有效路径")
    if item["kind"] == "图片文字" and not item["ids"]:
        raise ValueError("图片文字须关联归档")
    card = {
        k: item[k]
        for k in ("kind", "title", "body", "status", "paths", "ids", "aliases")
    }
    card.update(key=key, revision=revision + 1)
    for field in ("aliases", "paths", "ids"):
        card[field] = list(dict.fromkeys(card[field]))
    with db:
        db.execute(
            "REPLACE INTO cards VALUES(?,?,?)",
            (key, revision + 1, json.dumps(card, ensure_ascii=False)),
        )
    return {"message": "已保存知识条目", "key": key}


def classify(db, args):
    rows = args["rows"]
    if not rows or len(rows) > 500:
        raise ValueError("请一次选择 1 至 500 条")
    category = args.get("category", "").strip()
    tags = args.get("tags")
    if len(category) > 80 or (
        tags is not None
        and (
            not isinstance(tags, list)
            or len(tags) > 50
            or not all(isinstance(t, str) and 0 < len(t.strip()) <= 80 for t in tags)
        )
    ):
        raise ValueError("请检查分类和标签")
    with db:
        for row in rows:
            record = db.execute(
                "SELECT i.id,i.signature,i.note,i.ai FROM insights i JOIN tasks t USING(id,signature) WHERE i.id=? AND i.signature=?",
                (row["id"], row["signature"]),
            ).fetchone()
            if not record:
                raise ValueError("原会话版本已变化，请重新选择")
            if args.get("unlock"):
                db.execute("DELETE FROM taxonomy WHERE id=?", (row["id"],))
            else:
                if not category and tags is None:
                    raise ValueError("请指定分类或标签")
                db.execute(
                    "INSERT INTO taxonomy VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET category=coalesce(excluded.category,category),tags=coalesce(excluded.tags,tags)",
                    (
                        row["id"],
                        category or None,
                        json.dumps(list(dict.fromkeys(tags)))
                        if tags is not None
                        else None,
                    ),
                )
            index_one(db, *record)
    return {"message": f"已更新 {len(rows)} 条会话"}


def facets(db):
    result = {}
    for key, expr in (
        ("项目", "project"),
        ("分支", "branch"),
        (
            "客户端",
            "CASE WHEN instr(id,':') THEN substr(id,1,instr(id,':')-1) ELSE 'codex' END",
        ),
    ):
        result[key] = [
            list(r)
            for r in db.execute(
                f"SELECT {expr} AS v,count(*) FROM tasks GROUP BY 1 HAVING v IS NOT NULL AND v!='' ORDER BY 2 DESC,1"
            )
        ]
    if exists(db, "search_fields"):
        for (
            field,
            value,
            n,
        ) in db.execute("""SELECT field,value,count(*) FROM search_fields JOIN tasks USING(id,signature)
         WHERE field IN ('分类','标签','关键词') GROUP BY field,value ORDER BY 3 DESC,2"""):
            result.setdefault(field, []).append([value, n])
    return {
        "groups": result,
        "names": project_names.read(db),
        "display": project_names.read(db, "project:"),
        "indexed": sum(n for _, n in result.get("分类", [])),
        "total": db.execute("SELECT count(*) FROM tasks").fetchone()[0],
    }


def aliases(db, kind, value):
    values = {value}
    for card in cards(db, kind):
        if card["status"] == "当前有效" and value in (card["title"], *card["aliases"]):
            values.update([card["title"], *card["aliases"]])
    return values


def project_scope(db, project):
    if not project:
        return None
    if db.execute("SELECT 1 FROM tasks WHERE project=? LIMIT 1", (project,)).fetchone():
        return {project}
    paths = set()
    for card in cards(db, "逻辑项目"):
        if card["status"] == "当前有效" and project_names.normalize(project) in map(
            project_names.normalize, [card["title"], *card["aliases"]]
        ):
            paths.update(card["paths"])
    for prefix in ("project:", "project-cn:"):
        paths.update(project_names.scope(project_names.read(db, prefix), project) or ())
    return paths or None
