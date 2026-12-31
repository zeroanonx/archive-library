"""Parse archive commands and coordinate CLI output and errors."""

import argparse
import json
import plistlib
import sqlite3
import sys
from pathlib import Path

from archive_desk.core import desk
from archive_desk.db.schema import schema
from archive_desk.infrastructure import desktop
from archive_desk.integrations import sources
from archive_desk.services import explore, retrieval


def output(value):
    print(json.dumps(value, ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="cmd", required=True)
    for cmd in ("status", "sync", "stop", "watch"):
        sub.add_parser(cmd)
    sub.add_parser("web")
    detect = sub.add_parser("detect")
    mode = detect.add_mutually_exclusive_group()
    mode.add_argument(
        "--ai", action="store_true", help="从标准输入接收当前 AI 的检测结果"
    )
    mode.add_argument("--local", action="store_true", help="仅执行本地检测")
    mode.add_argument(
        "--plan", action="store_true", help="显示宿主检测规范，不执行扫描"
    )
    adapt = sub.add_parser("adapt")
    adapt.add_argument("--source", required=True)
    adapt.add_argument("--input", required=True, type=Path)
    adapt.add_argument("--mapping", type=Path)
    activation = adapt.add_mutually_exclusive_group()
    activation.add_argument("--enable", action="store_true")
    activation.add_argument("--inspect", action="store_true")

    setup = sub.add_parser("setup")
    setup.add_argument("--clients", nargs="*", choices=sorted(sources.BUILTINS))
    setup.add_argument("--name", required=True)
    setup.add_argument("--directory", required=True)
    query = sub.add_parser("search")
    query.add_argument("--explore", help="综合检索词，可为空串")
    for k in ("tag", "field", "branch", "date", "status", "kind", "related"):
        query.add_argument("--" + k, default="")
    for k in ("starred", "pinned", "vector", "boost"):
        query.add_argument("--" + k, action="store_true")
    sub.add_parser("index")
    history = sub.add_parser("source")
    history.add_argument("--repo", required=True)
    selector = history.add_mutually_exclusive_group(required=True)
    selector.add_argument("--keyword")
    selector.add_argument("--commit")
    history.add_argument("--start", default="0000")
    history.add_argument("--end", default="9999")
    alias = sub.add_parser("alias")
    alias.add_argument("project")
    alias.add_argument("names", nargs="*")
    query.add_argument("--source")
    query.add_argument("--question", default="")
    query.add_argument("--result-skip", type=int, default=0)
    query.add_argument("--stage", choices=["summary", "evidence"], default="summary")
    query.add_argument("--turn", type=int, default=0)
    listing = sub.add_parser("sessions")
    listing.add_argument(
        "--source", required=True, choices=sorted(sources.BUILTINS - {"codex"})
    )
    listing.add_argument("--project", default="")
    listing.add_argument("--limit", type=int, default=10)
    listing.add_argument("--skip", type=int, default=0)
    for action in ("archive", "unarchive"):
        sub.add_parser(action).add_argument("--id", required=True)
    query.add_argument("--recent", action="store_true")
    query.add_argument("words", nargs="*")
    for key, default in (
        ("id", ""),
        ("project", ""),
        ("category", ""),
        ("start", "0000"),
        ("end", "9999"),
    ):
        query.add_argument("--" + key, default=default)
    for key, default in (
        ("line", 0),
        ("offset", 0),
        ("skip", 0),
        ("excerpts", 3),
        ("limit", 6),
    ):
        query.add_argument("--" + key, type=int, default=default)
    args = parser.parse_args()
    if args.cmd == "search" and args.result_skip < 0:
        parser.error("--result-skip 不能小于零")
    if (
        args.cmd == "search"
        and args.question
        and (args.words or args.line or args.recent)
    ):
        parser.error("--question 与关键词、--line、--recent 不能混用")
    if args.cmd == "detect":
        if args.plan:
            return output(
                {
                    "clients": sorted(sources.BUILTINS),
                    "root": str(desk.ROOT),
                    "hints": sources.catalog.HINTS,
                    "locations": {
                        key: list(map(str, paths))
                        for key, paths in sources.catalog.legacy_paths(
                            sources.HOME, desk.ROOT, sources.CURSOR, sources.OPEN
                        ).items()
                    },
                    "patterns": {
                        key: sources.catalog.patterns_for(key)
                        for key in sources.catalog.EXTRA
                    },
                    "exports": str(
                        Path(
                            json.loads(desk.CONFIG.read_text(encoding="utf-8"))[
                                "directory"
                            ]
                        )
                        / "exports"
                    )
                    if desk.CONFIG.exists()
                    else None,
                    "response": {"complete": True, "clients": [], "unknown": []},
                    "opaque": sources.catalog.OPAQUE,
                    "apps": sources.catalog.APPS,
                }
            )
        survey = None
        if args.ai:
            try:
                survey = json.load(sys.stdin)
            except (ValueError, OSError):
                survey = {}
            if survey is None:
                survey = {}
        return output(desk.detection(submitted=survey, local=args.local))
    if args.cmd == "source":
        from archive_desk.services.history import history as lookup

        try:
            return output(lookup(args))
        except sources.ERRORS as exc:
            parser.error(str(exc))
    if args.cmd == "stop":
        desk.watch(False)
        return output({"watch": False})
    if args.cmd == "setup":
        directory = Path(args.directory).expanduser()
        if (
            not args.name.strip()
            or not directory.is_absolute()
            or directory.resolve().is_relative_to(desk.ROOT)
        ):
            parser.error("提供非空名称和 Codex 数据目录以外的绝对路径")
        config = {"name": args.name.strip(), "directory": str(directory.resolve())}
    elif desk.CONFIG.exists():
        config = json.loads(desk.CONFIG.read_text(encoding="utf-8"))
    else:
        return output(
            {
                "setup_required": True,
                "preset": desk.DEFAULT,
                **desk.detection(),
            }
        )
    if args.cmd == "status":
        return output(
            dict(
                **config,
                **desk.detection(directory=Path(config["directory"])),
                agent_file=desk.AGENT.exists(),
                database=(Path(config["directory"]) / desk.DB).exists(),
            )
        )
    if args.cmd == "web":
        from archive_desk.api.viewer import serve

        return serve(Path(config["directory"]) / desk.DB, config["name"])
    if args.cmd == "watch":
        desk.watch(True)
        return output({"watch": True})
    desk.SUPPORT.mkdir(parents=True, exist_ok=True)
    with (desk.SUPPORT / "sync.lock").open("a") as lock:
        desktop.lock_file(lock, wait=True)
        directory = Path(config["directory"])
        if args.cmd == "setup":
            directory.mkdir(mode=0o700, parents=True, exist_ok=True)
            (directory / "inbox").mkdir(mode=0o700, exist_ok=True)
        if args.cmd == "adapt":
            from archive_desk.integrations.adapters import adapt

            try:
                return output(adapt(directory, args))
            except sources.ERRORS as exc:
                parser.error(str(exc))
        dest = directory / desk.DB
        if dest.is_symlink():
            parser.error("索引文件不能为符号链接")
        db = sqlite3.connect(dest)
        db.row_factory = sqlite3.Row
        fresh = db.execute("PRAGMA application_id").fetchone()[0] != 1095910212
        if fresh:
            if db.execute("SELECT count(*) FROM sqlite_master").fetchone()[0]:
                parser.error("目标存在其他数据库")
            db.execute("PRAGMA application_id=1095910212")
        try:
            if args.cmd in ("index", "alias"):
                if fresh:
                    parser.error("请先初始化知识库")
                if args.cmd == "alias":
                    return output(retrieval.set_aliases(db, args.project, args.names))
                retrieval.refresh(db)
                return output(
                    {"turns": db.execute("SELECT count(*) FROM turns").fetchone()[0]}
                )
            initial = set()
            if args.cmd == "setup" and (fresh or args.clients is not None):
                schema(db)
                initial = desk.connect_clients(
                    db, args.clients or [], pending=args.clients is None
                )
                if fresh:
                    initial = set(args.clients or [])
            # Scheduled searches use the last snapshot. On-demand mode refreshes first.
            if args.cmd == "search" and desk.AGENT.exists():
                if args.question:
                    retrieval.refresh(db)
                result = {"snapshot": True}
            else:
                result = desk.sync(db, directory, args, initial)
            if args.cmd == "search":
                if args.explore is not None:
                    db.row_factory = sqlite3.Row
                    result.update(
                        explore.search(
                            db,
                            {**vars(args), "q": args.explore, "skip": args.result_skip},
                        )
                    )
                else:
                    result.update(desk.search(db, args))
        except sources.ERRORS as exc:
            parser.error(str(exc))
        if args.cmd == "setup":
            connected, pending = sources.connections(db)
            result.update(
                **desk.detection(directory=Path(config["directory"])),
                clients=sorted(connected),
                choose_clients=pending,
            )
            tmp = desk.CONFIG.with_suffix(".tmp")
            tmp.write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")
            tmp.replace(desk.CONFIG)
        db.close()
        output(dict(**config, **result))


def scheduled():
    """Windows tasks restore the configured Codex directory before syncing."""
    # Help must work even before setup or after the schedule is removed.
    if desktop.WINDOWS and sys.argv[1:] == ["sync"]:
        sys.stderr = (desk.SUPPORT / "sync.err").open("a", encoding="utf-8")
        desk.ROOT = Path(plistlib.loads(desk.AGENT.read_bytes())["root"])
        desk.ARCHIVE = desk.ROOT / "archived_sessions"
    main()
