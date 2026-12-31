"""Host-assisted discovery. Detection checks file names only, never transcripts."""

import json
import os
import re
import tempfile
import time
from pathlib import Path

from archive_desk.infrastructure import desktop

# A host may nominate only these readers. Unknown clients are informational.
EXTRA = {
    "gemini": (".gemini/tmp/*/chats/session-*.json*",),
    "copilot": (
        ".copilot/session-state/*/events.jsonl",
        "Library/Application Support/Code/User/workspaceStorage/*/chatSessions/*.json*",
        "Library/Application Support/Code/User/globalStorage/emptyWindowChatSessions/*.json*",
    ),
    "cline": (".cline/data/tasks/*/api_conversation_history.json",),
    "roo": (".roo/tasks/*/api_conversation_history.json",),
    "kiro": (
        "Library/Application Support/Kiro/User/globalStorage/kiro.kiroagent/*/*.chat",
        "Library/Application Support/Kiro/User/globalStorage/kiro.kiroagent/sessions/*.json",
    ),
    "windsurf": (),
    "trae": (),
    "qoder": (),
    "antigravity": (),
    "chatgpt": (),
}
HINTS = {
    "gemini": [".gemini/tmp", ".gemini/settings.json"],
    "copilot": [".copilot", ".vscode/extensions/github.copilot-*"],
    "cline": [".cline", ".vscode/extensions/saoudrizwan.claude-dev-*"],
    "roo": [".roo", ".vscode/extensions/rooveterinaryinc.roo-cline-*"],
    "kiro": [".kiro", "Library/Application Support/Kiro"],
    "windsurf": [".codeium/windsurf", "Library/Application Support/Windsurf"],
    "trae": [".trae-aicc", "Library/Application Support/Trae"],
    "qoder": [".qoder", "Library/Application Support/Qoder"],
    "antigravity": [".gemini/antigravity", "Library/Application Support/Antigravity"],
    "chatgpt": [
        "Library/Containers/com.openai.chat",
        "Library/Application Support/com.openai.chat",
    ],
}
APPS = {
    "codex": "Codex",
    "cursor": "Cursor",
    "kiro": "Kiro",
    "windsurf": "Windsurf",
    "trae": "Trae",
    "qoder": "Qoder",
    "antigravity": "Antigravity",
    "chatgpt": "ChatGPT",
    "workbuddy": "WorkBuddy",
}
OPAQUE = {
    "windsurf": ".codeium/windsurf/cascade/*.pb",
    "trae": "Library/Application Support/Trae/ModularData/ai-chat/database.db",
    "qoder": "Library/Application Support/Qoder/User/workspaceStorage/*/state.vscdb",
    "antigravity": ".gemini/antigravity/conversations/*",
}


def matches(home, pattern):
    if desktop.WINDOWS and pattern.startswith("Library/Application Support/"):
        return desktop.ROAMING.glob(
            pattern.removeprefix("Library/Application Support/")
        )
    return home.glob(pattern)


def patterns_for(key):
    patterns = list(EXTRA[key])
    if key in ("cline", "roo"):
        ext = (
            "saoudrizwan.claude-dev" if key == "cline" else "rooveterinaryinc.roo-cline"
        )
        for editor in (
            "Code",
            "Cursor",
            "Windsurf",
            "Kiro",
            "Trae",
            "Qoder",
            "Antigravity",
        ):
            patterns.append(
                f"Library/Application Support/{editor}/User/globalStorage/{ext}/tasks/*/api_conversation_history.json"
            )
    return patterns


def paths(home, directory, key):
    """Enumerate known file layouts and explicitly supplied exports only."""
    for root, pattern in [(home, p) for p in patterns_for(key)] + (
        [(directory / "exports" / key, "*.json*")] if directory else []
    ):
        for path in matches(root, pattern):
            if (
                path.suffix in (".json", ".jsonl", ".chat")
                and path.name != "sessions.json"
                and path.is_file()
                and path.resolve() == path
            ):
                yield path


