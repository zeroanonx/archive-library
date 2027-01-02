"""Read-only archive exports, source discovery and diagnostics."""

import hashlib
import io
import json
import re
import zipfile
from pathlib import Path
from urllib.parse import quote

from archive_desk.integrations import sources
from archive_desk.services import (
    catalog,
    insights,
    pictures,
    project_names,
    reading,
    scan_cache,
)


def labels(db):
    if db.execute(
        "SELECT 1 FROM sqlite_master WHERE name='labels' AND type='table'"
    ).fetchone():
        return "LEFT JOIN labels l ON l.id=t.id"
    return "LEFT JOIN (SELECT NULL id,NULL alias,0 starred,0 pinned) l ON 0"


def personal_document(db):
    """首页目录和列表按实际入库位置归组，旧库没有分区记录时仍按项目展示。"""
    if not catalog.exists(db, "document_areas"):
        return "0"
    return """(t.id LIKE 'documents:%' AND EXISTS (
        SELECT 1 FROM document_areas d WHERE d.id=t.id AND d.area='personal'))"""


def sessions(db, params):
    prefix = "bin_" if params.get("trash") == "1" else ""
    names = project_names.read(db)
    indexed = catalog.exists(db, "insights")
    title = "json_extract(i.ai,'$.aiTitle')" if indexed else "NULL"
    join = (
        "LEFT JOIN insights i ON i.id=t.id AND i.signature=t.signature"
        if indexed
        else ""
    )
    project = params.get("project")
    paths = catalog.project_scope(db, project)
    filters = {"q": params.get("q", ""), "project": project}
    condition = "(:project IS NULL OR coalesce(t.project,'')=:project)"
    if paths:
        keys = {f"path{i}": path for i, path in enumerate(paths)}
        filters.update(keys)
        condition = "t.project IN (" + ",".join(":" + k for k in keys) + ")"
    personal = personal_document(db)
    group = params.get("group")
    if group == "personal":
        condition += f" AND {personal}"
    elif group == "project":
        condition += f" AND NOT {personal}"
    # Return one bounded context excerpt per hit. instr treats % and _ literally.
    rows = db.execute(
        f"""
        SELECT t.id,{personal} personal,{title} aiTitle,substr(t.title,1,160) title,t.project,t.archived,t.branch,t.signature,
               l.alias,coalesce(l.starred,0) starred,coalesce(l.pinned,0) pinned,
               CASE WHEN :q!='' THEN coalesce((
                    SELECT substr(body,max(1,instr(lower(body),lower(:q))-32),length(:q)+84)
                    FROM {prefix}entries e WHERE e.id=t.id AND instr(lower(body),lower(:q))
                    ORDER BY line LIMIT 1),
                    CASE WHEN instr(lower(t.title),lower(:q)) THEN
                    substr(t.title,max(1,instr(lower(t.title),lower(:q))-32),length(:q)+84) END)
                END snippet
        FROM {prefix}tasks t {labels(db)} {join}
        WHERE {condition}
        AND (:q='' OR instr(lower(l.alias),lower(:q)) OR instr(lower({title}),lower(:q)) OR snippet IS NOT NULL)
        ORDER BY pinned DESC,t.archived DESC,t.id
    """,
        filters,
    )
    result = [dict(row) for row in rows]
    for item in result:
        if item.pop("personal"):
            item["personal"] = True
        if item["project"] in names:
            item["chineseName"] = names[item["project"]]
    return result


