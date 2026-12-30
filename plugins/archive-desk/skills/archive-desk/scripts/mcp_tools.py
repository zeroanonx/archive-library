"""Typed Archive Desk tools. Reuse the local viewer services and CLI entry points."""

import base64
import json
import secrets
import sqlite3
import subprocess
import sys
import tempfile
import time
from contextlib import closing
from pathlib import Path

import collection
import desk
import manage
import pictures
import viewer

STRING = {"type": "string"}
TEXT = {"type": "string", "minLength": 1}
BOOL = {"type": "boolean"}
NUMBER = {"type": "integer", "minimum": 0}
POSITIVE = {"type": "integer", "minimum": 1}


def choice(*values):
    return {"type": "string", "enum": list(values)}


def array(items, minimum=0):
    return {"type": "array", "items": items, "minItems": minimum}


def obj(required, optional=None):
    return {
        "type": "object",
        "properties": {**required, **(optional or {})},
        "required": list(required),
        "additionalProperties": False,
    }


ROW = {"id": TEXT, "signature": TEXT}
ROWS = {"rows": array(obj(ROW), 1)}
SOURCES = choice(*sorted(desk.sources.BUILTINS))
PAGE = {"skip": NUMBER, "limit": POSITIVE}
GUARDED = {
    "setup": "配置知识库",
    "restore": "恢复",
    "unarchive": "取消归档",
    "delete": "删除",
    "purge": "删除来源",
    "update": "更新插件",
    "import": "导入",
}
TOOLS = {}


def register(
    name, description, required=None, optional=None, *, write=False, external=False
):
    optional = dict(optional or {})
    if name in GUARDED:
        description += (
            " 先省略 token 和 confirm 预览，用户确认后原样重传参数并附 token、confirm。"
        )
        optional.update(token=TEXT, confirm=TEXT)
    TOOLS["archive_" + name] = {
        "name": "archive_" + name,
        "description": description,
        "inputSchema": obj(required or {}, optional),
        "annotations": {
            "readOnlyHint": not write,
            "destructiveHint": name in GUARDED or name == "unarchive",
            "openWorldHint": external,
        },
    }


register("info", "查看知识库配置、是否需要初始化及检测状态。")
register(
    "setup",
    "初始化、更名或切换知识库。新增来源立即收录一次全部可读历史（含未归档）。目录为本机绝对路径。clients 省略保留原配置，空数组表示不接入。",
    {"name": TEXT, "directory": TEXT},
    {"clients": array(SOURCES)},
    write=True,
)
register("detect_plan", "宿主 AI 检测前取得检查规范和数据位置，不读取正文。")
register(
    "detect",
    "检测来源，优先复用有效 AI 报告。local=true 强制本机规则。",
    optional={"local": BOOL},
)
register(
    "survey",
    "提交当前 AI 的完整检测报告，仅传客户端标识和候选目录名，不自动接入。",
    {"complete": BOOL, "clients": array(SOURCES)},
    {"unknown": array(TEXT)},
    write=True,
)
register("clients", "读取接入范围和检测结果。")
register(
    "connect",
    "替换已接入客户端全集，新增来源立即收录一次全部可读历史（含未归档），取消接入也会停用它的自动收录。",
    {"clients": array(SOURCES)},
    write=True,
)
register(
    "automatic",
    "单独设置某个来源是否自动收录新会话和新消息。",
    {"source": SOURCES, "enabled": BOOL},
    write=True,
)
register("library", "列出项目和会话数量。")
register("overview", "查看存储、备份、排除项目、同步日志和定时任务。")
register(
    "candidates",
    "查看未收录和已移除候选，含操作所需 id 和 signature。",
    optional={"source": TEXT, "dismissed": BOOL, "q": STRING, **PAGE},
)
register(
    "discover",
    "查看已接入客户端的历史候选及手选状态，包含已选记录。",
    {"source": SOURCES},
    {"project": STRING, **PAGE},
)
register(
    "collect", "批量收录已核实的候选完整 ID。", {"ids": array(TEXT, 1)}, write=True
)
register("select", "手动收录指定会话并持续同步。", {"id": TEXT}, write=True)
register(
    "unselect", "停止跟踪手动收录 ID，保留原生归档状态。", {"id": TEXT}, write=True
)
register(
    "sessions",
    "按项目、来源、分支、归档日、收藏、关键词或回收站筛选会话，返回版本签名。",
    optional={
        "project": STRING,
        "source": TEXT,
        "branch": STRING,
        "start": TEXT,
        "end": TEXT,
        "starred": BOOL,
        "pinned": BOOL,
        "trash": BOOL,
        "q": STRING,
        **PAGE,
    },
)
register(
    "review",
    "只读筛查可能无意义的聊天和归档。默认初筛短对话，scope=all 逐页审阅全部在库会话。每页默认 30 条。用 archive_messages 核实原文，列出理由供用户选择。永久删除含本地来源，须另用 archive_delete 预览并等待用户输入确认词。",
    optional={
        "scope": choice("short", "all"),
        "source": TEXT,
        "project": STRING,
        "start": TEXT,
        "end": TEXT,
        **PAGE,
    },
)
register(
    "messages",
    "按归档行号顺序读取会话，可分页、按角色或关键词定位。",
    {"id": TEXT},
    {"q": STRING, "role": TEXT, **PAGE},
)
register(
    "label",
    "设置会话名称（空串清除）、收藏或置顶。签名取自 sessions。",
    {
        **ROW,
        "field": choice("alias", "starred", "pinned"),
        "value": {"type": ["string", "boolean"]},
    },
    write=True,
)
for key, description in {
    "trash": "移入回收站，保留来源。",
    "recover": "还原回收站会话。",
    "unarchive": "取消归档，可能同时修改客户端原生归档状态。",
    "delete": "永久删除归档和本机来源。回收站记录传 trash=true。",
    "dismiss": "移除候选并暂停收录，保留来源。",
    "reinstate": "从已移除列表恢复候选。",
    "purge": "永久删除未收录候选的本机来源。",
}.items():
    register(
        key,
        description + " rows 每项使用列表返回的 id 和 signature。",
        ROWS,
        {"trash": BOOL} if key == "delete" else {},
        write=True,
    )
