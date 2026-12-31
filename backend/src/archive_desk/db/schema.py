"""Initialize the SQLite library and associated indexes."""

from archive_desk.services import insights


def schema(db):
    insights.schema(db)
    db.executescript("""
        CREATE TABLE IF NOT EXISTS tasks(id TEXT PRIMARY KEY, project, title, started,
            archived, branch, file, signature);
        CREATE TABLE IF NOT EXISTS entries(id, line, time, role, body, PRIMARY KEY(id,line));
        CREATE TABLE IF NOT EXISTS selected(id TEXT PRIMARY KEY, added REAL);
    """)
    db.executescript("""
        CREATE TABLE IF NOT EXISTS bin_tasks AS SELECT * FROM tasks WHERE 0;
        CREATE UNIQUE INDEX IF NOT EXISTS bin_id ON bin_tasks(id);
        CREATE TABLE IF NOT EXISTS bin_entries AS SELECT * FROM entries WHERE 0;
        CREATE UNIQUE INDEX IF NOT EXISTS bin_line ON bin_entries(id,line);
        CREATE TABLE IF NOT EXISTS labels(id TEXT PRIMARY KEY, alias TEXT, starred INTEGER DEFAULT 0, pinned INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS removed_images(id TEXT, token TEXT, PRIMARY KEY(id,token));
        CREATE TABLE IF NOT EXISTS dismissed(id TEXT PRIMARY KEY);
        CREATE TABLE IF NOT EXISTS client_access(id INTEGER PRIMARY KEY CHECK(id=1), clients TEXT NOT NULL, pending INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS auto_clients(source TEXT PRIMARY KEY);
        CREATE TABLE IF NOT EXISTS baseline(id TEXT PRIMARY KEY, position INTEGER, kind TEXT);
        CREATE TABLE IF NOT EXISTS excluded(project TEXT PRIMARY KEY);
        CREATE TABLE IF NOT EXISTS deleted(id TEXT PRIMARY KEY);
        CREATE TABLE IF NOT EXISTS sync_log(at TEXT, refreshed INTEGER, added INTEGER, pending INTEGER, detail TEXT);
    """)