def review(db, rows, params):
    """Surface evidence for human review. Length alone cannot determine value."""
    skip, limit = params.get("skip", 0), params.get("limit", 30)
    short = params.get("scope", "all") == "short"
    smart = params.get("scope") == "smart"
    # Full audits read bodies only for this page. Five entries rule out a short chat.
    total = 0 if short else len(rows)
    result = []
    signals = {}
    decisions = reading.decisions(db)
    checks = (
        dict(
            db.execute(
                "SELECT id,stamp FROM cleanup_checks JOIN tasks USING(id,signature)"
            )
        )
        if catalog.exists(db, "cleanup_checks")
        else {}
    )
    versions = dict(db.execute("SELECT id,signature FROM tasks"))
    reserved = set()
    reviews = {}
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='insights'").fetchone():
        for uid, cleanup in db.execute(
            f"""SELECT i.id,{insights.cleanup_column(db)} FROM insights i JOIN tasks t ON t.id=i.id AND t.signature=i.signature"""
        ):
            signals[uid] = []
            review = json.loads(cleanup) if cleanup else None
            if review:
                reviews[uid] = review
                stamp = reading.key(cleanup)
                if params.get("compact"):
                    review["stamp"] = stamp
                if review.get("duplicateOf"):
                    if versions.get(review["duplicateOf"]) != review.get(
                        "duplicateSignature"
                    ):
                        checks[uid] = stamp
                    else:
                        reserved.add(review["duplicateOf"])
                if checks.get(uid) == stamp:
                    review["originalDecision"] = review["decision"]
                    review["decision"] = "复核"
                    review["reason"] = (
                        "原方案或关联依据已变化，请人工核对。" + review["reason"]
                    )
                    signals[uid] = ["依据变化"]
                elif review.get("paragraphs"):
                    review["plan"] = stamp
                    if uid not in decisions:
                        signals[uid] = review["flags"] or ["段落清理"]
                elif review["decision"] != "保留":
                    signals[uid] = review["flags"] or [review["decision"]]
    for uid in reserved:
        if signals.get(uid):
            signals[uid] = []
    if smart and not params.get("compact") and not signals and rows:
        raise ValueError("请先更新摘要索引")
    choices = {}
    if catalog.exists(db, "cleanup_choices"):
        choices = dict(
            db.execute("""SELECT c.id,c.choice FROM cleanup_choices c JOIN tasks t ON c.id=t.id
                             WHERE c.choice='never' OR c.signature=t.signature""")
        )
    if params.get("compact") and params.get("allResults"):
        items = [
            {
                **r,
                "title": insights.redact(r["title"] or ""),
                "choice": choices.get(r["id"]),
                "decision": decisions.get(r["id"]),
                "flags": reviews.get(r["id"], {}).get("flags", []),
                "review": reviews.get(r["id"]),
            }
            for r in rows
            if r["id"] in reviews or r["id"] in choices
        ]
        return {"total": len(items), "rows": items}
    if smart:
        rows = [
            r
            for r in rows
            if r["id"] not in choices
            and r["id"] not in decisions
            and signals.get(r["id"])
            and not (r["starred"] or r["pinned"] or r["alias"])
        ]
        total = len(rows)
        protected = {
            r[0]
            for r in db.execute(
                "SELECT DISTINCT id FROM entries WHERE role NOT IN ('user','assistant')"
            )
        }
        rows = [r for r in rows if r["id"] not in protected]
        total = len(rows)
        if params.get("compact"):
            items = [
                {
                    **r,
                    "title": insights.redact(r["title"] or ""),
                    "flags": signals[r["id"]],
                    "review": reviews.get(r["id"]),
                }
                for r in rows
            ]
            return {"total": len(items), "rows": items}
    for item in rows if short else rows[skip : skip + limit]:
        marked = item["starred"] or item["pinned"] or item["alias"]
        if short and (marked or item["id"] in choices):
            continue
        stats = db.execute(
            """SELECT count(*) messages,count(CASE WHEN role='user' THEN 1 END) questions,
                      count(CASE WHEN role='assistant' THEN 1 END) replies,
                      coalesce(sum(length(body)),0) chars,min(line) first,max(line) last
               FROM (SELECT role,body,line FROM entries WHERE id=? LIMIT ?)""",
            (item["id"], 5 if short else -1),
        ).fetchone()
        item.update(stats)
        extra = item["messages"] > item["questions"] + item["replies"]
        brief = item["messages"] <= 4 and item["chars"] <= 240
        if short:
            if extra or not brief:
                continue
            total += 1
            if not skip < total <= skip + limit:
                continue
        item["source"] = item["id"].partition(":")[0] if ":" in item["id"] else "codex"
        item["samples"] = [
            dict(entry)
            for entry in db.execute(
                """SELECT line,role,substr(body,1,120) excerpt FROM entries
                WHERE id=? AND line IN (?,?) ORDER BY line""",
                (item["id"], item.pop("first"), item.pop("last")),
            )
        ]
        if marked:
            reason = "用户已标记"
        elif extra:
            reason = "有补丁或其他记录"
        elif not item["chars"]:
            reason = "索引无正文，需核对来源"
        elif not item["replies"]:
            reason = "未见助手回复"
        elif not item["questions"]:
            reason = "未见用户提问"
        elif brief:
            reason = "不超过 4 条记录且合计不超过 240 字"
        else:
            reason = "含用户和助手消息"
        item["flags"] = signals.get(item["id"], [])
        if item["id"] in reviews:
            item["review"] = reviews[item["id"]]
            reason = item["review"]["reason"]
        if item["id"] in choices:
            item["choice"] = choices[item["id"]]
            item["flags"] = []
            reason = "用户已保护，请勿建议清理"
        for sample in item["samples"]:
            sample["excerpt"] = insights.redact(sample["excerpt"])
        item["title"] = insights.redact(item["title"] or "")
        result.append({**item, "reason": reason})
    return {"total": total, "rows": result}


