import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[2] / "backend/bin"


class RetrievalTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.env = dict(
            os.environ, HOME=str(self.root), CODEX_HOME=str(self.root / ".codex")
        )
        self.lib = self.root / "library"
        self.cli("setup", "--name", "demo", "--directory", self.lib, "--clients")
        self.cli("alias", "demo-app", "示例 H5", "示例")
        self.question = "示例h5 信息变更"

    def cli(self, *args):
        return json.loads(
            subprocess.check_output(
                [sys.executable, SCRIPTS / "desk.py", *args], env=self.env
            )
        )

    def mcp(self, **params):
        req = {
            "jsonrpc": "2.0",
            "method": "tools/call",
            "id": 1,
            "params": {"name": "archive_search", "arguments": params},
        }
        out = subprocess.check_output(
            [sys.executable, SCRIPTS / "mcp_server.py"],
            env=self.env,
            input=json.dumps(req) + "\n",
            text=True,
        )
        result = json.loads(out)["result"]
        self.assertFalse(result.get("isError"), result)
        return json.loads(result["content"][0]["text"])

    def write(self, name, *texts, project="/work/demo-app"):
        path = self.lib / "inbox" / "fixture" / (name + ".jsonl")
        path.parent.mkdir(exist_ok=True)
        path.write_text(
            "".join(
                json.dumps(
                    {
                        "project": project,
                        "timestamp": f"2026-10-0{i + 1}T12:00:00",
                        "role": "assistant" if i % 2 else "user",
                        "content": body,
                    }
                )
                + "\n"
                for i, body in enumerate(texts)
            )
        )

    def test_explore_cli(self):
        self.write("a", "做信息变更", "已修改")
        result = self.cli("search", "--explore", "信息变更", "--field", "提问")
        self.assertEqual(result["total"], 1)

    def test_layers_and_alias(self):
        for name in ("a", "b"):
            self.write(
                name,
                "做信息变更",
                "已修改 [详情](src/detail.vue#L42)",
                "提交",
                "提交：abcdef1",
                "登录权限",
                "参考信息变更页面 src/login.js:99",
            )
        self.write("c", "信息变更", project="/work/unrelated")
        self.write("d", "商家资料修改", "修改了 src/other.js")
        summary = self.cli("search", "--question", self.question)
        self.assertEqual(summary["total"], 4)
        # All matches keep their origin, including identical texts and references.
        self.assertEqual({r["match"] for r in summary["tasks"]}, {"direct"})
        self.assertEqual(len({(r["id"], r["first"]) for r in summary["tasks"]}), 4)
        self.assertTrue(all("信息" in r["matched_terms"] for r in summary["tasks"]))
        self.assertEqual(
            self.mcp(question=self.question, limit=2, result_skip=2)["tasks"],
            summary["tasks"][2:],
        )
        task = summary["tasks"][0]
        self.assertNotIn("files", task)
        self.assertEqual((task["first"], task["last"]), (1, 2))
        self.assertEqual(self.mcp(question=self.question)["tasks"], summary["tasks"])
        detail = self.mcp(
            question=self.question, stage="evidence", id=task["id"], turn=1
        )["tasks"][0]
        self.assertEqual(
            detail["files"],
            [
                {
                    "path": "/work/demo-app/src/detail.vue",
                    "line": 42,
                    "role": "assistant",
                    "evidence_line": 2,
                }
            ],
        )
        self.assertEqual(detail["commit_mentions"], {})
        follow = self.mcp(question="提交", stage="evidence", id=task["id"], turn=3)[
            "tasks"
        ][0]
        self.assertEqual(follow["commit_mentions"], {"abcdef1": 4})
        self.assertEqual(
            self.mcp(id=task["id"], line=2)["tasks"][0]["evidence"][0]["line"], 2
        )
        self.assertEqual(
            self.mcp(question=self.question, end="2026-10-01")["tasks"][0]["summary"],
            "",
        )
        self.assertEqual(self.mcp(question=self.question, source="other")["total"], 0)
        self.assertEqual(
            self.cli("search", "信息变更", "--project", "示例")["total"], 2
        )

    def test_index_update_and_legacy(self):
        self.write("a", "退款异常", "payment_status 字段")
        self.cli("sync")
        self.assertEqual(self.mcp(question="退钱报错")["total"], 0)
        self.assertEqual(self.mcp(question="退款异常")["total"], 1)
        self.assertEqual(self.mcp(question="payment_status")["total"], 1)
        self.write("a", "发票打印功能")
        self.cli("sync")
        self.assertEqual(self.mcp(question="退款异常")["total"], 0)
        self.assertEqual(self.mcp(question="发票打印")["total"], 1)
        with closing(sqlite3.connect(self.lib / "archive-desk.sqlite3")) as db, db:
            db.execute("DELETE FROM entries")
        self.assertEqual(self.cli("index")["turns"], 0)
        self.assertEqual(self.mcp(question="发票打印")["total"], 0)

    def test_source(self):
        def git(*args):
            return subprocess.check_output(
                [
                    "git",
                    "-C",
                    self.root,
                    "-c",
                    "user.name=Test",
                    "-c",
                    "user.email=test@example.invalid",
                    *args,
                ],
                text=True,
            ).strip()

        git("init", "-q")
        code = self.root / "源 文件.py"
        code.write_text("one\ntwo\n")
        git("add", code.name)
        git("commit", "-qm", "初始")
        code.write_text("two\n")
        git("commit", "-qam", "信息变更")
        cmd = ("source", "--repo", self.root)
        sha = self.cli(*cmd, "--keyword", "信息变更")["commits"][0]["commit"]
        result = self.cli(*cmd, "--commit", sha)["files"][0]
        self.assertEqual(result["path"], code.name)
        self.assertEqual(
            result["changes"], [{"old_line": 1, "line": None, "removed": 1, "added": 0}]
        )

    def test_learn_identifier(self):
        self.write("a", "收银台", "调用 checkoutEntry")
        self.write("b", "收银台入口", "校验 checkoutEntry")
        self.write("c", "checkoutEntry", "修复空白页面")
        self.cli("sync")
        result = self.mcp(question="收银台")
        self.assertEqual(result["total"], 3)
        related = result["tasks"][-1]
        self.assertEqual(related["match"], "related")
        self.assertEqual(related["related_identifiers"], ["checkoutentry"])

    def test_existing_snapshot_and_recovery(self):
        # Recreate a pre-index library, including a Codex patch with no source line.
        self.write("a", "商户信息变更", "修改完成")
        self.cli("sync")
        with closing(sqlite3.connect(self.lib / "archive-desk.sqlite3")) as db, db:
            db.executescript("""
                DROP TRIGGER turn_insert;
                DROP TRIGGER turn_delete;
                DROP TRIGGER turn_cleanup;
                DROP TABLE term_stats;
                DROP TABLE turn_terms;
                DROP TABLE dirty_turns;
                DROP TABLE turns;
                INSERT INTO entries SELECT id,3,NULL,'patch_attempt','*** Update File: src/pay.ts' FROM tasks;
            """)
        self.assertEqual(self.mcp(words=["信息变更"])["total"], 1)
        self.assertEqual(self.cli("index")["turns"], 1)
        item = self.mcp(question=self.question, stage="evidence")["tasks"][0]
        self.assertIsNone(item["files"][0]["line"])
        self.assertEqual(item["files"][0]["role"], "patch_attempt")
        with closing(sqlite3.connect(self.lib / "archive-desk.sqlite3")) as db, db:
            db.executescript("""
                INSERT INTO bin_entries SELECT * FROM entries;
                DELETE FROM entries;
                INSERT INTO bin_tasks SELECT * FROM tasks;
                DELETE FROM tasks;
            """)
        self.assertEqual(self.cli("index")["turns"], 0)
        self.assertEqual(self.mcp(question=self.question)["total"], 0)
        with closing(sqlite3.connect(self.lib / "archive-desk.sqlite3")) as db, db:
            db.executescript("""
                INSERT INTO tasks SELECT * FROM bin_tasks;
                INSERT INTO entries SELECT * FROM bin_entries;
            """)
        self.assertEqual(self.cli("index")["turns"], 1)
        self.assertEqual(self.mcp(question=self.question)["total"], 1)
