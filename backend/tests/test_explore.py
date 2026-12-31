"""Exercise the new index, ACL-neutral search and versioned writes in an isolated library."""

import sqlite3
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from archive_desk.db.schema import schema
from archive_desk.services import catalog, explore, insights, retrieval


class ExploreTest(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.row_factory = sqlite3.Row
        schema(self.db)
        for i in range(3):
            uid = f"demo:{i}"
            self.db.execute(
                "INSERT INTO tasks VALUES(?,?,?,?,'2026-04-03','feat','demo','a')",
                (uid, f"/repo/{i}", f"测试{i}", f"2026-02-0{3 - i}"),
            )
            self.db.execute(
                "INSERT INTO entries VALUES(?,1,'2026-03-01','user',?)",
                (uid, "支付 GET /api/pay ABC-23" if i < 2 else "构建 Error"),
            )
            self.db.execute(
                "INSERT INTO entries VALUES(?,2,'2026-03-02','assistant',?)",
                (uid, "commit abcdef1 EACCES function demo() src/app.ts image.png"),
            )
        retrieval.refresh(self.db)
        self.rows = [{"id": "demo:0", "signature": "a"}]

    def find(self, **args):
        return explore.search(self.db, args)["rows"]

    def test_evidence(self):
        for field, q in [
            ("接口", "/api/pay"),
            ("工单", "ABC-23"),
            ("符号", "demo"),
            ("提交", "abcdef1"),
            ("附件", "image.png"),
            ("错误", "EACCES"),
        ]:
            hit = self.find(q=q, field=field)[0]
            self.assertIn(hit["line"], (1, 2))
        self.assertEqual(len(self.find(related="demo:0")), 2)
        self.assertEqual(self.find(timeline=True)[0]["id"], "demo:2")
        self.assertEqual(
            len(self.find(q="支付", field="提问", date="消息", end="2026-03-01")), 2
        )
        self.assertFalse(self.find(q="支付", field="回答"))
        self.assertLessEqual(
            explore.context(self.db, {"budget": 300})["characters"], 300
        )
        self.assertTrue(self.find(q="支付失败", vector=True))
        self.assertEqual(catalog.facets(self.db)["indexed"], 3)

    def test_group_preserves_sources(self):
        hits = self.find(q="支付", field="提问", group=True)
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["also"][0]["id"], "demo:1")
        self.assertEqual(hits[0]["also"][0]["line"], 1)

    def test_scope_and_lock(self):
        card = {
            "kind": "逻辑项目",
            "title": "应用",
            "status": "当前有效",
            "paths": ["/repo/0", "/repo/1"],
            "aliases": ["示例"],
            "body": "",
            "ids": [],
        }
        key = catalog.save(self.db, {"card": card})["key"]
        self.assertEqual(len(self.find(project="示例")), 2)
        with self.assertRaises(ValueError):
            catalog.save(self.db, {"card": {**card, "key": key, "revision": 0}})
        catalog.classify(
            self.db, {"rows": self.rows, "category": "开发", "tags": ["客户端"]}
        )
        insights.save(
            self.db,
            {
                **self.rows[0],
                "note": {
                    "summary": "自定义摘要",
                    "keywords": ["演示"],
                    "category": "其他",
                    "files": [],
                    "facts": [],
                    "tags": [],
                    "conclusion": "已验证",
                },
            },
        )
        self.assertEqual(len(self.find(q="已验证", category="开发", tag="客户端")), 1)
        self.assertEqual(insights.report(self.db, {"category": "开发"})["total"], 1)
        self.assertEqual(len(self.find(category="其他")), 0)
        catalog.classify(self.db, {"rows": self.rows, "unlock": True})
        self.assertEqual(len(self.find(category="其他")), 1)
        self.db.execute("UPDATE tasks SET signature='b' WHERE id='demo:0'")
        self.db.commit()
        with self.assertRaises(ValueError):
            catalog.classify(self.db, {"rows": self.rows, "category": "旧版本"})
        retrieval.refresh(self.db)
        self.assertEqual(len(self.find(category="其他")), 0)
        self.assertEqual(catalog.facets(self.db)["indexed"], 3)