def candidates(db, directory):
    errors = []
    dismissed = (
        {r[0] for r in db.execute("SELECT id FROM dismissed")}
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='dismissed'").fetchone()
        else set()
    )
    blocked = {
        r[0]
        for r in db.execute(
            "SELECT id FROM tasks UNION SELECT id FROM bin_tasks UNION SELECT id FROM deleted"
        )
    }
    excluded = {r[0] for r in db.execute("SELECT project FROM excluded")}
    rows = []
    for item in sources.discover(directory, errors, allowed=sources.connections(db)[0]):
        if (
            item["source"] not in sources.BUILTINS
            or item["id"] in blocked
            or item["project"] in excluded
        ):
            continue
        try:
            signature = sources.candidate_stamp(item)
        except sources.ERRORS:
            signature = ""
            errors.append(item["id"])
        rows.append(
            {
                "id": item["id"],
                "title": item["title"],
                "project": item["project"],
                "signature": signature,
                "dismissed": item["id"] in dismissed,
            }
        )
    return {"rows": rows, "errors": len(errors)}


def _digest(db, uid):
    digest = hashlib.sha256()
    count = 0
    for role, body in db.execute(
        "SELECT role,body FROM entries WHERE id=? ORDER BY line", (uid,)
    ):
        if body.strip():
            digest.update(
                (json.dumps([role, body.strip()], ensure_ascii=False) + "\n").encode()
            )
            count += 1
    return digest.hexdigest() if count else ""


def inspect_archive(db, kind, full=False):
    if kind not in ("duplicates", "images"):
        raise ValueError("未知检测类型")
    cache = scan_cache.ScanCache(db, kind, full)
    groups = {}
    issues = []
    skipped = 0
    empty = []
    for task in db.execute(
        f"""SELECT t.id,t.title,t.project,t.archived,t.signature,l.alias,t.file
        FROM tasks t {labels(db)} ORDER BY t.archived DESC,t.id"""
    ).fetchall():
        uid = task["id"]
        item = dict(task)
        file = item.pop("file")
        # Always rebuild groups against all live versions, including previous matches.
        if kind == "images":
            stamp = None
            if ":" not in uid and file:
                try:
                    stat = Path(file).stat()
                    stamp = (stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)
                except OSError:
                    pass
            version = scan_cache.key(
                uid, task["signature"], file, stamp, sorted(pictures.removed(db, uid))
            )
            found, ignored = pictures.inspect(db, uid, cache, version)
            skipped += ignored
            issues.extend({**item, **issue} for issue in found)
            continue
        digest = cache.get(
            scan_cache.key(uid, task["signature"]), lambda uid=uid: _digest(db, uid)
        )
        if digest:
            groups.setdefault(digest, []).append(item)
        else:
            empty.append(uid)
    return {
        **cache.finish(),
        "empty": empty,
        "groups": [v for v in groups.values() if len(v) > 1],
        "issues": issues,
        "skipped": skipped,
    }


def title(row):
    return " ".join((row["alias"] or row["title"] or "未命名会话").splitlines())


def markdown(row, messages):
    lines = [
        "# " + title(row),
        "",
        f"- 会话 ID：{row['id']}",
        f"- 项目：{row['project'] or '未指定项目'}",
        f"- 分支：{row['branch'] or '无'}",
        f"- 归档：{row['archived'] or '未知'}",
        "",
    ]
    roles = {"user": "我", "assistant": "助手", "patch_attempt": "代码补丁"}
    for m in messages:
        body = m["body"]
        if m["role"] == "patch_attempt":
            fence = "`" * max([3] + [len(x) + 1 for x in re.findall(r"`+", body)])
            body = f"{fence}diff\n{body}\n{fence}"
        lines.extend(
            [
                f"## {roles.get(m['role'], m['role'])} · {m['time'] or '时间未知'}",
                "",
                body,
                "",
            ]
        )
    return "\n".join(lines)


def pdf(text):
    try:
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.cidfonts import UnicodeCIDFont
        from reportlab.pdfgen.canvas import Canvas
    except ImportError as exc:
        raise ValueError(
            "PDF 导出需要在启动环境执行 python3 -m pip install reportlab"
        ) from exc
    font = "STSong-Light"
    pdfmetrics.registerFont(UnicodeCIDFont(font))
    output = io.BytesIO()
    canvas = Canvas(output, pagesize=(595, 842))
    canvas.setTitle("Archive Desk")
    y = 790
    for raw in text.splitlines():
        size = 16 if raw.startswith("# ") else 12 if raw.startswith("## ") else 10
        line = ""
        width = 0
        for c in raw.expandtabs(4) + "\n":
            w = pdfmetrics.stringWidth(c, font, size)
            if width + w > 503 or c == "\n":
                if y < 48:
                    canvas.showPage()
                    y = 790
                canvas.setFont(font, size)
                canvas.drawString(46, y, line)
                y -= size + 6
                line = ""
                width = 0
            line += c
            width += w
    canvas.save()
    return output.getvalue()


