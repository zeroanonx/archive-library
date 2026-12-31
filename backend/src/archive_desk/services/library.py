"""Read models shared by MCP and the local viewer."""

import sqlite3

from archive_desk.core import desk
from archive_desk.integrations import sources
from archive_desk.services import (
    catalog,
    collection,
    explore,
    insights,
    manage,
    pictures,
    project_names,
)


def query(db, route, params, name):
    """Keep message bodies out of list responses and bind all search values."""
    db.row_factory = sqlite3.Row
    if route == "/explore":
        return explore.search(db, params)
    if route == "/facets":
        return catalog.facets(db)
    if route == "/cards":
        rows = catalog.cards(db, params.get("kind", ""))
        for card in rows:
            if card.get("evidence"):
                card["timeline"] = catalog.timeline(db, card)
        return {"rows": rows}
    if route == "/cleanup":
        db.execute("BEGIN")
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
        projects = db.execute(
            "SELECT coalesce(project,'') path,count(*) n FROM tasks GROUP BY 1 ORDER BY n DESC,path"
        )
        clients, pending = sources.connections(db)
        return {
            "name": name,
            **(
                {"names": names}
                if (names := project_names.read(db, "project:"))
                else {}
            ),
            **({"chineseNames": cn} if (cn := project_names.read(db)) else {}),
            "projects": [dict(row) for row in projects],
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
        return pictures.messages(db, params["id"])
    raise KeyError(route)
