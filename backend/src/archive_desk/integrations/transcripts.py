"""Read user/assistant messages only, ignoring tools and workspace context."""

import json
from pathlib import Path


def requests(rows):
    """VS Code stores snapshots followed by assignments and array splices."""
    state = {}
    for event in rows:
        kind = event.get("kind")
        if kind == 0:
            state = event["v"]
            continue
        path = event.get("k", [])
        if not path or path[0] != "requests":
            continue
        target = state
        for part in path[:-1]:
            target = target[part]
        key = path[-1]
        if kind == 1:
            target[key] = event.get("v")
        elif kind == 2:
            if isinstance(target, dict):
                target.setdefault(key, [])
            values = target[key]
            values[event.get("i", len(values)) :] = event.get("v", [])
        else:
            raise ValueError("未知 VS Code 聊天增量")
    return state["requests"]


def content(value):
    if isinstance(value, str):
        return value.strip()
    if not isinstance(value, list):
        return ""
    return "\n".join(
        b["text"]
        for b in value
        if isinstance(b, dict)
        and b.get("type", "text") == "text"
        and isinstance(b.get("text"), str)
    ).strip()


def messages(path):
    if path.suffix == ".jsonl":
        with path.open(encoding="utf-8-sig") as stream:
            data = [json.loads(line) for line in stream if line.strip()]
    else:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    if path.parent.name in ("chatSessions", "emptyWindowChatSessions"):
        for req in requests(data) if isinstance(data, list) else data["requests"]:
            prompt = req.get("message", "")
            yield (
                req.get("timestamp"),
                "user",
                content(prompt.get("text") if isinstance(prompt, dict) else prompt),
            )
            parts = [
                b if isinstance(b, str) else b.get("value")
                for b in req.get("response") or []
                if isinstance(b, str)
                or isinstance(b, dict)
                and b.get("kind") in (None, "markdownContent")
            ]
            yield (
                req.get("timestamp"),
                "assistant",
                "".join(t for t in parts if isinstance(t, str)).strip(),
            )
        return
    if isinstance(data, dict):
        data = next((data[k] for k in ("messages", "history", "chat") if k in data), [])
    if not isinstance(data, list):
        raise TypeError("未识别会话格式")
    for row in data:
        if not isinstance(row, dict):
            continue
        msg = row.get("message", row)
        if row.get("type") in ("user.message", "assistant.message"):
            msg = row["data"]
        if not isinstance(msg, dict):
            continue
        role = msg.get("role") or row.get("type")
        role = {
            "human": "user",
            "bot": "assistant",
            "gemini": "assistant",
            "user.message": "user",
            "assistant.message": "assistant",
        }.get(role, role)
        if role in ("user", "assistant"):
            yield row.get("timestamp"), role, content(msg.get("content"))


def records(item):
    try:
        for i, (when, role, body) in enumerate(messages(Path(item["file"])), 1):
            if body:
                yield i, when, role, body
    except (IndexError, KeyError, TypeError, AttributeError) as exc:
        raise ValueError("会话格式无法识别") from exc
