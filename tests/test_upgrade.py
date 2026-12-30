import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(
    0,
    str(
        Path(__file__).resolve().parents[1]
        / "plugins/archive-desk/skills/archive-desk/scripts"
    ),
)
import desk
import upgrade


class UpgradeTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.remote = self.root / "upstream"
        self.repo = self.root / "work"
        self.remote.mkdir()
        self.git(self.remote, "init", "-b", "main")
        self.plugin = self.remote / upgrade.PLUGIN
        self.manifest = self.plugin / ".codex-plugin/plugin.json"
        self.manifest.parent.mkdir(parents=True)
        skill = self.plugin / upgrade.SKILL
        (skill / "scripts").mkdir(parents=True)
        (skill / "scripts/archive-desk").write_text("test")
        (skill / "web").mkdir()
        (skill / "web/.gitignore").write_text("out/\n")
        self.release("1.0.0")
        self.git(self.root, "clone", str(self.remote), str(self.repo))
        self.release("1.1.0")
        self.cache = self.root / "plugins/cache/archive-library/archive-desk"
        self.cache.mkdir(parents=True)
        for obj, key, value in [
            (upgrade, "UPSTREAM", str(self.remote)),
            (desk, "ROOT", self.root),
            (desk, "SUPPORT", self.root),
        ]:
            ctx = patch.object(obj, key, value)
            ctx.start()
            self.addCleanup(ctx.stop)

    def git(self, cwd, *args):
        subprocess.run(
            [
                "git",
                "-c",
                "user.name=Test",
                "-c",
                "user.email=test@example.invalid",
                *args,
            ],
            cwd=cwd,
            check=True,
            capture_output=True,
        )

    def release(self, version):
        self.manifest.write_text(
            json.dumps({"name": "archive-desk", "version": version})
        )
        self.git(self.remote, "add", ".")
        self.git(self.remote, "commit", "-m", version)
        self.git(self.remote, "tag", "v" + version)

    @patch("upgrade.latest")
    def test_dirty_stops_before_network(self, lookup):
        (self.repo / "untracked").write_text("keep")
        with self.assertRaisesRegex(ValueError, "未提交"):
            upgrade.install(self.repo)
        lookup.assert_not_called()

    @patch("upgrade.latest", return_value="v1.1.0")
    def test_release(self, lookup):
        run = upgrade.run

        def build(folder, *args):
            if args[0] != "pnpm":
                return run(folder, *args)
            if args[1] == "build":
                (folder / "out/_next/static").mkdir(parents=True)
                (folder / "out/index.html").write_text("release")

        with patch("upgrade.run", side_effect=build):
            self.assertIn("已更新", upgrade.install(self.repo))
            self.assertIn("已是最新", upgrade.install(self.repo))
        for base in [self.cache / "1.1.0", self.repo / upgrade.PLUGIN]:
            self.assertEqual(
                (base / upgrade.SKILL / "web/out/index.html").read_text(), "release"
            )

    @patch("upgrade.latest", return_value="v1.1.0")
    def test_build_failure(self, lookup):
        run = upgrade.run

        def fail(folder, *args):
            if args[0] == "pnpm":
                raise ValueError("build failed")
            return run(folder, *args)

        with (
            patch("upgrade.run", side_effect=fail),
            self.assertRaisesRegex(ValueError, "build failed"),
        ):
            upgrade.install(self.repo)
        self.assertEqual(upgrade.version(self.repo / upgrade.PLUGIN), "1.0.0")
        self.assertFalse(any(self.cache.iterdir()))


class UpdateCheckTest(unittest.TestCase):
    def test_each_call_and_offline(self):
        import mcp_server

        request = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": "archive_search", "arguments": {}},
        }
        with (
            patch("mcp_server.query", return_value={"total": 0}),
            patch(
                "upgrade.latest", side_effect=["v99.0.0", TimeoutError(), "v0.0.1"]
            ) as latest,
            patch("upgrade.install") as install,
        ):
            results = [
                mcp_server.handle(request, full=True)["result"] for _ in range(3)
            ]
            self.assertIn("v99.0.0", results[0]["content"][1]["text"])
            self.assertEqual(len(results[1]["content"]), 1)
            self.assertEqual(len(results[2]["content"]), 1)
            self.assertEqual(results[1]["structuredContent"], {"total": 0})
            mcp_server.handle(request, full=False)
            self.assertEqual(latest.call_count, 3)
            install.assert_not_called()
