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

    def test_message_dates_and_vector(self):
        self.assertEqual(
            len(
                self.find(
                    q="测试0",
                    field="标题",
                    date="消息",
                    start="2026-03-01",
                    end="2026-03-02",
                )
            ),
            1,
        )
        self.assertEqual(len(self.find(q="支付失败", field="提问", vector=True)), 2)
        self.assertFalse(
            self.find(q="支付", field="提问", date="消息", start="2026-03-02")
        )

    def test_card_validity(self):
        catalog.save(
            self.db,
            {
                "card": {
                    "kind": "决策",
                    "title": "支付策略",
                    "aliases": ["独家别名"],
                    "ids": ["demo:0"],
                    "paths": [],
                    "body": "旧结论",
                    "status": "当前有效",
                    "evidence": [dict(self.rows[0], line=1)],
                }
            },
        )
        self.assertEqual(len(self.find(q="独家别名", field="知识")), 1)
        c = catalog.cards(self.db)[0]
        self.db.execute("UPDATE tasks SET signature='b' WHERE id='demo:0'")
        self.assertTrue(self.find(q="旧结论")[0]["staleEvidence"])
        self.assertFalse(self.find(q="旧结论", status="当前有效"))
        self.db.execute("DELETE FROM tasks WHERE id='demo:0'")
        catalog.save(self.db, {"card": {**c, "status": "已停用"}})

    def test_card_versions_and_expiration(self):
        note = {
            "title": "旧规则",
            "status": "当前有效",
            "body": "文档",
            "kind": "经验",
            "ids": [],
            "paths": [],
            "aliases": [],
            "validUntil": "2001-01-01",
        }
        key = catalog.save(self.db, {"card": note})["key"]
        self.assertEqual(
            explore.search(self.db, {"status": "当前有效", "q": "旧规则"})["cardTotal"],
            0,
        )
        rule = {
            **note,
            "title": "新规则",
            "validUntil": "",
            "links": [{"key": key, "relation": "替代"}],
        }
        catalog.save(self.db, {"card": rule})
        with self.assertRaises(ValueError):
            catalog.save(self.db, {"card": {**rule, "key": key, "revision": 1}})
        catalog.save(
            self.db, {"card": {**note, "key": key, "revision": 1, "status": "已被替代"}}
        )
        self.assertEqual(
            self.db.execute(
                "SELECT revision FROM card_history WHERE key=?", (key,)
            ).fetchone()[0],
            1,
        )

    def test_domain_notes(self):
        note = {
            "summary": "活动复盘",
            "category": "社群运营",
            "keywords": [],
            "tags": [],
            "files": [],
            "conclusion": "",
            "facts": [{"kind": "报名渠道", "text": "群内报名", "line": 1}],
        }
        for title in ("   ", 123):
            with self.assertRaises(ValueError):
                insights.save(
                    self.db, {**self.rows[0], "note": {**note, "factsTitle": title}}
                )
        insights.save(self.db, {**self.rows[0], "note": note})
        self.assertNotIn(
            "factsTitle", insights.report(self.db, {"facts": True})["rows"][0]
        )
        insights.save(
            self.db,
            {**self.rows[0], "full": True, "note": {**note, "factsTitle": "春季招募"}},
        )
        self.assertEqual(self.find(q="春季招募", field="知识")[0]["id"], "demo:0")
        self.assertEqual(self.find(q="报名渠道", field="知识")[0]["line"], 1)
        self.assertEqual(insights.report(self.db, {"q": "春季招募"})["total"], 1)
        insights.save(
            self.db, {**self.rows[0], "full": True, "note": {**note, "facts": []}}
        )
        self.assertFalse(self.find(q="报名渠道", field="知识"))
        self.assertFalse(self.find(q="春季招募", field="知识"))
        self.assertTrue(self.find(q="/api/pay", field="接口"))

    def test_knowledge_content_search(self):
        self.db.execute("INSERT INTO labels(id,alias) VALUES('demo:0','春季招募')")
        self.db.execute(
            "INSERT INTO archive_options VALUES('project:/repo/0','会员活动')"
        )
        for q in ("summary", "files", "category"):
            self.assertEqual(insights.report(self.db, {"q": q})["total"], 0)
        for q in ("春季招募", "会员活动"):
            self.assertEqual(insights.report(self.db, {"q": q})["total"], 1)
        for i in range(2):
            note = {
                "aiTitle": "采访安排",
                "summary": "复盘",
                "category": "活动",
                "files": [],
                "tags": [],
                "keywords": [],
                "conclusion": "",
                "facts": [
                    {"kind": "分工", "group": "人员安排", "text": "轮班", "line": 1}
                ],
            }
            insights.save(self.db, {"id": f"demo:{i}", "signature": "a", "note": note})
        self.assertEqual(insights.report(self.db, {"q": "人员安排"})["total"], 2)
        self.assertEqual(self.find(q="采访安排")[0]["aiTitle"], "采访安排")
        self.assertIn("人员安排", self.find(related="demo:0")[0]["shared"])
        catalog.save(
            self.db,
            {
                "card": {
                    "kind": "长期记忆",
                    "title": "采访偏好",
                    "status": "当前有效",
                    "body": "上午",
                    "ids": [],
                    "paths": [],
                    "aliases": [],
                }
            },
        )
        self.assertEqual(
            explore.context(self.db, {"q": "采访偏好"})["cards"][0]["title"], "采访偏好"
        )
        self.assertEqual(explore.search(self.db, {"q": "采访偏好"})["cardTotal"], 1)
        self.assertEqual(
            explore.search(self.db, {"q": "采访偏好", "project": "/repo/0"})[
                "cardTotal"
            ],
            0,
        )

    def test_memory_timeline(self):
        refs = [{**self.rows[0], "line": n} for n in [2, 1]]
        card = {
            "kind": "长期记忆",
            "title": "发布偏好",
            "status": "当前有效",
            "body": "上午",
            "ids": ["demo:0"],
            "paths": [],
            "aliases": [],
            "evidence": refs,
        }
        with self.assertRaises(ValueError):
            catalog.save(
                self.db, {"card": {**card, "evidence": [{**refs[0], "line": 99}]}}
            )
        catalog.save(self.db, {"card": card})
        stored = catalog.cards(self.db)[0]
        self.assertEqual([r["line"] for r in catalog.timeline(self.db, stored)], [1, 2])
        self.db.execute("UPDATE tasks SET signature='new' WHERE id='demo:0'")
        self.assertTrue(all(r["stale"] for r in catalog.timeline(self.db, stored)))
        catalog.save(self.db, {"card": {**stored, "status": "已停用"}})
        self.assertFalse(self.find(kind="长期记忆"))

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
