"""Local requirement index. Evidence always points into the original entries."""

import math
import re
from collections import Counter
from pathlib import Path
from urllib.parse import unquote

from archive_desk.integrations import clients
from archive_desk.services import catalog, insights, project_names

CHINESE = re.compile(r"[\u3400-\u9fff]+")
IDENTIFIER = re.compile(r"[a-z0-9_]+")
FILE = re.compile(
    r"(?<![\w:/.-])((?:[\w@%+.-]+/|/)*[\w@%+.-]+\."
    r"(?:vue|[jt]sx?|mjs|cjs|py|java|go|php|rs|swift|kt|css|scss|less|html|sql|xml|json|ya?ml|sh|rb|dart|wxml|wxss))"
    r"(?::(\d+)|#L(\d+))?(?![\w.-])",
    re.IGNORECASE,
)
COMMIT = re.compile(
    r"(?:commit|提交(?:号|哈希)?)[\s:：为`*]+([a-f0-9]{7,40})\b", re.IGNORECASE
)


def clean(body):
    return body.split("<oai-mem-citation>", 1)[0].strip()


def features(body):
    body = body.casefold()
    terms = set(IDENTIFIER.findall(body))
    for run in CHINESE.findall(body):
        terms.update(run[i : i + 2] for i in range(len(run) - 1))
        if len(run) == 1:
            terms.add(run)
    return terms


def groups(rows):
    """Separate user requests, keeping consecutive instructions before a reply together."""
    turn = []
    for row in rows:
        if row["role"] == "user" and turn and turn[-1]["role"] != "user":
            yield turn
            turn = []
        turn.append(row)
    if turn:
        yield turn


def summarize(rows):
    request, reply, terms = [], [], set()
    for row in rows:
        body = clean(row["body"])
        terms.update(features(body))
        if row["role"] == "user":
            request.append(body)
        elif row["role"] == "assistant":
            reply.append(body)
    return (
        " ".join(" ".join(request).split())[:220],
        " ".join(" ".join(reply).split())[:320],
        terms,
    )


def refresh(db):
    # Keep source rows authoritative, including changes by older sync scripts.
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='turns'").fetchone():
        db.executescript("""
            BEGIN IMMEDIATE;
            CREATE TABLE turns(uid TEXT, first INTEGER, last INTEGER, time TEXT, request TEXT, summary TEXT,
                UNIQUE(uid,first));
            CREATE VIRTUAL TABLE turn_terms USING fts5(terms, tokenize="ascii tokenchars '_'" , detail=none);
            CREATE VIRTUAL TABLE term_stats USING fts5vocab(turn_terms,'row');
            CREATE TABLE dirty_turns(uid TEXT PRIMARY KEY);
            INSERT INTO dirty_turns SELECT id FROM tasks;
            CREATE TRIGGER turn_insert AFTER INSERT ON entries BEGIN
                INSERT OR IGNORE INTO dirty_turns VALUES(new.id);
            END;
            CREATE TRIGGER turn_delete AFTER DELETE ON entries BEGIN
                DELETE FROM turns WHERE uid=old.id;
                INSERT OR IGNORE INTO dirty_turns VALUES(old.id);
            END;
            CREATE TRIGGER turn_cleanup AFTER DELETE ON turns BEGIN
                DELETE FROM turn_terms WHERE rowid=old.rowid;
            END;
            COMMIT;
        """)
    with db:
        # Rebuild old merged turns once. This only replaces derived search rows.
        insights.schema(db)
        if not db.execute(
            "SELECT 1 FROM archive_options WHERE key='literal_turns_v1'"
        ).fetchone():
            db.execute("INSERT OR IGNORE INTO dirty_turns SELECT id FROM tasks")
            db.execute("INSERT INTO archive_options VALUES('literal_turns_v1','1')")
        # 旧库仅为资料补建文件名索引，不改写正文和证据行号。
        if not db.execute(
            "SELECT 1 FROM archive_options WHERE key='document_names_v1'"
        ).fetchone():
            db.execute(
                "INSERT OR IGNORE INTO dirty_turns SELECT id FROM tasks WHERE id LIKE 'documents:%'"
            )
            db.execute("INSERT INTO archive_options VALUES('document_names_v1','1')")
        for (uid,) in db.execute("SELECT uid FROM dirty_turns").fetchall():
            db.execute("DELETE FROM turns WHERE uid=?", (uid,))
            rows = db.execute("SELECT * FROM entries WHERE id=? ORDER BY line", (uid,))
            title = (
                db.execute("SELECT title FROM tasks WHERE id=?", (uid,)).fetchone()
                if uid.startswith("documents:")
                else None
            )
            for group in groups(rows):
                request, summary, terms = summarize(group)
                if title:
                    terms.update(features(title[0]))
                cursor = db.execute(
                    "INSERT INTO turns VALUES(?,?,?,?,?,?)",
                    (
                        uid,
                        group[0]["line"],
                        group[-1]["line"],
                        group[0]["time"],
                        request,
                        summary,
                    ),
                )
                db.execute(
                    "INSERT INTO turn_terms(rowid,terms) VALUES(?,?)",
                    (cursor.lastrowid, " ".join(sorted(terms))),
                )
            db.execute("DELETE FROM dirty_turns WHERE uid=?", (uid,))
        insights.refresh(db, locations)
        catalog.refresh(db)


