import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[2] / "backend/bin"
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from archive_desk.integrations import clients, origins


class ClientsTest(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.home = Path(td.name).resolve()
        self.env = dict(
            os.environ,
            HOME=str(self.home),
            USERPROFILE=str(self.home),
            APPDATA=str(self.home / "AppData/Roaming"),
            LOCALAPPDATA=str(self.home / "AppData/Local"),
            CODEX_HOME=str(self.home / ".codex"),
            PYTHONUTF8="1",
        )
        self.library = self.home / "library"
        self.support = self.home / (
            "AppData/Roaming" if os.name == "nt" else "Library/Application Support"
        )

    def cli(self, *args, stdin=None):
        return json.loads(
            subprocess.check_output(
                [sys.executable, SCRIPTS / "archive-desk", *args],
                env=self.env,
                input=stdin,
                text=True,
                encoding="utf-8",
            )
        )

    def write(self, path, obj):
        path = self.home / path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(obj)
            if path.suffix != ".jsonl"
            else "".join(json.dumps(r) + "\n" for r in obj),
            encoding="utf-8",
        )
        return path

    def setup(self, *names):
        self.cli(
            "setup", "--name", "demo", "--directory", self.library, "--clients", *names
        )

    def test_host_first(self):
        self.write(".claude/projects/demo/a.jsonl", [{"content": "SECRET"}])
        self.write(".gemini/tmp/p/chats/session-1.json", {})
        (self.home / ".newbot/chats").mkdir(parents=True)
        self.assertEqual(len(self.cli("detect", "--plan")["clients"]), 16)
        ai = self.cli(
            "detect",
            "--ai",
            stdin=json.dumps(
                {
                    "complete": True,
                    "clients": ["claude", "opencode"],
                    "unknown": [".newbot"],
                }
            ),
        )
        self.assertEqual(ai["method"], "ai")
        self.assertEqual(ai["detected"], ["claude"])
        self.assertEqual(ai["unknown"], [".newbot"])
        self.assertNotIn("SECRET", json.dumps(ai))
        self.assertEqual(self.cli("info")["method"], "ai")
        local = self.cli("detect", "--local")
        self.assertEqual(local["method"], "local")
        self.assertIn("gemini", local["detected"])
        for raw in (
            "bad",
            '{"complete":false}',
            '{"complete":true,"clients":["../../x"]}',
        ):
            self.assertEqual(self.cli("detect", "--ai", stdin=raw)["method"], "local")
        for path in self.home.rglob("client-survey.json"):
            os.utime(path, (1, 1))
        self.assertEqual(self.cli("detect")["method"], "local")

    def test_readers(self):
        pair = [
            {"role": "user", "content": "问题"},
            {
                "role": "assistant",
                "content": [
                    {"type": "text", "text": "答案"},
                    {"type": "tool_result", "text": "SECRET"},
                ],
            },
        ]
        self.write(
            ".gemini/tmp/demo/chats/session-1.json",
            {
                "messages": [
                    {"type": "user", "content": "问题"},
                    {"type": "gemini", "content": [{"text": "答案"}]},
                ]
            },
        )
        self.write(".cline/data/tasks/test/api_conversation_history.json", pair)
        self.write(
            self.support
            / "Code/User/globalStorage/rooveterinaryinc.roo-cline/tasks/roo/api_conversation_history.json",
            pair,
        )
        self.write(
            self.support / "Kiro/User/globalStorage/kiro.kiroagent/demo/one.chat",
            {
                "chat": [
                    {"role": "human", "content": "问题"},
                    {"role": "bot", "content": "答案"},
                    {"role": "tool", "content": "SECRET"},
                ]
            },
        )
        self.write(
            self.support / "Code/User/workspaceStorage/demo/chatSessions/one.jsonl",
            [
                {"kind": 0, "v": {"requests": []}},
                {
                    "kind": 2,
                    "k": ["requests"],
                    "v": [
                        {"message": {"text": "问题"}, "response": [{"value": "SECRET"}]}
                    ],
                },
                {
                    "kind": 2,
                    "k": ["requests", 0, "response"],
                    "i": 0,
                    "v": [{"value": "答案"}],
                },
            ],
        )
        keys = ["gemini", "copilot", "cline", "roo", "kiro"]
        self.setup(*keys)
        self.assertEqual(self.cli("sync")["indexed"], 5)
        for key in keys:
            (item,) = self.cli("sessions", "--source", key)["sessions"]
            self.cli("archive", "--id", item["id"])
            with self.assertRaisesRegex(ValueError, "只读"):
                origins.change(None, item, True, None, "")
        self.assertEqual(self.cli("search", "问题", "答案")["total"], 5)
        self.assertEqual(self.cli("search", "SECRET")["total"], 0)

    def test_mapping_and_chatgpt(self):
        self.setup("chatgpt")
        path = self.write(
            "sample.json", {"history": [{"who": "u", "body": "private text"}]}
        )
        mapping = self.write(
            "format.json",
            {
                "messages": "history",
                "role": "who",
                "user": "u",
                "assistant": "a",
                "content": "body",
            },
        )
        cmd = ("adapt", "--source", "mybot", "--input", path)
        self.assertNotIn("private text", json.dumps(self.cli(*cmd, "--inspect")))
        self.assertFalse(self.cli(*cmd, "--mapping", mapping)["written"])
        self.assertFalse((self.library / "inbox/mybot").exists())
        self.cli(*cmd, "--mapping", mapping, "--enable")
        self.assertEqual(self.cli("search", "private")["total"], 1)
        conv = self.write(
            "conversations.json",
            [
                {
                    "id": "id",
                    "current_node": "1",
                    "mapping": {
                        k: {
                            "parent": None,
                            "message": {
                                "author": {"role": "user"},
                                "content": {"content_type": "text", "parts": [v]},
                            },
                        }
                        for k, v in [("1", "chosen"), ("2", "ignored")]
                    },
                }
            ],
        )
        self.cli("adapt", "--source", "chatgpt", "--input", conv, "--enable")
        (item,) = self.cli("sessions", "--source", "chatgpt")["sessions"]
        self.cli("archive", "--id", item["id"])
        self.assertEqual(self.cli("search", "chosen")["total"], 1)
        self.assertEqual(self.cli("search", "ignored")["total"], 0)

    def test_opaque(self):
        self.write(self.support / "Trae/ModularData/ai-chat/database.db", {})
        self.write(".gemini/antigravity/conversations/test.db", {})
        self.write(self.support / "Qoder/User/workspaceStorage/demo/state.vscdb", {})
        self.write(".codeium/windsurf/cascade/one.pb", {})
        local = self.cli("detect")
        for key in clients.OPAQUE:
            self.assertEqual(local["states"][key], "unsupported")
            self.assertNotIn(key, local["detected"])
