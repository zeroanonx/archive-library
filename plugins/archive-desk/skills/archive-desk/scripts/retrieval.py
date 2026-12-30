"""Local requirement index. Evidence always points into the original entries."""

import math
import re
from collections import Counter
from pathlib import Path
from urllib.parse import unquote

import clients

# Concept dimensions complement character pairs for common paraphrases.
CONCEPTS = (
    ("修改", "变更", "更改", "调整", "更新", "改动", "编辑"),
    ("资料", "信息", "档案"),
    ("商户", "商家", "商家端"),
    ("登录", "登陆", "登入", "login"),
    ("退款", "退钱", "退费", "refund"),
    ("支付", "付款", "付钱", "payment"),
    ("校验", "验证", "检查", "validation"),
    ("权限", "授权", "permission"),
    ("导出", "下载", "export"),
    ("修复", "修正", "解决", "fix"),
    ("报错", "异常", "错误", "error"),
)
CHINESE = re.compile(r"[\u3400-\u9fff]+")
IDENTIFIER = re.compile(r"[a-z0-9_]+")
REFERENCE = re.compile(
    r"(?:参考|对比|参照|借鉴|仿照|对照|沿用|复用|类似|举例|例如).{0,18}$"
)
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


SYNONYMS = {word: group[0] for group in CONCEPTS for word in group}
PHRASE = re.compile("|".join(sorted(SYNONYMS, key=len, reverse=True)))


def canonical(body):
    return PHRASE.sub(lambda m: SYNONYMS[m[0]], body)


def features(body):
    body = body.casefold()
    terms = set(IDENTIFIER.findall(body))
    for run in CHINESE.findall(body):
        terms.update(run[i : i + 2] for i in range(len(run) - 1))
        if len(run) == 1:
            terms.add(run)
    # Preserve adjacency across synonyms so 信息变更 also retrieves 资料修改.
    for run in CHINESE.findall(canonical(body)):
        terms.update("s" + run[i : i + 2] for i in range(len(run) - 1))
    return terms


def groups(rows):
    """Separate user requests, keeping consecutive instructions before a reply together."""
    turn = []
    for row in rows:
        # Short confirmations, commits and validation continue the preceding task.
        followup = re.fullmatch(
            r"(?:好[的]?|可以|继续|确认|执行|提交(?:推送)?|推送|跑一下测试|测试一下|[`]?origin/[\w./-]+[`]?)[。！]?",
            row["body"].strip(),
        )
        if (
            row["role"] == "user"
            and turn
            and turn[-1]["role"] != "user"
            and not followup
        ):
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
        for (uid,) in db.execute("SELECT uid FROM dirty_turns").fetchall():
            db.execute("DELETE FROM turns WHERE uid=?", (uid,))
            rows = db.execute("SELECT * FROM entries WHERE id=? ORDER BY line", (uid,))
            for group in groups(rows):
                request, summary, terms = summarize(group)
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


def aliases(db):
    if db.execute(
        "SELECT 1 FROM sqlite_master WHERE name='project_aliases'"
    ).fetchone():
        return dict(db.execute("SELECT alias,project FROM project_aliases"))
    return {}


def normalize(value):
    return "".join(value.casefold().split())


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


def resolve(db, question, project):
    mapping = aliases(db)
    project = mapping.get(normalize(project), project)
    text = question.casefold().strip()
    for name in sorted(mapping, key=len, reverse=True):
        if project and project != mapping[name]:
            continue
        if name in normalize(text):
            project = mapping[name]
            text = re.sub(r"\s*".join(map(re.escape, name)), "", text).strip()
            break
    text = re.sub(r"(?<![a-z0-9])\s+|\s+(?![a-z0-9])", "", " ".join(text.split()))
    text = re.sub(r"^(?:请问|请帮我|帮我|查一下|看一下|之前|上次|关于|的)+", "", text)
    text = re.sub(
        r"(?:都?改了什么(?:东西)?|做了什么|有哪些改动|改了哪些(?:东西)?|怎么实现的?|改动了什么|[?？。])+$",
        "",
        text,
    )
    return project, text.strip("的 ，,。")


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


def candidates(db, terms, project, args):
    # Only generated tokens reach MATCH. Raw questions never become FTS syntax.
    match = " OR ".join(f'"{t}"' for t in sorted(terms))
    sql = """SELECT t.*, r.first,r.last,r.time,r.request,r.summary, turn_terms.terms
             FROM turn_terms JOIN turns r ON r.rowid=turn_terms.rowid
             JOIN tasks t ON t.id=r.uid WHERE turn_terms MATCH ?"""
    for row in db.execute(sql, (match,)):
        uid = row["id"]
        source = uid.partition(":")[0] if ":" in uid else "codex"
        if args.source and args.source != source or not uid.startswith(args.id):
            continue
        if project.casefold() not in (row["project"] or "").casefold():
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
    project, text = resolve(db, args.question, args.project)
    query = features(text)
    if not query:
        raise ValueError("请提供项目之外的需求关键词")
    if not ready(db):
        raise ValueError("需求索引尚未更新，请运行 desk.py index")
    total = db.execute("SELECT count(*) FROM turns").fetchone()[0]
    # Binary TF-IDF vectors with shared synonym dimensions. Weight rare terms higher.
    weights = {}
    for term in query:
        row = db.execute("SELECT doc FROM term_stats WHERE term=?", (term,)).fetchone()
        weights[term] = math.log((total + 1) / ((row[0] if row else 0) + 1)) + 1
    norm = math.sqrt(sum(v * v for v in weights.values()))
    semantic_terms = {t for t in query if re.fullmatch(r"s[\u3400-\u9fff]{2}", t)}
    lexical = query - semantic_terms
    neighbors = code_neighbors(db, lexical)
    hits = []
    for row, source in candidates(db, query | neighbors.keys(), project, args):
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
        reference = pos >= 0 and REFERENCE.search(excerpt[:pos])
        exact = pos >= 0 and not reference
        semantic = bool(semantic_terms and semantic_terms <= common)
        if (
            pos < 0
            and not semantic
            and not association
            and len(common & lexical) < 0.7 * len(lexical)
        ):
            continue
        kind = "reference" if reference else "direct" if exact else "related"
        score = similarity + association / 2 + (2 if exact else -1 if reference else 0)
        if not exact and not reference and canonical(text) in canonical(excerpt):
            score += 1
        if normalize(text) in normalize(request) and not reference:
            score += 1
        hits.append((score, row, source, request, summary, kind, rows, identifiers))
    hits.sort(
        key=lambda h: (h[0], h[1]["time"] or h[1]["started"] or "", h[1]["first"]),
        reverse=True,
    )
    results, seen = [], set()
    for _, row, source, request, summary, kind, rows, identifiers in hits:
        key = (row["project"], request, summary, row["terms"])
        if key in seen:
            continue
        seen.add(key)
        if len(results) >= args.limit:
            continue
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
        item.update(
            source=source,
            location="ordinal"
            if source in clients.EXTRA or row["file"].endswith((".db", ".vscdb"))
            else "line",
            request=request,
            summary=summary,
            match=kind,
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
    return {"project": project, "query": text, "total": len(seen), "tasks": results}


def read_turn(db, row):
    return db.execute(
        "SELECT * FROM entries WHERE id=? AND line BETWEEN ? AND ? ORDER BY line",
        (row["id"], row["first"], row["last"]),
    ).fetchall()
