import json
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

SCRIPTS = (
    Path(__file__).resolve().parents[1]
    / "plugins/archive-desk/skills/archive-desk/scripts"
)
sys.path.insert(0, str(SCRIPTS))
import desk
import manage
import sources
import viewer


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
            self.assertEqual(
                (self.home / "sync.py").read_bytes(), (SCRIPTS / "desk.py").read_bytes()
            )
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
        import pictures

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

        import collection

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

        import collection
        import pictures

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
        import pictures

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

        import collection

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
        import collection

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
        import collection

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
        import collection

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
        import collection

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