def traces(home):
    """Suggest unrecognized tools without recursively scanning the home directory."""
    known = {p.split("/")[0] for values in HINTS.values() for p in values}
    known.update({".claude", ".codex", ".cursor", ".workbuddy-ai", ".dsh", ".opencode"})
    for path in home.glob(".*"):
        if (
            path.name in known
            or not re.fullmatch(r"\.[a-zA-Z0-9_-]+", path.name)
            or path.is_symlink()
        ):
            continue
        if path.is_dir() and any(
            (path / d).is_dir()
            for d in ("sessions", "chats", "conversations", "agent-transcripts")
        ):
            yield path.name


def legacy_paths(home, root, cursor, opencode):
    return {
        "codex": (root / "state_5.sqlite", root / "archived_sessions"),
        "cursor": (home / ".cursor/projects", cursor / "workspaceStorage"),
        "claude": (home / ".claude/projects",),
        "workbuddy": (home / ".workbuddy-ai/projects",),
        "dsh": (home / ".dsh/sessions",),
        "opencode": (opencode,),
    }


def unknown_path(home, name):
    if not isinstance(name, str):
        return None
    if re.fullmatch(r"\.[a-zA-Z0-9_-]+", name):
        return home / name
    if re.fullmatch(r"support:[\w][\w .-]*", name):
        base = (
            desktop.ROAMING if desktop.WINDOWS else home / "Library/Application Support"
        )
        return base / name.split(":", 1)[1]
    return None


def report(
    home, root, cursor, opencode, directory, support, *, submitted=None, local=False
):
    """Prefer a recent complete host survey. No client list authorizes ingestion."""
    cache = support / "client-survey.json" if support else None
    survey = submitted
    if (
        survey is None
        and not local
        and cache
        and cache.is_file()
        and not cache.is_symlink()
    ):
        try:
            if 0 <= time.time() - cache.stat().st_mtime < 600:
                survey = json.loads(cache.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
    legacy = legacy_paths(home, root, cursor, opencode)
    known = [*legacy, *EXTRA]
    ai = (
        isinstance(survey, dict)
        and survey.get("complete") is True
        and isinstance(survey.get("clients"), list)
        and all(k in known for k in survey["clients"])
        and isinstance(survey.get("unknown", []), list)
        and all(unknown_path(home, v) is not None for v in survey.get("unknown", []))
    )
    detected, states = [], {}
    for key in known:
        if ai and key not in survey["clients"]:
            continue
        if key in legacy:
            locations = legacy[key]
            present = [
                p.is_file() if p.suffix in (".db", ".sqlite") else p.is_dir()
                for p in locations
            ]
            if any(present):
                detected.append(key)
                states[key] = (
                    "partial" if key == "codex" and not all(present) else "location"
                )
                continue
        elif next(paths(home, directory, key), None):
            states[key] = "candidate"
            detected.append(key)
            continue
        app = APPS.get(key)
        if key in OPAQUE and next(matches(home, OPAQUE[key]), None):
            states[key] = "unsupported"
        elif app and any(
            (base / (app + ".app")).is_dir()
            for base in (home / "Applications", Path("/Applications"))
        ):
            states[key] = "app"
        elif any(next(matches(home, pattern), None) for pattern in HINTS.get(key, ())):
            states[key] = "trace"
    unknown = (
        [
            n
            for n in survey.get("unknown", [])
            if (path := unknown_path(home, n)).is_dir() and not path.is_symlink()
        ]
        if ai
        else list(traces(home))
    )
    if submitted is not None and not ai and cache:
        # An incomplete host survey supersedes the old one for subsequent Web reads.
        cache.unlink(missing_ok=True)
    if submitted is not None and ai and cache:
        support.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile("w", dir=support, delete=False) as f:
            json.dump(
                {"complete": True, "clients": list(states), "unknown": unknown}, f
            )
        os.replace(f.name, cache)
    return {
        "detected": detected,
        "states": states,
        "unknown": sorted(set(unknown)),
        "method": "ai" if ai else "local",
    }
