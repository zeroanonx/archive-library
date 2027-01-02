"""Local extractive notes. Host AI refinements are bound to one source revision."""

import json
import re
from collections import Counter
from datetime import datetime, timedelta

from archive_desk.services import catalog, project_names, reading

SECRETS = {
    "私钥": re.compile(
        r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?(?:-----END [A-Z0-9 ]*PRIVATE KEY-----|\Z)"
    ),
    "访问令牌": re.compile(
        r"(?i)\b(?:bearer\s+[^\s,\"']+|(?:sk-|gh[pousr]_|github_pat_|xox[baprs]-|AKIA)[\w.-]{8,}|eyJ[\w-]+\.[\w-]+\.[\w-]+)"
    ),
    "凭据": re.compile(
        r"""(?i)(?:\b[\w-]{0,32}(?:password|passwd|pwd|secret|token|api[_-]?key|authorization|cookie)|密码|口令|密钥)["']?\s*(?:[:：=]|是|为)\s*(?:"[^"\n]*"|'[^'\n]*'|[^\n]+)"""
    ),
    "连接口令": re.compile(r"\b[a-zA-Z]{2,20}://[^/\s:@]+:[^/\s@]+@"),
}


def redact(text):
    for pattern in SECRETS.values():
        text = pattern.sub("[已隐藏]", text)
    return text


def has_cleanup(db):
    return any(row[1] == "cleanup" for row in db.execute("PRAGMA table_info(insights)"))


def cleanup_column(db):
    """旧库首次写入前也支持只读查看清理结果。"""
    if has_cleanup(db):
        return "i.cleanup"
    return "json_extract(i.ai,'$.review')"


def split_reviews(db):
    db.execute("""UPDATE insights SET cleanup=json_extract(ai,'$.review'),
                 ai=json_remove(ai,'$.review') WHERE json_type(ai,'$.review')='object'""")


def schema(db):
    db.execute(
        "CREATE TABLE IF NOT EXISTS insights(id TEXT PRIMARY KEY,signature TEXT,question TEXT,flags TEXT,note TEXT,ai TEXT,cleanup TEXT)"
    )
    if not has_cleanup(db):
        # 旧版把清理建议嵌入知识摘要。字段和数据一起迁移，避免中断后漏算。
        db.execute("SAVEPOINT split_reviews")
        try:
            db.execute("ALTER TABLE insights ADD COLUMN cleanup TEXT")
            split_reviews(db)
        except Exception:
            db.execute("ROLLBACK TO split_reviews")
            raise
        finally:
            db.execute("RELEASE split_reviews")
    db.execute(
        "CREATE TABLE IF NOT EXISTS cleanup_choices(id TEXT PRIMARY KEY,signature TEXT,choice TEXT NOT NULL)"
    )
    db.execute("""CREATE TRIGGER IF NOT EXISTS remove_cleanup_choice AFTER DELETE ON insights
        BEGIN DELETE FROM cleanup_choices WHERE id=old.id; END""")
    db.execute("CREATE INDEX IF NOT EXISTS same_question ON insights(question)")
    db.execute("CREATE TABLE IF NOT EXISTS action_log(at,action,id,title,result)")
    db.execute(
        "CREATE TABLE IF NOT EXISTS archive_options(key TEXT PRIMARY KEY,value TEXT)"
    )
    db.execute(
        "CREATE TABLE IF NOT EXISTS export_history(profile,id,version,PRIMARY KEY(profile,id))"
    )
    db.execute("CREATE TABLE IF NOT EXISTS sync_issues(id,reason)")


def extract(rows, files):
    questions = []
    replies = []
    keywords = Counter()
    for row in rows:
        if row["role"] not in ("user", "assistant"):
            continue
        body = redact(row["body"])
        text = " ".join(body.split())
        if not text:
            continue
        if row["role"] == "user":
            questions.append(text)
            keywords.update(
                re.findall(r"[a-zA-Z][\w.-]{2,30}|[\u3400-\u9fff]{2,8}", text[:500])
            )
        else:
            replies.append(text)
    # Keep the old columns for installed libraries. No local value judgments.
    return (
        "",
        "[]",
        json.dumps(
            {
                "chars": sum(len(r["body"] or "") for r in rows),
                "summary": " ".join(questions)[:240],
                "keywords": [k for k, _ in keywords.most_common(8)],
                "files": list(dict.fromkeys(x["path"] for x in files))[:30],
                "conclusion": replies[-1][-280:] if replies else "",
                "category": "待 AI 分类",
                "tags": [],
                "facts": [],
            },
            ensure_ascii=False,
        ),
    )