def aliases(db):
    if db.execute(
        "SELECT 1 FROM sqlite_master WHERE name='project_aliases'"
    ).fetchone():
        return dict(db.execute("SELECT alias,project FROM project_aliases"))
    return {}


normalize = project_names.normalize


def set_aliases(db, project, names):
    names = {normalize(n) for n in names}
    if "" in names or not project.strip():
        raise ValueError("项目和别名不能为空")
    with db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS project_aliases(alias TEXT PRIMARY KEY, project TEXT)"
        )
        db.execute("DELETE FROM project_aliases WHERE project=?", (project,))
        db.executemany(
            "INSERT INTO project_aliases VALUES(?,?)", ((n, project) for n in names)
        )
    return aliases(db)


def resolve(db, question, project, names):
    mapping = {project_names.normalize(name): name for name in names.values()}
    for value in project_names.read(db, "project:").values():
        mapping.setdefault(normalize(value), value)
    for card in catalog.cards(db, "逻辑项目"):
        if catalog.current(db, card):
            for value in [card["title"], *card["aliases"]]:
                mapping[normalize(value)] = value
    mapping.update(aliases(db))
    project = mapping.get(normalize(project), project)
    text = question.casefold().strip()
    for name in sorted(mapping, key=len, reverse=True):
        if (
            project
            and project != mapping[name]
            and normalize(names.get(project, "")) != name
        ):
            continue
        if name in normalize(text):
            project = project or mapping[name]
            text = re.sub(r"\s*".join(map(re.escape, name)), "", text).strip()
            break
    text = re.sub(r"(?<![a-z0-9])\s+|\s+(?![a-z0-9])", "", " ".join(text.split()))
    return project, text.strip(" ，,。?？")


def locations(rows, project):
    """Parse citations as data only. Never open a path supplied by an archive."""
    files, commits = {}, {}
    for row in rows:
        body = clean(row["body"])
        for match in FILE.finditer(body):
            path = Path(unquote(match[1]))
            if (
                ".." in path.parts
                or ".zero-tui" in path.parts
                or ".codex" in path.parts
            ):
                continue
            if not path.is_absolute() and Path(project).is_absolute():
                path = Path(project) / path
            number = match[2] or match[3]
            key = (str(path), int(number) if number and len(number) < 10 else None)
            files.setdefault(
                key,
                {
                    "path": key[0],
                    "line": key[1],
                    "evidence_line": row["line"],
                    "role": row["role"],
                },
            )
        if row["role"] == "assistant":
            for sha in COMMIT.findall(body):
                commits.setdefault(sha, row["line"])
    return list(files.values()), commits


