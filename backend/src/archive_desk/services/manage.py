"""Local archive administration. All writes share the CLI sync lock."""

import json
import os
import plistlib
import re
import shutil
import sqlite3
import subprocess
import tempfile
import time
import zipfile
from contextlib import closing
from datetime import date
from pathlib import Path
from types import SimpleNamespace

from archive_desk.core import desk
from archive_desk.db.schema import schema
from archive_desk.infrastructure import desktop, upgrade
from archive_desk.integrations import origins, sources
from archive_desk.paths import SKILL as ACTIVE_SKILL
from archive_desk.services import (
    ai_queue,
    catalog,
    cleanup_batches,
    documents,
    host_tasks,
    insights,
    maintenance,
    pictures,
    reading,
    retrieval,
    review_queue,
    uploads,
)


def backups(directory):
    root = directory / "backups"
    if root.is_symlink():
        raise ValueError("备份目录不能为符号链接")
    daily = [
        p.relative_to(root).as_posix()
        for p in root.glob("*/auto-*.sqlite3")
        if p.is_file()
        and p.resolve() == p
        and re.fullmatch(
            r"[a-zA-Z0-9_-]{1,40}/auto-\d{8}\.sqlite3", p.relative_to(root).as_posix()
        )
    ]
    return sorted(
        (
            p.name
            for p in root.glob("archive-*.sqlite3")
            if p.is_file()
            and not p.is_symlink()
            and re.fullmatch(r"archive-\d{8}-\d{6}-\d+\.sqlite3", p.name)
        ),
        reverse=True,
    ) + sorted(daily, reverse=True)


def schedule():
    if not desk.AGENT.exists():
        return {"enabled": False, "loaded": False, "time": "00:00"}
    spec = plistlib.loads(desk.AGENT.read_bytes())["StartCalendarInterval"]
    loaded = (
        desktop.windows_task(desk.AGENT, "Query")
        if desktop.WINDOWS
        else (
            subprocess.run(
                ["launchctl", "print", f"gui/{os.getuid()}/{desk.LABEL}"],
                capture_output=True,
                check=False,
            ).returncode
            == 0
        )
    )
    return {
        "enabled": True,
        "loaded": loaded,
        "time": f"{spec['Hour']:02d}:{spec['Minute']:02d}",
    }


def ready(db):
    return bool(
        db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='bin_tasks'"
        ).fetchone()
    )


def overview(db, path):
    active = ready(db)
    return {
        "git_install": upgrade.repository() is not None,
        "automatic": [r[0] for r in db.execute("SELECT source FROM auto_clients")]
        if db.execute(
            "SELECT 1 FROM sqlite_master WHERE name='auto_clients'"
        ).fetchone()
        else [],
        "sessions": db.execute("SELECT count(*) FROM tasks").fetchone()[0],
        "messages": db.execute("SELECT count(*) FROM entries").fetchone()[0],
        "directory": str(path.parent),
        "characters": insights.characters(db),
        "size": path.stat().st_size,
        "trash": db.execute("SELECT count(*) FROM bin_tasks").fetchone()[0]
        if active
        else 0,
        "excluded": [
            x[0] for x in db.execute("SELECT project FROM excluded ORDER BY project")
        ]
        if active
        else [],
        "logs": [
            dict(r)
            for r in db.execute("SELECT * FROM sync_log ORDER BY rowid DESC LIMIT 30")
        ]
        if active
        else [],
        "backups": backups(path.parent),
        "schedule": schedule(),
    }


def backup(db, directory):
    backups(directory)
    root = directory / "backups"
    root.mkdir(exist_ok=True, mode=0o700)
    path = root / (
        time.strftime("archive-%Y%m%d-%H%M%S-") + str(time.time_ns()) + ".sqlite3"
    )
    with closing(sqlite3.connect(path)) as copy:
        db.backup(copy)
    return path.name


def import_snapshot(directory, name, password=None):
    """仅提取本库 downloads 中迁移包的固定快照成员。恢复仍需单独确认。"""
    folder = directory / "downloads"
    if not isinstance(name, str) or not re.fullmatch(
        r"archive-migration-[\w-]+\.zip", name
    ):
        raise ValueError("请选择迁移 ZIP")
    path = folder / name
    if path.resolve() != path or not path.is_file():
        raise ValueError("迁移包不存在或路径异常")
    backups(directory)
    root = directory / "backups"
    root.mkdir(mode=0o700, exist_ok=True)
    dest = root / (
        time.strftime("archive-%Y%m%d-%H%M%S-") + str(time.time_ns()) + ".sqlite3"
    )
    try:
        with (
            tempfile.TemporaryDirectory(dir=root) as tmp,
            zipfile.ZipFile(
                maintenance.unpack_migration(path, tmp, password)
            ) as archive,
        ):
            if (
                archive.namelist().count(desk.DB) != 1
                or "manifest.json" not in archive.namelist()
            ):
                raise ValueError("请选择完整的迁移包")
            member = archive.getinfo(desk.DB)
            if member.file_size > shutil.disk_usage(root).free // 2:
                raise ValueError("空间不足以导入并恢复快照")
            snapshot = Path(tmp) / desk.DB
            with archive.open(member) as source, snapshot.open("xb") as output:
                shutil.copyfileobj(source, output)
            with closing(sources.readonly(snapshot)) as copy:
                copy.execute("PRAGMA trusted_schema=OFF")
                if (
                    copy.execute("PRAGMA application_id").fetchone()[0] != 1095910212
                    or copy.execute("PRAGMA quick_check").fetchone()[0] != "ok"
                ):
                    raise ValueError("快照格式或完整性检查失败")
                count = copy.execute("SELECT count(*) FROM tasks").fetchone()[0]
                trash = copy.execute("SELECT count(*) FROM bin_tasks").fetchone()[0]
                originals = documents.unpack_sources(
                    copy, archive, Path(tmp), dest.with_suffix(".originals")
                )
            snapshot.replace(dest)
    except (zipfile.BadZipFile, RuntimeError, sqlite3.Error) as exc:
        raise ValueError("无法读取迁移包或快照不完整") from exc
    return {
        "message": f"已验证 {count} 条会话、回收站 {trash} 条。含 {originals} 份资料原件，尚未覆盖当前库。",
        "snapshot": dest.name,
    }