def refresh(db, locations):
    schema(db)
    db.execute(
        "DELETE FROM insights WHERE id NOT IN (SELECT id FROM tasks UNION SELECT id FROM bin_tasks)"
    )
    for uid, signature, project in db.execute(
        "SELECT t.id,t.signature,t.project FROM tasks t LEFT JOIN insights i USING(id) WHERE i.id IS NULL OR t.signature IS NOT i.signature"
    ).fetchall():
        rows = db.execute(
            "SELECT line,role,body FROM entries WHERE id=? ORDER BY line", (uid,)
        ).fetchall()
        db.execute(
            "REPLACE INTO insights(id,signature,question,flags,note) VALUES(?,?,?,?,?)",
            (uid, signature, *extract(rows, locations(rows, project or "")[0])),
        )


def characters(db):
    """Reuse extraction lengths, falling back to bodies only for unindexed revisions."""
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='insights'").fetchone():
        return db.execute(
            "SELECT coalesce(sum(length(body)),0) FROM entries JOIN tasks USING(id)"
        ).fetchone()[0]
    total = 0
    for uid, note in db.execute(
        "SELECT t.id,i.note FROM tasks t LEFT JOIN insights i USING(id,signature)"
    ):
        count = json.loads(note).get("chars") if note else None
        if count is None:
            count = db.execute(
                "SELECT coalesce(sum(length(body)),0) FROM entries WHERE id=?", (uid,)
            ).fetchone()[0]
        total += count
    return total


def knowledge_note(db, uid, note):
    required = {
        "summary",
        "category",
        "keywords",
        "tags",
        "files",
        "conclusion",
        "facts",
    }
    # 旧版提炼记录没有分组标题，保留其原有要点和证据。
    if "factsTitle" in note:
        title = note["factsTitle"]
        if not isinstance(title, str) or not title.strip() or not note.get("facts"):
            raise ValueError("要点标题须与非空要点一起提供")
        note["factsTitle"] = redact(title.strip())
    if "aiTitle" in note:
        title = note["aiTitle"]
        if not isinstance(title, str) or not title.strip() or len(title) > 120:
            raise ValueError("会话标题须为 1 至 120 字")
        note["aiTitle"] = redact(title.strip())
    if set(note) - {"factsTitle", "aiTitle"} != required:
        raise ValueError("摘要字段不完整")
    for key in ["summary", "category", "conclusion"]:
        if not isinstance(note[key], str):
            raise TypeError("摘要文本无效")
        note[key] = redact(note[key])
    for key in ["keywords", "tags", "files"]:
        if not isinstance(note[key], list) or not all(
            isinstance(v, str) for v in note[key]
        ):
            raise ValueError("标签或文件无效")
        note[key] = list(dict.fromkeys(redact(v) for v in note[key]))
    if not isinstance(note["facts"], list):
        raise TypeError("知识条目无效")
    for f in note["facts"]:
        if (
            not isinstance(f, dict)
            or set(f) - {"group"} != {"kind", "text", "line"}
            or (
                "group" in f
                and (not isinstance(f["group"], str) or not f["group"].strip())
            )
            or not isinstance(f["text"], str)
            or not isinstance(f["kind"], str)
            or not f["kind"].strip()
            or not f["text"].strip()
            or type(f["line"]) != int
            or not db.execute(
                "SELECT 1 FROM entries WHERE id=? AND line=?", (uid, f["line"])
            ).fetchone()
        ):
            raise ValueError("知识条目必须指向真实的证据行")
        if "group" in f:
            f["group"] = redact(f["group"].strip())
        f["text"] = redact(f["text"])
        f["kind"] = redact(f["kind"].strip())
    if not note["summary"].strip() or not note["category"].strip():
        raise ValueError("摘要与分类不能为空")
    return note


def cleanup_note(db, uid, review):
    if (
        not isinstance(review, dict)
        or set(review)
        - {
            "paragraphs",
            "retain",
            "duplicateOf",
            "analyzedAt",
            "rulesVersion",
            "duplicateSignature",
        }
        != {"decision", "confidence", "reason", "flags"}
        or review["decision"] not in ("保留", "复核", "建议清理")
        or type(review["confidence"]) is not int
        or not 0 <= review["confidence"] <= 100
        or not isinstance(review["reason"], str)
        or not review["reason"].strip()
        or not isinstance(review["flags"], list)
        or not all(
            isinstance(x, str) and x.strip() and len(x) <= 40 for x in review["flags"]
        )
    ):
        raise ValueError("检测结论、理由、标签或置信度无效")
    review = dict(review)
    review.pop("duplicateSignature", None)
    if "retain" in review:
        if not isinstance(review["retain"], str) or not review["retain"].strip():
            raise ValueError("请说明保留内容")
        review["retain"] = redact(review["retain"])
    if "duplicateOf" in review:
        target = review["duplicateOf"]
        row = (
            isinstance(target, str)
            and db.execute(
                "SELECT signature FROM tasks WHERE id=? AND id!=?", (target, uid)
            ).fetchone()
        )
        if not row:
            raise ValueError("请核对重复会话的保留版本")
        review["duplicateSignature"] = row[0]
    if "paragraphs" in review:
        hints = review["paragraphs"]
        if hints != []:
            if review["decision"] == "建议清理":
                raise ValueError("段落清理方案必须保留整条会话")
            reading.positions(db, uid, hints)
            if any(
                set(h) != {"line", "part", "reason"}
                or not isinstance(h["reason"], str)
                or not h["reason"].strip()
                for h in hints
            ):
                raise ValueError("段落建议需要具体理由")
            review = {
                **review,
                "paragraphs": [{**h, "reason": redact(h["reason"])} for h in hints],
            }
    return {
        **review,
        "reason": redact(review["reason"]),
        "flags": list(dict.fromkeys(redact(x) for x in review["flags"])),
        "engine": "AI",
        "analyzedAt": datetime.now().astimezone().isoformat(timespec="microseconds"),
        "rulesVersion": 2,
    }


