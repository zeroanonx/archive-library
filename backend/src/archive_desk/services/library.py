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
        projects = db.execute(
            f"""SELECT coalesce(t.project,'') path,count(*) n,
                sum({collection.personal_document(db)}) personal
                FROM tasks t GROUP BY 1 ORDER BY n DESC,path"""
        )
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
        if params.get("plan"):
            return reading.preview(db, params["id"], params["plan"])
        if params.get("paragraphs") == "1":
            return reading.messages(
                db, params["id"], pictures.messages(db, params["id"])
            )
        return pictures.messages(db, params["id"])
    raise KeyError(route)
