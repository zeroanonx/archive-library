import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from archive_desk.api import viewer


class ViewerTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name).resolve() / "index"
        with closing(sqlite3.connect(self.path)) as db:
            db.executescript("""
                CREATE TABLE tasks(id, title, project, archived, branch, signature);
                CREATE TABLE entries(id, line, time, role, body);
                INSERT INTO tasks VALUES ('a','demo','/one','2026',NULL,'1'),('b','支付','/two','2025',NULL,'2');
                INSERT INTO entries VALUES ('a',2,NULL,'patch_attempt','+ABC'),('a',1,NULL,'user','支付%');
            """)
        self.db = viewer.sources.readonly(self.path)
        self.addCleanup(self.db.close)

    def test_workspace_routes(self):
        app = Path(__file__).resolve().parents[2] / "frontend/app"
        routes = {
            "/" + page.parent.relative_to(app).as_posix()
            for page in (app / "workspace").glob("*/page.tsx")
        }
        self.assertEqual(routes, set(viewer.WORKSPACE_ROUTES))
        for route in routes:
            self.assertTrue((app / "view" / Path(route).name / "index.tsx").is_file())

    def test_filter(self):
        rows = viewer.query(self.db, "/sessions", {"q": "支付"}, "test")
        self.assertEqual([r["id"] for r in rows], ["a", "b"])
        self.assertNotIn("body", rows[0])
        for term in ("abc", "%", "支付"):
            self.assertEqual(
                len(
                    viewer.query(
                        self.db, "/sessions", {"q": term, "project": "/one"}, "test"
                    )
                ),
                1,
            )
        self.assertEqual(
            viewer.query(self.db, "/sessions", {"q": "no match"}, "test"), []
        )

    def test_order_and_readonly(self):
        rows = viewer.query(self.db, "/messages", {"id": "a"}, "test")
        self.assertEqual([r["line"] for r in rows], [1, 2])
        with self.assertRaises(sqlite3.OperationalError):
            self.db.execute("DELETE FROM entries")
        with self.assertRaises(ValueError):
            viewer.create_server(self.path, "test")