def ready(db):
    return bool(
        db.execute("SELECT 1 FROM sqlite_master WHERE name='dirty_turns'").fetchone()
        and not db.execute("SELECT 1 FROM dirty_turns LIMIT 1").fetchone()
    )


def code_neighbors(db, lexical):
    """Learn business term to identifier associations from binary turn vectors."""
    if not any(CHINESE.search(t) for t in lexical):
        return {}
    # A shared turn contributes once. Require repeated support and high cosine
    # similarity to avoid expanding a query to incidental code or common words.
    match = " AND ".join(f'"{t}"' for t in sorted(lexical))
    counts = Counter()
    n = 0
    for (terms,) in db.execute(
        "SELECT terms FROM turn_terms WHERE turn_terms MATCH ?", (match,)
    ):
        n += 1
        counts.update(
            t
            for t in terms.split()
            if len(t) >= 5 and IDENTIFIER.fullmatch(t) and not t.isdecimal()
        )
    neighbors = {}
    for term, shared in counts.items():
        if shared < 2 or shared < 0.75 * n or term in lexical:
            continue
        freq = db.execute(
            "SELECT doc FROM term_stats WHERE term=?", (term,)
        ).fetchone()[0]
        cosine = shared / math.sqrt(n * freq)
        if cosine >= 0.75 and freq > shared:
            neighbors[term] = cosine
    return neighbors


def scope_ids(db, args, category):
    """在排序分页前限定来源。未标记归属的旧资料属于公共区。"""
    ids = insights.category_ids(db, category)
    area = getattr(args, "area", "")
    if not area:
        return ids
    folder = getattr(args, "folder", "")
    values = ()
    if area == "sessions":
        sql = "SELECT id FROM tasks WHERE id NOT LIKE 'documents:%'"
    else:
        sql = "SELECT id FROM tasks WHERE id LIKE 'documents:%'"
        if catalog.exists(db, "document_areas"):
            sql += " AND coalesce((SELECT area FROM document_areas WHERE id=tasks.id),'public')=?"
            values = (area,)
        elif area == "personal":
            return set()
        if folder:
            if not all(
                catalog.exists(db, t)
                for t in ("personal_locations", "personal_folders")
            ):
                return set()
            sql += """ AND id IN (SELECT l.id FROM personal_locations l
                JOIN personal_folders f ON f.id=l.folder WHERE f.name=?)"""
            values += (folder,)
    selected = {row[0] for row in db.execute(sql, values)}
    return selected if ids is None else selected & ids


def candidates(db, terms, project, args, paths):
    # Only generated tokens reach MATCH. Raw questions never become FTS syntax.
    category = getattr(args, "category", "")
    ids = scope_ids(db, args, category)
    match = " OR ".join(f'"{t}"' for t in sorted(terms))
    sql = """SELECT t.*, r.first,r.last,r.time,r.request,r.summary, turn_terms.terms
             FROM turn_terms JOIN turns r ON r.rowid=turn_terms.rowid
             JOIN tasks t ON t.id=r.uid WHERE turn_terms MATCH ?"""
    for row in db.execute(sql, (match,)):
        uid = row["id"]
        if ids is not None and uid not in ids:
            continue
        source = uid.partition(":")[0] if ":" in uid else "codex"
        if args.source and args.source != source or not uid.startswith(args.id):
            continue
        if (
            row["project"] not in paths
            if paths
            else project.casefold() not in (row["project"] or "").casefold()
        ):
            continue
        if args.turn and args.turn != row["first"]:
            continue
        yield row, source


def evidence(rows, text, query, args):
    scores, seen = [], set()
    for r in rows:
        body = clean(r["body"])
        if not body or body in seen:
            continue
        seen.add(body)
        folded = body.casefold()
        offset = folded.find(text)
        exact = offset >= 0
        if not exact:
            offset = min((p for t in query if (p := folded.find(t)) >= 0), default=0)
        offset = max(0, offset - 100)
        scores.append(
            (
                (exact, r["role"] == "assistant", r["line"]),
                {
                    "line": r["line"],
                    "time": r["time"],
                    "role": r["role"],
                    "text": body[offset : offset + 480],
                    "offset": offset,
                    "size": len(r["body"]),
                },
            )
        )
    scores.sort(reverse=True)
    return [item for _, item in scores[args.skip : args.skip + args.excerpts]]


