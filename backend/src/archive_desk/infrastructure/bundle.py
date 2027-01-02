"""Build the same standalone plugin for releases, Git updates and source archives."""

import json
import os
import shutil
from pathlib import Path

PLUGIN = Path("plugins/archive-desk")
SKILL = Path("skills/archive-desk")
ENTRIES = (
    "archive-desk",
    "archive-desk.cmd",
    "_runtime.py",
    "mcp_server.py",
    "desk.py",
    "upgrade.py",
)


def archive_name(windows: bool):
    """Keep the existing release filename for macOS and older installers."""
    return "archive-desk-windows.zip" if windows else "archive-desk.zip"


def assemble(root: Path, destination: Path, *, windows: bool = os.name == "nt"):
    """Map checkout files to an empty staging directory without modifying the checkout."""
    plugin = root / PLUGIN
    skill = destination / SKILL
    frontend = root / "frontend"
    clients = frontend / "app/assets/clients"
    backend = root / "backend"
    destination.mkdir(parents=True, exist_ok=False)

    def copy(source, target):
        if source.resolve() != source:
            raise ValueError(f"拒绝打包链接 {source}")
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)

    for name in (".codex-plugin/plugin.json", "plugin.json", "assets/archive.svg"):
        copy(plugin / name, destination / name)
    # 离线包保留 README 的相对链接，手册和截图与插件一起更新。
    for name in (
        "guide.md",
        "home.png",
        "explore.png",
        "jobs.png",
        "upload.png",
        "cleanup.png",
    ):
        source = plugin / "docs" / name
        if source.is_file():
            copy(source, destination / "docs" / name)
    # Source manifests point into backend/bin. Published manifests stay inside the plugin.
    for name in (".mcp.json", "mcp.json"):
        source = plugin / name
        if source.resolve() != source:
            raise ValueError(f"拒绝打包链接 {source}")
        manifest = json.loads(source.read_text(encoding="utf-8"))
        server = manifest["mcpServers"]["archive-desk"]
        server["command"] = "python" if windows else "python3"
        args = server["args"]
        args[args.index("../../backend/bin/mcp_server.py")] = (
            "./skills/archive-desk/scripts/mcp_server.py"
        )
        (destination / name).write_text(
            json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
        )
    for source in plugin.glob("skills/archive-*/SKILL.md"):
        copy(source, destination / source.relative_to(plugin))
    for source in plugin.glob("skills/archive-*/agents/openai.yaml"):
        copy(source, destination / source.relative_to(plugin))
    for name in ("references/tasks.json", "references/annotation.md"):
        copy(plugin / SKILL / name, skill / name)
    for source in [*clients.glob("*.svg"), clients / "LICENSE", clients / "NOTICE"]:
        copy(source, skill / "assets/clients" / source.name)
    for name in ENTRIES:
        copy(backend / "bin" / name, skill / "scripts" / name)
    (skill / "scripts/archive-desk").chmod(0o755)
    for source in (backend / "src/archive_desk").rglob("*.py"):
        copy(source, skill / "scripts" / source.relative_to(backend / "src"))
    out = frontend / "out"
    for source in out.rglob("*"):
        if source.is_file() and source.suffix in {
            ".js",
            ".html",
            ".txt",
            ".css",
            ".woff2",
            ".svg",
            ".png",
            ".ico",
        }:
            copy(source, skill / "web/out" / source.relative_to(out))
