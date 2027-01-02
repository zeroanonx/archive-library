"""Diagnostics, versioned exports and offline transfer packages."""

import hashlib
import json
import shutil
import sqlite3
import tempfile
import zipfile
from collections import Counter
from contextlib import closing
from pathlib import Path

from archive_desk.core import desk
from archive_desk.integrations import origins, sources
from archive_desk.services import collection, insights, retrieval, scan_cache


def _sensitive(db, uid):
    return [
        [line, name]
        for line, body in db.execute("SELECT line,body FROM entries WHERE id=?", (uid,))
        for name, pattern in insights.SECRETS.items()
        if pattern.search(body or "")
    ]


def _index_errors(db, full):
    """Skip quick_check only for an unchanged on-disk database and WAL.
    Never persist SQLite diagnostics or reuse a failed integrity check.
    """
    name = db.execute("PRAGMA database_list").fetchone()[2]
    cache = scan_cache.ScanCache(db, "integrity", full)
    if name and not db.in_transaction:
        files = [Path(name), Path(name + "-wal")]
        stamps = []
        for file in files:
            try:
                st = file.stat()
                stamps.append((st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns))
            except FileNotFoundError:
                stamps.append(None)
        version = scan_cache.key(stamps)
        if cache.old.get(version) is True:
            return []
    else:
        version = None
    errors = [r[0] for r in db.execute("PRAGMA quick_check") if r[0] != "ok"]
    if version and not errors:
        cache.current[version] = True
        cache.finish()
    return errors


def health(db, directory, sensitive=False, full=False):
    issues = []

    def issue(kind, uid="", reason="", line=None):
        issues.append(
            {
                "kind": kind,
                "id": uid,
                "reason": reason,
                **({"line": line} if line else {}),
            }
        )

    if sensitive:
        cache = scan_cache.ScanCache(db, "sensitive", full)
        for uid, signature, title, alias in db.execute(
            f"SELECT t.id,t.signature,t.title,l.alias FROM tasks t {collection.labels(db)}"
        ):
            for line, name in cache.get(
                scan_cache.key(uid, signature), lambda uid=uid: _sensitive(db, uid)
            ):
                issue(name, uid, f"第 {line} 行", line)
            for value in (title, alias):
                for name, pattern in insights.SECRETS.items():
                    if pattern.search(value or ""):
                        issue(name, uid, "标题")
        stats = cache.finish()
    else:
        inventory = origins.Inventory(directory)
        for reason in _index_errors(db, full):
            issue("索引异常", reason=reason)
        for (uid,) in db.execute(
            "SELECT DISTINCT id FROM entries WHERE id NOT IN (SELECT id FROM tasks)"
        ):
            issue("孤立记录", uid)
        if not retrieval.ready(db):
            issue("索引待更新", reason="运行索引更新")
        for row in db.execute("SELECT t.id,t.file,t.signature FROM tasks t"):
            uid = row["id"]
            file = Path(row["file"])
            if not file.is_file():
                issue("来源丢失", uid)
            elif file.suffix not in (".db", ".vscdb"):
                try:
                    version = (
                        json.loads(row["signature"])[0]
                        if ":" in uid
                        else row["signature"]
                    )
                    if sources.stamp(file) != version:
                        issue("来源已变化", uid)
                except sources.ERRORS + (IndexError,):
                    issue("来源无法核实", uid)
            else:
                try:
                    inventory.check(row)
                except sources.ERRORS as exc:
                    issue("来源异常", uid, str(exc)[:120])
        duplicates = collection.inspect_archive(db, "duplicates", full)
        for uid in duplicates["empty"]:
            issue("空会话", uid)
        for i, g in enumerate(duplicates["groups"], 1):
            for r in g:
                issue("重复内容", r["id"], f"第 {i} 组")
        images = collection.inspect_archive(db, "images", full)
        stats = {k: images[k] + duplicates[k] for k in ("checked", "reused")}
        for r in images["issues"]:
            issue("失效图片", r["id"], r["reason"], r.get("line"))
    return {
        **stats,
        "counts": dict(Counter(i["kind"] for i in issues)),
        "rows": issues,
        "total": len(issues),
        "skipped": 0 if sensitive else images["skipped"],
    }


