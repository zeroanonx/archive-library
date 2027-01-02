"""Initialize the SQLite library and associated indexes."""

from archive_desk.services import insights


def schema(db):
    insights.schema(db)
    db.executescript("""
        CREATE TABLE IF NOT EXISTS tasks(id TEXT PRIMARY KEY, project, title, started,
            archived, branch, file, signature);
        CREATE TABLE IF NOT EXISTS entries(id, line, time, role, body, PRIMARY KEY(id,line));
        CREATE TABLE IF NOT EXISTS personal_folders(id TEXT PRIMARY KEY,name TEXT UNIQUE NOT NULL);
        CREATE TABLE IF NOT EXISTS personal_locations(id TEXT PRIMARY KEY,folder TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS personal_folder_files ON personal_locations(folder);
        CREATE TABLE IF NOT EXISTS document_areas(id TEXT PRIMARY KEY,area TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS selected(id TEXT PRIMARY KEY, added REAL);
    """)
    db.executescript("""
        CREATE TABLE IF NOT EXISTS bin_tasks AS SELECT * FROM tasks WHERE 0;
        CREATE UNIQUE INDEX IF NOT EXISTS bin_id ON bin_tasks(id);
        CREATE TABLE IF NOT EXISTS bin_entries AS SELECT * FROM entries WHERE 0;
        CREATE UNIQUE INDEX IF NOT EXISTS bin_line ON bin_entries(id,line);
        CREATE TABLE IF NOT EXISTS labels(id TEXT PRIMARY KEY, alias TEXT, starred INTEGER DEFAULT 0, pinned INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS reading_plans(id TEXT,signature TEXT,plan TEXT,mode TEXT,positions TEXT,PRIMARY KEY(id,signature));
        CREATE TABLE IF NOT EXISTS queue_handoffs(
            uid TEXT PRIMARY KEY,batch TEXT,position INTEGER,kind TEXT,
            delegate INTEGER,expires REAL,claimed INTEGER);
        CREATE TABLE IF NOT EXISTS cleanup_batches(batch TEXT PRIMARY KEY,ticket TEXT UNIQUE,kind TEXT,created INTEGER,state TEXT);
        CREATE TABLE IF NOT EXISTS cleanup_items(batch TEXT,n INTEGER,id TEXT,signature TEXT,stamp TEXT,scope TEXT,result TEXT,detail TEXT,owned INTEGER DEFAULT 0,PRIMARY KEY(batch,n));
        CREATE INDEX IF NOT EXISTS cleanup_item_id ON cleanup_items(id,owned);
        CREATE TABLE IF NOT EXISTS cleanup_proposals(batch TEXT,n INTEGER,mode TEXT,reason TEXT,PRIMARY KEY(batch,n));
        CREATE TABLE IF NOT EXISTS cleanup_checks(id TEXT PRIMARY KEY,signature TEXT,stamp TEXT);
        CREATE TRIGGER IF NOT EXISTS release_trash AFTER DELETE ON bin_tasks BEGIN
            UPDATE cleanup_items SET owned=0 WHERE id=old.id AND result='trash' AND owned=1;
        END;
        CREATE TRIGGER IF NOT EXISTS release_plan AFTER DELETE ON reading_plans BEGIN
            UPDATE cleanup_items SET owned=0 WHERE id=old.id AND result='partial' AND owned=1;
        END;
        CREATE TRIGGER IF NOT EXISTS release_keep AFTER DELETE ON cleanup_choices BEGIN
            UPDATE cleanup_items SET owned=0 WHERE id=old.id AND result='keep' AND owned=1;
        END;
        CREATE TABLE IF NOT EXISTS removed_images(id TEXT, token TEXT, PRIMARY KEY(id,token));
        CREATE TABLE IF NOT EXISTS dismissed(id TEXT PRIMARY KEY);
        CREATE TABLE IF NOT EXISTS client_access(id INTEGER PRIMARY KEY CHECK(id=1), clients TEXT NOT NULL, pending INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS auto_clients(source TEXT PRIMARY KEY);
        CREATE TABLE IF NOT EXISTS baseline(id TEXT PRIMARY KEY, position INTEGER, kind TEXT);
        CREATE TABLE IF NOT EXISTS excluded(project TEXT PRIMARY KEY);
        CREATE TABLE IF NOT EXISTS deleted(id TEXT PRIMARY KEY);
        CREATE TABLE IF NOT EXISTS sync_log(at TEXT, refreshed INTEGER, added INTEGER, pending INTEGER, detail TEXT);
    """)