def restore(db, directory, name):
    if name not in backups(directory):
        raise ValueError("请选择已有备份")
    path = directory / "backups" / name
    db.execute("ATTACH DATABASE ? AS snapshot", (path.as_uri() + "?mode=ro",))
    if (
        db.execute("PRAGMA snapshot.application_id").fetchone()[0] != 1095910212
        or db.execute("PRAGMA snapshot.quick_check").fetchone()[0] != "ok"
    ):
        raise ValueError("备份格式或完整性检查失败")
    backup(db, directory)
    # Keep current tombstones. An older snapshot must never resurrect a deleted source.
    with db, documents.restore_sources(db, directory, path):
        db.execute("INSERT OR IGNORE INTO deleted SELECT id FROM snapshot.deleted")
        for table in ("tasks", "entries", "bin_tasks", "bin_entries", "selected"):
            db.execute(f"DELETE FROM {table}")
            db.execute(
                f"INSERT INTO {table} SELECT * FROM snapshot.{table} WHERE id NOT IN (SELECT id FROM deleted)"
            )
        # Old backups have no labels. Preserve the current automatic opt-ins and source checkpoints.
        if db.execute(
            "SELECT 1 FROM snapshot.sqlite_master WHERE name='labels'"
        ).fetchone():
            db.execute("DELETE FROM labels")
            db.execute(
                "INSERT INTO labels SELECT * FROM snapshot.labels WHERE id NOT IN (SELECT id FROM deleted)"
            )
        if db.execute(
            "SELECT 1 FROM snapshot.sqlite_master WHERE name='project_aliases'"
        ).fetchone():
            db.execute(
                "CREATE TABLE IF NOT EXISTS main.project_aliases(alias TEXT PRIMARY KEY, project TEXT)"
            )
            db.execute("DELETE FROM main.project_aliases")
            db.execute(
                "INSERT INTO main.project_aliases SELECT alias,project FROM snapshot.project_aliases"
            )
        if not db.execute(
            "SELECT 1 FROM snapshot.sqlite_master WHERE name='reading_plans'"
        ).fetchone():
            db.execute("DELETE FROM main.reading_plans")
        # 不允许恢复前的执行指令作用到恢复后的资料。
        for table in (
            "cleanup_batches",
            "cleanup_items",
            "cleanup_checks",
            "cleanup_proposals",
        ):
            db.execute(f"DELETE FROM main.{table}")
            if db.execute(
                "SELECT 1 FROM snapshot.sqlite_master WHERE name=?", (table,)
            ).fetchone():
                db.execute(f"INSERT INTO main.{table} SELECT * FROM snapshot.{table}")
        db.execute(
            "UPDATE cleanup_batches SET state='cancelled' WHERE state IN ('waiting','running','paused')"
        )
        db.execute("DELETE FROM main.personal_locations")
        db.execute("DELETE FROM main.personal_folders")
        if db.execute(
            "SELECT 1 FROM snapshot.sqlite_master WHERE name='personal_folders'"
        ).fetchone():
            db.execute(
                "INSERT INTO main.personal_folders SELECT id,name FROM snapshot.personal_folders"
            )
        db.execute("DELETE FROM main.document_areas")
        for table in (
            "personal_locations",
            "document_areas",
            "reading_plans",
            "removed_images",
            "insights",
            "cleanup_choices",
        ):
            if db.execute(
                "SELECT 1 FROM snapshot.sqlite_master WHERE name=?", (table,)
            ).fetchone():
                if table == "insights" and not any(
                    col[1] == "cleanup"
                    for col in db.execute("PRAGMA snapshot.table_info(insights)")
                ):
                    db.execute("DELETE FROM main.insights")
                    db.execute("""INSERT INTO main.insights(id,signature,question,flags,note,ai)
                                SELECT id,signature,question,flags,note,ai FROM snapshot.insights
                                WHERE id NOT IN (SELECT id FROM deleted)""")
                    insights.split_reviews(db)
                    continue
                db.execute(f"DELETE FROM main.{table}")
                db.execute(
                    f"INSERT INTO main.{table} SELECT * FROM snapshot.{table} WHERE id NOT IN (SELECT id FROM deleted)"
                )
        catalog.schema(db)
        db.execute("DELETE FROM main.card_history")
        for table in ("cards", "card_history", "taxonomy"):
            if db.execute(
                "SELECT 1 FROM snapshot.sqlite_master WHERE name=?", (table,)
            ).fetchone():
                db.execute(f"DELETE FROM main.{table}")
                db.execute(f"INSERT INTO main.{table} SELECT * FROM snapshot.{table}")
        if db.execute(
            "SELECT 1 FROM snapshot.sqlite_master WHERE name='archive_options'"
        ).fetchone():
            db.execute(
                "DELETE FROM main.archive_options WHERE key GLOB 'project:*' OR key GLOB 'project-cn:*' OR key GLOB 'search:*'"
            )
            db.execute(
                "INSERT INTO main.archive_options SELECT * FROM snapshot.archive_options WHERE key GLOB 'project:*' OR key GLOB 'project-cn:*' OR key GLOB 'search:*'"
            )
        db.execute("DELETE FROM excluded")
        db.execute("INSERT INTO excluded SELECT * FROM snapshot.excluded")