def save(db, args):
    note = dict(args["note"]) if isinstance(args["note"], dict) else {}
    review = note.pop("review", None)
    kind = args.get("kind")
    uid, signature = args["id"], args["signature"]
    # 旧网页指令可能提交混合结果，票据仅允许写入本任务的字段。
    if not kind and review is not None and note:
        raise ValueError("请将清理建议与知识提炼分开提交")
    cleanup = kind in ("cleanup", "selection") or (not kind and review is not None)
    result = cleanup_note(db, uid, review) if cleanup else knowledge_note(db, uid, note)
    payload = json.dumps(result, ensure_ascii=False)
    if len(payload) > 32000:
        raise ValueError("分析结果过长")
    field = "cleanup" if cleanup else "ai"
    with db:
        old = db.execute(
            f"SELECT {field} FROM tasks JOIN insights USING(id,signature) WHERE id=? AND signature=?",
            (uid, signature),
        ).fetchone()
        if not old:
            raise ValueError("请先更新索引并重新核对会话版本")
        if old[0] and args.get("full") is not True:
            return {"message": "该版本已处理，已保留原结果", "skipped": True}
        db.execute(
            f"UPDATE insights SET {field}=? WHERE id=? AND signature=?",
            (payload, uid, signature),
        )
        if cleanup:
            return {"message": "已保存清理建议"}
        catalog.schema(db)
        indexed = db.execute(
            "SELECT 1 FROM search_fields WHERE id=? AND signature=? AND field='分类'",
            (args["id"], args["signature"]),
        ).fetchone()
        record = db.execute(
            "SELECT id,signature,note,ai FROM insights WHERE id=?", (args["id"],)
        ).fetchone()
        catalog.index_one(db, *record, bodies=not indexed)
    return {"message": "已保存 AI 提炼结果"}


def category_ids(db, category):
    """Mirror the knowledge center and never reuse annotations after a source change."""
    if not category:
        return None
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='insights'").fetchone():
        return set()
    if catalog.exists(db, "search_fields"):
        return {
            uid
            for (uid,) in db.execute(
                "SELECT id FROM search_fields JOIN tasks USING(id,signature) WHERE field='分类' AND value=?",
                (category,),
            )
        }
    return {
        uid
        for uid, ai in db.execute(
            "SELECT t.id,i.ai FROM tasks t JOIN insights i USING(id,signature)"
        )
        if (json.loads(ai)["category"] if ai else "待 AI 分类") == category
    }


