"""Read models shared by MCP and the local viewer."""

import json
import sqlite3

from archive_desk.core import desk
from archive_desk.integrations import sources
from archive_desk.services import (
    catalog,
    cleanup_batches,
    collection,
    documents,
    explore,
    insights,
    manage,
    pictures,
    project_names,
    reading,
)


def project_directory(db):
    """原路径清单供筛选和首页使用，项目目录另外按来源聚合，不修改归档。"""
    paths = {}
    clients = {}
    for path, source, n, personal in db.execute(
        f"""SELECT coalesce(t.project,''),
            CASE WHEN instr(t.id,':') THEN substr(t.id,1,instr(t.id,':')-1)
                 ELSE 'codex' END, count(*), sum({collection.personal_document(db)})
            FROM tasks t GROUP BY 1,2 ORDER BY 1,3 DESC,2"""
    ):
        item = paths.setdefault(path, {"path": path, "n": 0, "personal": 0})
        item["n"] += n
        item["personal"] += personal
        clients.setdefault(path, []).append({"source": source, "n": n})

    # 有效逻辑项目优先。只对完整桌面路径归一化，避免同名目录或个人资料误合并。
    linked = {}
    for card in catalog.cards(db, "逻辑项目"):
        if catalog.current(db, card):
            for path in card["paths"]:
                if path:
                    linked.setdefault(path, ("card", card["key"]))

    identities = {}
    encoded = {}
    for path in paths:
        key = path
        if path.startswith("/Users/") or path[1:3] in (":\\", ":/"):
            key = path.replace("\\", "/").rstrip("/").casefold()
        identity = linked.get(path, ("path", key))
        identities[path] = identity
        if key.startswith("/") or key[1:3] == ":/":
            slug = key.strip("/").replace("/", "-").replace(":", "-")
            encoded.setdefault(slug, set()).add(identity)

    groups = {}
    for path, rows in clients.items():
        identity = identities[path]
        # 从完整路径正向生成客户端编码；多条路径编码相同时，保留独立来源。
        if path not in linked and all(
            r["source"] in ("cursor", "claude") for r in rows
        ):
            slug = path.lstrip("-")
            candidates = encoded.get(slug) or encoded.get(slug.casefold())
            if candidates and len(candidates) == 1:
                identity = next(iter(candidates))
        group = groups.setdefault(identity, {"n": 0, "paths": []})
        group["n"] += paths[path]["n"]
        group["paths"].append({"path": path, "clients": rows})

    for group in groups.values():
        # 主行以完整路径为先，避免会话数变化导致行内编辑对象切换。
        group["paths"].sort(
            key=lambda p: ("/" not in p["path"] and "\\" not in p["path"], p["path"])
        )
        group["path"] = group["paths"][0]["path"]
    return tuple(
        sorted(items, key=lambda row: (-row["n"], row["path"]))
        for items in (paths.values(), groups.values())
    )


def query(db, route, params, name):
    """Keep message bodies out of list responses and bind all search values."""
    db.row_factory = sqlite3.Row
    if route == "/personal-folders":
        return documents.folders(db)
    if route == "/personal":
        return documents.personal(db, params)
    if route == "/explore":
        return explore.search(db, params)
    if route == "/facets":
        return catalog.facets(db)
    if route == "/card-history":
        rows = []
        if catalog.exists(db, "card_history"):
            rows = [
                json.loads(r[0])
                for r in db.execute(
                    "SELECT data FROM card_history WHERE key=? ORDER BY revision DESC",
                    (params["key"],),
                )
            ]
        return {"rows": rows}
    if route == "/cards":
        rows = catalog.cards(db, params.get("kind", ""))
        for card in rows:
            if catalog.expired(card):
                card["expired"] = True
            if card.get("evidence"):
                card["timeline"] = catalog.timeline(db, card)
        return {"rows": rows}
    if route in ("/cleanup-history", "/cleanup-items"):
        db.execute("BEGIN")
        return cleanup_batches.history(
            db, params["batch"] if route == "/cleanup-items" else None
        )
    if route == "/cleanup":
        db.execute("BEGIN")
        if params.get("all") != "1":
            return cleanup_batches.listing(db)
        return collection.review(
            db,
            collection.sessions(db, {}),
            {
                "scope": "smart",
                "limit": -1,
                "compact": True,
                "allResults": params.get("all") == "1",
            },
        )
    if route == "/insights":
        return insights.report(
            db,
            {
                **params,
                "weekly": params.get("weekly") == "1",
                "facts": params.get("facts") == "1",
                "pending": params.get("pending") == "1",
                "limit": max(1, min(100, int(params.get("limit", 20)))),
                "skip": max(0, int(params.get("skip", 0))),
            },
        )
    if route == "/library":
        projects, groups = project_directory(db)
        clients, pending = sources.connections(db)
        return {
            "name": name,
            "searches": [
                json.loads(r[0])
                for r in db.execute(
                    "SELECT value FROM archive_options WHERE key GLOB 'search:*' ORDER BY rowid DESC"
                )
            ]
            if catalog.exists(db, "archive_options")
            else [],
            **(
                {"names": names}
                if (names := project_names.read(db, "project:"))
                else {}
            ),
            **({"chineseNames": cn} if (cn := project_names.read(db)) else {}),
            "projects": projects,
            "projectGroups": groups,
            "clients": sorted(clients),
            "chooseClients": pending,
        }
    if route == "/clients":
        clients, pending = sources.connections(db)
        report = desk.detection(local=params.get("mode") == "local")
        # Legacy entries are not proof an app is currently installed.
        if clients is sources.LEGACY:
            clients = clients.intersection(report["detected"])
            if db.execute(
                "SELECT 1 FROM sqlite_master WHERE name='auto_clients'"
            ).fetchone():
                clients.update(
                    r[0] for r in db.execute("SELECT source FROM auto_clients")
                )
        return {**report, "connected": sorted(clients), "pending": pending}
    if route == "/sessions":
        trash = params.get("trash") == "1"
        if trash and not manage.ready(db):
            return []
        return collection.sessions(db, params)
    if route == "/inspect":
        return collection.inspect_archive(
            db, params["kind"], params.get("full") in (True, "1")
        )
    if route == "/pictures":
        try:
            return pictures.manifest(db, params["id"])
        except sources.ERRORS:
            return None
    if route == "/messages":
        if params.get("plan"):
            return reading.preview(db, params["id"], params["plan"])
        if params.get("paragraphs") == "1":
            return reading.messages(
                db, params["id"], pictures.messages(db, params["id"])
            )
        return pictures.messages(db, params["id"])
    raise KeyError(route)
