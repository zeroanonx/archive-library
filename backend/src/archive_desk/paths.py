"""Resolve the two supported layouts independently of the process working directory."""

from pathlib import Path

package = Path(__file__).resolve().parent
if package.parent.name == "scripts":
    SKILL = package.parents[1]
    BIN = package.parent
    WEB = SKILL / "web/out"
else:
    root = package.parents[2]
    SKILL = root / "plugins/archive-desk/skills/archive-desk"
    BIN = root / "backend/bin"
    WEB = root / "frontend/out"

# Both the HTTP allowlist and offline package verification use these exact paths.
WORKSPACE_ROUTES = (
    "/workspace/explore",
    "/workspace/notebook",
    "/workspace/organize",
    "/workspace/jobs",
    "/workspace/metrics",
    "/workspace/knowledge",
    "/workspace/personal",
    "/workspace/upload",
    "/workspace/projects",
    "/workspace/cleanup",
    "/workspace/diagnostics",
    "/workspace/clients",
    "/workspace/collect",
    "/workspace/sync",
    "/workspace/tools",
    "/workspace/storage",
    "/workspace/trash",
    "/workspace/settings",
)