def batch(db, path, body, progress=None):
    action = body["action"]
    rows = body["rows"]
    if (
        not isinstance(rows, list)
        or not rows
        or any(
            not isinstance(r, dict)
            or not isinstance(r.get("id"), str)
            or not isinstance(r.get("signature"), str)
            for r in rows
        )
    ):
        raise ValueError("请选择至少一条会话")
    if len({r["id"] for r in rows}) != len(rows):
        raise ValueError("会话重复")
    if action == "delete" and body.get("confirm") != f"删除 {len(rows)}":
        raise ValueError("请确认删除本地来源")
    if not isinstance(body.get("children", {}), dict):
        raise TypeError("子会话预览无效")
    prefix = "bin_" if body.get("trash") is True else ""
    errors = []
    inventory = origins.Inventory(path.parent)
    for number, item in enumerate(rows, 1):
        row = None
        result = "成功"
        uid = item["id"]
        try:
            row = db.execute(
                f"SELECT * FROM {prefix}tasks WHERE id=? AND signature=?",
                (uid, item["signature"]),
            ).fetchone()
            if not row:
                raise ValueError("记录已变化，请刷新后重试")
            if action in ("delete", "unarchive"):
                origins.change(
                    path,
                    row,
                    action == "delete",
                    path.parent,
                    prefix,
                    children=body.get("children", {}).get(uid),
                    inventory=inventory,
                )
            else:
                dest = "bin_" if action == "trash" else ""
                if prefix == dest:
                    raise ValueError("记录状态不符")
                with db:
                    cleanup_batches.move(db, uid, prefix, dest)
        except sources.ERRORS as exc:
            result = str(exc)[:200]
            errors.append({"id": uid, "reason": result})
        maintenance.record(db, action, uid, row["title"] if row else "", result)
        if progress:
            progress(number, len(rows))
    retrieval.refresh(db)
    return {
        "message": f"成功 {len(rows) - len(errors)} 条，失败 {len(errors)} 条",
        "failed": errors,
    }


MODES = ("system", "light", "dark")
ACCENTS = ("ink", "blue", "green", "violet", "rust", "rose")


def appearance():
    # Old preferences are browser-only. Leave their cookie untouched until a shared value is set.
    path = desk.SUPPORT / "appearance.json"
    if path.is_file() and not path.is_symlink():
        value = json.loads(path.read_text(encoding="utf-8"))
        if (
            isinstance(value, dict)
            and value.get("mode") in MODES
            and value.get("accent") in ACCENTS
        ):
            return {"mode": value["mode"], "accent": value["accent"], "shared": True}
    return {"mode": "system", "accent": "ink", "shared": False}


