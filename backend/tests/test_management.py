import json
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
import zipfile
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from archive_desk.api import viewer
from archive_desk.core import desk
from archive_desk.integrations import sources
from archive_desk.mcp import mcp_tools
from archive_desk.services import (
    collection,
    host_tasks,
    insights,
    maintenance,
    manage,
    review_queue,
)


class ManagementTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.root = self.home / ".codex"
        archive = self.root / "archived_sessions"
        archive.mkdir(parents=True)
        paths = {
            desk: {
                "ROOT": self.root,
                "ARCHIVE": archive,
                "SUPPORT": self.home,
                "CONFIG": self.home / "lib.json",
                "AGENT": self.home / "test.plist",
            },
            sources: {
                "HOME": self.home,
                "CURSOR": self.home / "Cursor",
                "OPEN": self.home / "opencode.db",
            },
        }
        for module, fields in paths.items():
            replacement = patch.multiple(module, **fields)
            replacement.start()
            self.addCleanup(replacement.stop)
        self.path = self.home / desk.DB
        desk.CONFIG.write_text(
            json.dumps({"directory": str(self.home), "name": "test"})
        )
        self.db = sqlite3.connect(self.path)
        self.addCleanup(self.db.close)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA application_id=1095910212")
        desk.schema(self.db)

    def act(self, action, **args):
        return manage.execute(self.path, dict(action=action, **args))

    def rows(self, trash=False):
        return viewer.query(
            self.db, "/sessions", {"trash": "1" if trash else "0"}, "test"
        )

    def codex(self):
        uid = "12345678-1234-1234-1234-123456789012"
        self.uid = uid
        path = desk.ARCHIVE / f"rollout-2026-10-07T11-20-00-{uid}.jsonl"
        path.write_text(
            json.dumps(
                {
                    "type": "response_item",
                    "timestamp": 1700000000,
                    "payload": {
                        "type": "message",
                        "role": "user",
                        "content": [{"type": "input_text", "text": "界面测试"}],
                    },
                }
            )
            + "\n"
        )
        self.state = sqlite3.connect(self.root / "state_5.sqlite")
        self.addCleanup(self.state.close)
        self.state.execute(
            "CREATE TABLE threads(id PRIMARY KEY,cwd,title,created_at,archived_at,git_branch,archived,source,rollout_path)"
        )
        self.state.execute(
            "INSERT INTO threads VALUES(?, 'demo','项目整理',1700000000,1700000001,'main',1,'cli',?)",
            (uid, str(path)),
        )
        self.state.commit()
        self.index = self.root / "session_index.jsonl"
        self.index.write_text(json.dumps({"id": uid}) + '\n{"id":"keep"}\n')
        return path

    def test_bulk_trash_recover_over_500(self):
        self.db.executemany(
            "INSERT INTO tasks VALUES(?,?,?,?,?,?,?,?)",
            [
                (f"demo:{n}", "/demo", "row", "", "2026-12-30", None, "", "1")
                for n in range(501)
            ],
        )
        self.db.commit()
        self.assertFalse(self.act("trash", rows=self.rows())["failed"])
        self.assertEqual(len(self.rows(True)), 501)
        self.assertFalse(
            self.act("recover", rows=self.rows(True), trash=True)["failed"]
        )
        self.assertEqual(len(self.rows()), 501)

    def test_trash_restore_and_delete(self):
        path = self.codex()
        self.act("sync")
        self.act("backup")
        backup = manage.backups(self.home)[0]
        self.act("trash", rows=self.rows())
        self.act("sync")
        self.assertFalse(self.rows())
        self.assertTrue(path.exists())
        self.act("recover", rows=self.rows(True), trash=True)
        self.assertEqual(len(self.rows()), 1)
        with self.assertRaises(ValueError):
            self.act("delete", rows=self.rows())
        self.assertFalse(
            self.act("delete", rows=self.rows(), confirm="删除 1")["failed"]
        )
        self.assertFalse(path.exists())
        self.assertEqual(self.index.read_text(), '{"id":"keep"}\n')
        self.assertFalse(self.state.execute("SELECT * FROM threads").fetchall())
        self.act("restore", name=backup, confirm="恢复")
        self.assertFalse(self.rows())
        self.assertEqual(len(manage.backups(self.home)), 2)

    def test_rollback(self):
        path = self.codex()
        self.act("sync")
        self.state.execute(
            "CREATE TRIGGER stop BEFORE DELETE ON threads BEGIN SELECT RAISE(ABORT,'test'); END"
        )
        self.assertTrue(
            self.act("delete", rows=self.rows(), confirm="删除 1")["failed"]
        )
        self.assertTrue(path.exists())
        self.assertIn(self.uid, self.index.read_text())
        self.assertEqual(len(self.rows()), 1)
        self.state.execute("DROP TRIGGER stop")
        path.write_text("changed")
        self.assertTrue(
            self.act("delete", rows=self.rows(), confirm="删除 1")["failed"]
        )
        self.assertTrue(path.exists())

    @unittest.skipUnless(shutil.which("zstd"), "requires zstd")
    def test_unarchive_compressed(self):
        path = self.codex()
        subprocess.run(["zstd", "-q", "--rm", str(path)], check=True)
        self.act("sync")
        self.assertFalse(self.act("unarchive", rows=self.rows())["failed"])
        dest = self.root / "sessions/2026/10/07" / path.name
        self.assertTrue(dest.exists())
        self.assertEqual(
            self.state.execute("SELECT archived,rollout_path FROM threads").fetchone(),
            (0, str(dest)),
        )
        self.assertFalse(self.rows())

    def test_feedback_progress(self):
        self.act("host_begin", kind="projects")
        ticket = host_tasks.read(self.path, "projects")["ticket"]
        args = {"kind": "projects", "ticket": ticket, "report": "核对"}
        self.act("feedback", state="running", **args)
        self.assertNotIn("done", host_tasks.public_task(self.db, self.path, "projects"))
        for counts in (
            {"done": 1},
            {"total": 2},
            {"done": 3, "total": 2},
            {"done": 0, "total": 0},
        ):
            with self.assertRaises(ValueError):
                self.act("feedback", state="running", **args, **counts)
        mcp_tools.call("archive_feedback", dict(args, state="running", done=2, total=5))
        for row in (
            host_tasks.public_task(self.db, self.path, "projects"),
            host_tasks.jobs(self.db, self.path)["rows"][0],
        ):
            self.assertEqual((row["done"], row["total"]), (2, 5))
        self.act("feedback", state="done", **args)
        self.assertEqual(
            host_tasks.public_task(self.db, self.path, "projects")["done"], 5
        )

    def test_web_tasks_hide_current_and_previous_reports(self):
        for report in ("历史结论", "当前结论"):
            self.act("host_begin", kind="weekly")
            task = host_tasks.read(self.path, "weekly")
            args = {"kind": "weekly", "ticket": task["ticket"], "report": report}
            for state in ("running", "done"):
                self.act("feedback", state=state, **args)
                for view in (
                    host_tasks.public_task(self.db, self.path, "weekly"),
                    host_tasks.jobs(self.db, self.path)["rows"][0],
                ):
                    self.assertEqual(view["state"], state)
                    self.assertNotIn("report", view)
                    self.assertNotIn("history", view)
        row = host_tasks.jobs(self.db, self.path, include_reports=True)["rows"][0]
        self.assertEqual(row["report"], "当前结论")
        self.assertEqual(row["history"][0]["report"], "历史结论")

    def test_host_lifecycle(self):
        self.act("host_begin", kind="weekly")
        task = host_tasks.read(self.path, "weekly")
        args = {"kind": "weekly", "ticket": task["ticket"], "report": "进度"}

        def state():
            return host_tasks.public_task(self.db, self.path, "weekly")["state"]

        with self.assertRaises(ValueError):
            self.act("feedback", state="paused", **args)
        self.act("feedback", state="running", **args)
        stamp = host_tasks.location(self.path, "weekly").stat().st_mtime
        with patch.object(host_tasks.time, "time", return_value=stamp + 301):
            self.assertEqual(state(), "stale")
            self.assertEqual(
                host_tasks.jobs(self.db, self.path)["rows"][0]["state"], "stale"
            )
            self.act("feedback", state="paused", **args)
            self.assertEqual(state(), "paused")
        with self.assertRaises(ValueError):
            self.act("feedback", state="done", **args)
        self.act("job_control", kind="weekly", mode="resume", expires=task["expires"])
        self.act("feedback", state="running", **args)
        self.assertEqual(state(), "running")
        self.act("feedback", state="done", **args)
        self.assertEqual(state(), "done")
        with patch.object(host_tasks.time, "time", return_value=task["expires"]):
            self.assertEqual(state(), "expired")
            self.assertNotIn(
                "ticket", host_tasks.public_task(self.db, self.path, "weekly")
            )

    def test_job_control(self):
        self.act("host_begin", kind="weekly")
        task = host_tasks.read(self.path, "weekly")
        args = {"ticket": task["ticket"], "kind": "weekly", "report": "开始"}
        self.act("feedback", state="running", **args)
        control = {"kind": "weekly", "expires": task["expires"]}
        self.act("job_control", mode="pause", **control)
        with self.assertRaises(ValueError):
            self.act("feedback", state="done", **args)
        self.act("job_control", mode="resume", **control)
        self.act("feedback", state="running", **args)
        self.act("job_control", mode="cancel", **control)
        self.assertEqual(
            host_tasks.jobs(self.db, self.path)["rows"][0]["state"], "cancelled"
        )
        with self.assertRaises(ValueError):
            self.act("feedback", state="done", **args)

    def test_project_deltas(self):
        self.codex()
        self.act("sync")
        for state, count in [("failed", 1), ("done", 1), ("done", 0)]:
            self.act("host_begin", kind="projects")
            ticket = host_tasks.read(self.path, "projects")["ticket"]
            args = {"kind": "projects", "ticket": ticket, "report": "核对"}
            self.act("feedback", state="running", **args)
            items = mcp_tools.call("archive_library", {"ticket": ticket})["projects"]
            self.assertEqual(len(items), count)
            if count:
                view = host_tasks.public_task(self.db, self.path, "projects")
                self.assertEqual((view["done"], view["total"]), (0, count))
                with self.assertRaises(ValueError):
                    self.act(
                        "feedback", state="running", done=1, total=count + 1, **args
                    )
            self.act("feedback", state=state, **args)

    def test_web_host_feedback(self):
        folder = self.home / "inbox/demo"
        folder.mkdir(parents=True)
        for name in ["first", "second"]:
            (folder / f"{name}.jsonl").write_text(
                json.dumps({"role": "user", "content": name}) + "\n"
            )
        self.act("sync")
        selected = self.rows()[0]
        for kind in host_tasks.TASKS:
            self.act(
                "host_begin", kind=kind, rows=[selected], question="上次如何安排活动？"
            )
            data = host_tasks.read(self.path, kind)
            self.assertEqual(
                data["prompt"].splitlines()[0],
                "请使用 Archive Desk 完整 MCP 执行以下限定任务。",
            )
            self.assertNotIn("宿主", data["prompt"])
            self.assertIn("完整报告只在当前 AI 对话中展示", data["prompt"])
            self.assertIn("默认增量", data["prompt"])
            self.assertNotIn("{ticket}", data["prompt"])
            self.assertIn(data["ticket"], data["prompt"])
            self.assertIn("archive_feedback", data["prompt"])
            with self.assertRaises(ValueError):
                self.act(
                    "feedback",
                    kind=kind,
                    ticket="wrong",
                    state="running",
                    report="start",
                )
            args = {
                "kind": kind,
                "ticket": data["ticket"],
                "report": "password=private-value",
            }
            self.act("feedback", state="running", **args)
            if kind == "selection":
                item = host_tasks.selected(self.db, self.path, data["ticket"])
                self.assertEqual(item["id"], selected["id"])
                self.assertEqual(item["remaining"], 1)
                self.assertNotIn("related", item)
                self.assertNotIn("instruction", item)
            state = "done"
            if kind in ("selection", "cleanup", "knowledge"):
                with self.assertRaises(ValueError):
                    self.act("feedback", state="done", **args)
                state = "failed"
            if kind == "selection":
                note = {
                    "summary": "示例",
                    "category": "调研",
                    "keywords": [],
                    "tags": [],
                    "files": [],
                    "facts": [],
                    "conclusion": "",
                    "review": {
                        "decision": "保留",
                        "flags": [],
                        "reason": "有证据",
                        "confidence": 88,
                    },
                }
                with self.assertRaisesRegex(ValueError, "范围"):
                    self.act(
                        "annotate",
                        id=self.rows()[1]["id"],
                        signature=self.rows()[1]["signature"],
                        note=note,
                        **args,
                    )
                self.act(
                    "annotate",
                    id=selected["id"],
                    signature=selected["signature"],
                    note=note,
                    **args,
                )
                state = "done"
            self.act("feedback", state=state, **args)
            report = host_tasks.read(self.path, kind)
            self.assertEqual(report["state"], state)
            self.assertNotIn("private-value", report["report"])
            with self.assertRaises(ValueError):
                self.act("feedback", state="running", **args)
            with patch(
                "archive_desk.services.host_tasks.time.time",
                return_value=data["expires"],
            ):
                self.assertEqual(host_tasks.read(self.path, kind)["state"], "idle")

    def test_host_only(self):
        for action in ("model", "ai_step"):
            with self.assertRaises((ValueError, KeyError)):
                self.act(
                    action, provider="api", url="https://example.invalid", model="test"
                )
        self.assertFalse(list(self.home.glob("model-*.json")))

    def test_host_queue(self):
        self.seed_review_queue()

    def seed_review_queue(self):
        root = self.home / "inbox/demo"
        root.mkdir(parents=True)
        for name in ["a", "b"]:
            (root / f"{name}.jsonl").write_text(
                json.dumps({"role": "user", "content": "private body " * 2000}) + "\n"
            )
        self.act("sync")
        self.assertEqual(review_queue.status(self.db)["pending"], 2)
        item = review_queue.host_task(self.db)
        self.db.rollback()
        self.assertTrue(item["paged"])
        self.assertEqual(item["messages"], [])
        self.assertNotIn("private body", str(item))
        self.assertNotIn("instruction", item)
        self.assertNotIn("related", item)
        self.assertEqual(item["remaining"], 2)
        note = {
            "summary": "项目核查",
            "keywords": [],
            "category": "技术调研",
            "files": [],
            "facts": [],
            "tags": [],
            "conclusion": "",
            "review": {
                "decision": "复核",
                "reason": "缺少结论",
                "flags": [],
                "confidence": 80,
            },
        }
        target = {"id": item["id"], "signature": item["signature"]}
        with self.assertRaisesRegex(ValueError, "分开提交"):
            self.act("annotate", **target, note=note, full=True)
        self.act("annotate", **target, note={"review": note.pop("review")})
        self.assertEqual(review_queue.status(self.db, "knowledge")["pending"], 2)
        self.assertEqual(insights.ai_queue(self.db)["pending"], 2)
        self.act("annotate", **target, note=note)
        self.assertEqual(review_queue.status(self.db)["pending"], 1)
        self.assertNotEqual(review_queue.host_task(self.db)["id"], item["id"])

    def test_independent_analysis_tickets(self):
        self.seed_review_queue()
        self.db.rollback()
        scopes = {}
        for kind in ("cleanup", "knowledge"):
            self.act("host_begin", kind=kind)
            task = host_tasks.read(self.path, kind)
            self.assertIn(
                f'archive_insights(deep=true,ticket="{task["ticket"]}")', task["prompt"]
            )
            self.assertEqual("note.review" in task["prompt"], kind == "cleanup")
            self.assertEqual("summary" in task["prompt"], kind == "knowledge")
            self.assertEqual("factsTitle" in task["prompt"], kind == "knowledge")
            scopes[kind] = {"kind": kind, "ticket": task["ticket"]}
            self.act("feedback", state="running", report="开始", **scopes[kind])
        item = host_tasks.selected(self.db, self.path, scopes["knowledge"]["ticket"])
        row = {k: item[k] for k in ("id", "signature")}
        ai, cleanup = self.db.execute(
            "SELECT ai,cleanup FROM insights WHERE ai IS NOT NULL"
        ).fetchone()
        review = json.loads(cleanup)
        review.pop("engine")
        review.update(reason="清理专属理由", flags=["清理线索"])
        with self.assertRaises(ValueError):
            self.act("annotate", **row, **scopes["cleanup"], note=json.loads(ai))
        with self.assertRaises(ValueError):
            self.act("annotate", **row, **scopes["knowledge"], note={"review": review})
        self.act("annotate", **row, **scopes["knowledge"], note=json.loads(ai))
        self.assertEqual(
            host_tasks.selected(self.db, self.path, scopes["knowledge"]["ticket"])[
                "remaining"
            ],
            0,
        )
        self.assertEqual(
            host_tasks.selected(self.db, self.path, scopes["cleanup"]["ticket"])["id"],
            row["id"],
        )
        jobs = {
            j["kind"]: j["done"] for j in host_tasks.jobs(self.db, self.path)["rows"]
        }
        self.assertEqual(jobs, {"cleanup": 1, "knowledge": 2})
        self.act("feedback", state="done", report="完成", **scopes["knowledge"])
        with self.assertRaises(ValueError):
            self.act("feedback", state="done", report="完成", **scopes["cleanup"])
        self.act("annotate", **row, **scopes["cleanup"], note={"review": review})
        self.act("feedback", state="done", report="完成", **scopes["cleanup"])
        self.assertEqual(insights.report(self.db, {"q": "清理专属理由"})["total"], 0)
        self.assertNotIn("清理线索", str(insights.report(self.db, {})))
        self.assertIn(
            "清理专属理由", str(viewer.query(self.db, "/cleanup", {}, "test"))
        )

    def test_scoped_retry_and_protection(self):
        self.seed_review_queue()
        self.db.rollback()
        uid, signature, ai = self.db.execute(
            "SELECT id,signature,ai FROM insights WHERE ai IS NOT NULL"
        ).fetchone()
        row = {"id": uid, "signature": signature}
        for value in ("mistake", "never", "clear"):
            self.act("cleanup_choice", value=value, **row)
            for show in (False, True):
                result = viewer.query(
                    self.db, "/cleanup", {"all": "1" if show else "0"}, "test"
                )
                self.assertEqual(result["total"], int(show or value == "clear"))
                self.db.rollback()
        with self.db:
            self.db.execute(
                "UPDATE tasks SET archived='2026-12-01', project='活动' WHERE id=?",
                (uid,),
            )
        for scope in (
            {},
            {"id": uid, "signature": "stale"},
            {"project": "未知"},
            {"start": "2026-12-02", "end": "2026-12-01"},
        ):
            with self.assertRaises(ValueError):
                self.act("host_begin", kind="knowledge", full=True, scope=scope)
        self.act(
            "host_begin",
            kind="knowledge",
            full=True,
            scope={"project": "活动", "start": "2026-12-01", "end": "2026-12-01"},
        )
        task = host_tasks.read(self.path, "knowledge")
        self.assertEqual(task["rows"], [row])
        scope = {"kind": "knowledge", "ticket": task["ticket"]}
        self.act("feedback", state="running", report="开始", **scope)
        with self.assertRaises(ValueError):
            self.act(
                "feedback",
                state="running",
                report="失败",
                failedRow={**row, "signature": "wrong"},
                **scope,
            )
        self.act("feedback", state="running", report="失败", failedRow=row, **scope)
        self.assertEqual(
            host_tasks.selected(self.db, self.path, task["ticket"])["remaining"], 0
        )
        with self.assertRaises(ValueError):
            self.act("feedback", state="done", report="完成", **scope)
        self.act("feedback", state="failed", report="失败", **scope)
        view = host_tasks.jobs(self.db, self.path)["rows"][0]
        self.assertEqual(
            (view["failedCount"], view["remaining"], view["done"]), (1, 0, 0)
        )
        self.act("job_control", kind="knowledge", mode="retry", expires=task["expires"])
        new = host_tasks.read(self.path, "knowledge")
        self.assertNotEqual(new["ticket"], task["ticket"])
        self.assertEqual(new["rows"], [row])
        scope["ticket"] = new["ticket"]
        self.act("feedback", state="running", report="开始", **scope)
        self.act(
            "annotate", note={**json.loads(ai), "aiTitle": "活动准备"}, **row, **scope
        )
        self.act("feedback", state="done", report="完成", **scope)
        self.assertEqual(host_tasks.jobs(self.db, self.path)["rows"][0]["processed"], 1)
        self.assertEqual(review_queue.status(self.db, "knowledge")["pending"], 1)
        self.assertEqual(collection.sessions(self.db, {"q": "活动准备"})[0]["id"], uid)

    def test_incremental_failure_isolation(self):
        self.seed_review_queue()
        with self.db:
            self.db.execute("UPDATE insights SET cleanup=NULL")
        self.act("host_begin", kind="cleanup")
        task = host_tasks.read(self.path, "cleanup")
        scope = {"ticket": task["ticket"], "kind": "cleanup"}
        self.act("feedback", state="running", report="开始", **scope)
        item = host_tasks.selected(self.db, self.path, task["ticket"])
        row = {k: item[k] for k in ("id", "signature")}
        self.act("feedback", state="running", report="失败", failedRow=row, **scope)
        second = host_tasks.selected(self.db, self.path, task["ticket"])
        self.assertNotEqual(second["id"], item["id"])
        note = {
            "review": {
                "decision": "保留",
                "confidence": 95,
                "reason": "重要",
                "flags": [],
            }
        }
        self.act(
            "annotate",
            note=note,
            id=second["id"],
            signature=second["signature"],
            **scope,
        )
        self.act("feedback", state="failed", report="部分失败", **scope)
        self.act("job_control", kind="cleanup", mode="retry", expires=task["expires"])
        new = host_tasks.read(self.path, "cleanup")
        self.assertFalse(new["full"])
        self.assertEqual(new["rows"], [row])
        scope["ticket"] = new["ticket"]
        self.act("feedback", state="running", report="开始", **scope)
        self.act("annotate", note=note, **row, **scope)
        self.act("feedback", state="done", report="完成", **scope)
        self.assertEqual(review_queue.status(self.db, "cleanup")["pending"], 0)

    def test_legacy_analysis_migration(self):
        self.seed_review_queue()
        self.db.rollback()
        with self.db:
            self.db.execute(
                "UPDATE insights SET ai=json_set(ai,'$.review',json(cleanup)) WHERE ai IS NOT NULL"
            )
            self.db.execute("ALTER TABLE insights DROP COLUMN cleanup")
        snapshot = manage.backup(self.db, self.home)
        for _ in range(2):
            for kind in ("cleanup", "knowledge"):
                self.assertEqual(review_queue.status(self.db, kind)["pending"], 1)
            self.assertNotIn(
                "review", insights.report(self.db, {"category": "技术调研"})["rows"][0]
            )
            insights.schema(self.db)
        ai, cleanup = self.db.execute(
            "SELECT ai,cleanup FROM insights WHERE ai IS NOT NULL"
        ).fetchone()
        self.assertNotIn("review", json.loads(ai))
        self.assertEqual(json.loads(cleanup)["reason"], "缺少结论")
        with self.db:
            self.db.execute("UPDATE insights SET ai=NULL,cleanup=NULL")
        self.act("restore", name=snapshot, confirm="恢复")
        restored = self.db.execute(
            "SELECT ai,cleanup FROM insights WHERE ai IS NOT NULL"
        ).fetchone()
        self.assertEqual(tuple(restored), (ai, cleanup))

    def test_full_review_counts_locked_versions_not_incremental_queue(self):
        self.seed_review_queue()
        self.db.rollback()
        incremental = review_queue.status(self.db)

        def check_progress(kind, done):
            view = host_tasks.public_task(self.db, self.path, kind)
            jobs = host_tasks.jobs(self.db, self.path)["rows"]
            for item in (view, next(r for r in jobs if r["kind"] == kind)):
                self.assertTrue(item["full"])
                self.assertEqual((item["done"], item["total"]), (done, 2))
                self.assertEqual(item["tokens"], (2 - done) * incremental["tokens"])
                self.assertNotIn("rows", item)

        for kind in ("cleanup", "knowledge"):
            self.act("host_begin", kind=kind, full=True)
            task = host_tasks.read(self.path, kind)
            scope = {"kind": kind, "ticket": task["ticket"], "report": "进度"}
            check_progress(kind, 0)
            self.act("feedback", state="running", **scope)
            check_progress(kind, 0)
            ai, cleanup = self.db.execute(
                "SELECT ai,cleanup FROM insights WHERE ai IS NOT NULL"
            ).fetchone()
            note = json.loads(ai)
            note["review"] = json.loads(cleanup)
            note["review"].pop("engine")
            note["summary"] = "仅知识任务更新"
            note["review"]["reason"] = "仅清理任务更新"
            for index, row in enumerate(task["rows"]):
                self.act("annotate", kind=kind, ticket=task["ticket"], note=note, **row)
                check_progress(kind, index + 1)
                if not index:
                    self.act("feedback", state="paused", **scope)
                    check_progress(kind, 1)
                    self.act(
                        "job_control", kind=kind, mode="resume", expires=task["expires"]
                    )
                    check_progress(kind, 1)
                    self.act("feedback", state="running", **scope)
            self.act("feedback", state="done", **scope)
            check_progress(kind, 2)
            self.assertEqual(
                review_queue.status(self.db, "knowledge")["pending"],
                int(kind == "cleanup"),
            )
            for ai, cleanup in self.db.execute("SELECT ai,cleanup FROM insights"):
                self.assertEqual(json.loads(cleanup)["reason"], "仅清理任务更新")
                if ai:
                    self.assertEqual(
                        json.loads(ai)["summary"],
                        "项目核查" if kind == "cleanup" else "仅知识任务更新",
                    )
                    self.assertNotIn("review", json.loads(ai))

    def test_protect_previous_and_full_review(self):
        self.seed_review_queue()
        self.db.rollback()
        uid, signature, ai, cleanup = self.db.execute(
            "SELECT id,signature,ai,cleanup FROM insights WHERE ai IS NOT NULL"
        ).fetchone()
        note = json.loads(ai)
        note["review"] = json.loads(cleanup)
        note["summary"] = "重新整理"
        note["review"].pop("engine")
        args = {"id": uid, "signature": signature, "note": note}
        self.assertTrue(
            self.act(
                "annotate", id=uid, signature=signature, note={"review": note["review"]}
            )["skipped"]
        )
        self.assertEqual(
            insights.report(self.db, {"category": "技术调研"})["rows"][0]["summary"],
            "项目核查",
        )
        self.act(
            "host_begin",
            kind="selection",
            full=True,
            rows=[{"id": uid, "signature": signature}],
        )
        task = host_tasks.read(self.path, "selection")
        self.assertIn("明确要求全量", task["prompt"])
        scope = {"kind": "selection", "ticket": task["ticket"]}
        self.act("feedback", state="running", report="开始", **scope)
        self.assertEqual(
            host_tasks.selected(self.db, self.path, task["ticket"])["remaining"], 1
        )
        progress = host_tasks.public_task(self.db, self.path, "selection")
        self.assertEqual((progress["done"], progress["total"]), (0, 1))
        self.act("annotate", **args, **scope)
        progress = host_tasks.public_task(self.db, self.path, "selection")
        self.assertEqual((progress["done"], progress["total"]), (1, 1))
        with self.assertRaises(ValueError):
            self.act("annotate", **args, **scope)
        self.act("feedback", state="done", report="完成", **scope)
        self.assertEqual(
            insights.report(self.db, {"category": "技术调研"})["rows"][0]["summary"],
            "项目核查",
        )
        self.assertEqual(insights.report(self.db, {"category": "调研"})["total"], 0)
        self.assertEqual(
            insights.report(self.db, {"category": "待 AI 分类"})["total"], 1
        )

    def test_incremental_scans_and_characters(self):
        root = self.home / "inbox/demo"
        root.mkdir(parents=True)
        message = "中文 test.py token=examplesecret"
        for i in range(2):
            (root / f"{i}.jsonl").write_text(
                json.dumps({"role": "user", "content": message}) + "\n"
            )
            self.act("sync")
            result = collection.inspect_archive(self.db, "duplicates")
            self.assertEqual(result["checked"], 1)
            self.assertEqual(result["reused"], i)
            self.assertEqual(len(result["groups"]), i)
            self.assertEqual(
                maintenance.dashboard(self.db, self.path)["characters"],
                (i + 1) * len(message),
            )
        self.assertEqual(
            collection.inspect_archive(self.db, "duplicates", True)["checked"], 2
        )
        maintenance.health(self.db, self.home, True)
        self.assertEqual(maintenance.health(self.db, self.home, True)["reused"], 2)
        # Both the generated title and the body match in each of the two sessions.
        for state, total in [("failed", 4), ("done", 4), ("done", 0)]:
            self.act("host_begin", kind="sensitive")
            ticket = host_tasks.read(self.path, "sensitive")["ticket"]
            scope = {"kind": "sensitive", "ticket": ticket, "report": "检查"}
            self.act("feedback", state="running", **scope)
            options = {"ticket": ticket, "sensitive": True, "limit": 1}
            page = mcp_tools.read(self.db, self.path, {}, "health", options)
            self.assertEqual(page["total"], total)
            if total and state == "done":
                with self.assertRaises(ValueError):
                    self.act("feedback", state="done", **scope)
                mcp_tools.read(
                    self.db, self.path, {}, "health", {**options, "skip": 1, "limit": 3}
                )
            self.act("feedback", state=state, **scope)
        for file in self.home.glob("scan-*.json"):
            self.assertNotIn("examplesecret", file.read_text())

    def test_review_diagnostics_and_export(self):
        folder = self.home / "inbox/demo"
        folder.mkdir(parents=True)
        secret = "secret-not-for-export"
        source = folder / "a.jsonl"
        for file in [source, folder / "b.jsonl"]:
            file.write_text(
                json.dumps({"role": "user", "content": "测试"})
                + "\n"
                + json.dumps(
                    {
                        "role": "assistant",
                        "content": "必须检查 sql.py，操作失败。password=" + secret,
                    }
                )
                + "\n"
            )
        self.act("ai_policy", enabled=True)
        self.act("backup_policy", folder="weekly", keep=2)
        self.act("sync")
        self.assertEqual(len(list((self.home / "backups/weekly").glob("*.sqlite3"))), 1)
        self.assertEqual(
            maintenance.dashboard(self.db, self.path)["ai"],
            {"enabled": True, "pending": 2},
        )
        self.assertEqual(
            maintenance.health(self.db, self.home)["counts"]["重复内容"], 2
        )
        scan = maintenance.health(self.db, self.home, True)
        self.assertEqual(scan["total"], 2)
        self.assertNotIn(secret, str(scan))
        data = viewer.query(self.db, "/insights", {}, "test")
        self.assertEqual(data["total"], 2)
        for r in data["rows"]:
            self.assertEqual(r["category"], "待 AI 分类")
            self.assertNotIn("flags", r)
            self.assertEqual(r["facts"], [])
        self.assertFalse(viewer.query(self.db, "/cleanup", {}, "test")["rows"])
        self.db.rollback()
        self.assertEqual(len(self.act("preflight", rows=self.rows())["ready"]), 2)
        package = self.act("package", mode="incremental", redact=True)
        self.assertEqual(package["count"], 2)
        with zipfile.ZipFile(package["path"]) as z:
            self.assertFalse(any(secret.encode() in z.read(n) for n in z.namelist()))
        self.assertEqual(
            self.act("package", mode="incremental", redact=True)["count"], 0
        )
        self.assertEqual(self.act("package", mode="incremental")["count"], 2)
        changed = self.rows()[0]
        self.act(
            "label",
            id=changed["id"],
            signature=changed["signature"],
            field="starred",
            value=True,
        )
        self.assertEqual(self.act("package", mode="incremental")["count"], 1)
        source.write_text("changed")
        check = self.act("preflight", rows=self.rows())
        self.assertEqual(check["ready"], ["demo:b"])
        self.assertEqual(check["blocked"][0]["id"], "demo:a")
        self.assertTrue(source.exists())
        self.assertEqual(
            maintenance.health(self.db, self.home)["counts"]["来源已变化"], 1
        )
        with self.assertRaises(ValueError):
            self.act("backup_policy", folder="../external", keep=9)

    def test_legacy_notes_and_snapshot_rotation(self):
        self.codex()
        self.act("sync")
        with self.db:
            for table in (
                "insights",
                "sync_issues",
                "archive_options",
                "action_log",
                "export_history",
            ):
                self.db.execute("DROP TABLE " + table)
        self.assertEqual(maintenance.dashboard(self.db, self.path)["indexed"], 0)
        self.act("reindex")
        self.assertEqual(maintenance.dashboard(self.db, self.path)["indexed"], 1)
        self.act("backup_policy", folder="weekly", keep=1)
        folder = self.home / "backups/weekly"
        folder.mkdir(parents=True)
        (folder / "auto-20010101.sqlite3").write_bytes(b"old")
        (folder / "personal.sqlite3").write_bytes(b"keep")
        self.act("sync")
        self.assertFalse((folder / "auto-20010101.sqlite3").exists())
        self.assertTrue((folder / "personal.sqlite3").is_file())
        name = manage.backups(self.home)[0]
        self.assertTrue(name.startswith("weekly/auto-"))
        self.act("trash", rows=self.rows())
        self.act("restore", name=name, confirm="恢复")
        self.assertEqual(len(self.rows()), 1)
        self.assertEqual(maintenance.dashboard(self.db, self.path)["indexed"], 1)

    def test_migration_snapshot(self):
        path = self.codex()
        self.act("sync")
        self.act("project-name", project="sample", name="自定义名称")
        self.assertEqual(
            viewer.query(self.db, "/library", {}, "test")["names"]["sample"],
            "自定义名称",
        )
        with self.assertRaises(ValueError):
            self.act("package", mode="migration", redact=True)
        package = self.act("package", mode="migration")
        with zipfile.ZipFile(package["path"]) as z:
            self.assertIsNone(z.testzip())
            self.assertIn(desk.DB, z.namelist())
            manifest = json.loads(z.read("manifest.json"))
            self.assertEqual(z.read(manifest["sources"][self.uid]), path.read_bytes())
        self.act("trash", rows=self.rows())
        self.assertEqual(
            maintenance.dashboard(self.db, self.path)["logs"][0]["action"], "trash"
        )

    def test_import_batch(self):
        folder = self.home / "inbox/demo"
        folder.mkdir(parents=True)
        for i in range(2):
            (folder / f"{i}.jsonl").write_text(
                '{"role":"user","content":"test","project":"demo"}\n'
            )
        self.act("sync")
        self.assertEqual(len(self.rows()), 2)
        path = folder / "0.jsonl"
        path.write_text("changed")
        result = self.act("delete", rows=self.rows(), confirm="删除 2")
        self.assertEqual(len(result["failed"]), 1)
        self.assertEqual(self.rows()[0]["id"], "demo:0")
        self.assertTrue(path.exists())
        self.assertFalse((folder / "1.jsonl").exists())

    def test_exclusion(self):
        self.codex()
        self.act("sync")
        self.act("exclude", project="demo")
        self.state.execute("UPDATE threads SET title='new'")
        self.state.commit()
        self.act("sync")
        self.assertNotEqual(self.rows()[0]["title"], "new")
        self.act("include", project="demo")
        self.act("sync")
        self.assertEqual(self.rows()[0]["title"], "new")
        self.assertEqual(len(manage.overview(self.db, self.path)["logs"]), 3)

    def test_opencode(self):
        with closing(sqlite3.connect(sources.OPEN)) as conn:
            conn.executescript("""CREATE TABLE session(id PRIMARY KEY,directory,title,time_created,time_updated INTEGER,time_archived,parent_id);
            CREATE TABLE message(id PRIMARY KEY,session_id REFERENCES session(id) ON DELETE CASCADE,data);
            CREATE TABLE part(id,message_id REFERENCES message(id) ON DELETE CASCADE,session_id,time_created,data);
            INSERT INTO session VALUES('a','demo','test',1700000000,1700000001,1700000002,NULL);
            INSERT INTO message VALUES('m','a','{"role":"user"}');
            INSERT INTO part VALUES('p','m','a',1700000000,'{"type":"text","text":"find"}');""")
            self.act("sync")
            self.assertFalse(
                self.act("delete", rows=self.rows(), confirm="删除 1")["failed"]
            )
            self.assertFalse(conn.execute("SELECT * FROM part").fetchall())

    def test_cursor(self):
        ws = sources.CURSOR / "workspaceStorage/demo/state.vscdb"
        ws.parent.mkdir(parents=True)
        file = self.home / ".cursor/projects/demo/agent-transcripts/a.jsonl"
        file.parent.mkdir(parents=True)
        file.write_text('{"role":"assistant","message":{"content":"hello"}}\n')
        with closing(sqlite3.connect(ws)) as conn:
            conn.executescript("""CREATE TABLE ItemTable(key,value);
            INSERT INTO ItemTable VALUES('composer.composerData','{"allComposers":[{"composerId":"a","isArchived":true}]}');""")
            self.act("sync")
            self.assertFalse(
                self.act("delete", rows=self.rows(), confirm="删除 1")["failed"]
            )
            self.assertFalse(file.exists())
            self.assertEqual(
                json.loads(conn.execute("SELECT value FROM ItemTable").fetchone()[0])[
                    "allComposers"
                ],
                [],
            )

    def test_cursor_shared_store_batch(self):
        ws = sources.CURSOR / "workspaceStorage/demo/state.vscdb"
        ws.parent.mkdir(parents=True)
        keys = ["a", "ab", "b", "c"]
        data = {
            "allComposers": [
                {"composerId": key, "isArchived": True, "lastUpdatedAt": 1}
                for key in keys
            ]
        }
        with closing(sqlite3.connect(ws)) as conn:
            conn.execute("CREATE TABLE ItemTable(key,value)")
            conn.execute(
                "INSERT INTO ItemTable VALUES('composer.composerData',?)",
                (json.dumps(data),),
            )
            conn.commit()
        path = sources.CURSOR / "globalStorage/state.vscdb"
        path.parent.mkdir(parents=True)
        with closing(sqlite3.connect(path)) as conn:
            conn.execute("CREATE TABLE cursorDiskKV(key TEXT PRIMARY KEY,value)")
            for key in keys:
                conn.execute(
                    "INSERT INTO cursorDiskKV VALUES(?,?)",
                    (
                        "composerData:" + key,
                        json.dumps({"conversation": [{"bubbleId": "one"}]}),
                    ),
                )
                conn.execute(
                    "INSERT INTO cursorDiskKV VALUES(?,?)",
                    (f"bubbleId:{key}:one", json.dumps({"type": 1, "text": "hello"})),
                )
            conn.execute("INSERT INTO cursorDiskKV VALUES('bubbleId:b:old',NULL)")
            conn.commit()
            self.act("sync")
            rows = self.rows()
            self.assertEqual(len(rows), 4)
            # Changing another key must not invalidate the selected conversations.
            conn.execute("INSERT INTO cursorDiskKV VALUES('settings','{}')")
            conn.commit()
            batch = [row for row in rows if row["id"] != "cursor:ab"]
            self.assertEqual(
                self.act("delete", rows=batch, confirm="删除 3")["failed"], []
            )
            self.assertEqual([r["id"] for r in self.rows()], ["cursor:ab"])
            # Same length, timestamp and message count, different content.
            conn.execute(
                "UPDATE cursorDiskKV SET value=? WHERE key='bubbleId:ab:one'",
                (json.dumps({"type": 1, "text": "other"}),),
            )
            conn.commit()
            self.assertTrue(
                self.act("delete", rows=self.rows(), confirm="删除 1")["failed"]
            )
            self.assertEqual(
                conn.execute("SELECT count(*) FROM cursorDiskKV").fetchone()[0], 3
            )
            self.act("sync")
            self.assertFalse(
                self.act("delete", rows=self.rows(), confirm="删除 1")["failed"]
            )

    def test_open_library_directory(self):
        self.assertEqual(
            manage.overview(self.db, self.path)["directory"], str(self.home)
        )
        with patch("subprocess.run") as command:
            command.return_value.returncode = 0
            self.act("open-directory", directory="/tmp")
            command.assert_called_once_with(
                ["/usr/bin/open", str(self.home)],
                capture_output=True,
                timeout=10,
                check=False,
            )
            command.return_value.returncode = 1
            with self.assertRaisesRegex(ValueError, "无法打开"):
                self.act("open-directory")
            desk.CONFIG.write_text(json.dumps({"directory": "/tmp"}))
            with self.assertRaisesRegex(ValueError, "知识库已切换"):
                self.act("open-directory")
            self.assertEqual(command.call_count, 2)

    def test_schedule(self):
        with patch("subprocess.run") as command:
            command.return_value.returncode = 0
            self.act("schedule", enabled=True, time="06:45")
            self.assertEqual(
                manage.schedule(), {"enabled": True, "loaded": True, "time": "06:45"}
            )
            with zipfile.ZipFile(self.home / "sync.py") as worker:
                self.assertIn("archive_desk/core/desk.py", worker.namelist())
                self.assertIn("__main__.py", worker.namelist())
            self.act("schedule", enabled=False, time="06:45")
            self.assertFalse(desk.AGENT.exists())
            with self.assertRaises(ValueError):
                self.act("schedule", enabled=True, time="24:00")

    def test_codex_conflicting_path(self):
        path = self.codex()
        self.act("sync")
        self.state.execute("UPDATE threads SET rollout_path='elsewhere'")
        self.state.commit()
        self.assertTrue(
            self.act("delete", rows=self.rows(), confirm="删除 1")["failed"]
        )
        self.assertTrue(path.is_file())
        self.assertEqual(len(self.rows()), 1)

    def test_manual_file_sources(self):
        for source, folder in (("claude", ".claude"), ("workbuddy", ".workbuddy-ai")):
            file = self.home / folder / "projects/demo/a.jsonl"
            file.parent.mkdir(parents=True)
            data = {"role": "user", "content": "hello"}
            record = (
                {"type": "user", "message": data}
                if source == "claude"
                else dict(type="message", **data)
            )
            file.write_text(json.dumps(record) + "\n")
            desk.sync(
                self.db,
                self.home,
                manage.SimpleNamespace(cmd="archive", id=source + ":a"),
            )
            self.assertFalse(
                self.act("delete", rows=self.rows(), confirm="删除 1")["failed"]
            )
            self.assertFalse(file.exists())

    @unittest.skipUnless(shutil.which("zstd"), "requires zstd")
    def test_dsh_file(self):
        folder = self.home / ".dsh/sessions/demo/a"
        folder.mkdir(parents=True)
        file = folder / "session.v4.jsonl.zstd"
        content = [
            {"type": "session", "id": "a", "cwd": "demo", "createdAt": 1700000000000},
            {
                "type": "user/message",
                "time": 1700000000000,
                "data": {
                    "role": "user",
                    "source": {"kind": "user"},
                    "content": "hello",
                },
            },
        ]
        subprocess.run(
            ["zstd", "-q", "-o", str(file)],
            input=("\n".join(map(json.dumps, content)) + "\n").encode(),
            check=True,
        )
        desk.sync(self.db, self.home, manage.SimpleNamespace(cmd="archive", id="dsh:a"))
        self.assertFalse(
            self.act("delete", rows=self.rows(), confirm="删除 1")["failed"]
        )
        self.assertFalse(file.exists())

    @unittest.skipUnless(shutil.which("zstd"), "requires zstd")
    def test_archived_pictures(self):
        from archive_desk.services import pictures

        path = self.codex()
        event = json.loads(path.read_text())
        event["payload"]["content"] = [
            {"type": "input_image", "image_url": "data:image/png;base64,iVBORw0KGgo="}
        ]
        with path.open("a") as f:
            f.write(json.dumps(event) + "\n")
        subprocess.run(["zstd", "-q", "--rm", str(path)], check=True)
        self.act("sync")
        self.assertEqual(pictures.manifest(self.db, self.uid)[0]["line"], 2)
        args = {"id": self.uid, "line": "2", "slot": "0"}
        self.assertEqual(pictures.get(self.db, args)[1], "image/png")
        with self.assertRaises(ValueError):
            pictures.get(self.db, dict(args, slot="-1"))
        self.act("trash", rows=self.rows())
        self.assertEqual(pictures.manifest(self.db, self.uid), [])

    def test_export_and_remove_individual_images(self):
        import io
        import zipfile

        from archive_desk.services import collection

        path = self.codex()
        original = path.read_bytes()
        self.act("sync")
        image = self.home / "可用 图.png"
        raw = b"\x89PNG\r\n\x1a\noriginal"
        image.write_bytes(raw)
        missing = self.home / "missing.png"
        recovered = self.home / "recovered.png"
        body = f'正文 ![图](<{image}>)\n<img src="{image}">\n![坏图]({missing})\n![恢复]({recovered})\n![远程](https://example.com/a.png)'
        with self.db:
            self.db.execute("UPDATE entries SET body=? WHERE id=?", (body, self.uid))
        report = collection.inspect_archive(self.db, "images")
        self.assertEqual(report["skipped"], 1)
        a, b = report["issues"]
        self.assertNotEqual(a["token"], b["token"])
        self.assertIn(
            "跳过 1",
            self.act("remove-images", images=[dict(a, signature="stale")])["message"],
        )
        recovered.write_bytes(raw)
        self.assertIn("已删除 1", self.act("remove-images", images=[a, b])["message"])
        self.assertEqual(collection.inspect_archive(self.db, "images")["issues"], [])
        self.assertEqual(path.read_bytes(), original)
        self.assertEqual(len(self.rows()), 1)
        self.assertFalse(self.rows(True))
        self.act("sync")
        text = viewer.query(self.db, "/messages", {"id": self.uid}, "test")[0]["body"]
        self.assertNotIn(str(missing), text)
        self.assertIn(str(recovered), text)
        self.assertIn("正文", text)
        for fmt in ("zip", "md", "json"):
            with closing(sources.readonly(self.path)) as db:
                db.row_factory = sqlite3.Row
                data, mime = collection.export(
                    db, {"format": fmt, "images": "1", "id": self.uid}
                )
            self.assertEqual(mime, "application/zip")
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                (img,) = [name for name in z.namelist() if name.startswith("images/")]
                self.assertEqual(z.read(img), raw)
                if fmt != "json":
                    (doc,) = [
                        name
                        for name in z.namelist()
                        if name.endswith(".md") and name != "索引.md"
                    ]
                    self.assertIn(
                        ("../" if fmt == "zip" else "") + img, z.read(doc).decode()
                    )
        with closing(sources.readonly(self.path)) as db:
            db.row_factory = sqlite3.Row
            self.assertEqual(
                collection.export(db, {"format": "md", "images": "0", "id": self.uid})[
                    1
                ],
                "text/markdown",
            )

    def test_clean_embedded_without_deleting_source(self):
        import io
        import zipfile

        from archive_desk.services import collection, pictures

        path = self.codex()
        event = json.loads(path.read_text())
        event["payload"]["content"] = [
            {"type": "input_image", "image_url": "data:image/png;base64,bad"},
            {"type": "input_image", "image_url": "data:image/png;base64,iVBORw0KGgo="},
        ]
        with path.open("a") as f:
            f.write(json.dumps(event) + "\n")
        original = path.read_bytes()
        self.act("sync")
        issues = collection.inspect_archive(self.db, "images")["issues"]
        self.assertEqual(len(issues), 1)
        self.act("remove-images", images=issues)
        self.assertEqual(path.read_bytes(), original)
        self.assertEqual(pictures.manifest(self.db, self.uid)[0]["count"], 1)
        self.assertEqual(
            pictures.get(self.db, {"id": self.uid, "line": 2, "slot": 0})[1],
            "image/png",
        )
        with closing(sources.readonly(self.path)) as db:
            db.row_factory = sqlite3.Row
            data, _ = collection.export(db, {"format": "zip"})
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                self.assertEqual(
                    len([x for x in z.namelist() if x.startswith("images/")]), 1
                )
        path.unlink()
        self.assertNotIn(
            "token", collection.inspect_archive(self.db, "images")["issues"][0]
        )

    def test_markdown_file_scope(self):
        from archive_desk.services import pictures

        self.codex()
        self.act("sync")
        image = self.home / "diagram.png"
        image.write_bytes(b"\x89PNG\r\n\x1a\n")
        with self.db:
            self.db.execute(
                "UPDATE entries SET body=?", ("![diagram](" + str(image) + ")",)
            )
        args = {"id": self.uid, "line": "1", "src": str(image)}
        self.assertEqual(pictures.get(self.db, args)[0], image.read_bytes())
        with self.assertRaises(ValueError):
            pictures.get(self.db, dict(args, src=str(self.home / "unrelated.png")))
        with self.assertRaises(ValueError):
            pictures.get(self.db, dict(args, line="2"))
        image.write_text("<svg></svg>")
        with self.assertRaises(ValueError):
            pictures.get(self.db, args)

    def test_automatic_baseline(self):
        path = self.home / ".claude/projects/demo/a.jsonl"
        path.parent.mkdir(parents=True)
        msg = '{"type":"user","message":{"role":"user","content":"hello"}}\n'
        path.write_text(msg)
        desk.automatic(self.db, self.home, "claude", True)
        self.act("sync")
        self.assertFalse(self.rows())
        path.write_text(msg + '{"type":"title"}\n')
        self.act("sync")
        self.assertFalse(self.rows())
        path.write_text(path.read_text() + msg)
        path.with_name("b.jsonl").write_text(msg)
        self.act("sync")
        self.assertEqual(len(self.rows()), 2)
        self.assertEqual(
            self.db.execute("select count(*) from entries").fetchone()[0], 3
        )
        self.act("unarchive", rows=self.rows())
        self.act("sync")
        self.assertFalse(self.rows())
        desk.automatic(self.db, self.home, "claude", False)
        path.with_name("c.jsonl").write_text(msg)
        self.act("sync")
        self.assertFalse(self.rows())

    def test_alias_search_restore(self):
        self.codex()
        self.act("sync")
        original = self.rows()[0]
        for field, value in [
            ("starred", True),
            ("alias", "支付 100%"),
            ("pinned", True),
        ]:
            self.act(
                "label",
                id=self.uid,
                signature=original["signature"],
                field=field,
                value=value,
            )
        self.act("backup")
        self.act("sync")
        self.assertEqual(
            viewer.query(self.db, "/sessions", {"q": "100%"}, "test")[0]["alias"],
            "支付 100%",
        )
        self.assertIn(
            "界面测试",
            viewer.query(self.db, "/sessions", {"q": "测试"}, "test")[0]["snippet"],
        )
        self.act("trash", rows=[original])
        self.assertEqual(self.rows(True)[0]["pinned"], 1)
        self.act("recover", rows=[original], trash=True)
        self.act(
            "label",
            id=self.uid,
            signature=original["signature"],
            field="alias",
            value="",
        )
        self.assertIsNone(self.rows()[0]["alias"])
        self.act("restore", name=manage.backups(self.home)[0], confirm="恢复")
        self.assertEqual(self.rows()[0]["alias"], "支付 100%")
        self.act("delete", rows=[original], confirm="删除 1")
        self.assertFalse(self.db.execute("select * from labels").fetchall())

    def test_detect_export(self):
        import io
        import zipfile

        from archive_desk.services import collection

        for i in range(3):
            with self.db:
                self.db.execute(
                    "INSERT INTO tasks VALUES(?,?,?,?,?,?,?,?)",
                    (str(i), "../a", "../x", "", str(i), None, "", "v"),
                )
                self.db.execute(
                    "INSERT INTO entries VALUES(?,?,?,?,?)",
                    (str(i), 1, None, "user", "重复" if i else "![坏图](/no.png)"),
                )
        self.assertEqual(
            len(collection.inspect_archive(self.db, "duplicates")["groups"][0]), 2
        )
        self.assertEqual(
            len(collection.inspect_archive(self.db, "images")["issues"]), 1
        )
        self.act("trash", rows=[self.rows()[0]])
        with closing(sources.readonly(self.path)) as db:
            db.row_factory = sqlite3.Row
            data, _ = collection.export(db, {"format": "zip"})
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                self.assertEqual(len(z.namelist()), 3)
                self.assertEqual(len(set(z.namelist())), 3)
                self.assertTrue(all(".." not in Path(n).parts for n in z.namelist()))
                self.assertIsNone(z.testzip())

    def test_collect_only_explicit(self):
        from archive_desk.services import collection

        folder = self.home / ".claude/projects/demo"
        folder.mkdir(parents=True)
        for stem in ("a", "b"):
            (folder / (stem + ".jsonl")).write_text(
                '{"type":"user","message":{"role":"user","content":"hello"}}\n'
            )
        self.assertEqual(len(collection.candidates(self.db, self.home)["rows"]), 2)
        result = self.act("collect", ids=["claude:a", "claude:unknown"])
        self.assertEqual(len(result["failed"]), 1)
        self.assertEqual([r["id"] for r in self.rows()], ["claude:a"])
        self.assertEqual(len(collection.candidates(self.db, self.home)["rows"]), 1)

    @unittest.skipUnless(shutil.which("zstd"), "requires zstd")
    def test_auto_other_clients(self):
        for source in ("cursor", "opencode", "dsh", "workbuddy"):
            desk.automatic(self.db, self.home, source, True)
        cursor = self.home / ".cursor/projects/demo/agent-transcripts/c.jsonl"
        cursor.parent.mkdir(parents=True)
        cursor.write_text('{"role":"assistant","message":{"content":"hello"}}\n')
        work = self.home / ".workbuddy-ai/projects/demo/w.jsonl"
        work.parent.mkdir(parents=True)
        work.write_text('{"type":"message","role":"user","content":"hello"}\n')
        with closing(sqlite3.connect(sources.OPEN)) as conn:
            conn.executescript("""CREATE TABLE session(id PRIMARY KEY,directory,title,time_created,time_updated INTEGER,time_archived,parent_id);
            CREATE TABLE message(id PRIMARY KEY,session_id,data);
            CREATE TABLE part(id,message_id,session_id,time_created,data);
            INSERT INTO session VALUES('a','demo','test',1700000000,1700000001,NULL,NULL);
            INSERT INTO message VALUES('m','a','{"role":"user"}');
            INSERT INTO part VALUES('p','m','a',1700000000,'{"type":"text","text":"find"}');""")
        path = self.home / ".dsh/sessions/demo/d/session.v1.jsonl.zstd"
        path.parent.mkdir(parents=True)
        subprocess.run(
            ["zstd", "-q", "-o", str(path)],
            input=b'{"type":"session","id":"d","cwd":"demo","createdAt":1700000000000}\n{"type":"user/message","time":1700000000000,"data":{"role":"user","source":{"kind":"user"},"content":"hello"}}\n',
            check=True,
        )
        self.act("sync")
        self.assertEqual(
            {r["id"] for r in self.rows()},
            {"cursor:c", "opencode:a", "dsh:d", "workbuddy:w"},
        )
        self.act("sync")
        self.assertEqual(len(self.rows()), 4)

    def test_inspection_rejects_changed_session(self):
        from archive_desk.services import collection

        folder = self.home / "inbox/demo"
        folder.mkdir(parents=True)
        for stem in ("one", "two"):
            (folder / (stem + ".jsonl")).write_text(
                '{"role":"user","content":"same"}\n'
            )
        self.act("sync")
        row = collection.inspect_archive(self.db, "duplicates")["groups"][0][0]
        with self.db:
            self.db.execute(
                "UPDATE tasks SET signature='changed' WHERE id=?", (row["id"],)
            )
        result = self.act("delete", rows=[row], confirm="删除 1")
        self.assertEqual(result["failed"][0]["id"], row["id"])
        self.assertEqual(len(list(folder.glob("*.jsonl"))), 2)
        self.assertEqual(len(self.rows()), 2)

    def test_connect_history_once(self):
        self.act("clients", clients=[])
        path = self.codex()
        live = self.root / "sessions/2026/10/07" / path.name
        live.parent.mkdir(parents=True)
        path.rename(live)
        self.state.execute(
            "UPDATE threads SET archived=0, archived_at=NULL, rollout_path=?",
            (str(live),),
        )
        self.state.commit()
        folder = self.home / ".claude/projects/demo"
        folder.mkdir(parents=True)
        text = '{"type":"user","message":{"role":"user","content":"a"}}\n'
        (folder / "one.jsonl").write_text(text)
        self.assertEqual(self.act("clients", clients=["claude"])["added"], 1)
        (folder / "two.jsonl").write_text(text)
        self.assertEqual(self.act("clients", clients=["claude"])["added"], 0)
        self.assertEqual(self.act("clients", clients=["claude", "codex"])["added"], 1)
        self.act("sync")
        self.assertEqual(len(self.rows()), 2)
        self.assertFalse(manage.overview(self.db, self.path)["automatic"])
        self.assertTrue(live.is_file())
        self.assertEqual(
            self.state.execute("SELECT archived FROM threads").fetchone()[0], 0
        )

    def test_client_scope_and_dismiss(self):
        from archive_desk.services import collection

        folder = self.home / ".claude/projects/demo"
        folder.mkdir(parents=True)
        path = folder / "one.jsonl"
        text = '{"type":"user","message":{"role":"user","content":"a"}}\n'
        self.act("clients", clients=[])
        self.assertFalse(collection.candidates(self.db, self.home)["rows"])
        self.act("clients", clients=["claude"])
        path.write_text(text)
        self.act("automatic", source="claude", enabled=True)
        row = collection.candidates(self.db, self.home)["rows"][0]
        self.act("dismiss", rows=[row])
        path.write_text(text * 2)
        self.act("sync")
        self.assertFalse(self.rows())
        self.assertTrue(self.act("collect", ids=[row["id"]])["failed"])
        self.assertTrue(path.exists())
        self.act("reinstate", rows=[row])
        with self.assertRaises(ValueError):
            self.act("purge", rows=[row])
        self.assertTrue(self.act("purge", rows=[row], confirm="删除来源 1")["failed"])
        self.assertTrue(path.exists())
        self.act("sync")
        self.assertEqual(len(self.rows()), 1)
        self.assertTrue(self.act("purge", rows=[row], confirm="删除来源 1")["failed"])
        self.act("clients", clients=[])
        self.assertFalse(manage.overview(self.db, self.path)["automatic"])
        self.assertTrue(path.exists())

    def test_purge_cursor_headers(self):
        from archive_desk.services import collection

        ws = sources.CURSOR / "workspaceStorage/demo/state.vscdb"
        ws.parent.mkdir(parents=True)
        data = {
            "allComposers": [
                {"composerId": key, "isArchived": False} for key in ["a", "ab", "b"]
            ]
        }
        with closing(sqlite3.connect(ws)) as conn:
            conn.execute("CREATE TABLE ItemTable(key,value)")
            conn.execute(
                "INSERT INTO ItemTable VALUES('composer.composerData',?)",
                (json.dumps(data),),
            )
            conn.commit()
        path = sources.CURSOR / "globalStorage/state.vscdb"
        path.parent.mkdir(parents=True)
        with closing(sqlite3.connect(path)) as conn:
            conn.execute("CREATE TABLE cursorDiskKV(key TEXT PRIMARY KEY,value)")
            conn.executemany(
                "INSERT INTO cursorDiskKV VALUES(?,'{}')",
                [(k,) for k in ("bubbleId:a:one", "bubbleId:ab:two", "composerData:a")],
            )
            conn.commit()
            rows = [
                row
                for row in collection.candidates(self.db, self.home)["rows"]
                if row["id"] != "cursor:ab"
            ]
            self.assertEqual(len(rows), 2)
            self.assertEqual(
                self.act("purge", rows=rows, confirm="删除来源 2")["failed"], []
            )
            self.assertEqual(
                conn.execute("SELECT key FROM cursorDiskKV").fetchall(),
                [("bubbleId:ab:two",)],
            )
        self.assertEqual(
            [r["id"] for r in collection.candidates(self.db, self.home)["rows"]],
            ["cursor:ab"],
        )