def encrypted_zip(path, mode, password):
    """只在用户选择加密时加载可选依赖。缺失时禁止降级为明文。"""
    if (
        not isinstance(password, str)
        or not 12 <= len(password) <= 256
        or not password.strip()
    ):
        raise ValueError("迁移密码请使用 12 至 256 个字符")
    try:
        import pyzipper
    except ImportError as exc:
        raise ValueError("加密迁移需要在后台 Python 环境安装 pyzipper") from exc
    archive = pyzipper.AESZipFile(path, mode)
    archive.setpassword(password.encode())
    if mode == "w":
        archive.setencryption(pyzipper.WZ_AES, nbits=256)
    return archive


def unpack_migration(path, tmp, password):
    if not path.name.startswith("archive-migration-aes-"):
        return path
    dest = Path(tmp) / "migration.zip"
    try:
        with encrypted_zip(path, "r", password) as archive:
            if archive.namelist() != ["migration.zip"]:
                raise ValueError("加密迁移包结构异常")
            member = archive.getinfo("migration.zip")
            if (
                member.wz_aes_strength != 3
                or member.file_size > shutil.disk_usage(tmp).free
            ):
                raise ValueError("加密格式无效或可用空间不足")
            with archive.open(member) as source, dest.open("xb") as output:
                shutil.copyfileobj(source, output)
    except (RuntimeError, AttributeError, zipfile.BadZipFile) as exc:
        raise ValueError("密码错误或加密迁移包已损坏") from exc
    return dest


def package(db, path, args):
    """Advance a per-profile checkpoint only after publishing the completed local ZIP."""
    folder = path.parent / "downloads"
    if folder.is_symlink():
        raise ValueError("导出目录异常")
    folder.mkdir(mode=0o700, exist_ok=True)
    if any(type(args[k]) is not bool for k in ("redact", "images") if k in args):
        raise ValueError("无效的导出选项")
    mode = args["mode"]
    if mode not in ("full", "incremental", "migration"):
        raise ValueError("导出类型错误")
    migration = mode == "migration"
    mask = args.get("redact", False)
    if migration and mask:
        raise ValueError("迁移包包含原始数据库，不支持脱敏")
    images = migration or (args.get("images", True) and not mask)
    profile = f"{int(mask)}-{int(images)}"
    versions = {}
    db.execute("BEGIN")
    previous = (
        dict(
            db.execute(
                "SELECT id,version FROM export_history WHERE profile=?", (profile,)
            )
        )
        if mode == "incremental"
        else {}
    )
    for r in db.execute("""SELECT t.id,t.signature,t.title,t.project,t.archived,t.branch,l.alias,l.starred,l.pinned,
 (SELECT group_concat(token) FROM removed_images WHERE id=t.id),i.ai FROM tasks t LEFT JOIN labels l USING(id) LEFT JOIN insights i USING(id)"""):
        versions[r[0]] = hashlib.sha256(json.dumps(tuple(r)).encode()).hexdigest()
    ids = {k for k, v in versions.items() if previous.get(k) != v}
    data, _ = collection.export(
        db,
        {
            "format": "zip",
            "images": "1" if images else "0",
            "redact": "1" if mask else "0",
        },
        ids,
    )
    skipped = []
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        dest = Path(temp) / "package.zip"
        dest.write_bytes(data)
        if migration:
            with zipfile.ZipFile(
                dest, "a", compression=zipfile.ZIP_DEFLATED
            ) as archive:
                snapshot = Path(temp) / desk.DB
                with closing(sqlite3.connect(snapshot)) as copy:
                    db.backup(copy)
                    copy.execute("VACUUM")
                    if copy.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                        raise ValueError("备份校验失败")
                archive.write(snapshot, desk.DB)
                archive.write(desk.CONFIG, "library.json")
                pref = desk.SUPPORT / "appearance.json"
                if pref.is_file() and not pref.is_symlink():
                    archive.write(pref, "appearance.json")
                manifest = {}
                inventory = origins.Inventory(path.parent)
                for r in db.execute(
                    "SELECT * FROM tasks UNION ALL SELECT * FROM bin_tasks"
                ):
                    file = Path(r["file"])
                    try:
                        if file.suffix not in (".jsonl", ".zst", ".json", ".md"):
                            raise ValueError("共享库或非独立文件")
                        inventory.check(r, copying=True)
                        if file.resolve() != file:
                            raise ValueError("路径异常")
                        version = sources.stamp(file)
                        name = (
                            "sources/"
                            + hashlib.sha256(r["id"].encode()).hexdigest()
                            + file.suffix
                        )
                    except sources.ERRORS:
                        skipped.append(r["id"])
                        continue
                    archive.write(file, name)
                    if sources.stamp(file) != version:
                        raise ValueError("打包期间来源变化，请重新导出")
                    manifest[r["id"]] = name
                archive.writestr(
                    "manifest.json",
                    json.dumps(
                        {"sources": manifest, "skipped": skipped}, ensure_ascii=False
                    ),
                )
        with zipfile.ZipFile(dest) as z:
            if z.testzip():
                raise ValueError("压缩包校验失败")
        output = folder / ("archive-" + mode + "-" + Path(temp).name + ".zip")
        if "password" in args:
            if not migration:
                raise ValueError("仅迁移包支持密码")
            encrypted = Path(temp) / "encrypted.zip"
            with encrypted_zip(encrypted, "w", args["password"]) as archive:
                archive.write(dest, "migration.zip")
            with encrypted_zip(encrypted, "r", args["password"]) as archive:
                if archive.testzip():
                    raise ValueError("加密迁移包校验失败")
            output = folder / ("archive-migration-aes-" + Path(temp).name + ".zip")
            dest = encrypted
        dest.replace(output)
    db.rollback()
    if not migration:
        with db:
            db.execute("DELETE FROM export_history WHERE profile=?", (profile,))
            db.executemany(
                "INSERT INTO export_history VALUES(?,?,?)",
                [(profile, k, v) for k, v in versions.items()],
            )
    return {
        "path": str(output),
        "count": len(ids),
        "skipped": skipped,
        "message": f"已导出 {len(ids)} 条，未附独立来源 {len(skipped)} 条。文件位于 {output}",
    }


