"""Exercise the actual JSON-RPC transport with an isolated local library."""

import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[2] / "plugins/archive-desk"


class ProtocolTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.library = self.root / "知识库"
        self.env = dict(
            os.environ,
            HOME=str(self.root),
            USERPROFILE=str(self.root),
            CODEX_HOME=str(self.root / ".codex"),
            APPDATA=str(self.root / "roaming"),
            LOCALAPPDATA=str(self.root / "local"),
            PYTHONUTF8="1",
        )
        self.seq = 0
        self.start()

    def start(self, full=True):
        config = json.loads((PLUGIN / ".mcp.json").read_text())["mcpServers"][
            "archive-desk"
        ]
        args = config["args"] if full else config["args"][:-1]
        self.server = subprocess.Popen(
            [sys.executable, *args],
            env=self.env,
            cwd=PLUGIN / config["cwd"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            encoding="utf-8",
        )
        self.addCleanup(self.stop, self.server)
        response = self.request("initialize", protocolVersion="2025-11-25")
        self.assertEqual(response["result"]["protocolVersion"], "2025-11-25")
        self.server.stdin.write(
            '{"jsonrpc":"2.0","method":"notifications/initialized"}\n'
        )

    def stop(self, server):
        server.stdin.close()
        self.assertEqual(server.wait(timeout=10), 0)
        server.stdout.close()

    def request(self, method, **params):
        self.seq += 1
        payload = {"jsonrpc": "2.0", "method": method, "id": self.seq, "params": params}
        self.server.stdin.write(json.dumps(payload) + "\n")
        self.server.stdin.flush()
        result = json.loads(self.server.stdout.readline())
        self.assertEqual(result["id"], self.seq)
        return result

    def call(self, tool, fail=False, **args):
        result = self.request("tools/call", name="archive_" + tool, arguments=args)[
            "result"
        ]
        if fail:
            self.assertTrue(result["isError"])
            return result
        self.assertFalse(result.get("isError"), result)
        if tool == "picture":
            return result["content"][0]
        data = result["structuredContent"]
        self.assertEqual(data, json.loads(result["content"][0]["text"]))
        return data

    def confirmed(self, tool, **args):
        preview = self.call(tool, **args)
        self.assertTrue(preview["confirmation_required"])
        return self.call(
            tool, **args, confirm=preview["confirm"], token=preview["token"]
        )

    def setup_library(self):
        self.confirmed(
            "setup", name="临时库", directory=str(self.library), clients=["claude"]
        )
        self.assertEqual(self.call("library")["name"], "临时库")

    def test_upload_protocol(self):
        self.setup_library()
        doc = self.confirmed(
            "write_document", name="外部.md", content="资料内容" * 7000
        )
        self.assertNotIn("ticket", self.call("next_task"))
        # 模拟网页已针对这一版本发放票据，验证真正的 stdio 请求和回执。
        with sqlite3.connect(self.library / ".uploads" / "queue.sqlite3") as queue:
            queue.execute(
                "INSERT INTO requests VALUES(?,?,?)",
                (doc["id"], "approved", 4102444800),
            )
        queue.close()
        ticket = self.call("next_task")["ticket"]
        self.call("upload_read", ticket="invalid", fail=True)
        self.call("upload_read", ticket=ticket, skip=3, fail=True)
        page = self.call("upload_read", ticket=ticket)
        self.assertEqual(page["next"], 3)
        note = {
            "summary": "摘要",
            "category": "资料",
            "keywords": [],
            "tags": [],
            "files": [],
            "conclusion": "结论",
            "facts": [],
            "review": {
                "decision": "保留",
                "confidence": 95,
                "reason": "有用",
                "flags": [],
            },
        }
        self.call("upload_result", ticket=ticket, note=note, fail=True)
        self.assertIsNone(self.call("upload_read", ticket=ticket, skip=3)["next"])
        self.call("upload_result", ticket=ticket, note=note)
        self.call("upload_result", ticket=ticket, note=note, fail=True)
        self.assertNotIn("ticket", self.call("next_task"))

    def test_queue_handoff_protocol(self):
        self.setup_library()
        doc = self.confirmed("write_document", name="队列.md", content="上传资料")
        with sqlite3.connect(self.library / ".uploads" / "queue.sqlite3") as db:
            db.execute(
                "INSERT INTO requests VALUES(?,?,?)",
                (doc["id"], "upload-ticket", 4102444800),
            )
        db.close()
        with sqlite3.connect(self.library / "archive-desk.sqlite3") as db:
            db.execute(
                "INSERT INTO queue_handoffs VALUES(?,?,1,'upload',0,4102444800,0)",
                (
                    hashlib.sha256(b"upload-ticket").hexdigest(),
                    hashlib.sha256(b"batch").hexdigest(),
                ),
            )
        db.close()
        self.assertNotIn("ticket", self.call("next_task"))
        item = self.call("next_task", queue="batch")
        self.assertEqual(item["ticket"], "upload-ticket")
        self.assertIn("archive_upload_read", item["instruction"])
        self.assertTrue(self.call("next_task", queue="batch")["blocked"])

    def test_manifest_and_access(self):
        spec = json.loads((PLUGIN / "mcp.json").read_text())["mcpServers"][
            "archive-desk"
        ]
        self.assertEqual(spec["type"], "stdio")
        self.assertTrue((PLUGIN / spec["args"][-2]).is_file())
        tools = self.request("tools/list")["result"]["tools"]
        self.assertEqual(len({t["name"] for t in tools}), 81)
        self.assertTrue(
            all(not t["inputSchema"]["additionalProperties"] for t in tools)
        )
        self.assertTrue(self.call("info")["setup_required"])
        self.assertIn("kiro", self.call("detect_plan")["clients"])
        self.assertEqual(self.call("survey", complete=True, clients=[])["method"], "ai")
        self.assertEqual(self.call("detect", local=True)["method"], "local")
        self.assertTrue(self.call("update")["confirmation_required"])
        self.call("label", fail=True, id="a", field="starred", value=True)
        self.call("sync", fail=True, action="delete")
        self.call("messages", fail=True, id="demo", skip=True)
        self.assertEqual(self.request("ping")["result"], {})
        self.start(full=False)
        self.assertEqual(
            [t["name"] for t in self.request("tools/list")["result"]["tools"]],
            ["archive_search"],
        )
        self.assertIn(
            "error", self.request("tools/call", name="archive_sync", arguments={})
        )

    def test_project_chinese_names(self):
        self.setup_library()
        folder = self.library / "inbox" / "fixture"
        folder.mkdir(parents=True, exist_ok=True)
        for i in range(3):
            (folder / f"{i}.jsonl").write_text(
                json.dumps(
                    {
                        "project": f"/work/app{i}",
                        "role": "user",
                        "content": "支付修复",
                        "timestamp": "2026-10-01T12:00:00",
                    }
                )
                + "\n"
            )
        self.call("sync")
        changes = [
            {"project": f"/work/app{i}", "previous": "", "chineseName": "应用 H5"}
            for i in range(2)
        ]
        self.assertTrue(
            self.call("project_names", changes=changes)["confirmation_required"]
        )
        self.assertNotIn("chineseNames", self.call("library"))
        self.confirmed("project_names", changes=changes)
        self.assertEqual(len(self.call("library")["chineseNames"]), 2)
        self.assertEqual(
            self.call("search", category="待 AI 分类", excerpts=0)["total"], 3
        )
        self.assertEqual(
            self.call("search", question="应用 H5 支付", category="待 AI 分类")[
                "total"
            ],
            2,
        )
        self.assertEqual(
            self.call("search", category="后台开发", words=["支付"])["total"], 0
        )
        self.assertEqual(self.call("sessions", project="应用h5")["total"], 2)
        self.assertEqual(self.call("insights", project="应用 H5")["total"], 2)
        for params in (
            {"question": "应用h5 支付修复"},
            {"project": "应用 H5", "words": ["支付"]},
        ):
            result = self.call("search", **params)
            self.assertEqual(result["total"], 2)
            self.assertEqual(result["tasks"][0]["chineseName"], "应用 H5")
        self.assertEqual(
            self.call("search", project="/work/app0", question="应用 H5 支付修复")[
                "total"
            ],
            1,
        )

        item = self.call("sessions", project="/work/app0")["rows"][0]
        self.call(
            "annotate",
            id=item["id"],
            signature=item["signature"],
            note={
                "summary": "支付修复",
                "category": "前端构建排障",
                "keywords": [],
                "files": [],
                "facts": [],
                "tags": [],
                "conclusion": "",
            },
        )
        result = self.call(
            "search", category="前端构建排障", project="应用 H5", question="支付修复"
        )
        self.assertEqual(result["total"], 1)
        self.assertEqual(result["tasks"][0]["id"], item["id"])
        self.assertEqual(
            self.call("search", category="待 AI 分类", excerpts=0)["total"], 2
        )
        stale = [dict(changes[0], previous="应用 H5", chineseName="更新"), changes[1]]
        preview = self.call("project_names", changes=stale)
        self.call(
            "project_names",
            changes=stale,
            confirm=preview["confirm"],
            token=preview["token"],
            fail=True,
        )
        self.assertEqual(self.call("library")["chineseNames"]["/work/app0"], "应用 H5")

        filters = {"category": "前端构建排障", "project": "应用 H5", "q": "支付"}
        self.assertEqual(self.call("search", filters=filters)["total"], 1)
        self.assertEqual(self.call("context", **filters)["total"], 1)
        self.assertEqual(self.call("facets")["indexed"], 3)
        self.confirmed(
            "classify",
            rows=[{"id": item["id"], "signature": item["signature"]}],
            category="排障",
            tags=["支付"],
        )
        self.assertEqual(self.call("timeline", tag="支付")["total"], 1)
        self.confirmed(
            "save_card",
            card={
                "title": "支付处理",
                "kind": "专题",
                "status": "待验证",
                "body": "检查",
                "ids": [item["id"]],
                "paths": [],
                "aliases": [],
            },
        )
        self.assertEqual(self.call("topics")["total"], 1)
        self.confirmed(
            "save_card",
            card={
                "title": "发布前检查",
                "kind": "选题标准",
                "evidence": [
                    {"id": item["id"], "signature": item["signature"], "line": 1}
                ],
                "status": "当前有效",
                "body": "先核对采访授权",
                "ids": [item["id"]],
                "paths": [],
                "aliases": [],
            },
        )
        self.assertIn(["选题标准", 1], self.call("facets")["groups"]["知识类型"])
        for tool in ("rules", "cards"):
            self.assertEqual(self.call(tool, kind="选题标准")["total"], 1)
        self.assertFalse(
            self.call("cards", kind="选题标准")["rows"][0]["timeline"][0]["stale"]
        )
        self.assertEqual(self.call("rules")["total"], 0)
        self.assertEqual(self.call("search", filters={"kind": "选题标准"})["total"], 1)
        self.assertEqual(self.call("jobs")["rows"], [])
        self.start(full=False)
        self.assertEqual(self.call("search", filters={"category": "排障"})["total"], 1)

    def test_review_then_delete_selected(self):
        self.setup_library()
        project = self.root / ".claude/projects/demo"
        project.mkdir(parents=True)
        for name, text in [("a", "你好"), ("b", "测试"), ("c", "业务需求" * 80)]:
            (project / (name + ".jsonl")).write_text(
                json.dumps(
                    {"type": "user", "message": {"role": "user", "content": text}}
                )
                + "\n"
            )
        ids = [r["id"] for r in self.call("candidates")["rows"]]
        self.assertEqual(self.call("collect", ids=ids)["collected"], 3)
        self.assertEqual(self.call("review")["total"], 3)
        first = self.call("review", scope="short", source="claude", limit=1)
        self.assertEqual(first["total"], 2)
        (row,) = first["rows"]
        self.assertEqual(row["reason"], "未见助手回复")
        self.assertIn(row["samples"][0]["excerpt"], ["你好", "测试"])
        self.assertNotEqual(
            self.call("review", scope="short", skip=1)["rows"][0]["id"], row["id"]
        )
        self.assertEqual(self.call("review", project="other")["total"], 0)
        self.assertEqual(self.call("review", source="codex")["total"], 0)
        self.assertEqual(self.call("review", end="1900-01-01")["total"], 0)
        self.call("review", scope="delete", fail=True)
        target = {k: row[k] for k in ("id", "signature")}
        self.call("label", field="starred", value=True, **target)
        self.assertEqual(self.call("review", scope="short")["total"], 1)
        self.assertEqual(self.call("review", scope="all")["total"], 3)
        self.call("trash", rows=[target])
        self.assertEqual(self.call("review", scope="all")["total"], 2)
        other = self.call("review", scope="short")["rows"][0]
        rows = [{k: other[k] for k in ("id", "signature")}]
        preview = self.call("delete", rows=rows)
        self.assertEqual(preview["confirm"], "删除 1")
        self.call(
            "delete", rows=rows, confirm="删除 2", token=preview["token"], fail=True
        )
        self.assertEqual(len(list(project.glob("*.jsonl"))), 3)
        self.assertEqual(self.confirmed("delete", rows=rows)["failed"], [])
        self.assertEqual(len(list(project.glob("*.jsonl"))), 2)
        self.assertEqual(self.call("review", scope="short")["total"], 0)
        self.assertEqual(self.call("sessions", trash=True)["total"], 1)

    def test_paragraph_review_is_advice(self):
        self.setup_library()
        folder = self.library / "inbox" / "sample"
        folder.mkdir(parents=True, exist_ok=True)
        body = "需要保留\n\n可以删减"
        (folder / "parts.jsonl").write_text(
            json.dumps({"role": "user", "content": body}) + "\n"
        )
        self.call("sync")
        item = self.call("insights", deep=True)
        row = {k: item[k] for k in ("id", "signature")}
        review = {
            "decision": "保留",
            "reason": "含结论",
            "flags": [],
            "confidence": 92,
            "paragraphs": [{"line": 1, "part": 2, "reason": "重复"}],
        }
        self.call("annotate", **row, note={"review": review})
        self.assertEqual(self.call("messages", id=row["id"])["rows"][0]["body"], body)
        self.assertEqual(self.call("review", scope="smart")["total"], 1)
        self.assertEqual(
            self.call("review", scope="all")["rows"][0]["review"]["paragraphs"],
            review["paragraphs"],
        )
        self.assertTrue((folder / "parts.jsonl").exists())
        # 网页生成票据，再经真实 stdio 领取和写回，原文始终可检索。
        sys.path.insert(0, str(PLUGIN.parents[1] / "backend/src"))
        self.addCleanup(sys.path.pop, 0)
        from archive_desk.services import cleanup_batches

        db = sqlite3.connect(self.library / "archive-desk.sqlite3")
        self.addCleanup(db.close)
        db.row_factory = sqlite3.Row
        snapshot = cleanup_batches.listing(db)["snapshot"]
        cleanup_batches.begin(db, {"kind": "execute", "snapshot": snapshot})
        ticket = db.execute("SELECT ticket FROM cleanup_batches").fetchone()[0]
        page = self.call("cleanup_page", ticket=ticket)
        self.assertEqual(page["rows"][0]["scope"], "partial")
        out = self.call("cleanup_apply", ticket=ticket, page=page["page"])
        self.assertEqual(out["counts"], {"partial": 1})
        self.call("cleanup_apply", ticket=ticket, page=page["page"], fail=True)
        self.assertEqual(self.call("review", scope="smart")["total"], 0)
        self.assertEqual(self.call("messages", id=row["id"])["rows"][0]["body"], body)

    def test_host_ai_and_preflight(self):
        self.setup_library()
        folder = self.library / "inbox" / "sample"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / "demo.jsonl"
        path.write_text(json.dumps({"role": "user", "content": "放弃任务"}) + "\n")
        self.call("sync")
        self.assertEqual(
            self.call("messages", id="sample:demo", role="user", skip=1, limit=1),
            {"total": 1, "rows": []},
        )
        self.assertEqual(self.call("review", scope="smart")["total"], 0)
        item = self.call("insights", deep=True)
        self.call(
            "feedback",
            kind="health",
            ticket="invalid",
            state="running",
            report="test",
            fail=True,
        )
        target = {k: item[k] for k in ["id", "signature"]}
        note = {
            "summary": "整理示例",
            "category": "技术调研",
            "keywords": ["示例"],
            "files": [],
            "tags": ["示例"],
            "conclusion": "未完成",
            "facts": [{"kind": "技术决策", "line": 99, "text": "暂停"}],
        }
        self.call("annotate", fail=True, **target, note=note)
        note["facts"][0]["line"] = 1
        note["factsTitle"] = "任务暂停的原因"
        note["facts"][0]["kind"] = "暂停原因"
        self.call("annotate", **target, note=note)
        stored = self.call("insights", facts=True)["rows"][0]
        self.assertTrue(stored["ai"])
        self.assertEqual(stored["factsTitle"], note["factsTitle"])
        self.assertEqual(stored["facts"], note["facts"])
        self.assertEqual(
            self.call("search", filters={"field": "知识", "q": note["factsTitle"]})[
                "total"
            ],
            1,
        )
        self.assertEqual(self.call("insights", pending=True)["total"], 0)
        task = self.call("insights", deep=True)
        self.assertEqual(task["id"], item["id"])
        self.assertEqual(task["messages"][0][2], "放弃任务")
        self.call("insights", deep=True, project="other", fail=True)
        note["review"] = {
            "reason": "有排查价值",
            "decision": "保留",
            "confidence": 101,
            "flags": [],
        }
        self.call("annotate", fail=True, **target, note={"review": note["review"]})
        note["review"]["confidence"] = 92
        self.call("annotate", **target, note={"review": note["review"]})
        self.assertEqual(self.call("insights", deep=True)["remaining"], 0)
        self.assertEqual(self.call("review", scope="smart")["total"], 0)
        self.assertEqual(self.call("health", sensitive=True)["total"], 0)
        self.assertEqual(self.call("dashboard")["sessions"], 1)
        self.assertEqual(
            self.call("sync")["ai_queue"], {"enabled": False, "pending": 0}
        )
        self.assertEqual(self.call("package", mode="incremental")["count"], 1)
        self.assertEqual(self.call("preflight", rows=[target])["ready"], [item["id"]])
        path.write_text(json.dumps({"role": "user", "content": "改为继续处理"}) + "\n")
        blocked = self.call("delete", rows=[target])
        self.assertNotIn("token", blocked)
        self.assertTrue(blocked["blocked"])
        self.call("sync")
        self.assertEqual(self.call("insights", pending=True)["total"], 1)
        self.call("annotate", fail=True, **target, note={"review": note["review"]})
        self.assertEqual(self.call("insights", deep=True)["remaining"], 1)
        self.assertTrue(path.is_file())

    def test_read_write(self):
        self.setup_library()
        self.call("connect", clients=["claude", "kiro"])
        self.assertIn("kiro", self.call("clients")["connected"])
        self.call("automatic", source="claude", enabled=True)
        self.assertIn("claude", self.call("overview")["automatic"])
        self.call("automatic", source="claude", enabled=False)
        source = self.root / ".claude/projects/demo/a.jsonl"
        source.parent.mkdir(parents=True)
        source.write_text(
            json.dumps(
                {"type": "user", "message": {"role": "user", "content": "测试登录"}}
            )
            + "\n"
        )
        row = self.call("candidates", source="claude")["rows"][0]
        candidate = {k: row[k] for k in ("id", "signature")}
        self.call("dismiss", rows=[candidate])
        self.assertEqual(self.call("candidates", dismissed=True)["total"], 1)
        self.call("reinstate", rows=[candidate])
        uid = self.call("discover", source="claude")["sessions"][0]["id"]
        self.call("select", id=uid)
        self.call("unselect", id=uid)
        self.assertEqual(self.call("collect", ids=[uid])["collected"], 1)
        self.call("index")
        self.assertEqual(self.call("sync")["indexed"], 1)
        self.assertEqual(self.call("messages", id=uid, role="user")["total"], 1)
        self.call("alias", project="demo", names=["示例"])
        self.assertEqual(self.call("aliases")["aliases"]["示例"], "demo")
        self.assertEqual(self.call("search", question="示例登录")["total"], 1)
        self.call("exclude", projects=["demo"])
        self.call("include", projects=["demo"])
        entry = self.call("sessions", q="登录")["rows"][0]
        target = {k: entry[k] for k in ("id", "signature")}
        for field, value in [("alias", "新名称"), ("pinned", True), ("starred", True)]:
            self.call("label", field=field, value=value, **target)
        self.assertEqual(
            self.call("sessions", pinned=True, starred=True)["rows"][0]["alias"],
            "新名称",
        )
        self.call("trash", rows=[target])
        self.assertEqual(self.call("sessions", trash=True)["total"], 1)
        self.call("recover", rows=[target])
        self.assertEqual(self.call("inspect", kind="duplicates")["groups"], [])
        self.call("backup")
        backup = self.call("overview")["backups"][0]
        self.confirmed("restore", name=backup)
        self.confirmed("unarchive", rows=[target])
        self.assertTrue(source.exists())
        self.confirmed("purge", rows=[candidate])
        self.assertFalse(source.exists())

    def test_export_and_confirmation(self):
        self.setup_library()
        mapping = {
            "messages": "items",
            "role": "who",
            "content": "body",
            "user": "me",
            "assistant": "bot",
        }
        file = self.root / "data.json"
        image = self.root / "pic.png"
        image.write_bytes(b"\x89PNG\r\n\x1a\n")
        file.write_text(
            json.dumps(
                {"items": [{"who": "me", "body": "![test](" + str(image) + ")"}]}
            )
        )
        args = {"input": str(file), "source": "demo", "fields": mapping}
        self.assertEqual(self.call("adapt", **args)["messages"], 1)
        self.confirmed("import", **args)
        self.call("sync")
        item = self.call("sessions")["rows"][0]
        uid = item["id"]
        self.assertEqual(
            self.call("picture", id=uid, line=1, src=str(image))["mimeType"],
            "image/png",
        )
        self.assertTrue(zipfile.is_zipfile(self.call("export", format="zip")["path"]))
        for fmt in ("md", "json"):
            self.assertTrue(
                Path(self.call("export", format=fmt, id=uid)["path"]).is_file()
            )
        self.assertEqual(self.call("appearance")["mode"], "system")
        self.call("set_appearance", mode="dark", accent="green")
        self.assertEqual(self.call("appearance")["accent"], "green")
        self.call("set_appearance", mode="bad", accent="green", fail=True)
        rows = [{"id": uid, "signature": item["signature"]}]
        preview = self.call("delete", rows=rows)
        params = {"token": preview["token"], "confirm": preview["confirm"]}
        self.call("delete", rows=rows, trash=True, fail=True, **params)
        self.call("delete", rows=rows, fail=True, **params)
        self.assertEqual(self.call("sessions")["total"], 1)
        self.confirmed("delete", rows=rows)
        self.assertEqual(self.call("sessions")["total"], 0)
        self.assertTrue(file.is_file())
