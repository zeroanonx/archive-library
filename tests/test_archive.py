import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = (
    Path(__file__).resolve().parents[1]
    / "plugins/archive-desk/skills/archive-desk/scripts"
)


class ArchiveTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.env = dict(
            os.environ, HOME=str(self.home), CODEX_HOME=str(self.home / ".codex")
        )
        self.library = self.home / "library"
        self.cli(
            "setup",
            "--name",
            "test",
            "--directory",
            self.library,
            "--clients",
            "codex",
            "cursor",
            "claude",
            "workbuddy",
            "dsh",
            "opencode",
        )

    def cli(self, *args):
        return json.loads(
            subprocess.check_output(
                [sys.executable, SCRIPTS / "desk.py", *args], env=self.env
            )
        )

    def path(self, name):
        path = self.home / name
        path.parent.mkdir(parents=True, exist_ok=True)
        return path

    def write(self, name, *rows):
        path = self.path(name)
        path.write_text("".join(json.dumps(r) + "\n" for r in rows))
        return path

    def test_daily_search(self):
        agent = self.path("Library/LaunchAgents/local.archive-desk.sync.plist")
        agent.touch()
        self.write("library/inbox/demo/1.jsonl", {"role": "user", "content": "hello"})
        self.assertEqual(self.cli("search", "hello")["total"], 0)
        self.assertEqual(self.cli("sync")["refreshed"], 1)
        self.assertEqual(self.cli("search", "hello")["total"], 1)
        agent.unlink()
        self.write("library/inbox/demo/2.jsonl", {"role": "user", "content": "hello"})
        self.assertEqual(self.cli("search", "hello")["total"], 2)

    def test_manual(self):
        msg = {
            "role": "user",
            "content": [
                {"type": "text", "text": "分页 demo"},
                {"type": "tool_result", "text": "secret"},
            ],
        }
        self.write(
            ".claude/projects/demo/a.jsonl",
            {"type": "user", "timestamp": 1700000000000, "message": msg},
        )
        self.write(
            ".workbuddy-ai/projects/demo/a.jsonl",
            dict(type="message", timestamp=1700000000000, **msg),
        )
        self.write(
            ".cursor/projects/demo/agent-transcripts/a/a.jsonl",
            {"role": "user", "message": msg},
        )
        self.assertEqual(self.cli("sync")["indexed"], 0)
        for source in ("cursor", "claude", "workbuddy"):
            self.assertEqual(self.cli("sessions", "--source", source)["total"], 1)
            self.cli("archive", "--id", source + ":a")
        self.assertEqual(self.cli("search", "分页", "demo")["total"], 3)
        self.assertEqual(self.cli("search", "secret")["total"], 0)
        self.assertEqual(self.cli("search", "--start", "2023-01-01")["total"], 2)
        self.assertEqual(self.cli("search", "--source", "cursor")["total"], 1)
        self.assertEqual(self.cli("sync")["refreshed"], 0)
        self.cli("unarchive", "--id", "cursor:a")
        self.assertEqual(self.cli("sync")["indexed"], 2)

    @unittest.skipUnless(shutil.which("zstd"), "requires zstd")
    def test_dsh(self):
        for key, depth in (("a", 0), ("b", 1)):
            path = self.write(
                ".dsh/sessions/demo/" + key + "/session.v4.jsonl",
                {
                    "type": "session",
                    "id": key,
                    "cwd": "demo",
                    "createdAt": 1700000000000,
                    "delegationDepth": depth,
                },
                {
                    "type": "user/message",
                    "time": 1700000000000,
                    "data": {
                        "role": "user",
                        "source": {"kind": "user"},
                        "content": "ask",
                    },
                },
                {
                    "type": "assistant/message",
                    "time": 1700000001000,
                    "data": {"message": {"role": "assistant", "content": "reply"}},
                },
            )
            subprocess.run(
                ["zstd", "-q", str(path), "-o", str(path) + ".zstd"], check=True
            )
        self.assertEqual(self.cli("sessions", "--source", "dsh")["total"], 1)
        self.cli("archive", "--id", "dsh:a")
        self.assertEqual(self.cli("search", "ask", "reply")["total"], 1)

    def test_native(self):
        uid = "12345678-1234-1234-1234-123456789012"
        state = sqlite3.connect(self.path(".codex/state_5.sqlite"))
        state.execute(
            "CREATE TABLE threads(id,cwd,title,created_at,archived_at,git_branch,archived,source)"
        )
        state.execute(
            "INSERT INTO threads VALUES(?, 'demo','title',1700000000,1700000001,'main',1,'cli')",
            (uid,),
        )
        state.commit()
        self.write(
            ".codex/archived_sessions/rollout-" + uid + ".jsonl",
            {
                "type": "response_item",
                "timestamp": 1700000000,
                "payload": {
                    "type": "message",
                    "role": "user",
                    "content": [{"type": "input_text", "text": "find"}],
                },
            },
        )
        oc = sqlite3.connect(self.path(".local/share/opencode/opencode.db"))
        oc.executescript("""CREATE TABLE session(id,directory,title,time_created,time_updated,time_archived,parent_id);
        CREATE TABLE message(id,session_id,data);
        CREATE TABLE part(id,message_id,session_id,time_created,data);
        INSERT INTO session VALUES('a','demo','test',1700000000,1700000001,1700000002,NULL);
        INSERT INTO message VALUES('m','a','{"role":"user"}');
        INSERT INTO part VALUES('p','m','a',1700000000,'{"type":"text","text":"find"}');""")
        ws = sqlite3.connect(
            self.path(
                "Library/Application Support/Cursor/User/workspaceStorage/x/state.vscdb"
            )
        )
        ws.execute("CREATE TABLE ItemTable(key,value)")
        ws.execute(
            "INSERT INTO ItemTable VALUES('composer.composerData',?)",
            (json.dumps({"allComposers": [{"composerId": "a", "isArchived": True}]}),),
        )
        ws.commit()
        self.write(
            ".cursor/projects/demo/agent-transcripts/a/a.jsonl",
            {"role": "assistant", "message": {"content": "find"}},
        )
        self.assertEqual(self.cli("search", "find")["total"], 3)
        state.execute("UPDATE threads SET archived=0")
        state.commit()
        self.assertEqual(self.cli("sync")["indexed"], 2)
        ws.execute("UPDATE ItemTable SET value=replace(value,'true','false')")
        ws.commit()
        oc.execute("UPDATE session SET time_archived=NULL")
        oc.commit()
        self.assertEqual(self.cli("sync")["indexed"], 0)
        for conn in (state, oc, ws):
            conn.close()

    def test_inbox_and_mcp(self):
        path = self.write(
            "library/inbox/other/1.jsonl", {"role": "assistant", "content": "find"}
        )
        self.assertEqual(self.cli("sync")["indexed"], 1)
        path.write_text("{")
        result = self.cli("search", "find")
        self.assertTrue(result["pending"])
        self.assertEqual(result["total"], 1)
        requests = [
            {
                "jsonrpc": "2.0",
                "id": i,
                "method": m,
                "params": {"name": "archive_search", "arguments": {"words": ["find"]}},
            }
            for i, m in enumerate(("initialize", "tools/list", "tools/call"))
        ]
        output = subprocess.check_output(
            [sys.executable, SCRIPTS / "mcp_server.py"],
            env=self.env,
            input="".join(json.dumps(r) + "\n" for r in requests),
            text=True,
        )
        replies = [json.loads(line)["result"] for line in output.splitlines()]
        self.assertEqual(json.loads(replies[2]["content"][0]["text"])["total"], 1)
        path.unlink()
        self.assertEqual(self.cli("sync")["indexed"], 0)

    def test_first_launch_detection(self):
        self.write(
            ".claude/projects/demo/test.jsonl",
            {"type": "user", "message": {"role": "user", "content": "test"}},
        )
        config = self.home / "Library/Application Support/ArchiveDesk/library.json"
        config.unlink()
        self.assertEqual(self.cli("status")["detected"], ["claude"])
        new = self.home / "fresh"
        result = self.cli("setup", "--name", "fresh", "--directory", new)
        self.assertTrue(result["choose_clients"])
        self.assertEqual(result["clients"], [])
        result = self.cli(
            "setup", "--name", "fresh", "--directory", new, "--clients", "claude"
        )
        self.assertEqual(result["clients"], ["claude"])
        self.assertFalse(result["choose_clients"])
        self.assertEqual(result["indexed"], 1)