def export(db, params, selected=None):
    fmt = params.get("format")
    if fmt not in ("md", "json", "pdf", "zip"):
        raise ValueError("未知格式")
    uid = None if fmt == "zip" else params["id"]
    # Hold a consistent read snapshot across index, filenames and message bodies.
    if not db.in_transaction:
        db.execute("BEGIN")
    mask = params.get("redact") == "1"
    rows = db.execute(
        f"""SELECT t.id,t.project,t.title,t.branch,t.archived,l.alias,l.pinned,l.starred
       FROM tasks t {labels(db)} WHERE (? IS NULL OR t.id=?) ORDER BY t.archived DESC,t.id""",
        (uid, uid),
    )
    buf = io.BytesIO()
    index = ["# Archive Desk", ""]
    folders = {}
    include = params.get("images", "1" if fmt == "zip" else "0") == "1"
    include = include and not mask
    saved = set()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as archive:

        def store(image):
            # Preserve original bytes. Content-based names avoid collisions and unsafe paths.
            data, mime = image
            name = (
                "images/" + hashlib.sha256(data).hexdigest() + "." + mime.split("/")[1]
            )
            if name not in saved:
                archive.writestr(name, data, compress_type=zipfile.ZIP_STORED)
                saved.add(name)
            return ("../" if fmt == "zip" else "") + name

        for i, row in enumerate(rows, 1):
            key = row["id"]
            if selected is not None and key not in selected:
                continue
            messages = pictures.messages(
                db, key, store if include and fmt in ("md", "zip") else None
            )
            if mask:
                row = {
                    k: insights.redact(v) if isinstance(v, str) else v
                    for k, v in dict(row).items()
                }
                for m in messages:
                    m["body"] = insights.redact(
                        re.sub(r"data:image/[^\s)]+", "[图片已移除]", m["body"])
                    )
            attachments = []
            if include:
                if fmt in ("pdf", "json"):
                    for message in messages:
                        if message["role"] not in ("user", "assistant"):
                            continue
                        for src in pictures.references(message["body"]):
                            if pictures.external(src):
                                continue
                            try:
                                image = pictures.read_reference(
                                    db, key, message["line"], src
                                )
                            except sources.ERRORS:
                                continue
                            store(image)
                try:
                    for line, _, images in pictures.parts(db, key):
                        for data in images:
                            try:
                                image = pictures.inline(data)
                            except sources.ERRORS:
                                continue
                            attachments.append(f"![第 {line} 行附件]({store(image)})")
                except sources.ERRORS:
                    # An unavailable rollout must not prevent exporting the indexed text.
                    pass
            if fmt == "zip":
                project = row["project"] or ""
                name = Path(project).name or "未指定项目"
                folder = folders.setdefault(
                    project, f"{len(folders) + 1:03d}-" + safe(name)
                )
                filename = f"{folder}/{i:05d}-{safe(title(row))}.md"
                label = re.sub(r"[\[\]<>]", " ", title(row))[:120]
                index.append(f"- [{label}]({quote(filename)}) · {project}")
            else:
                filename = "session." + fmt
            if fmt == "json":
                payload = json.dumps(
                    dict(row, messages=messages), ensure_ascii=False, indent=2
                ).encode()
                mime = "application/json"
            else:
                text = markdown(row, messages)
                if selected is not None:
                    note = db.execute(
                        "SELECT coalesce(ai,note) FROM insights WHERE id=?", (key,)
                    ).fetchone()
                    if note:
                        value = json.loads(note[0])
                        extra = "\n## 整理摘要\n" + "\n".join(
                            [
                                value["summary"],
                                "、".join(value["tags"]),
                                value["conclusion"],
                            ]
                        )
                        text += insights.redact(extra) if mask else extra
                if fmt == "pdf":
                    payload, mime = pdf(text), "application/pdf"
                else:
                    if attachments:
                        text += "\n## 会话附件\n\n" + "\n\n".join(attachments) + "\n"
                    payload, mime = text.encode(), "text/markdown"
            if fmt != "zip" and not saved:
                return payload, mime
            archive.writestr(filename, payload)
        if fmt == "zip":
            archive.writestr("索引.md", "\n".join(index))
        elif not archive.namelist():
            raise KeyError("会话不存在")
    return buf.getvalue(), "application/zip"


def safe(text):
    return re.sub(r"[^\w.-]+", "_", text)[:48].strip(".") or "会话"
