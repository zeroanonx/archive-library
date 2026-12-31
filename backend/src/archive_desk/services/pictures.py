"""Read archived image parts without adding binary data to the search index."""

import base64
import hashlib
import json
import re
import tempfile
from pathlib import Path
from urllib.parse import unquote

from archive_desk.core import desk
from archive_desk.infrastructure import desktop
from archive_desk.integrations import sources


def raster(data):
    for header, mime in (
        (b"\x89PNG\r\n\x1a\n", "image/png"),
        (b"\xff\xd8\xff", "image/jpeg"),
        (b"GIF87a", "image/gif"),
        (b"GIF89a", "image/gif"),
    ):
        if data.startswith(header):
            return data, mime
    if data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return data, "image/webp"
    raise ValueError("图片格式不可预览")


def attachments(db, uid, until=None):
    """Resolve only a matching Codex rollout. Rows are keyed by the original JSONL line."""
    row = db.execute("SELECT file,signature FROM tasks WHERE id=?", (uid,)).fetchone()
    if not row or not re.fullmatch("[0-9a-f-]{36}", uid):
        return
    path = Path(row[0])
    if (
        path.parent != desk.ARCHIVE
        or path.resolve() != path
        or not re.fullmatch(r"rollout-.*-" + uid + r"\.jsonl(?:\.zst)?", path.name)
        or sources.stamp(path) != row[1]
    ):
        raise ValueError("原始会话文件已变化，请同步后重试")
    hidden = removed(db, uid)
    with sources.stream(path) as stream:
        for line, raw in enumerate(stream, 1):
            if until and line != until:
                if line > until:
                    break
                continue
            if b"response_item" not in raw[:240] or b'"input_image"' not in raw:
                continue
            event = json.loads(raw)
            item = event["payload"]
            if item.get("type") != "message" or item.get("role") != "user":
                continue
            images = [
                c.get("image_url", "")
                for c in item["content"]
                if c.get("type") == "input_image"
            ]
            visible = []
            for slot, data in enumerate(images):
                key = token(uid, line, "attachment", slot, data)
                if key not in hidden:
                    visible.append((slot, key, data))
            if visible:
                yield line, desk.local_time(event["timestamp"]), visible


def parts(db, uid, until=None):
    for line, when, images in attachments(db, uid, until):
        yield line, when, [data for _, _, data in images]


def manifest(db, uid):
    return [
        {"line": line, "time": when, "count": len(images)}
        for line, when, images in parts(db, uid)
    ]


# Use the same source span for inspection, removal and portable Markdown links.
REFERENCE = re.compile(
    r"!\[(?P<alt>[^\]\n]*)\]\(<?(?P<md>[^>\n]+?)>?\)(?=\s|$|[，。])"
    r"""|<img\b[^>]*?\bsrc=["'](?P<html>[^"']+)["'][^>]*>""",
    re.IGNORECASE,
)


def references(body):
    return [m["md"] or m["html"] for m in REFERENCE.finditer(body)]


def token(uid, line, kind, slot, src):
    # Never persist the path or base64 payload. A replacement at the same slot gets a new key.
    return hashlib.sha256(
        json.dumps([uid, line, kind, slot, src], ensure_ascii=False).encode()
    ).hexdigest()


def removed(db, uid):
    if not db.execute(
        "SELECT 1 FROM sqlite_master WHERE name='removed_images'"
    ).fetchone():
        return set()
    return {
        r[0] for r in db.execute("SELECT token FROM removed_images WHERE id=?", (uid,))
    }


def messages(db, uid, store=None, *, role=None, limit=-1, skip=0):
    """Remove only marked references in the rendered copy. Preserve the source and search evidence."""
    hidden = removed(db, uid)
    result = []
    for row in db.execute(
        "SELECT line,time,role,body FROM entries WHERE id=? AND (? IS NULL OR role=?) ORDER BY line LIMIT ? OFFSET ?",
        (uid, role, role, limit, skip),
    ):
        message = dict(row)
        if (hidden or store) and message["role"] in ("user", "assistant"):
            chunks = []
            start = 0
            for slot, match in enumerate(REFERENCE.finditer(message["body"])):
                src = match["md"] or match["html"]
                if token(uid, row["line"], "body", slot, src) in hidden:
                    replacement = match["alt"] or ""
                elif store and not external(src):
                    try:
                        image = read_reference(db, uid, row["line"], src)
                    except sources.ERRORS:
                        replacement = match["alt"] or ""
                    else:
                        name = store(image)
                        replacement = (
                            "![" + (match["alt"] or "图片") + "](" + name + ")"
                        )
                else:
                    continue
                chunks.extend([message["body"][start : match.start()], replacement])
                start = match.end()
            chunks.append(message["body"][start:])
            message["body"] = "".join(chunks)
        result.append(message)
    return result


def external(src):
    return src.lower().startswith(("http://", "https://", "//", chr(92) * 2))


def read_reference(db, uid, line, src):
    if src.startswith("data:"):
        return inline(src)
    return get(db, {"id": uid, "line": line, "src": src})