def execute(path, body, progress=None):
    if not isinstance(body, dict) or not isinstance(body.get("action"), str):
        raise TypeError("无效操作")
    action = body["action"]
    if action == "update":
        skill = ACTIVE_SKILL
        before = upgrade.installed_version(skill)
        message = upgrade.update()
        return {
            "message": message,
            "updated": before != upgrade.installed_version(skill),
        }
    with (desk.SUPPORT / "sync.lock").open("a") as lock:
        desktop.lock_file(lock)
        if path.is_symlink() or path.parent != Path(
            json.loads(desk.CONFIG.read_text(encoding="utf-8"))["directory"]
        ):
            raise ValueError("知识库已切换，请重启服务")
        with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True)) as db:
            db.row_factory = sqlite3.Row
            if db.execute("PRAGMA application_id").fetchone()[0] != 1095910212:
                raise ValueError("无效索引")
            if action == "appearance":
                if body["mode"] not in MODES or body["accent"] not in ACCENTS:
                    raise ValueError("无效外观设置")
                pref = desk.SUPPORT / "appearance.json"
                with tempfile.NamedTemporaryFile(
                    "w", dir=desk.SUPPORT, delete=False, encoding="utf-8"
                ) as tmp:
                    json.dump({"mode": body["mode"], "accent": body["accent"]}, tmp)
                os.replace(tmp.name, pref)
                return {"message": "已保存外观", **appearance()}
            if action == "open-directory":
                # Only open the verified library directory, never a path from the browser.
                if desktop.WINDOWS:
                    os.startfile(str(path.parent))
                    return {"message": "已在文件资源管理器中打开知识库文件夹"}
                result = subprocess.run(
                    ["/usr/bin/open", str(path.parent)],
                    capture_output=True,
                    timeout=10,
                    check=False,
                )
                if result.returncode:
                    raise ValueError("无法打开知识库文件夹，请在访达中前往所示路径")
                return {"message": "已在访达中打开知识库文件夹"}
            schema(db)
            # 在同一同步锁内识别此次新建的票据，避免把其他页面的任务混入批量指令。
            previous = None
            if "delivery" in body:
                if body["delivery"] not in ("copy", "queue") or action not in (
                    "deliver_task",
                    "host_begin",
                    "upload_begin",
                    "upload_batch",
                    "cleanup_begin",
                    "organize",
                ):
                    raise ValueError("无效的任务提交方式")
                previous = set(ai_queue.pending(db, path, include_external=True))
                if action == "deliver_task":
                    return ai_queue.deliver(db, path, body, previous, {})
            if action in (
                "cleanup_begin",
                "cleanup_apply",
                "cleanup_propose",
                "cleanup_control",
                "cleanup_undo",
            ):
                return ai_queue.deliver(
                    db, path, body, previous, cleanup_batches.execute(db, body)
                )
            if action == "search_filter":
                name = body.get("name")
                filters = body.get("filters")
                if not isinstance(name, str) or not name.strip() or len(name) > 100:
                    raise ValueError("请输入 1 至 100 字的名称")
                key = "search:" + name.strip()
                with db:
                    if body.get("mode") == "remove":
                        db.execute("DELETE FROM archive_options WHERE key=?", (key,))
                        return {"message": "已移除常用条件"}
                    if (
                        not isinstance(filters, dict)
                        or not all(isinstance(v, str) for v in filters.values())
                        or len(json.dumps(filters)) > 32000
                    ):
                        raise ValueError("条件格式无效或内容过长")
                    db.execute(
                        "REPLACE INTO archive_options VALUES(?,?)",
                        (key, json.dumps({"name": name.strip(), "filters": filters})),
                    )
                return {"message": "已保存到当前库"}
            if action == "import_snapshot":
                return import_snapshot(
                    path.parent, body.get("name"), body.get("password")
                )
            if action == "review_schedule":
                if type(body.get("enabled")) is not bool:
                    raise ValueError("请明确是否开启自动复核")
                with db:
                    db.execute(
                        "REPLACE INTO archive_options VALUES('review_schedule',?)",
                        ("1" if body["enabled"] else "0",),
                    )
                if body["enabled"]:
                    host_tasks.schedule_reviews(db, path)
                else:
                    for kind in ("audit", "remember", "synthesis"):
                        task = host_tasks.read(path, kind)
                        if task.get("scheduled") and task["state"] == "waiting":
                            task.pop("scheduled")
                            host_tasks.store(
                                path,
                                kind,
                                {**task, "state": "cancelled", "dispatch": False},
                            )
                return {
                    "message": "已开启自动复核排队"
                    if body["enabled"]
                    else "已停止自动排队，执行中的任务请到任务中心处理"
                }
            if action == "document_folder":
                if type(body.get("enabled")) is not bool:
                    raise ValueError("请明确是否启用目录同步")
                if body["enabled"]:
                    folder = path.parent / "待导入"
                    if folder.resolve() != folder:
                        raise ValueError("投递目录异常")
                    folder.mkdir(mode=0o700, exist_ok=True)
                with db:
                    db.execute(
                        "REPLACE INTO archive_options VALUES('document_folder',?)",
                        ("1" if body["enabled"] else "0",),
                    )
                return {
                    "message": "已开启待导入目录同步"
                    if body["enabled"]
                    else "已停止目录同步，已入库内容保留"
                }
            if action == "create_folder":
                return documents.create_folder(
                    db, body.get("name"), body.get("parent", "")
                )
            if action == "edit_text":
                return {
                    "message": "已读取文件",
                    "text": documents.edit_text(db, path.parent, body.get("previous")),
                }
            if action == "release_handoff":
                with db:
                    if not db.execute(
                        "DELETE FROM queue_handoffs WHERE uid=? AND claimed=0",
                        (body["id"],),
                    ).rowcount:
                        raise ValueError("该任务已被领取或状态已变化，请刷新")
                return {"message": "已撤回交接，任务重新排队"}
            if action == "queue_handoff":
                return ai_queue.handoff(db, path, body)
            if action == "next_task":
                if "queue" in body:
                    return ai_queue.take_next(db, path, body["queue"])
                try:
                    guard = ai_queue.queue_lock()
                except BlockingIOError:
                    return {"message": "本机 AI 正在处理队列，请勿重复领取"}
                with guard:
                    hidden = ai_queue.copied(db) | ai_queue.reservations(db).keys()
                    pending = uploads.next_upload(path.parent, hidden)
                    if pending:
                        return pending
                    for kind in host_tasks.TASKS:
                        task = host_tasks.read(path, kind)
                        if (
                            task.get("dispatch")
                            and task["state"] == "waiting"
                            and ai_queue.fingerprint(task["ticket"]) not in hidden
                        ):
                            return {"kind": kind, "prompt": task["prompt"]}
                    return {"message": "没有明确交接的待处理任务"}
            if action == "dispatch":
                kind = body["kind"]
                task = host_tasks.read(path, kind)
                if task["state"] != "waiting" or (
                    task["ticket"] != body.get("ticket")
                    and ai_queue.fingerprint(task["ticket"]) != body.get("id")
                ):
                    raise ValueError("任务已变化，请刷新")
                task["dispatch"] = True
                host_tasks.store(path, kind, task)
                return {"message": "已交接，告诉宿主 AI 领取网页任务即可"}
            if action in (
                "stage_document",
                "upload_batch",
                "upload_begin",
                "upload_result",
                "upload_read",
                "upload_publish",
                "upload_preview",
                "upload_discard",
                "upload_cancel",
                "write_document",
            ):
                return ai_queue.deliver(
                    db, path, body, previous, uploads.run(db, path.parent, body)
                )
            if action == "personal_write":
                return documents.write_document(db, path.parent, body)
            if action == "import_document":
                return documents.upload(db, path.parent, body)
            if action == "paragraphs":
                return reading.change(db, body)
            if action == "cancel_tasks":
                return ai_queue.cancel(db, path, body.get("ids"))
            if action == "job_control":
                result = host_tasks.control(path, body)
                if body["mode"] == "resume":
                    # 恢复沿用旧票据，允许原队列再次领取暂停的断点。
                    task = host_tasks.read(path, body["kind"])
                    with db:
                        db.execute(
                            "UPDATE queue_handoffs SET claimed=0 WHERE uid=?",
                            (ai_queue.fingerprint(task["ticket"]),),
                        )
                return result
            if action == "merge_cards":
                catalog.schema(db)
                return catalog.merge(db, body)
            if action in ("save_card", "classify"):
                catalog.schema(db)
                return (
                    catalog.save(db, body)
                    if action == "save_card"
                    else catalog.classify(db, body)
                )
            if action == "preflight":
                return preflight(db, path.parent, body)
            if action == "package":
                return maintenance.package(db, path, body)
            if action == "reindex":
                retrieval.refresh(db)
                return {"message": "摘要与需求索引已更新"}
            if action == "organize":
                return ai_queue.deliver(
                    db, path, body, previous, host_tasks.organize(db, path, body)
                )
            if action == "host_begin":
                rows = []
                if body["kind"] == "selection" or body["kind"] in host_tasks.SCOPED:
                    for row in body["rows"]:
                        if not db.execute(
                            "SELECT 1 FROM tasks t JOIN insights i USING(id,signature) WHERE t.id=? AND t.signature=?",
                            (row["id"], row["signature"]),
                        ).fetchone():
                            raise ValueError("请更新索引并重新选择会话")
                        rows.append({"id": row["id"], "signature": row["signature"]})
                full = body.get("full", False)
                if (
                    type(full) is not bool
                    or full
                    and body["kind"] not in ("knowledge", "cleanup", "selection")
                ):
                    raise ValueError("无效的复核范围")
                scope = body.get("scope")
                recheck = (
                    body["kind"] == "cleanup" and full and scope == {"decision": "复核"}
                )
                if body.get("documents") is not None:
                    documents_rows = body["documents"]
                    if (
                        not full
                        or scope is not None
                        or body["kind"] not in ("knowledge", "cleanup")
                        or not isinstance(documents_rows, list)
                        or not documents_rows
                    ):
                        raise ValueError("资料任务范围无效")
                    for doc in documents_rows:
                        if (
                            not isinstance(doc, dict)
                            or not isinstance(doc.get("id"), str)
                            or not doc["id"].startswith("documents:")
                            or not db.execute(
                                "SELECT 1 FROM tasks JOIN insights USING(id,signature) WHERE id=? AND signature=?",
                                (doc["id"], doc.get("signature")),
                            ).fetchone()
                        ):
                            raise ValueError("文件已变化，请重新核对")
                        rows.append({"id": doc["id"], "signature": doc["signature"]})
                    scope = {"documents": True}
                elif recheck:
                    rows = review_queue.recheck_rows(db)
                    if not rows:
                        raise ValueError("没有待复核的会话")
                elif scope is not None:
                    if (
                        body["kind"] != "knowledge"
                        or not full
                        or not isinstance(scope, dict)
                        or not scope
                    ):
                        raise ValueError("请先指定知识提炼范围")
                    if set(scope) == {"id", "signature"}:
                        if not all(isinstance(v, str) and v for v in scope.values()):
                            raise ValueError("请选择有效的会话版本")
                        rows = [scope]
                    else:
                        if set(scope) - {"project", "start", "end"} or not all(
                            isinstance(v, str) and v.strip() for v in scope.values()
                        ):
                            raise ValueError("无效的提炼范围")
                        start = date.fromisoformat(
                            scope.get("start", "0001-01-01")
                        ).isoformat()
                        end = date.fromisoformat(
                            scope.get("end", "9999-12-31")
                        ).isoformat()
                        if start > end:
                            raise ValueError("开始日期晚于结束日期")
                        rows = [
                            {"id": uid, "signature": sig}
                            for uid, sig in db.execute(
                                """SELECT id,signature FROM tasks WHERE (:project IS NULL OR project=:project)
                            AND (:dated=0 OR substr(archived,1,10) BETWEEN :start AND :end)
                            ORDER BY archived DESC,id""",
                                {
                                    "project": scope.get("project"),
                                    "dated": int("start" in scope or "end" in scope),
                                    "start": start,
                                    "end": end,
                                },
                            )
                        ]
                    if not rows:
                        raise ValueError("范围内没有会话")
                    indexed = set(
                        map(
                            tuple,
                            db.execute(
                                "SELECT id,signature FROM tasks JOIN insights USING(id,signature)"
                            ),
                        )
                    )
                    if any((r["id"], r["signature"]) not in indexed for r in rows):
                        raise ValueError("会话已变化或缺少索引，请刷新")
                elif full and body["kind"] != "selection":
                    rows = [
                        {"id": r[0], "signature": r[1]}
                        for r in db.execute(
                            "SELECT id,signature FROM tasks ORDER BY archived DESC,id"
                        )
                    ]
                incremental = body["kind"] == "cleanup" and not full
                if body["kind"] == "cleanup" and scope is None:
                    if db.execute(
                        "SELECT 1 FROM tasks LEFT JOIN insights USING(id,signature) WHERE insights.id IS NULL LIMIT 1"
                    ).fetchone():
                        retrieval.refresh(db)
                    if incremental:
                        rows = [
                            {"id": r["id"], "signature": r["signature"]}
                            for r in review_queue.pending(db)
                        ]
                        if not rows:
                            raise ValueError("当前没有待分析的会话")
                result = host_tasks.begin(
                    path,
                    body["kind"],
                    rows,
                    full,
                    limited=scope is not None,
                    recheck=recheck,
                    incremental=incremental,
                    question=body.get("question", ""),
                    question_scope=body.get("questionScope"),
                    draft=body.get("draft", False),
                )
                return ai_queue.deliver(db, path, body, previous, result)
            if action == "answer_decision":
                return host_tasks.decide_answer(db, path, body)
            if action == "feedback":
                return host_tasks.feedback(db, path, body)
            if action == "annotate":
                if "ticket" in body or "kind" in body:
                    task = host_tasks.check_annotation(path, body)
                    result = insights.save(
                        db,
                        {**body, "full": task["full"] and not task.get("incremental")},
                    )
                    if task["full"] or task.get("retry") or task.get("incremental"):
                        task["position"] += 1
                    if not result.get("skipped"):
                        task["processed"] = task.get("processed", 0) + 1
                    host_tasks.store(path, body["kind"], task)
                    return result
                return insights.save(db, body)
            if action == "ai_policy":
                if type(body.get("enabled")) != bool:
                    raise ValueError("无效的摘要设置")
                with db:
                    db.execute(
                        "REPLACE INTO archive_options VALUES('ai',?)",
                        ("1" if body["enabled"] else "0",),
                    )
                return {"message": "已保存 AI 整理设置"}
            if action == "project_names":
                changes = body["changes"]
                if not isinstance(changes, list) or not changes or len(changes) > 500:
                    raise ValueError("请一次选择 1 至 500 个项目")
                seen = set()
                with db:
                    for item in changes:
                        project = item["project"]
                        name = item["chineseName"].strip()
                        if not project or project in seen or not 1 <= len(name) <= 60:
                            raise ValueError("请检查项目是否重复及中文名长度")
                        seen.add(project)
                        key = "project-cn:" + project
                        current = db.execute(
                            "SELECT value FROM archive_options WHERE key=?", (key,)
                        ).fetchone()
                        if (current[0] if current else "") != item[
                            "previous"
                        ] or not db.execute(
                            "SELECT 1 FROM tasks WHERE project=? LIMIT 1", (project,)
                        ).fetchone():
                            raise ValueError("项目或中文名称已变化，请重新核对")
                        db.execute(
                            "REPLACE INTO archive_options VALUES(?,?)", (key, name)
                        )
                return {"message": f"已保存 {len(changes)} 个项目的中文名称"}
            if action == "project-name":
                project = body["project"]
                if not isinstance(project, str) or not project:
                    raise ValueError("项目路径不能为空")
                fields = {"project:": body["name"]}
                if "chineseName" in body:
                    fields["project-cn:"] = body["chineseName"]
                with db:
                    for prefix, value in fields.items():
                        if not isinstance(value, str) or len(value.strip()) > 60:
                            raise ValueError("名称须为最多 60 字的文本")
                        key = prefix + project
                        if value.strip():
                            db.execute(
                                "REPLACE INTO archive_options VALUES(?,?)",
                                (key, value.strip()),
                            )
                        else:
                            db.execute(
                                "DELETE FROM archive_options WHERE key=?", (key,)
                            )
                return {"message": "已保存显示名称"}
            if action == "backup_policy":
                keep, folder = body["keep"], body["folder"]
                if (
                    type(keep) != int
                    or not 0 <= keep <= 90
                    or not re.fullmatch("[a-zA-Z0-9_-]{1,40}", folder)
                ):
                    raise ValueError(
                        "请填写 0 到 90 的保留份数及英文、数字、下划线或短横线组成的子目录"
                    )
                with db:
                    db.execute(
                        "REPLACE INTO archive_options VALUES('backup',?)",
                        (json.dumps({"keep": keep, "folder": folder}),),
                    )
                return {"message": "已保存每日同步备份设置"}
            if action in ("dismiss", "reinstate", "purge"):
                return change_candidates(db, path, body, progress)
            if action == "remove-images":
                return pictures.remove_invalid(db, body["images"])
            if action == "clients":
                initial = desk.connect_clients(db, body["clients"])
                if not initial:
                    return {"message": "已保存接入范围", "added": 0, "pending": []}
                result = desk.sync(
                    db, path.parent, SimpleNamespace(cmd="connect"), initial
                )
                return {
                    **result,
                    "message": f"已接入 {len(initial)} 个新来源，新增 {result['added']} 条，待处理 {len(result['pending'])} 条",
                }
            if action == "automatic":
                desk.automatic(db, path.parent, body["source"], body["enabled"])
                return {
                    "message": "已开启后续自动收录"
                    if body["enabled"]
                    else "已关闭自动收录，已收录会话仍会同步"
                }
            if action == "collect":
                ids = body["ids"]
                if (
                    not isinstance(ids, list)
                    or not 1 <= len(ids) <= 500
                    or any(not isinstance(uid, str) for uid in ids)
                    or len(ids) != len(set(ids))
                ):
                    raise ValueError("请选择 1 至 500 个不同会话")
                choices = {}
                for item in sources.discover(
                    path.parent, [], allowed=sources.connections(db)[0]
                ):
                    if item["id"] in ids and item["source"] in sources.BUILTINS:
                        choices.setdefault(item["id"], []).append(item)
                excluded = {r[0] for r in db.execute("SELECT project FROM excluded")}
                failed = []
                for uid in ids:
                    try:
                        rows = choices.get(uid, [])
                        if (
                            len(rows) != 1
                            or rows[0]["project"] in excluded
                            or db.execute(
                                "SELECT id FROM tasks WHERE id=? UNION SELECT id FROM bin_tasks WHERE id=? UNION SELECT id FROM deleted WHERE id=? UNION SELECT id FROM dismissed WHERE id=?",
                                (uid, uid, uid, uid),
                            ).fetchone()
                        ):
                            raise ValueError("来源已变化、已收录或已排除")
                        if not desk.update_session(
                            db, rows[0], time.time(), excluded=excluded
                        ):
                            raise ValueError("项目已排除")
                    except sources.ERRORS as exc:
                        failed.append({"id": uid, "reason": str(exc)[:120]})
                retrieval.refresh(db)
                return {
                    "message": f"已收录 {len(ids) - len(failed)} 条，失败 {len(failed)} 条",
                    "failed": failed,
                }
            if action == "cleanup_choice":
                choice = body["value"]
                uid, signature = body["id"], body["signature"]
                if choice not in ("never", "mistake", "keep", "clear"):
                    raise ValueError("无效的清理标记")
                with db:
                    if not db.execute(
                        "SELECT 1 FROM tasks WHERE id=? AND signature=?",
                        (uid, signature),
                    ).fetchone():
                        raise ValueError("会话已变化，请刷新")
                    db.execute(
                        "UPDATE cleanup_items SET owned=0 WHERE owned=1 AND id=? AND result='keep'",
                        (uid,),
                    )
                    if choice == "clear":
                        db.execute("DELETE FROM cleanup_choices WHERE id=?", (uid,))
                    else:
                        db.execute(
                            "REPLACE INTO cleanup_choices VALUES(?,?,?)",
                            (uid, signature, choice),
                        )
                return {"message": "已更新清理保护"}
            if action == "label":
                uid = body["id"]
                key = body["field"]
                value = body["value"]
                if key == "alias" and isinstance(value, str) and len(value) <= 120:
                    value = value.strip() or None
                elif key not in ("pinned", "starred") or type(value) is not bool:
                    raise ValueError("标记或名称无效")
                with db:
                    if not db.execute(
                        "SELECT 1 FROM tasks WHERE id=? AND signature=?",
                        (uid, body["signature"]),
                    ).fetchone():
                        raise ValueError("会话已变化，请刷新")
                    db.execute("INSERT OR IGNORE INTO labels(id) VALUES(?)", (uid,))
                    db.execute(f"UPDATE labels SET {key}=? WHERE id=?", (value, uid))
                return {"message": "已保存"}
            if action in ("trash", "recover", "delete", "unarchive"):
                return batch(db, path, body, progress)
            if action == "sync":
                result = desk.sync(db, path.parent, SimpleNamespace(cmd="sync"))
                added = result["added"]
                updated = result["refreshed"] - added
                return {
                    "message": f"新增 {added} 条，更新 {updated} 条，待处理 {len(result['pending'])} 条"
                }
            if action == "schedule":
                if type(body["enabled"]) is not bool or not re.fullmatch(
                    r"(?:[01]\d|2[0-3]):[0-5]\d", body["time"]
                ):
                    raise ValueError("定时参数错误")
                desk.watch(body["enabled"], *map(int, body["time"].split(":")))
                if schedule()["loaded"] != body["enabled"]:
                    raise ValueError("后台任务未正确加载")
            elif action in ("exclude", "include"):
                projects = body.get("projects", [body.get("project")])
                if (
                    not isinstance(projects, list)
                    or not projects
                    or any(not isinstance(project, str) for project in projects)
                ):
                    raise ValueError("项目参数错误")
                with db:
                    for project in projects:
                        if action == "include":
                            db.execute(
                                "DELETE FROM excluded WHERE project=?", (project,)
                            )
                        elif db.execute(
                            "SELECT 1 FROM tasks WHERE coalesce(project,'')=?",
                            (project,),
                        ).fetchone():
                            db.execute(
                                "INSERT OR IGNORE INTO excluded VALUES(?)", (project,)
                            )
                        else:
                            raise ValueError("项目不存在")
            elif action == "backup":
                return {"message": "已备份至 backups/" + backup(db, path.parent)}
            elif action == "restore" and body.get("confirm") == "恢复":
                restore(db, path.parent, body["name"])
                retrieval.refresh(db)
            else:
                raise ValueError("操作无效或未确认")
    return {"message": "操作完成"}


