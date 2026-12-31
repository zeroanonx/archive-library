"""Validate declarative mappings against an explicit export. Never execute generated code."""

import hashlib
import json
import re
import tempfile
from pathlib import Path

from archive_desk.integrations import sources


def field(row, path):
    for key in path.split(".") if path else ():
        if not isinstance(row, dict):
            return None
        row = row.get(key)
    return row


def structure(value, depth=0):
    if depth < 5 and isinstance(value, list) and value:
        return [structure(value[0], depth + 1)]
    if depth < 5 and isinstance(value, dict):
        return {
            k: structure(v, depth + 1)
            for k, v in value.items()
            if re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_]{0,48}", k)
        }
    return type(value).__name__


def mapped(data, spec):
    required = {"messages", "role", "content", "user", "assistant"}
    if (
        not isinstance(spec, dict)
        or not required <= spec.keys()
        or spec.keys() - required - {"timestamp"}
        or not all(isinstance(v, str) for v in spec.values())
        or spec["user"] == spec["assistant"]
    ):
        raise ValueError("字段映射无效")
    rows = field(data, spec["messages"])
    if not isinstance(rows, list):
        raise TypeError("消息字段必须是数组")
    for row in rows:
        value = field(row, spec["role"])
        body = field(row, spec["content"])
        if (
            value in (spec["user"], spec["assistant"])
            and isinstance(body, str)
            and body.strip()
        ):
            yield {
                "role": "user" if value == spec["user"] else "assistant",
                "content": body,
                "timestamp": field(row, spec["timestamp"])
                if spec.get("timestamp")
                else None,
            }


def chatgpt(conversation):
    # Follow only the active branch. Alternate regenerations must not be spliced together.
    nodes = conversation["mapping"]
    key = conversation["current_node"]
    seen = set()
    rows = []
    while key:
        if key in seen:
            raise ValueError("对话分支存在循环")
        seen.add(key)
        node = nodes[key]
        key = node.get("parent")
        msg = node.get("message")
        if not msg or msg.get("metadata", {}).get(
            "is_visually_hidden_from_conversation"
        ):
            continue
        role = msg["author"]["role"]
        body = msg.get("content", {})
        if role in ("user", "assistant") and body.get("content_type") in (
            "text",
            "multimodal_text",
        ):
            text = "\n".join(p for p in body.get("parts", []) if isinstance(p, str))
            if text.strip():
                rows.append(
                    {"role": role, "content": text, "timestamp": msg.get("create_time")}
                )
    return reversed(rows)


def adapt(directory, args):
    from archive_desk.core.desk import local_time

    source = args.source
    if not re.fullmatch(r"[a-z][a-z0-9_-]*", source) or source in sources.LEGACY:
        raise ValueError("请使用独立的来源名称")
    path = args.input
    if (
        path.suffix not in (".json", ".jsonl")
        or not path.is_file()
        or path.is_symlink()
    ):
        raise ValueError("请选择导出的 JSON 或 JSONL 文件")
    raw = path.read_text(encoding="utf-8-sig")
    data = (
        json.loads(raw)
        if path.suffix == ".json"
        else [json.loads(line) for line in raw.splitlines() if line.strip()]
    )
    if args.inspect:
        # Report field names/types only, never scalar values or message examples.
        return {"structure": structure(data)}
    if args.mapping:
        spec = json.loads(args.mapping.read_text(encoding="utf-8"))
        groups = [(str(path.resolve()), mapped(data, spec))]
    elif source == "chatgpt" and isinstance(data, list):
        groups = [(str(c.get("id") or c["conversation_id"]), chatgpt(c)) for c in data]
    else:
        raise ValueError("请传入已核对的字段映射 --mapping")
    folder = (
        directory / ("exports" if source in sources.catalog.EXTRA else "inbox") / source
    )
    if folder.resolve() != folder:
        raise ValueError("导入目录不能包含符号链接")
    outputs = {}
    count = 0
    for key, rows in groups:
        target = folder / (hashlib.sha256(key.encode()).hexdigest()[:24] + ".jsonl")
        lines = []
        for row in rows:
            local_time(row["timestamp"])
            lines.append(json.dumps(row, ensure_ascii=False) + "\n")
        if lines:
            if target in outputs:
                raise ValueError("重复会话")
            outputs[target] = lines
            count += len(lines)
    if not count:
        raise ValueError("没有可识别的问答，请检查映射")
    if args.enable:
        folder.mkdir(parents=True, exist_ok=True)
        for target, lines in outputs.items():
            if target.exists() or target.is_symlink():
                raise ValueError("目标已存在，未覆盖已有文件")
        for target, lines in outputs.items():
            with tempfile.NamedTemporaryFile(
                "w", encoding="utf-8", dir=folder, delete=False
            ) as tmp:
                tmp.writelines(lines)
            Path(tmp.name).replace(target)
    return {
        "source": source,
        "sessions": len(outputs),
        "messages": count,
        "written": args.enable,
    }
