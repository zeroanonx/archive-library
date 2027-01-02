"""将用户上传的资料封装为可独立迁移的本地来源，不执行文档中的内容。"""

import base64
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import uuid
import zipfile
from contextlib import contextmanager
from html.parser import HTMLParser
from pathlib import Path
from xml.etree import ElementTree

from archive_desk.core import desk
from archive_desk.integrations import sources
from archive_desk.services import catalog, insights, retrieval

MAX_BYTES = 16 * 1024 * 1024
MAX_TEXT = 2 * 1024 * 1024
IMAGES = {".jpg", ".jpeg", ".bmp", ".webp", ".png", ".tiff", ".tif"}
TEXT = {
    ".md",
    ".markdown",
    ".txt",
    ".csv",
    ".json",
    ".jsonl",
    ".log",
    ".rst",
    ".tsv",
    ".yaml",
    ".yml",
}


class HTMLText(HTMLParser):
    """仅收集可见正文，不访问 HTML 引用的本机和远程资源。"""

    def __init__(self):
        super().__init__()
        self.skip = 0
        self.chunks = []

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "head", "template"):
            self.skip += 1
        elif not self.skip and tag in (
            "p",
            "br",
            "li",
            "div",
            "section",
            "h1",
            "h2",
            "h3",
            "tr",
        ):
            self.chunks.append("\n\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "head", "template") and self.skip:
            self.skip -= 1

    def handle_data(self, data):
        if not self.skip:
            self.chunks.append(data)


def office(data, suffix):
    """按工作表和幻灯片读取文字及公式缓存值，不运行宏或跟随外部引用。"""
    with zipfile.ZipFile(io.BytesIO(data)) as doc:
        remaining = MAX_BYTES

        def xml(name):
            nonlocal remaining
            if doc.getinfo(name).file_size > remaining:
                raise ValueError("Office 解压正文超出上限")
            content = doc.read(name)
            remaining -= len(content)
            return ElementTree.fromstring(content)

        if suffix == ".pptx":
            names = sorted(
                (
                    name
                    for name in doc.namelist()
                    if re.fullmatch(r"ppt/slides/slide\d+\.xml", name)
                ),
                key=lambda n: int(re.search(r"\d+", n)[0]),
            )
            # 演示文稿调整页序后，物理文件名不再代表放映顺序。
            if "ppt/presentation.xml" in doc.namelist():
                relations = {
                    r.get("Id"): r.get("Target", "")
                    for r in xml("ppt/_rels/presentation.xml.rels")
                    if r.get("TargetMode") != "External"
                }
                names = []
                for slide in xml("ppt/presentation.xml").findall(".//{*}sldId"):
                    rid = next(
                        (v for k, v in slide.attrib.items() if k.endswith("}id")), None
                    )
                    target = relations.get(rid, "")
                    name = (
                        target.lstrip("/")
                        if target.startswith("/")
                        else "ppt/" + target
                    )
                    if not name.startswith("ppt/slides/"):
                        raise ValueError("未找到对应幻灯片")
                    names.append(name)
            slides = []
            for i, name in enumerate(names, 1):
                text = "\n".join(t.text for t in xml(name).findall(".//{*}t") if t.text)
                if text.strip():
                    slides.append(f"幻灯片 {i}\n{text}")
            return "\n\n".join(slides)
        strings = []
        if "xl/sharedStrings.xml" in doc.namelist():
            strings = [
                "".join(t.text or "" for t in item.findall(".//{*}t"))
                for item in xml("xl/sharedStrings.xml").findall("{*}si")
            ]
        sheets = xml("xl/workbook.xml").findall(".//{*}sheet")
        targets = {
            r.get("Id"): r.get("Target", "")
            for r in xml("xl/_rels/workbook.xml.rels")
            if r.get("TargetMode") != "External"
        }
        lines = []
        used = 0
        for sheet in sheets:
            rid = next((v for k, v in sheet.attrib.items() if k.endswith("}id")), None)
            target = targets.get(rid, "")
            name = target.lstrip("/") if target.startswith("/") else "xl/" + target
            if not name.startswith("xl/worksheets/"):
                continue
            for row in xml(name).findall(".//{*}row"):
                values = []
                for cell in row.findall("{*}c"):
                    value = cell.findtext("{*}v", "")
                    if cell.get("t") == "s":
                        if not value.isdigit() or not 0 <= int(value) < len(strings):
                            raise ValueError("共享字符串索引异常")
                        value = strings[int(value)]
                    if cell.get("t") == "inlineStr":
                        value = "".join(t.text or "" for t in cell.findall(".//{*}t"))
                    if value:
                        text = cell.get("r", "") + "=" + value
                        used += len(text)
                        if used > MAX_TEXT:
                            raise ValueError("表格正文过长")
                        values.append(text)
                if values:
                    lines.append(sheet.get("name", "") + " · " + " | ".join(values))
        return "\n\n".join(lines)


def recognize(data, suffix):
    """在本机临时目录识别图片或无文字层 PDF，不将原件送往第三方。"""
    with tempfile.TemporaryDirectory() as tmp:
        source = Path(tmp) / ("source" + suffix)
        source.write_bytes(data)
        if sys.platform == "darwin" and shutil.which("swift"):
            program = r"""
import Foundation
import Vision
import PDFKit
import AppKit
let url = URL(fileURLWithPath:CommandLine.arguments[1])
func read(_ image:CGImage) throws {
    let task = VNRecognizeTextRequest()
    task.recognitionLevel = .accurate
    if #available(macOS 13.0, *) { task.automaticallyDetectsLanguage = true }
    try VNImageRequestHandler(cgImage:image).perform([task])
    for line in task.results ?? [] {
        if let text = line.topCandidates(1).first { print(text.string) }
    }
    print("")
}
if url.pathExtension == "pdf", let pdf = PDFDocument(url:url) {
    for i in 0..<pdf.pageCount {
        try autoreleasepool {
            guard let p = pdf.page(at:i) else { return }
            let img=p.thumbnail(of:NSSize(width:1800,height:2400),for:.mediaBox)
            if let cg=img.cgImage(forProposedRect:nil,context:nil,hints:nil) { try read(cg) }
        }
    }
} else if let cg=NSImage(contentsOf:url)?.cgImage(forProposedRect:nil,context:nil,hints:nil) {
    try read(cg)
}
"""
            cmd = ["swift", "-", str(source)]
        elif suffix != ".pdf" and shutil.which("tesseract"):
            cmd = ["tesseract", str(source), "stdout"]
            program = ""
        else:
            raise ValueError(
                "本机不可用 OCR。图片可安装 Tesseract，扫描 PDF 需 macOS Swift 和 Vision"
            )
        try:
            result = subprocess.run(
                cmd,
                input=program,
                capture_output=True,
                text=True,
                timeout=100,
                check=True,
            )
        except subprocess.SubprocessError as exc:
            raise ValueError("本机识别失败或超时，请检查 OCR 环境或拆分文件") from exc
        return result.stdout


def extract(data, suffix):
    if suffix in IMAGES:
        return recognize(data, suffix)
    if suffix in (".xlsx", ".pptx"):
        try:
            return office(data, suffix)
        except (
            zipfile.BadZipFile,
            ElementTree.ParseError,
            KeyError,
            RuntimeError,
        ) as exc:
            raise ValueError("Office 文件格式无效或已加密") from exc

    if suffix in (".html", ".htm"):
        parser = HTMLText()
        parser.feed(extract(data, ".txt"))
        parser.close()
        return "".join(parser.chunks)
    if suffix in TEXT:
        try:
            return data.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise ValueError("请上传 UTF-8 编码的文本") from exc
    if suffix == ".docx":
        try:
            with (
                zipfile.ZipFile(io.BytesIO(data)) as doc,
                doc.open("word/document.xml") as content,
            ):
                xml = content.read(MAX_BYTES + 1)
            if len(xml) > MAX_BYTES:
                raise ValueError("Word 正文 XML 超出处理上限")
            root = ElementTree.fromstring(xml)
            ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
            return "\n\n".join(
                "".join(t.text or "" for t in p.iter(ns + "t"))
                for p in root.iter(ns + "p")
            )
        except (
            ElementTree.ParseError,
            zipfile.BadZipFile,
            RuntimeError,
            KeyError,
        ) as exc:
            raise ValueError("无法读取 Word 正文，请检查文件或另存为文本") from exc
    if suffix == ".pdf":
        try:
            from pypdf import PdfReader
        except ImportError as exc:
            raise ValueError("PDF 需要本机 Python 环境安装 pypdf") from exc
        try:
            reader = PdfReader(io.BytesIO(data))
            pages = []
            size = 0
            for page in reader.pages:
                text = page.extract_text() or ""
                size += len(text)
                if size > MAX_BYTES:
                    raise ValueError
                pages.append(text)
            return (
                "\n\n".join(pages)
                if any(p.strip() for p in pages)
                else recognize(data, suffix)
            )
        except ValueError as exc:
            raise ValueError(str(exc) or "PDF 正文过长") from exc
        except Exception as exc:
            raise ValueError("PDF 无法读取，请检查加密、文件大小或格式") from exc
    raise ValueError("文件类型不支持")


def folders(db):
    """只返回逻辑文件夹，已删除和回收站文件不参与计数。"""
    if not catalog.exists(db, "personal_folders"):
        return {"rows": []}
    return {
        "rows": [
            dict(r)
            for r in db.execute("""
        SELECT f.id,f.name,count(t.id) AS total FROM personal_folders f
        LEFT JOIN personal_locations l ON l.folder=f.id
        LEFT JOIN tasks t ON t.id=l.id
        GROUP BY f.id ORDER BY f.name COLLATE NOCASE""")
        ]
    }


# 只拼接展示路径，不改写项目字段或原件位置。逻辑文件夹名的每一段都禁止斜杠。
PERSONAL_PATH = """trim(coalesce((
    SELECT f.name FROM personal_locations l JOIN personal_folders f ON f.id=l.folder
    WHERE l.id=t.id),'') || '/' || trim(coalesce(t.project,''),'/'),'/')"""


def directory_counts(db):
    """手建目录可为空，项目目录由当前在库文件推导。相同路径只显示一行。"""
    counts = {row["name"]: 0 for row in folders(db)["rows"]}
    for path, count in db.execute(
        "SELECT "
        + PERSONAL_PATH
        + """ AS full_path, count(*)
        FROM tasks t JOIN document_areas a ON a.id=t.id
        WHERE a.area='personal' AND t.id LIKE 'documents:%' GROUP BY full_path"""
    ):
        counts[path] = count
    return counts


def create_folder(db, name, parent=""):
    """用完整逻辑路径区分不同父目录下的同名文件夹，上传仍引用原有 ID。"""
    if not isinstance(name, str):
        raise TypeError("请填写文件夹名称")
    name = name.strip()
    if (
        not name
        or len(name) > 100
        or name in (".", "..")
        or not name.isprintable()
        or "/" in name
        or "\\" in name
    ):
        raise ValueError("请输入 1 至 100 字的文件夹名称，不含路径分隔符")
    if not isinstance(parent, str):
        raise TypeError("请选择父目录")
    paths = directory_counts(db)
    if parent and not any(p == parent or p.startswith(parent + "/") for p in paths):
        raise ValueError("父目录不存在，请刷新后重试")
    name = parent + "/" + name if parent else name
    if len(name) > 1024:
        raise ValueError("文件夹路径不能超过 1024 字")
    key = name.casefold()
    if any(p.casefold() == key or p.casefold().startswith(key + "/") for p in paths):
        raise ValueError("当前目录中已有同名文件夹")
    uid = uuid.uuid4().hex
    with db:
        db.execute("INSERT INTO personal_folders VALUES(?,?)", (uid, name))
    return {"id": uid, "message": "已创建文件夹"}


def personal(db, params):
    """个人库按资料版本分页，只查当前在库文件，不把正文或原件放入列表。"""
    q = params.get("q", "").strip()
    offset = max(0, int(params.get("skip", 0)))
    limit = max(1, min(100, int(params.get("limit", 20))))
    clause = """ FROM tasks t LEFT JOIN insights i USING(id,signature)
        WHERE t.id LIKE 'documents:%' AND (instr(lower(t.title),lower(?)) OR instr(lower(t.project),lower(?)))"""
    area = params.get("area", "personal")
    if area not in ("personal", "public"):
        raise ValueError("请选择个人库或公共区")
    if catalog.exists(db, "document_areas"):
        clause += (
            " AND coalesce((SELECT area FROM document_areas WHERE id=t.id),'public')=?"
        )
    elif area == "personal":
        return {"rows": [], "total": 0}
    else:
        clause += " AND ?='public'"
    values = (q, q, area)
    if "folder" in params:
        folder = params["folder"]
        if catalog.exists(db, "personal_locations"):
            clause += " AND coalesce((SELECT folder FROM personal_locations WHERE id=t.id),'')=?"
            values = (*values, folder)
        elif folder:
            return {"rows": [], "total": 0}
    directories = []
    if area == "personal" and "directory" in params:
        directory = params["directory"].strip("/")
        prefix = directory + "/" if directory else ""
        # 指定文件夹 ID 的旧调用保留相对路径语义，列表从个人库顶层统一浏览。
        tree = "folder" not in params and catalog.exists(db, "personal_folders")
        path_sql = PERSONAL_PATH if tree else "trim(coalesce(t.project,''),'/')"
        if not q:
            paths = (
                directory_counts(db).items()
                if tree
                else db.execute(
                    "SELECT " + path_sql + ",count(*)" + clause + " GROUP BY t.project",
                    values,
                )
            )
            counts = {}
            for path, count in paths:
                if path.startswith(prefix):
                    name = path[len(prefix) :].split("/", 1)[0]
                    if name:
                        counts[name] = counts.get(name, 0) + count
            directories = [
                {"name": name, "total": counts[name]}
                for name in sorted(counts, key=str.casefold)
            ]
            clause += " AND " + path_sql + "=?"
            values = (*values, directory)
        elif tree and directory:
            clause += f" AND ({path_sql}=? OR instr({path_sql},?)=1)"
            values = (*values, directory, prefix)
    page = directories[offset : offset + limit]
    offset = max(0, offset - len(directories))
    limit -= len(page)
    rows = []
    for r in db.execute(
        f"""SELECT t.id,t.signature,t.title,t.project,t.archived,i.ai IS NOT NULL extracted,
      {insights.cleanup_column(db)} IS NOT NULL reviewed"""
        + clause
        + " ORDER BY t.archived DESC,t.rowid DESC LIMIT ? OFFSET ?",
        (*values, limit, offset),
    ):
        rows.append(
            {
                **dict(r),
                "editable": Path(r["title"]).suffix.lower() in TEXT,
                "extracted": bool(r["extracted"]),
                "reviewed": bool(r["reviewed"]),
            }
        )
    return {
        "rows": rows,
        **({"directories": page} if "directory" in params else {}),
        "total": len(directories)
        + db.execute("SELECT count(*)" + clause, values).fetchone()[0],
    }


def edit_text(db, directory, previous):
    if (
        not isinstance(previous, dict)
        or not isinstance(previous.get("id"), str)
        or not isinstance(previous.get("signature"), str)
    ):
        raise TypeError("请指定个人库文件版本")
    row = db.execute(
        "SELECT title FROM tasks JOIN document_areas USING(id) WHERE id=? AND signature=? AND area='personal'",
        (previous["id"], previous["signature"]),
    ).fetchone()
    if not row or Path(row[0]).suffix.lower() not in TEXT:
        raise ValueError("文件已变化或格式不可编辑")
    return original(db, directory, previous["id"]).decode("utf-8-sig")


def write_document(db, directory, body):
    name = body.get("name")
    text = body.get("content")
    if (
        not isinstance(name, str)
        or Path(name).suffix.lower() not in TEXT
        or not isinstance(text, str)
        or not text.strip()
    ):
        raise ValueError("请输入有效的文本文件名和正文")
    if "previous" in body:
        edit_text(db, directory, body["previous"])
    result = upload(
        db,
        directory,
        {
            "name": name,
            "project": body.get("project", ""),
            "content": base64.b64encode(text.encode()).decode(),
        },
    )
    with db:
        db.execute(
            "REPLACE INTO document_areas VALUES(?,?)", (result["id"], "personal")
        )
        if "previous" in body:
            db.execute(
                "INSERT INTO personal_locations SELECT ?,folder FROM personal_locations WHERE id=?",
                (result["id"], body["previous"]["id"]),
            )
    return result


def ingest_folder(db, directory, errors, queue):
    """只收取专用目录中的普通文件，保留用户投递的原件和历史版本。"""
    root = directory / "待导入"
    if not root.is_dir() or root.resolve() != root:
        errors.append(["待导入", "投递目录缺失或路径异常"])
        return 0
    count = 0

    def failed(exc):
        errors.append(["待导入", "读取子目录失败"])

    for parent, folders, names in os.walk(root, onerror=failed):
        base = Path(parent)
        folders[:] = [
            v
            for v in folders
            if not v.startswith(".")
            and not (base / v).is_symlink()
            and (base / v).resolve() == base / v
        ]
        for name in names:
            if name.startswith((".", "~$")):
                continue
            source = base / name
            try:
                if (
                    not source.is_file()
                    or source.resolve() != source
                    or source.stat().st_nlink != 1
                ):
                    continue
                if source.suffix.lower() not in TEXT | IMAGES | {
                    ".html",
                    ".htm",
                    ".docx",
                    ".xlsx",
                    ".pptx",
                    ".pdf",
                }:
                    continue
                version = sources.stamp(source)
                with source.open("rb") as file:
                    data = file.read(MAX_BYTES + 1)
                if sources.stamp(source) != version or len(data) > MAX_BYTES:
                    raise ValueError("文件正在变化或过大")
                project = "" if base == root else base.relative_to(root).as_posix()
                uid = (
                    "documents:"
                    + hashlib.sha256(project.encode() + b"\0" + data).hexdigest()
                )
                if (
                    db.execute(
                        "SELECT 1 FROM tasks WHERE id=? UNION SELECT 1 FROM deleted WHERE id=? UNION SELECT 1 FROM bin_tasks WHERE id=? UNION SELECT 1 FROM excluded WHERE project=?",
                        (uid, uid, uid, project),
                    ).fetchone()
                    or queue.execute(
                        "SELECT 1 FROM dismissed WHERE id=?", (uid,)
                    ).fetchone()
                ):
                    continue
                item = upload(
                    queue,
                    directory / ".uploads",
                    {
                        "name": name,
                        "project": project,
                        "content": base64.b64encode(data).decode(),
                    },
                    syncing=True,
                )
                count += int(bool(item))
            except sources.ERRORS as exc:
                errors.append([str(source.relative_to(directory)), str(exc)[:120]])
    return count


def upload(db, directory, args, *, syncing=False):
    name = args.get("name")
    project = args.get("project", "")
    raw = args.get("content")
    if (
        not isinstance(name, str)
        or not name.isprintable()
        or len(name) > 255
        or Path(name).name != name
        or "\\" in name
        or not isinstance(raw, str)
        or not isinstance(project, str)
        or len(project) > 1024
    ):
        raise ValueError("文件名、项目或内容无效")
    if db.execute("SELECT 1 FROM excluded WHERE project=?", (project,)).fetchone():
        raise ValueError("该项目已排除")
    data = base64.b64decode(raw, validate=True)
    if not 0 < len(data) <= MAX_BYTES:
        raise ValueError("单个文件须非空且不超过 16 MiB")
    digest = hashlib.sha256(project.encode() + b"\0" + data).hexdigest()
    uid = "documents:" + digest
    folder = directory / "inbox" / "documents"
    if folder.resolve() != folder:
        raise ValueError("资料目录异常")
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    target = folder / (digest + ".jsonl")
    if db.execute(
        "SELECT 1 FROM bin_tasks WHERE id=? UNION SELECT 1 FROM deleted WHERE id=?",
        (uid, uid),
    ).fetchone():
        if syncing:
            return None
        raise ValueError("该资料已移入回收站或已永久删除")
    if (
        target.exists()
        or db.execute("SELECT 1 FROM tasks WHERE id=?", (uid,)).fetchone()
    ):
        if syncing:
            return None
        raise ValueError("本项目已收录相同文件，请勿重复上传")
    text = extract(data, Path(name).suffix.lower())
    if not text.strip() or "\x00" in text or len(text.encode()) > MAX_TEXT:
        raise ValueError("未识别出可用文字或正文超过 2 MiB，扫描件请先识别文字")
    # 原件只在来源文件中保留。按自然段落分块，避免一条超长消息无法分页取证。
    with tempfile.NamedTemporaryFile(
        dir=folder, mode="w", encoding="utf-8", delete=False
    ) as out:
        tmp = Path(out.name)
        try:
            out.write(
                json.dumps(
                    {
                        "type": "document",
                        "title": name,
                        "project": project,
                        "original": raw,
                    },
                    ensure_ascii=False,
                )
                + "\n"
            )
            while text:
                end = (
                    len(text)
                    if len(text) <= 8000
                    else (text.rfind("\n", 0, 8000) + 1 or 8000)
                )
                out.write(
                    json.dumps(
                        {"role": "user", "content": text[:end]}, ensure_ascii=False
                    )
                    + "\n"
                )
                text = text[end:]
            out.close()
            os.link(tmp, target)
        finally:
            tmp.unlink(missing_ok=True)
    item = sources.session("documents", digest, target, archived=target.stat().st_mtime)
    try:
        desk.update_session(db, item, None)
    except sources.ERRORS:
        target.unlink(missing_ok=True)
        raise
    retrieval.refresh(db)
    signature = db.execute("SELECT signature FROM tasks WHERE id=?", (uid,)).fetchone()[
        0
    ]
    return {"message": "文件已保存并建立索引", "id": uid, "signature": signature}


def original(db, directory, uid):
    """仅下载由上传入口封装、仍属于本库当前版本的原件。"""
    row = db.execute(
        "SELECT file,signature,project FROM tasks WHERE id=?", (uid,)
    ).fetchone()
    if not row or not uid.startswith("documents:"):
        raise ValueError("资料不存在")
    path = Path(row[0])
    folder = directory / "inbox" / "documents"
    if (
        path.parent != folder
        or path.resolve() != path
        or path.stem != uid.split(":", 1)[1]
        or sources.stamp(path) != json.loads(row[1])[0]
    ):
        raise ValueError("原件已变化或来源不可用")
    with path.open("rb") as file:
        header = json.loads(file.readline(2 * MAX_BYTES))
    data = base64.b64decode(header["original"], validate=True)
    if (
        header.get("type") != "document"
        or hashlib.sha256(row[2].encode() + b"\0" + data).hexdigest() != path.stem
    ):
        raise ValueError("原件校验失败")
    return data


def unpack_sources(db, archive, tmp, destination):
    """迁移预检只取清单中能与本库资料 ID 和版本匹配的独立副本。"""
    manifest = json.loads(archive.read("manifest.json"))["sources"]
    pending = tmp / "originals"
    pending.mkdir(mode=0o700)
    count = 0
    for uid, project, signature in db.execute(
        "SELECT id,project,signature FROM tasks WHERE id LIKE 'documents:%' UNION ALL SELECT id,project,signature FROM bin_tasks WHERE id LIKE 'documents:%'"
    ):
        if uid not in manifest:
            continue
        digest = uid.split(":", 1)[1]
        expected = "sources/" + hashlib.sha256(uid.encode()).hexdigest() + ".jsonl"
        if not re.fullmatch("[0-9a-f]{64}", digest) or manifest[uid] != expected:
            raise ValueError("资料清单不匹配")
        member = archive.getinfo(expected)
        if member.file_size > 3 * MAX_BYTES:
            raise ValueError("资料超出迁移上限")
        target = pending / (digest + ".jsonl")
        with archive.open(member) as source, target.open("xb") as output:
            shutil.copyfileobj(source, output)
        with target.open("rb") as file:
            header = json.loads(file.readline(2 * MAX_BYTES))
        data = base64.b64decode(header["original"], validate=True)
        if (
            header.get("type") != "document"
            or header.get("project") != project
            or hashlib.sha256(project.encode() + b"\0" + data).hexdigest() != digest
        ):
            raise ValueError("资料原件校验失败")
        stamp = json.loads(signature)[0]
        ns = int(stamp.split("-", 1)[1])
        os.utime(target, ns=(ns, ns))
        if sources.stamp(target) != stamp:
            raise ValueError("资料版本校验失败")
        count += 1
    if count:
        pending.rename(destination)
    return count


@contextmanager
def restore_sources(db, directory, snapshot):
    """确认后恢复资料，数据库回滚时只清除本次新建的副本。"""
    pending = snapshot.with_suffix(".originals")
    created = []
    try:
        yield
        if pending.is_dir() and pending.resolve() == pending:
            folder = directory / "inbox" / "documents"
            if folder.resolve() != folder:
                raise ValueError("资料目录异常")
            folder.mkdir(mode=0o700, parents=True, exist_ok=True)
            for table in ("tasks", "bin_tasks"):
                for uid, signature in db.execute(
                    f"SELECT id,signature FROM {table} WHERE id LIKE 'documents:%'"
                ).fetchall():
                    digest = uid.split(":", 1)[1]
                    if not re.fullmatch("[0-9a-f]{64}", digest):
                        raise ValueError("资料 ID 无效")
                    source = pending / (digest + ".jsonl")
                    if not source.exists():
                        continue
                    if (
                        source.resolve() != source
                        or sources.stamp(source) != json.loads(signature)[0]
                    ):
                        raise ValueError("快照原件已变化，请重新导入")
                    target = folder / source.name
                    if target.is_symlink():
                        raise ValueError("目标路径异常")
                    if target.exists():
                        if (
                            sources.stamp(target) != sources.stamp(source)
                            or target.read_bytes() != source.read_bytes()
                        ):
                            raise ValueError("同名原件不同，已停止恢复")
                    else:
                        with tempfile.NamedTemporaryFile(
                            dir=folder, delete=False
                        ) as temp:
                            tmp = Path(temp.name)
                        try:
                            shutil.copy2(source, tmp)
                            os.link(tmp, target)
                            created.append(target)
                        finally:
                            tmp.unlink(missing_ok=True)
                    db.execute(
                        f"UPDATE {table} SET file=? WHERE id=?", (str(target), uid)
                    )
    except Exception:
        for target in created:
            target.unlink(missing_ok=True)
        raise