def change_candidates(db, path, body, progress=None):
    action = body["action"]
    rows = body["rows"]
    if (
        not isinstance(rows, list)
        or not rows
        or any(
            not isinstance(r, dict)
            or not isinstance(r.get("id"), str)
            or not isinstance(r.get("signature"), str)
            for r in rows
        )
    ):
        raise ValueError("请选择候选会话")
    targets = {r["id"]: r["signature"] for r in rows}
    clients = {uid.split(":", 1)[0] for uid in targets}
    if (
        len(targets) != len(rows)
        or len(clients) != 1
        or not clients <= sources.connections(db)[0] - {"codex"}
    ):
        raise ValueError("请在已接入的同一客户端内选择不同会话")
    if action == "purge" and body.get("confirm") != f"删除来源 {len(rows)}":
        raise ValueError("请确认删除候选来源")
    errors = []
    matches = {}
    for item in sources.discover(path.parent, errors, only=next(iter(clients))):
        if item["id"] in targets:
            matches.setdefault(item["id"], []).append(item)
    blocked = {
        r[0]
        for r in db.execute(
            "SELECT id FROM tasks UNION SELECT id FROM bin_tasks UNION SELECT id FROM deleted UNION SELECT id FROM selected"
        )
    }
    excluded = {r[0] for r in db.execute("SELECT project FROM excluded")}
    dismissed = {r[0] for r in db.execute("SELECT id FROM dismissed")}
    failed = []
    for number, (uid, signature) in enumerate(targets.items(), 1):
        result = "成功"
        try:
            items = matches.get(uid, [])
            if (
                len(items) != 1
                or uid in blocked
                or items[0]["project"] in excluded
                or (uid in dismissed) != (action == "reinstate")
            ):
                raise ValueError("候选状态已变化，请刷新后核对")
            item = items[0]
            if action == "purge":
                if (
                    errors
                    or not signature
                    or sources.candidate_stamp(item) != signature
                ):
                    raise ValueError("来源已变化或扫描不完整，请重新核对")
                origins.change(
                    path,
                    {"id": uid, "signature": signature},
                    True,
                    path.parent,
                    "",
                    candidate=item,
                )
            else:
                with db:
                    if action == "dismiss":
                        db.execute("INSERT INTO dismissed VALUES(?)", (uid,))
                    else:
                        db.execute("DELETE FROM dismissed WHERE id=?", (uid,))
        except sources.ERRORS as exc:
            result = str(exc)[:120]
            failed.append({"id": uid, "reason": result})
        if action == "purge":
            maintenance.record(
                db, action, uid, items[0]["title"] if items else "", result
            )
        if progress:
            progress(number, len(rows))
    return {
        "message": f"成功 {len(rows) - len(failed)} 条，失败 {len(failed)} 条",
        "failed": failed,
    }


def preflight(db, directory, body):
    """网页和宿主删除前均展示受影响的知识，不向宿主提供原文。"""
    result = origins.preflight(db, directory, body)
    if result.get("children"):
        count = sum(map(len, result["children"].values()))
        result["message"] += f"。还将永久删除 {count} 条 OpenCode 关联子会话及其消息。"
    affected = {r["id"] for r in body["rows"]}
    linked = [
        card["title"]
        for card in catalog.cards(db)
        if affected.intersection(card["ids"])
    ]
    if linked:
        result["message"] += (
            f"。删除将导致 {len(linked)} 条知识的关联来源缺失，请先核实："
            + "、".join(insights.redact(t) for t in linked)
        )
    return result