register(
    "inspect", "检查重复归档或失效图片。", {"kind": choice("duplicates", "images")}
)
register("pictures", "列出会话中可用的图片附件位置。", {"id": TEXT})
register(
    "picture",
    "读取归档中引用的图片。传附件 slot（从零起）或消息中的 src。",
    {"id": TEXT, "line": POSITIVE},
    {"slot": NUMBER, "src": TEXT},
)
register(
    "export",
    "单条导出 md/json/pdf 需 id，全库 zip 不传 id。默认有原图时打包 ZIP，images=false 可跳过。写入知识库下的 downloads。",
    {"format": choice("md", "json", "pdf", "zip")},
    {"id": TEXT, "images": BOOL},
    write=True,
)
register("sync", "同步已接入来源并更新索引，返回新增、待处理及各来源数量。", write=True)
register("index", "只更新需求索引，不重新导入会话。", write=True)
register("aliases", "读取项目别名。")
register(
    "alias",
    "替换一个项目的别名，空数组清空。",
    {"project": TEXT, "names": array(TEXT)},
    write=True,
)
register(
    "exclude", "排除项目，阻止后续同步。", {"projects": array(STRING, 1)}, write=True
)
register("include", "重新允许项目同步。", {"projects": array(STRING, 1)}, write=True)
register(
    "schedule",
    "开启或关闭每日同步，time 为本地 HH:MM。",
    {"enabled": BOOL, "time": TEXT},
    write=True,
)
register("backup", "备份当前知识库。", write=True)
register(
    "restore",
    "恢复 overview 中的备份；恢复前自动备份当前库。",
    {"name": TEXT},
    write=True,
)
register(
    "source",
    "查询指定本地仓库的 Git 历史。keyword 查提交，commit 查文件与历史变更行号。",
    {"repo": TEXT},
    {"keyword": TEXT, "commit": TEXT, "start": TEXT, "end": TEXT},
)
MAPPING = obj(
    {
        "messages": STRING,
        "role": TEXT,
        "content": TEXT,
        "user": TEXT,
        "assistant": TEXT,
    },
    {"timestamp": TEXT},
)
register(
    "adapt",
    "检查用户指定导出的结构或试解析，只返回结构或数量。fields 直接传字段映射，或用 mapping 指定本地映射文件。",
    {"source": TEXT, "input": TEXT},
    {"mapping": TEXT, "fields": MAPPING, "inspect": BOOL},
)
register(
    "import",
    "将已获授权的导出转换为本地候选或 inbox 文件。",
    {"source": TEXT, "input": TEXT},
    {"mapping": TEXT, "fields": MAPPING},
    write=True,
)
register("appearance", "获取 Web 外观设置，旧浏览器专用 Cookie 无法读取。")
register(
    "set_appearance",
    "设置 Web 外观，页面重新加载生效。ink 为石墨。",
    {
        "mode": choice(*manage.MODES),
        "accent": choice(*manage.ACCENTS),
    },
    write=True,
)
register("web_status", "查看本机网页服务状态。")
register("web_open", "在本机浏览器打开归档管理。", write=True)
register("web_close", "停止本机网页服务。", write=True)
register("open_directory", "在系统文件管理器中打开知识库目录。", write=True)
register(
    "update",
    "在线检查并安装官方正式版，支持独立安装和 Git 源码安装。",
    write=True,
    external=True,
)


