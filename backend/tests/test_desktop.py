"""Check the shared entry point with an isolated profile, never the user's tasks."""

import errno
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

SCRIPTS = Path(__file__).resolve().parents[2] / "backend/bin"
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from archive_desk.cli import commands
from archive_desk.core import desk
from archive_desk.infrastructure import desktop
from archive_desk.services import manage


class DesktopTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve() / "本机 Test"
        self.home.mkdir()
        self.env = dict(
            os.environ,
            HOME=str(self.home),
            USERPROFILE=str(self.home),
            APPDATA=str(self.home / "Roaming"),
            LOCALAPPDATA=str(self.home / "Local"),
            CODEX_HOME=str(self.home / ".codex"),
            PYTHONUTF8="1",
            PYTHONDONTWRITEBYTECODE="1",
        )

    def cli(self, *args):
        return subprocess.check_output(
            [sys.executable, str(SCRIPTS / "archive-desk"), *args],
            cwd=self.home,
            env=self.env,
            encoding="utf-8",
            timeout=15,
        )

    def test_shared_commands(self):
        self.assertIn("未运行", self.cli("status"))
        self.assertIn("detected", json.loads(self.cli("detect")))
        self.assertTrue(json.loads(self.cli("info"))["setup_required"])
        folder = self.home / "归档"
        self.cli("setup", "--directory", str(folder), "--name", "测试", "--clients")
        self.assertEqual(json.loads(self.cli("info"))["name"], "测试")
        source = folder / "inbox/demo"
        source.mkdir()
        (source / "local.jsonl").write_text(
            '{"role":"user","content":"查看文档"}\n', encoding="utf-8"
        )
        self.cli("sync")
        self.cli("index")
        self.assertEqual(
            json.loads(self.cli("search", "查看文档"))["tasks"][0]["id"], "demo:local"
        )
        self.assertIn("未运行", self.cli("close"))

    def test_service_control(self):
        self.cli(
            "setup",
            "--directory",
            str(self.home / "data"),
            "--name",
            "Test",
            "--clients",
        )
        with subprocess.Popen(
            [sys.executable, str(SCRIPTS / "archive-desk"), "--serve"],
            cwd=self.home,
            env=self.env,
            stdout=subprocess.PIPE,
            encoding="utf-8",
        ) as server:
            try:
                self.assertEqual(server.stdout.readline().strip(), "ready")
                self.assertIn("运行中", self.cli("status"))
                self.assertIn("已关闭", self.cli("close"))
                self.assertEqual(server.wait(timeout=5), 0)
            finally:
                if server.poll() is None:
                    server.kill()
        self.assertIn("未运行", self.cli("status"))

    @patch.object(desktop, "WINDOWS", True)
    def test_schedule(self):
        agent = self.home / "schedule.plist"
        with (
            patch.object(desk, "SUPPORT", self.home),
            patch.object(desk, "AGENT", agent),
            patch.dict(os.environ, SystemRoot="C:/Windows"),
            patch("subprocess.run") as run,
        ):
            run.return_value.returncode = 0
            desk.watch(True, 6, 45)
            args = run.call_args.args[0]
            self.assertIn("/IT", args)
            self.assertIn("06:45", args)
            self.assertIn(
                '"' + str(self.home / "sync.py") + '"', args[args.index("/TR") + 1]
            )

            self.assertEqual(
                manage.schedule(), {"enabled": True, "loaded": True, "time": "06:45"}
            )
            run.return_value.returncode = 1
            with self.assertRaises(ValueError):
                desk.watch(True, 12, 0)
            self.assertEqual(manage.schedule()["time"], "06:45")
            run.return_value.returncode = 0
            desk.watch(False)
            self.assertIn("/Delete", run.call_args.args[0])
            self.assertFalse(agent.exists())
        # Launch outside the repository without the source tree on sys.path.
        result = subprocess.check_output(
            [sys.executable, "-I", "-X", "utf8", str(self.home / "sync.py"), "--help"],
            cwd=self.home,
            env=self.env,
            encoding="utf-8",
            timeout=10,
        )
        self.assertIn("sync", result)

    @patch.object(desktop, "WINDOWS", True)
    def test_worker_help_without_setup(self):
        with (
            patch.object(desk, "SUPPORT", self.home / "missing"),
            patch.object(sys, "argv", ["sync.py", "--help"]),
            patch.object(commands, "main") as main,
        ):
            commands.scheduled()
            main.assert_called_once_with()
            self.assertFalse((self.home / "missing").exists())

    @patch.object(desktop, "WINDOWS", True)
    def test_windows_lock(self):
        win = Mock()
        win.locking.side_effect = PermissionError(errno.EACCES, "locked")
        with (
            patch.dict(sys.modules, msvcrt=win),
            (self.home / "sync.lock").open("a") as handle,
        ):
            with self.assertRaises(BlockingIOError):
                desktop.lock_file(handle)
            win.locking.assert_called_once_with(handle.fileno(), win.LK_NBLCK, 1)