def dashboard(db, path):
    def table(name):
        return db.execute(
            "SELECT 1 FROM sqlite_master WHERE name=?", (name,)
        ).fetchone()

    cfg = (
        insights.policy(db)
        if table("archive_options")
        else {"keep": 0, "folder": "daily"}
    )
    return {
        "sessions": db.execute("select count(*) from tasks").fetchone()[0],
        "messages": db.execute("select count(*) from entries").fetchone()[0],
        "characters": insights.characters(db),
        "size": path.stat().st_size,
        "policy": cfg,
        "reviewSchedule": bool(
            table("archive_options")
            and db.execute(
                "SELECT 1 FROM archive_options WHERE key='review_schedule' AND value='1'"
            ).fetchone()
        ),
        "documentFolder": bool(
            table("archive_options")
            and db.execute(
                "SELECT 1 FROM archive_options WHERE key='document_folder' AND value='1'"
            ).fetchone()
        ),
        "migrations": sorted(
            p.name
            for p in (path.parent / "downloads").glob("archive-migration-*.zip")
            if p.is_file() and p.resolve() == p
        ),
        "ai": insights.ai_queue(db)
        if table("archive_options") and table("insights")
        else {"enabled": False, "pending": 0},
        "issues": [dict(r) for r in db.execute("SELECT * FROM sync_issues")]
        if table("sync_issues")
        else [],
        "logs": [
            dict(r)
            for r in db.execute(
                "SELECT * FROM action_log ORDER BY rowid DESC LIMIT 100"
            )
        ]
        if table("action_log")
        else [],
        "indexed": db.execute(
            "SELECT count(*) FROM insights i JOIN tasks t USING(id) WHERE i.signature=t.signature"
        ).fetchone()[0]
        if table("insights")
        else 0,
    }


def record(db, action, uid, title, result):
    with db:
        db.execute(
            "INSERT INTO action_log VALUES(datetime('now','localtime'),?,?,?,?)",
            (
                action,
                uid,
                insights.redact(title or "")[:120],
                insights.redact(result)[:150],
            ),
        )
        db.execute(
            "DELETE FROM action_log WHERE rowid<=(SELECT max(rowid)-1000 FROM action_log)"
        )