def report(db, args):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='insights'").fetchone():
        raise ValueError("请先同步或执行 archive-desk index 生成摘要")
    start = args.get("start", "")
    if args.get("weekly") and not start:
        start = (datetime.now().astimezone().date() - timedelta(days=6)).isoformat()
    end = args.get("end", "9999")
    if start > end:
        raise ValueError("日期范围无效")
    rows = []
    skip = args.get("skip", 0)
    total = 0
    names = project_names.read(db)
    display = project_names.read(db, "project:")
    aliases = (
        dict(db.execute("SELECT id,alias FROM labels WHERE alias IS NOT NULL"))
        if catalog.exists(db, "labels")
        else {}
    )
    query = args.get("q", "").strip().casefold()
    paths = catalog.project_scope(db, args.get("project"))
    overrides = (
        {r[0]: r[1:] for r in db.execute("SELECT id,category,tags FROM taxonomy")}
        if catalog.exists(db, "taxonomy")
        else {}
    )
    # 知识中心沿用默认库。明确保存到个人库的文件仅从该列表和统计排除。
    personal = (
        {
            r[0]
            for r in db.execute("SELECT id FROM document_areas WHERE area='personal'")
        }
        if args.get("area") == "public" and catalog.exists(db, "document_areas")
        else set()
    )
    stats = {k: Counter() for k in ["客户端", "项目", "归档日", "分类"]}
    for r in db.execute(
        """SELECT t.id,t.signature,t.title,t.archived,t.project,i.note,i.ai
 FROM tasks t JOIN insights i ON i.id=t.id AND i.signature=t.signature
 WHERE coalesce(substr(t.archived,1,10),'') BETWEEN ? AND ? ORDER BY t.archived DESC,t.id""",
        (start, end),
    ):
        if r["id"] in personal:
            continue
        source = r["id"].partition(":")[0] if ":" in r["id"] else "codex"
        if (
            args.get("source")
            and source != args["source"]
            or args.get("project")
            and (
                r["project"] not in paths if paths else args["project"] != r["project"]
            )
        ):
            continue
        note = json.loads(r["ai"] or r["note"])
        if not r["ai"]:
            # Hide old heuristic labels even before an existing library is reindexed.
            note.update(category="待 AI 分类", tags=[], facts=[])
        catalog.effective(note, overrides.get(r["id"]))
        note.pop("chars", None)
        note.pop("review", None)
        if args.get("flag") and args["flag"] not in note["tags"]:
            continue
        if args.get("pending") and r["ai"]:
            continue
        if args.get("facts") and not note["facts"]:
            continue
        # 只匹配内容，避免 summary、files 等 JSON 键名命中全库。
        if query:
            fields = [
                r["title"],
                r["project"],
                aliases.get(r["id"]),
                names.get(r["project"]),
                display.get(r["project"]),
                note.get("aiTitle"),
                note.get("factsTitle"),
                note["summary"],
                note["category"],
                note["conclusion"],
                *note["keywords"],
                *note["tags"],
                *note["files"],
            ]
            for fact in note["facts"]:
                fields.extend([fact.get("group"), fact["kind"], fact["text"]])
            if not any(query in (field or "").casefold() for field in fields):
                continue
        stats["分类"][note["category"]] += 1
        if args.get("category") and args["category"] != note["category"]:
            continue
        for k, v in zip(
            ["客户端", "项目", "归档日"],
            [
                source,
                r["project"] or "未指定",
                (r["archived"] or "")[:10],
            ],
        ):
            stats[k][v] += 1
        total += 1
        if not skip < total <= skip + args.get("limit", 20):
            continue
        rows.append(
            dict(
                id=r["id"],
                signature=r["signature"],
                title=redact(r["title"] or ""),
                alias=redact(aliases.get(r["id"], "")) or None,
                project=r["project"],
                **(
                    {"chineseName": names[r["project"]]}
                    if r["project"] in names
                    else {}
                ),
                archived=r["archived"],
                source=source,
                ai=bool(r["ai"]),
                **note,
            )
        )
    return {
        "total": total,
        "rows": rows,
        "stats": {
            k: (
                sorted(v.items(), reverse=True)[:10]
                if k == "归档日"
                else v.most_common(None if k == "分类" else 10)
            )
            for k, v in stats.items()
        },
    }


def ai_queue(db):
    # Never send messages from scheduled jobs. Only an opted-in host can pull notes.
    active = db.execute(
        "SELECT 1 FROM archive_options WHERE key='ai' AND value='1'"
    ).fetchone()
    pending = db.execute(
        "SELECT count(*) FROM insights i JOIN tasks t USING(id) WHERE i.signature=t.signature AND i.ai IS NULL"
    ).fetchone()[0]
    return {"enabled": bool(active), "pending": pending}


def policy(db):
    row = db.execute("SELECT value FROM archive_options WHERE key='backup'").fetchone()
    return json.loads(row[0]) if row else {"keep": 0, "folder": "daily"}


def automatic(db, directory):
    """Daily snapshots after sync. Rotate only managed names within this library."""
    import sqlite3
    import time
    from contextlib import closing

    cfg = policy(db)
    if not cfg["keep"]:
        return
    root = directory / "backups" / cfg["folder"]
    if not re.fullmatch("[a-zA-Z0-9_-]{1,40}", cfg["folder"]) or root.resolve() != root:
        raise ValueError("自动备份目录异常")
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    dest = root / ("auto-" + time.strftime("%Y%m%d") + ".sqlite3")
    if not dest.exists():
        import tempfile
        from pathlib import Path

        with tempfile.NamedTemporaryFile(dir=root, delete=False) as f:
            tmp = Path(f.name)
        try:
            with closing(sqlite3.connect(tmp)) as copy:
                db.backup(copy)
            tmp.replace(dest)
        finally:
            tmp.unlink(missing_ok=True)
    files = sorted(
        p
        for p in root.glob("auto-*.sqlite3")
        if re.fullmatch(r"auto-\d{8}\.sqlite3", p.name)
        and not p.is_symlink()
        and p.is_file()
    )
    for old in files[: -cfg["keep"]]:
        old.unlink()
