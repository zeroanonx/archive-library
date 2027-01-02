"""Assemble and verify a self-contained Archive Desk offline plugin."""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend/src"))
from archive_desk.infrastructure.bundle import PLUGIN, archive_name, assemble
from archive_desk.infrastructure.bundle import SKILL as MAIN
from archive_desk.paths import WORKSPACE_ROUTES

SKILL = PLUGIN / MAIN
SCRIPTS = SKILL / "scripts"


def files(stage, windows):
    """Keep documentation and the local marketplace beside the assembled plugin."""
    assemble(ROOT, stage / PLUGIN, windows=windows)
    for name in [
        "README.md",
        "ARCHITECTURE.md",
        "CHANGELOG.md",
        "INSTALL.md",
        "LICENSE",
        ".agents/plugins/marketplace.json",
    ]:
        yield ROOT / name, Path(name)
    for source in (stage / PLUGIN).rglob("*"):
        if source.is_file():
            yield source, source.relative_to(stage)


def verify(archive, windows):
    """Start the actual packaged entry points without a checkout or user library."""
    with tempfile.TemporaryDirectory() as folder, ZipFile(archive) as bundle:
        base = Path(folder).resolve()
        bundle.extractall(base)
        skill = base / SKILL
        if (
            len(list(skill.parent.glob("archive-*/SKILL.md"))) != 9
            or not (skill.parent / "archive-ask/SKILL.md").is_file()
            or not (skill.parent / "archive-ask/agents/openai.yaml").is_file()
            or not (base / PLUGIN / ".mcp.json").is_file()
        ):
            raise ValueError("插件清单或技能缺失")
        for name in [".mcp.json", "mcp.json"]:
            spec = json.loads((base / PLUGIN / name).read_text(encoding="utf-8"))[
                "mcpServers"
            ]["archive-desk"]
            script = base / PLUGIN / spec["cwd"] / spec["args"][-2]
            if (
                spec["command"] != ("python" if windows else "python3")
                or script.resolve() != base / SCRIPTS / "mcp_server.py"
                or spec["args"][-1] != "--full"
            ):
                raise ValueError("MCP 入口与离线安装目录不一致")
        if not any((skill / "assets/clients").glob("*.svg")):
            raise ValueError("客户端图标缺失")
        for page in [
            "index",
            "404",
            *(route[1:] for route in WORKSPACE_ROUTES),
        ]:
            if not (skill / "web/out" / (page + ".html")).is_file():
                raise ValueError(f"网页缺失 {page}")
        env = dict(
            os.environ,
            PYTHONUTF8="1",
            HOME=folder,
            USERPROFILE=folder,
            CODEX_HOME=str(base / ".codex"),
            LOCALAPPDATA=folder,
        )
        for args in [
            ["archive-desk", "--help"],
            ["mcp_server.py"],
            ["mcp_server.py", "--full"],
        ]:
            result = subprocess.run(
                [sys.executable, "-B", str(base / SCRIPTS / args[0]), *args[1:]],
                input='{"jsonrpc":"2.0","id":1,"method":"tools/list","params":{}}\n',
                cwd=base,
                env=env,
                capture_output=True,
                encoding="utf-8",
                check=True,
                timeout=15,
            )
            if args[0] == "mcp_server.py":
                tools = {
                    item["name"]
                    for item in json.loads(result.stdout)["result"]["tools"]
                }
                if "--full" in args:
                    if (
                        not {
                            "archive_feedback",
                            "archive_annotate",
                            "archive_insights",
                            "archive_cleanup_page",
                            "archive_cleanup_propose",
                            "archive_cleanup_apply",
                        }
                        <= tools
                    ):
                        raise ValueError("完整 MCP 工具缺失")
                    print(f"完整 MCP 共 {len(tools)} 个工具")
                elif tools != {"archive_search"}:
                    raise ValueError("只读 MCP 权限异常")


def main():
    if (
        len(
            {
                json.loads((ROOT / path).read_text(encoding="utf-8"))["version"]
                for path in [
                    PLUGIN / ".codex-plugin/plugin.json",
                    PLUGIN / "plugin.json",
                    "frontend/package.json",
                ]
            }
        )
        != 1
    ):
        raise ValueError("前端与插件版本不一致")
    for windows in (False, True):
        package(windows)


def package(windows):
    """Produce both targets on each build host, preserving the Unix executable bit."""
    dest = ROOT / "dist" / archive_name(windows)
    dest.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as folder:
        archive = Path(folder) / dest.name
        with ZipFile(archive, "w", ZIP_DEFLATED) as bundle:
            for source, name in sorted(files(Path(folder), windows)):
                if source.resolve() != source:
                    raise ValueError(f"拒绝打包链接 {source}")
                bundle.write(source, name)
                if name == SCRIPTS / "archive-desk":
                    entry = bundle.getinfo(name.as_posix())
                    entry.create_system = 3
                    entry.external_attr = 0o100755 << 16
        verify(archive, windows)
        archive.replace(dest)
    print(dest)


if __name__ == "__main__":
    main()