def _image_index(db, uid):
    # Local references may disappear independently. Remember only their line
    # numbers, then revalidate these lines on every pass, including cache hits.
    lines = []
    issues = []
    for line, body in db.execute(
        "SELECT line,body FROM entries WHERE id=? AND role IN ('user','assistant') ORDER BY line",
        (uid,),
    ):
        if REFERENCE.search(body):
            lines.append(line)
    try:
        for line, _, images in attachments(db, uid):
            for slot, key, data in images:
                try:
                    inline(data)
                except sources.ERRORS:
                    issues.append(
                        {
                            "line": line,
                            "token": key,
                            "reason": f"第 {slot + 1} 个内嵌附件不可用",
                        }
                    )
    except sources.ERRORS:
        issues.append({"reason": "原始会话不可读，无法检查附件"})
    return [lines, issues]


def inspect(db, uid, cache=None, version=None):
    """Destructive actions always bypass cached inspections."""
    hidden = removed(db, uid)
    lines, attachments_issues = (
        cache.get(version, lambda: _image_index(db, uid))
        if cache
        else _image_index(db, uid)
    )
    issues = []
    skipped = 0
    for line in lines:
        row = db.execute(
            "SELECT body FROM entries WHERE id=? AND line=?", (uid, line)
        ).fetchone()
        if not row:
            continue
        body = row[0]
        for slot, src in enumerate(references(body)):
            if external(src):
                skipped += 1
                continue
            key = token(uid, line, "body", slot, src)
            if key in hidden:
                continue
            try:
                read_reference(db, uid, line, src)
            except sources.ERRORS:
                issues.append(
                    {
                        "line": line,
                        "token": key,
                        "reason": f"第 {slot + 1} 张引用图片不可用",
                    }
                )
    issues.extend(attachments_issues)
    return issues, skipped


def remove_invalid(db, rows):
    """Recheck selected versions and images before recording a local removal."""
    if not isinstance(rows, list) or not rows:
        raise ValueError("请选择失效图片")
    requested = {}
    for row in rows:
        if (
            not isinstance(row, dict)
            or not isinstance(row.get("id"), str)
            or not re.fullmatch("[a-f0-9]{64}", row.get("token", ""))
        ):
            raise ValueError("图片选择无效")
        requested.setdefault((row["id"], row["signature"]), set()).add(row["token"])
    removals = []
    for (uid, signature), keys in requested.items():
        if db.execute(
            "SELECT 1 FROM tasks WHERE id=? AND signature IS ?", (uid, signature)
        ).fetchone():
            issues, _ = inspect(db, uid)
            removals.extend(
                (uid, item["token"]) for item in issues if item.get("token") in keys
            )
    with db:
        db.executemany("INSERT OR IGNORE INTO removed_images VALUES(?,?)", removals)
    return {
        "message": f"已删除 {len(removals)} 张失效图片，跳过 {len(rows) - len(removals)} 张。会话和来源已保留。"
    }


def inline(data):
    if isinstance(data, str) and data.startswith("data:image/") and ";base64," in data:
        return raster(base64.b64decode(data.split(",", 1)[1], validate=True))
    raise ValueError("附件不可用")


def get(db, params):
    uid = params["id"]
    line = int(params["line"])
    if "slot" in params:
        slot = int(params["slot"])
        # Closing the generator immediately also stops zstd after the requested line.
        iterator = parts(db, uid, line)
        try:
            result = next(iterator, None)
            if result and 0 <= slot < len(result[2]):
                return inline(result[2][slot])
        finally:
            iterator.close()
        raise ValueError("附件不可用")
    # A URL parameter alone never grants access to a local file.
    row = db.execute(
        "SELECT body,project FROM entries JOIN tasks USING(id) WHERE id=? AND line=? AND role IN ('user','assistant')",
        (uid, line),
    ).fetchone()
    if not row:
        raise ValueError("消息不存在")
    target = unquote(params["src"])
    refs = references(row[0])
    if not target or target not in [unquote(v) for v in refs]:
        raise ValueError("未引用此图片")
    roots = [
        desk.ROOT / "visualizations",
        desk.ROOT / "generated_images",
        Path(tempfile.gettempdir()).resolve(),
        *([] if desktop.WINDOWS else [Path("/private/tmp")]),
    ]
    project = Path(row[1] or "")
    if desktop.WINDOWS:
        # 先排除网络共享和设备路径，避免在判断目录范围时触发网络请求。
        target = target.removeprefix("file:///")
        if target.startswith(("/", "\\", "file:")) or str(project).startswith("\\"):
            raise ValueError("仅支持本机图片")
    if (
        project.is_absolute()
        and project.resolve().is_relative_to(Path.home())
        and project.resolve() != Path.home()
    ):
        roots.append(project.resolve())
    path = Path(target.removeprefix("file://"))
    if not path.is_absolute():
        if project not in roots:
            raise ValueError("无项目目录")
        path = project / path
    path = path.resolve()
    if (
        not any(path.is_relative_to(root) for root in roots)
        or path.suffix.lower() not in {".png", ".jpg", ".jpeg", ".webp", ".gif"}
        or not path.is_file()
    ):
        raise ValueError("图片不存在或不在可访问目录")
    return raster(path.read_bytes())
