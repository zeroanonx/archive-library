import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from archive_desk.core import desk
from archive_desk.infrastructure import upgrade


class NoticeTest(unittest.TestCase):
    @patch(
        "archive_desk.infrastructure.upgrade.installed_version", return_value="1.2.0"
    )
    @patch("archive_desk.infrastructure.upgrade.latest")
    def test_manual_and_background(self, latest, installed):
        latest.return_value = "v1.2.0"
        self.assertEqual(upgrade.check(manual=True), "已是最新版本 v1.2.0。")
        self.assertEqual(upgrade.check(), "")
        latest.return_value = "v1.1.9"
        self.assertIn("高于最新正式版 v1.1.9", upgrade.check(manual=True))
        self.assertEqual(upgrade.check(), "")
        latest.return_value = "v1.10.0"
        self.assertIn("有新版 v1.10.0", upgrade.check())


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
        root = Path(__file__).resolve().parents[2]
        shutil.copytree(
            root / upgrade.PLUGIN,
            self.plugin,
            dirs_exist_ok=True,
            ignore=shutil.ignore_patterns(".ruff_cache", "__pycache__"),
        )
        shutil.copytree(
            root / "backend/bin",
            self.remote / "backend/bin",
            ignore=shutil.ignore_patterns("__pycache__"),
        )
        shutil.copytree(
            root / "frontend/app/assets", self.remote / "frontend/app/assets"
        )
        package = self.remote / "backend/src/archive_desk/core"
        package.mkdir(parents=True)
        (package / "desk.py").write_text("# worker")
        (self.remote / "frontend/.gitignore").write_text("out/\n")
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

    @patch("archive_desk.infrastructure.upgrade.latest")
    def test_dirty_stops_before_network(self, lookup):
        (self.repo / "untracked").write_text("keep")
        with self.assertRaisesRegex(ValueError, "未提交"):
            upgrade.install(self.repo)
        lookup.assert_not_called()

    @patch("archive_desk.infrastructure.upgrade.latest", return_value="v1.1.0")
    def test_release(self, lookup):
        run = upgrade.run

        def build(folder, *args):
            if args[0] != "pnpm":
                return run(folder, *args)
            if args[1] == "build":
                (folder / "out/_next/static").mkdir(parents=True)
                (folder / "out/index.html").write_text("release")
                (folder / "out/404.html").write_text("not found")

        with patch("archive_desk.infrastructure.upgrade.run", side_effect=build):
            self.assertIn("已更新", upgrade.install(self.repo))
            self.assertIn("已是最新", upgrade.install(self.repo))
        cached = self.cache / "1.1.0" / upgrade.SKILL
        self.assertTrue((cached / "scripts/archive_desk/core/desk.py").is_file())
        self.assertTrue((cached / "scripts/archive-desk").is_file())
        self.assertTrue((cached / "assets/clients/cursor.svg").is_file())
        self.assertFalse(
            (self.repo / upgrade.PLUGIN / upgrade.SKILL / "scripts").exists()
        )
        with patch.object(upgrade, "BIN", self.repo / "backend/bin"):
            self.assertEqual(upgrade.repository(), self.repo)
        for path in [
            cached / "web/out/index.html",
            self.repo / "frontend/out/index.html",
        ]:
            self.assertEqual(path.read_text(), "release")

    @patch("archive_desk.infrastructure.upgrade.latest", return_value="v1.1.0")
    def test_build_failure(self, lookup):
        run = upgrade.run

        def fail(folder, *args):
            if args[0] == "pnpm":
                raise ValueError("build failed")
            return run(folder, *args)

        with (
            patch("archive_desk.infrastructure.upgrade.run", side_effect=fail),
            self.assertRaisesRegex(ValueError, "build failed"),
        ):
            upgrade.install(self.repo)
        self.assertEqual(upgrade.version(self.repo / upgrade.PLUGIN), "1.0.0")
        self.assertFalse(any(self.cache.iterdir()))


class StandaloneTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.plugin = self.root / upgrade.PLUGIN
        self.skill = self.plugin / upgrade.SKILL
        self.skill.mkdir(parents=True)
        manifest = self.plugin / ".codex-plugin/plugin.json"
        manifest.parent.mkdir()
        manifest.write_text(json.dumps({"name": "archive-desk", "version": "1.0.0"}))
        self.bundle = self.root / upgrade.archive_name(upgrade.desktop.WINDOWS)
        self.asset = {"name": self.bundle.name}
        self.release = {"tag_name": "v1.2.0", "assets": [self.asset]}
        self.package()
        for ctx in (
            patch.object(desk, "SUPPORT", self.root),
            patch("archive_desk.infrastructure.upgrade.repository", return_value=None),
            patch(
                "archive_desk.infrastructure.upgrade.release_info",
                return_value=self.release,
            ),
            patch(
                "archive_desk.infrastructure.upgrade.download",
                side_effect=lambda url, path: shutil.copyfile(self.bundle, path),
            ),
            patch.object(upgrade, "ACTIVE_SKILL", self.skill),
        ):
            ctx.start()
            self.addCleanup(ctx.stop)

    def package(self, source=False):
        plugin = upgrade.PLUGIN
        if source:
            plugin = Path("archive-library-1.2.0") / plugin
        skill = plugin / upgrade.SKILL
        with zipfile.ZipFile(self.bundle, "w") as bundle:
            bundle.writestr(
                (plugin / ".codex-plugin/plugin.json").as_posix(),
                json.dumps({"name": "archive-desk", "version": "1.2.0"}),
            )
            for name in (
                "SKILL.md",
                "scripts/archive-desk.cmd",
                "scripts/desk.py",
                "scripts/mcp_server.py",
                "scripts/_runtime.py",
                "scripts/archive_desk/core/desk.py",
                "scripts/archive_desk/mcp/mcp_server.py",
                "references/tasks.json",
                "references/annotation.md",
            ):
                bundle.writestr((skill / name).as_posix(), "# release")
            bundle.writestr(
                (skill / "scripts/archive-desk").as_posix(), 'print("ready")'
            )
            if not source:
                bundle.writestr((skill / "web/out/index.html").as_posix(), "new")
                bundle.writestr(
                    (skill / "web/out/_next/static/app.js").as_posix(), "app"
                )
        self.asset["digest"] = (
            "sha256:" + hashlib.sha256(self.bundle.read_bytes()).hexdigest()
        )

    def test_windows_release_selection(self):
        self.asset["name"] = "archive-desk-windows.zip"
        self.release["assets"].insert(
            0, {"name": "archive-desk.zip", "digest": "wrong"}
        )
        with (
            patch.object(upgrade.desktop, "WINDOWS", True),
            patch.object(
                upgrade,
                "download",
                side_effect=lambda url, path: shutil.copyfile(self.bundle, path),
            ) as download,
        ):
            self.assertIn("1.2.0", upgrade.install_standalone(self.skill))
            self.assertTrue(
                download.call_args.args[0].endswith("/archive-desk-windows.zip")
            )

    def test_prebuilt_install(self):
        library = self.root / "archive-desk.sqlite3"
        library.write_bytes(b"keep")
        with patch(
            "archive_desk.infrastructure.upgrade.shutil.which", return_value=None
        ):
            self.assertIn("1.2.0", upgrade.update())
        self.assertEqual(upgrade.version(self.plugin), "1.2.0")
        self.assertEqual((self.skill / "web/out/index.html").read_text(), "new")
        self.assertEqual(library.read_bytes(), b"keep")
        with patch("archive_desk.infrastructure.upgrade.download") as download:
            self.assertIn("已是最新", upgrade.update())
            download.assert_not_called()

    def test_bad_package(self):
        self.asset["digest"] = "sha256:invalid"
        with self.assertRaisesRegex(ValueError, "校验失败"):
            upgrade.update()
        self.assertEqual(upgrade.version(self.plugin), "1.0.0")
        with zipfile.ZipFile(self.bundle, "w") as bundle:
            bundle.writestr("plugins/archive-desk/../../escape", "bad")
        with self.assertRaisesRegex(ValueError, "无效路径"):
            upgrade.extract_package(self.bundle, self.root)

    def test_source_build_failure(self):
        self.package(source=True)
        self.release["assets"] = []
        with (
            patch(
                "archive_desk.infrastructure.upgrade.shutil.which",
                return_value="installed",
            ),
            patch(
                "archive_desk.infrastructure.upgrade.run",
                side_effect=["", ValueError("build failed")],
            ),
            self.assertRaisesRegex(ValueError, "build failed"),
        ):
            upgrade.update()
        self.assertEqual(upgrade.version(self.plugin), "1.0.0")

    def test_rollback(self):
        existing = self.root / "existing"
        existing.write_text("old")
        created = self.root / "created"
        with self.assertRaises(OSError):
            upgrade.replace_files(
                [
                    (self.bundle, existing),
                    (self.bundle, created),
                    (self.root / "missing", self.root / "another"),
                ]
            )
        self.assertEqual(existing.read_text(), "old")
        self.assertFalse(created.exists())


class UpdateCheckTest(unittest.TestCase):
    def test_conditional_release_check(self):
        response = json.dumps(
            {"tag_name": "v1.3.0", "draft": False, "prerelease": False}
        ).encode()
        with (
            patch("archive_desk.infrastructure.upgrade.sys.platform", "darwin"),
            patch("archive_desk.infrastructure.upgrade._cached_release", None),
            patch(
                "archive_desk.infrastructure.upgrade.subprocess.run",
                side_effect=[
                    subprocess.CompletedProcess([], 0, response + b'\n"cached"\n200'),
                    subprocess.CompletedProcess([], 0, b'\n"cached"\n304'),
                ],
            ) as run,
        ):
            self.assertEqual(upgrade.latest(), "v1.3.0")
            self.assertEqual(upgrade.latest(), "v1.3.0")
            self.assertIn('If-None-Match: "cached"', run.call_args.args[0])

    def test_each_call_and_offline(self):
        from archive_desk.mcp import mcp_server

        request = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": "archive_search", "arguments": {}},
        }
        with (
            patch("archive_desk.mcp.mcp_server.query", return_value={"total": 0}),
            patch(
                "archive_desk.infrastructure.upgrade.latest",
                side_effect=["v99.0.0", TimeoutError(), "v0.0.1"],
            ) as latest,
            patch("archive_desk.infrastructure.upgrade.install") as install,
        ):
            results = [
                mcp_server.handle(request, full=True)["result"] for _ in range(3)
            ]
            self.assertIn("v99.0.0", results[0]["content"][1]["text"])
            self.assertEqual(len(results[1]["content"]), 1)
            self.assertEqual(len(results[2]["content"]), 1)
            self.assertEqual(results[1]["structuredContent"], {"total": 0})
            mcp_server.handle(request, full=False)
            self.assertEqual(latest.call_count, 1)
            for expected in (2, 3):
                mcp_server.releases.next_check = 0
                self.assertEqual(
                    len(mcp_server.handle(request, full=True)["result"]["content"]), 1
                )
                self.assertEqual(latest.call_count, expected)
            install.assert_not_called()