def search(db, args):
    names = project_names.read(db)
    project, text = resolve(db, args.question, args.project, names)
    paths = catalog.project_scope(db, project)
    query = features(text)
    if not query:
        raise ValueError("请提供项目之外的需求关键词")
    if not ready(db):
        raise ValueError("需求索引尚未更新，请运行 desk.py index")
    total = db.execute("SELECT count(*) FROM turns").fetchone()[0]
    # Binary TF-IDF vectors over literal terms. Weight rare terms higher.
    weights = {}
    for term in query:
        row = db.execute("SELECT doc FROM term_stats WHERE term=?", (term,)).fetchone()
        weights[term] = math.log((total + 1) / ((row[0] if row else 0) + 1)) + 1
    norm = math.sqrt(sum(v * v for v in weights.values()))
    neighbors = code_neighbors(db, query)
    hits = []
    for row, source in candidates(db, query | neighbors.keys(), project, args, paths):
        request, summary = row["request"], row["summary"]
        terms = set(row["terms"].split())
        rows = None
        if args.start != "0000" or args.end != "9999":
            rows = [
                r
                for r in read_turn(db, row)
                if r["time"] and args.start <= r["time"][:10] <= args.end
            ]
            if not rows:
                continue
            request, summary, terms = summarize(rows)
        common = terms & query
        identifiers = sorted(terms & neighbors.keys())
        association = max((neighbors[t] for t in identifiers), default=0)
        if not common and not association:
            continue
        dot = sum(weights[t] ** 2 for t in common)
        similarity = dot / (norm * math.sqrt(dot + len(terms - query)))
        excerpt = normalize(request + " " + summary)
        pos = excerpt.find(normalize(text))
        # Rank observable text overlap only. Host decides whether a mention is relevant.
        exact = pos >= 0
        kind = "direct" if exact else "related"
        score = (
            similarity
            + association / 2
            + 2 * exact
            + int(normalize(text) in normalize(request))
        )
        hits.append(
            (
                score,
                row,
                source,
                request,
                summary,
                kind,
                rows,
                identifiers,
                sorted(common),
            )
        )
    hits.sort(
        key=lambda h: (h[0], h[1]["time"] or h[1]["started"] or "", h[1]["first"]),
        reverse=True,
    )
    start = getattr(args, "result_skip", 0)
    results = []
    for _, row, source, request, summary, kind, rows, identifiers, matched in hits[
        start : start + args.limit
    ]:
        item = {
            k: row[k]
            for k in (
                "id",
                "project",
                "started",
                "archived",
                "branch",
                "file",
                "first",
                "last",
            )
        }
        if source == "documents":
            item["original"] = {"id": row["id"], "name": row["title"]}
        if getattr(args, "category", ""):
            item["category"] = args.category
        if row["project"] in names:
            item["chineseName"] = names[row["project"]]
        item.update(
            source=source,
            location="ordinal"
            if source in clients.EXTRA or row["file"].endswith((".db", ".vscdb"))
            else "line",
            request=request,
            summary=summary,
            match=kind,
            matched_terms=matched,
        )
        item["time"] = rows[0]["time"] if rows else row["time"]
        if identifiers:
            item["related_identifiers"] = identifiers
        if args.stage == "evidence":
            if rows is None:
                rows = read_turn(db, row)
            item["files"], item["commit_mentions"] = locations(
                rows, row["project"] or ""
            )
            item["evidence"] = evidence(rows, text, query.union(identifiers), args)
        results.append(item)
    return {"project": project, "query": text, "total": len(hits), "tasks": results}


def read_turn(db, row):
    return db.execute(
        "SELECT * FROM entries WHERE id=? AND line BETWEEN ? AND ? ORDER BY line",
        (row["id"], row["first"], row["last"]),
    ).fetchall()