def validate(value, schema, key="arguments"):
    kind = schema["type"]
    types = {
        "string": str,
        "integer": int,
        "boolean": bool,
        "array": list,
        "object": dict,
    }
    kinds = kind if isinstance(kind, list) else [kind]
    if type(value) not in (types[k] for k in kinds):
        raise ValueError(f"{key} 类型错误")
    if "enum" in schema and value not in schema["enum"]:
        raise ValueError(f"{key} 选项错误")
    if kind == "object":
        props = schema["properties"]
        if value.keys() - props.keys() or set(schema["required"]) - value.keys():
            raise ValueError(f"{key} 缺少必填字段或含未知字段")
        for field, item in value.items():
            validate(item, props[field], field)
    elif kind == "array":
        if len(value) < schema["minItems"]:
            raise ValueError(f"{key} 数量不足")
        for item in value:
            validate(item, schema["items"], key)
    elif kind == "integer" and value < schema["minimum"]:
        raise ValueError(f"{key} 超出范围")
    elif kind == "string" and len(value) < schema.get("minLength", 0):
        raise ValueError(f"{key} 不能为空")


def cli(cmd, *options):
    # Only dispatch fixed subcommands. The CLI owns setup, locks and platform launchers.
    result = subprocess.run(
        [
            sys.executable,
            "-X",
            "utf8",
            str(Path(__file__).with_name("archive-desk")),
            cmd,
            *options,
        ],
        stdin=subprocess.DEVNULL,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    if result.returncode:
        raise ValueError(
            result.stderr.strip().splitlines()[-1]
            if result.stderr.strip()
            else "操作失败"
        )
    if cmd in ("open", "close", "status"):
        return {"message": result.stdout.strip()}
    return json.loads(result.stdout)


def page(rows, args):
    skip = args.get("skip", 0)
    return {
        "total": len(rows),
        "rows": rows[skip : skip + args.get("limit", len(rows))],
    }


def read(db, path, config, key, args):
    if key == "overview":
        return manage.overview(db, path)
    if key == "aliases":
        return {"aliases": desk.retrieval.aliases(db)}
    if key == "candidates":
        data = collection.candidates(db, path.parent)
        rows = [
            r
            for r in data["rows"]
            if ("dismissed" not in args or args["dismissed"] == r["dismissed"])
        ]
    elif key in ("messages", "sessions", "review"):
        if key == "review":
            if "start" in args and "end" in args and args["start"] > args["end"]:
                raise ValueError("开始日期不能晚于结束日期")
            # Keep signatures and excerpts on the same read-only snapshot.
            db.execute("BEGIN")
        params = {**args, "trash": "1" if args.get("trash") else "0"}
        route = "/messages" if key == "messages" else "/sessions"
        rows = viewer.query(db, route, params, config["name"])
        if key == "messages":
            return page(
                [
                    r
                    for r in rows
                    if ("role" not in args or args["role"] == r["role"])
                    and args.get("q", "").casefold() in r["body"].casefold()
                ],
                args,
            )
        rows = [
            r
            for r in rows
            if all(
                args[k] == r[k] for k in ("branch", "starred", "pinned") if k in args
            )
            and ("start" not in args or (r["archived"] or "")[:10] >= args["start"])
            and (
                "end" not in args or r["archived"] and r["archived"][:10] <= args["end"]
            )
        ]
    elif key == "picture":
        if ("slot" in args) == ("src" in args):
            raise ValueError("slot 和 src 必须二选一")
        image, mime = pictures.get(db, args)
        return {
            "type": "image",
            "mimeType": mime,
            "data": base64.b64encode(image).decode(),
        }
    elif key == "export":
        if (args["format"] == "zip") == ("id" in args):
            raise ValueError("仅单会话导出需要 id")
        data, mime = collection.export(
            db, {**args, "images": "1" if args.get("images", True) else "0"}
        )
        folder = path.parent / "downloads"
        if folder.is_symlink():
            raise ValueError("导出目录不能为符号链接")
        folder.mkdir(mode=0o700, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            dir=folder,
            prefix="archive-",
            suffix=".zip" if mime == "application/zip" else "." + args["format"],
            delete=False,
        ) as f:
            f.write(data)
        return {"path": f.name, "mimeType": mime, "bytes": len(data)}
    else:
        result = viewer.query(db, "/" + key, args, config["name"])
        return {"pictures": result} if key == "pictures" else result
    if args.get("source"):
        rows = [
            r
            for r in rows
            if (r["id"].partition(":")[0] if ":" in r["id"] else "codex")
            == args["source"]
        ]
    if key == "review":
        return collection.review(db, rows, args)
    if key == "candidates":
        q = args.get("q", "").casefold()
        rows = [
            r
            for r in rows
            if q in " ".join((r["id"], r["project"], r["title"])).casefold()
        ]
        return {**page(rows, args), "errors": data["errors"]}
    return page(rows, args)


# Bind a single use preview to this stdio session, exact library and exact arguments.
_pending = {}


def preview(key, args):
    token = args.pop("token", None)
    confirm = args.pop("confirm", None)
    phrase = GUARDED[key]
    if "rows" in args:
        phrase += " " + str(len(args["rows"]))
    config = desk.CONFIG.read_bytes() if desk.CONFIG.exists() else None
    now = time.monotonic()
    for old, entry in list(_pending.items()):
        if entry[0] <= now:
            del _pending[old]
    binding = (key, config, args)
    if token is None and confirm is None:
        token = secrets.token_urlsafe(24)
        _pending[token] = (now + 300, binding)
        return {
            "confirmation_required": True,
            "operation": key,
            "arguments": args,
            "token": token,
            "confirm": phrase,
            "expires_in": 300,
            "message": "尚未执行。向用户展示影响范围，取得明确确认后再提交。",
        }
    if _pending.pop(token, (None, None))[1] != binding or confirm != phrase:
        raise ValueError("预览已过期、参数变化或确认词不符，请重新预览")
    if key in ("delete", "purge", "restore"):
        args["confirm"] = phrase
    return None


def call(name, arguments):
    validate(arguments, TOOLS[name]["inputSchema"])
    args = arguments.copy()
    key = name.removeprefix("archive_")
    if key in GUARDED:
        review = preview(key, args)
        if review:
            return review
    if key == "info":
        return cli("info")
    if key == "detect_plan":
        return cli("detect", "--plan")
    if key == "detect":
        return desk.detection(local=args.get("local", False))
    if key == "survey":
        return desk.detection(submitted=args)
    if key == "setup":
        options = ["--clients", *args["clients"]] if "clients" in args else []
        return cli(
            "setup",
            "--name=" + args["name"],
            "--directory=" + args["directory"],
            *options,
        )
    if key.startswith("web_"):
        return cli(key.removeprefix("web_"))
    if key == "update":
        import upgrade

        return {"message": upgrade.update()}
    if key in ("source", "adapt", "import"):
        for field in ("repo", "input", "mapping"):
            if field in args and not Path(args[field]).is_absolute():
                raise ValueError("请指定本机绝对路径")
        fields = args.pop("fields", None)
        if fields and "mapping" in args:
            raise ValueError("fields 和 mapping 不能同时使用")
        options = ["--" + k + "=" + v for k, v in args.items() if k != "inspect"]
        if args.get("inspect"):
            options.append("--inspect")
        if key == "import":
            options.append("--enable")
        if fields:
            with tempfile.TemporaryDirectory() as folder:
                mapping = Path(folder) / "mapping.json"
                mapping.write_text(json.dumps(fields), encoding="utf-8")
                return cli("adapt", *options, "--mapping=" + str(mapping))
        return cli("source" if key == "source" else "adapt", *options)
    if key == "appearance":
        return manage.appearance()
    if not desk.CONFIG.is_file():
        raise ValueError("请先调用 archive_setup 初始化知识库")
    config = json.loads(desk.CONFIG.read_text(encoding="utf-8"))
    path = Path(config["directory"]) / desk.DB
    if path.is_symlink() or not path.is_file():
        raise ValueError("无法读取当前知识库")
    if key in ("sync", "index"):
        return cli(key)
    if key == "alias":
        return cli("alias", "--", args["project"], *args["names"])
    if key in ("select", "unselect"):
        return cli("archive" if key == "select" else "unarchive", "--id=" + args["id"])
    if key == "discover":
        return cli("sessions", *["--" + k + "=" + str(v) for k, v in args.items()])
    if key in (
        "clients",
        "library",
        "overview",
        "sessions",
        "review",
        "messages",
        "candidates",
        "inspect",
        "picture",
        "pictures",
        "export",
        "aliases",
    ):
        with closing(desk.sources.readonly(path)) as db:
            db.row_factory = sqlite3.Row
            if db.execute("PRAGMA application_id").fetchone()[0] != 1095910212:
                raise ValueError("无效索引")
            return read(db, path, config, key, args)
    if key == "recover":
        args["trash"] = True
    if key == "collect":
        ids = args["ids"]
        if len(ids) != len(set(ids)):
            raise ValueError("会话重复")
        failed = []
        for i in range(0, len(ids), 500):
            result = manage.execute(
                path, {"action": "collect", "ids": ids[i : i + 500]}
            )
            failed.extend(result["failed"])
        return {"collected": len(ids) - len(failed), "failed": failed}
    action = {
        "connect": "clients",
        "open_directory": "open-directory",
        "set_appearance": "appearance",
    }.get(key, key)
    return manage.execute(path, {"action": action, **args})
