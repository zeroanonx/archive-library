"""Search local evidence. A hit is a citation, not a conclusion."""

import math
import re
from collections import defaultdict

from archive_desk.services import catalog, project_names, retrieval, semantic


def values(args, key):
    value = args.get(key) or ""
    return set(value if isinstance(value, list) else value.split("|")) - {""}


def snippet(value, q):
    i = max(0, value.casefold().find(q.casefold()) - 48)
    return ("…" if i else "") + value[i : i + 240]


def search(db, args, *, ids_only=False):
    q = args.get("q", "").strip()
    if len(q) > 200:
        raise ValueError("检索词最多 200 字")
    start, end = args.get("start") or "0000", args.get("end") or "9999"
    if start > end:
        raise ValueError("开始日期晚于结束日期")
    scope = args.get("field", "")
    names = project_names.read(db)
    display = project_names.read(db, "project:")
    paths = catalog.project_scope(db, args.get("project"))
    if args.get("project") and not paths:
        paths = {
            retrieval.aliases(db).get(
                project_names.normalize(args["project"]), args["project"]
            )
        }
    clients = values(args, "source")
    by_message = args.get("date") == "消息"
    eligible = {}
    for row in (
        db.execute("""SELECT t.id,t.signature,t.project,t.title,t.branch,t.archived,t.started,l.alias,coalesce(l.starred,0) starred,coalesce(l.pinned,0) pinned
            FROM tasks t LEFT JOIN labels l ON t.id=l.id ORDER BY archived DESC,t.id""")
    ):
        r = dict(row)
        uid = r["id"]
        source = uid.partition(":")[0] if ":" in uid else "codex"
        path = r["project"] or ""
        date = (r["started"] if args.get("date") == "开始" else r["archived"]) or ""
        if (
            paths
            and path not in paths
            or clients
            and source not in clients
            or args.get("branch")
            and args["branch"] != r["branch"]
            or not by_message
            and (args.get("start") or args.get("end"))
            and not start <= date[:10] <= end
            or any(
                args.get(k) in ("1", True) and not r[k] for k in ("starred", "pinned")
            )
        ):
            continue
        r.update(
            source=source,
            chineseName=names.get(path, ""),
            display=display.get(path, ""),
        )
        eligible[uid] = r
    indexed = catalog.exists(db, "search_fields")
    fields = defaultdict(lambda: defaultdict(list))
    for k, label in (("category", "分类"), ("tag", "标签")):
        selected = values(args, k)
        if not selected:
            continue
        options = set().union(*(catalog.aliases(db, label, s) for s in selected))
        matched = set()
        if indexed:
            for v in options:
                matched.update(
                    uid
                    for (uid,) in db.execute(
                        "SELECT id FROM search_fields JOIN tasks USING(id,signature) WHERE field=? AND value=?",
                        (label, v),
                    )
                )
        eligible = {uid: r for uid, r in eligible.items() if uid in matched}
    anchor = args.get("related")
    shared = defaultdict(list)
    if anchor and indexed:
        for uid, value in db.execute(
            """SELECT DISTINCT b.id,b.value FROM search_fields a JOIN search_fields b USING(field,value)
        JOIN tasks t ON t.id=a.id AND t.signature=a.signature JOIN tasks u ON u.id=b.id AND u.signature=b.signature
        WHERE a.id=? AND a.field IN ('文件','工单','标签','接口','提交','关键词','要点主题') AND b.id!=a.id""",
            (anchor,),
        ):
            if value not in shared[uid]:
                shared[uid].append(value)
        eligible = {uid: r for uid, r in eligible.items() if uid in shared}
    for uid, r in eligible.items():
        fields[uid]["标题"] = [(v, None) for v in (r["title"], r["alias"]) if v]
        fields[uid]["项目"] = [
            (v, None) for v in (r["project"], r["display"], r["chineseName"]) if v
        ]
    if indexed:
        sql = """SELECT id,field,value,line FROM search_fields JOIN tasks USING(id,signature)
                WHERE field IN ('分类','标签','摘要','标题')"""
        params = ()
        if q or scope:
            sql += " OR (field=? OR ?='') AND (line IS NULL OR field='知识' OR instr(lower(value),lower(?)))"
            params = (scope, scope, q)
        for uid, label, value, line in db.execute(sql, params):
            if uid in eligible:
                if label == "标题":
                    eligible[uid]["aiTitle"] = value
                fields[uid][label].append((value, line))
    status = args.get("status")
    kind = args.get("kind")
    # 独立条目没有会话时间、来源等属性，不得绕过这些筛选。
    standalone = []
    show_cards = not (
        scope
        and scope != "知识"
        or any(
            args.get(k)
            for k in (
                "source",
                "start",
                "end",
                "branch",
                "project",
                "category",
                "tag",
                "pinned",
                "starred",
                "related",
                "must",
                "anyOf",
                "exclude",
            )
        )
    )
    stale = set()
    linked = set()
    for card in catalog.cards(db, kind):
        if (
            status
            and card["status"] != status
            or not status
            and card["status"] == "已停用"
        ):
            continue
        if catalog.expired(card):
            if status == "当前有效":
                continue
            card["expired"] = True
        if (
            show_cards
            and not card["ids"]
            and (q or kind or status or scope == "知识")
            and (
                q.casefold()
                in " ".join(
                    [card["title"], card["kind"], card["body"], *card["aliases"]]
                ).casefold()
            )
        ):
            standalone.append(card)
        outdated = catalog.expired(card) or any(
            r["stale"] for r in catalog.timeline(db, card)
        )
        if outdated and status == "当前有效":
            continue
        for uid in card["ids"]:
            if uid in eligible:
                linked.add(uid)
                if outdated:
                    stale.add(uid)
                # 自定义条目名可能与摘要、分类等索引字段重名，类型筛选仍用原值。
                field = "图片文字" if card["kind"] == "图片文字" else "知识"
                fields[uid][field].append(
                    (" ".join([card["title"], card["body"], *card["aliases"]]), None)
                )
    if status or kind:
        eligible = {uid: r for uid, r in eligible.items() if uid in linked}
    role = next((k for k, v in catalog.ROLES.items() if v == scope), "")
    vector = args.get("vector") in ("1", True)
    terms = retrieval.features(q) if vector else set()
    # 消息日期只约束消息所属范围。查标题、项目等字段时无须正文也含同一关键词。
    if by_message:
        dated = {
            uid
            for (uid,) in db.execute(
                "SELECT DISTINCT id FROM entries WHERE substr(time,1,10) BETWEEN ? AND ?",
                (start, end),
            )
        }
        eligible = {uid: r for uid, r in eligible.items() if uid in dated}
    # 附加词按会话取交集，可分布在不同消息。日期和角色与主查询保持一致。
    clauses = []
    params = [role, role, int(by_message), start, end]
    for mode in ("must", "anyOf", "exclude"):
        raw = args.get(mode, "")
        if not isinstance(raw, str) or len(raw) > 200:
            raise ValueError("每组正文条件最多 200 字")
        words = list(dict.fromkeys(w.strip() for w in raw.split("|") if w.strip()))
        if not words:
            continue
        params.extend(words)
        tests = ["MAX(instr(lower(coalesce(body,'')),lower(?)))>0"] * len(words)
        condition = (" AND " if mode == "must" else " OR ").join(tests)
        clauses.append(("NOT " if mode == "exclude" else "") + "(" + condition + ")")
    if clauses:
        # 仅拼接内部固定表达式，用户输入全部绑定，多个条件只遍历一次正文。
        sql = """SELECT id FROM entries WHERE (?='' OR role=?)
            AND (?=0 OR substr(time,1,10) BETWEEN ? AND ?) GROUP BY id HAVING """ + " AND ".join(
            clauses
        )
        found = {uid for (uid,) in db.execute(sql, params)}
        eligible = {uid: r for uid, r in eligible.items() if uid in found}
    if role or (q and not scope):
        # Existing FTS contains every two-character Chinese term of each indexed turn.
        # Use it only as a prefilter. Literal comparison still verifies the exact message.
        pair = re.search(r"[\u3400-\u9fff]{2}", q)
        candidates = None
        if (
            pair
            and not terms
            and catalog.exists(db, "turn_terms")
            and not db.execute("SELECT 1 FROM dirty_turns LIMIT 1").fetchone()
        ):
            candidates = {
                v
                for (v,) in db.execute(
                    "SELECT DISTINCT uid FROM turns JOIN turn_terms ON turns.rowid=turn_terms.rowid WHERE turn_terms MATCH ?",
                    (pair[0],),
                )
            }
        for uid in list(eligible):
            if candidates is not None and uid not in candidates:
                if role:
                    del eligible[uid]
                continue
            # Read only the matching window from SQLite, never hydrate entire transcripts.
            row = db.execute(
                """SELECT role,line,substr(body,max(1,instr(lower(body),lower(:q))-48),260) FROM entries
                WHERE id=:uid AND (:role='' OR role=:role)
                AND (:dated=0 OR substr(time,1,10) BETWEEN :start AND :end)
                AND (:q='' OR instr(lower(body),lower(:q))) ORDER BY line LIMIT 1""",
                {
                    "uid": uid,
                    "q": q,
                    "role": role,
                    "dated": int(by_message),
                    "start": start,
                    "end": end,
                },
            ).fetchone()
            if row:
                fields[uid][catalog.ROLES.get(row[0], row[0])].append((row[2], row[1]))
            elif terms:
                # 原文精确匹配优先，向量查询才扫描候选消息，保留最相关的原始行。
                best = 0
                for author, line, body in db.execute(
                    """SELECT role,line,body FROM entries
                    WHERE id=? AND (?='' OR role=?) AND (?=0 OR substr(time,1,10) BETWEEN ? AND ?) ORDER BY line""",
                    (uid, role, role, int(by_message), start, end),
                ):
                    tokens = retrieval.features(body)
                    score = len(tokens & terms) / math.sqrt(max(1, len(tokens)))
                    if score > best:
                        best = score
                        fields[uid][catalog.ROLES.get(author, author)] = [(body, line)]
    similarities = {}
    if q and args.get("semantic") in ("1", True):
        # 向量召回只使用可展示的标题、摘要、知识与结论，避免将全部原文发给模型。
        texts = dict.fromkeys(
            text[:512]
            for uid in eligible
            for label, items in fields[uid].items()
            if label in ("标题", "摘要", "知识", "结论")
            and (not scope or label == scope)
            for text, _ in items
            if text
        )
        similarities = semantic.scores(q, texts)
    hits = []
    for uid, r in eligible.items():
        groups = fields[uid]
        matches = []
        for label, items in groups.items():
            if scope and label != scope:
                continue
            for text, line in items:
                if not q or q.casefold() in text.casefold():
                    score = (
                        2
                        + int(line is not None)
                        + int(label in ("结论", "标题", "知识"))
                        + int(text.casefold() == q.casefold())
                    )
                elif (
                    label in ("标题", "摘要", "知识", "结论")
                    and similarities.get(text[:512], 0) > 0
                ):
                    score = similarities[text[:512]]
                elif terms:
                    tokens = retrieval.features(text)
                    score = len(tokens & terms) / math.sqrt(
                        len(terms) * max(1, len(tokens))
                    )
                    if not score:
                        continue
                else:
                    continue
                matches.append((score, label, text, line))
        if not matches and (q or scope):
            continue
        matches.sort(key=lambda m: -m[0])
        score, field, text, line = matches[0] if matches else (0, "会话", "", None)
        if not q and not scope:
            text = next(iter(groups["摘要"]), ("", None))[0]
            field = "摘要"
        r.update(
            staleEvidence=uid in stale,
            category=next(iter(groups["分类"]), ("", None))[0],
            tags=[v for v, _ in groups["标签"]],
            snippet=snippet(text, q),
            field=field,
            line=line,
            matches=list(dict.fromkeys(m[1] for m in matches)) if q else [field],
            shared=shared[uid][:10],
            score=round(score, 3),
        )
        hits.append(r)
    if ids_only:
        return {hit["id"] for hit in hits}
    if anchor:
        hits.sort(key=lambda r: -len(r["shared"]))
    elif q:
        hits.sort(key=lambda r: -r["score"])
    if args.get("boost") in ("1", True):
        hits.sort(key=lambda r: (-r["pinned"], -r["starred"]))
    if args.get("timeline") in (True, "1"):
        hits.sort(key=lambda r: r["started"] or r["archived"] or "")
    if args.get("group") in ("1", True):
        # Collapse identical excerpts only. Preserve each source and avoid implying duplicate transcripts.
        groups = {}
        for hit in hits:
            key = (hit["field"], hit["snippet"] or hit["id"])
            if key not in groups:
                groups[key] = hit
            else:
                groups[key].setdefault("also", []).append(
                    {k: hit[k] for k in ("id", "line", "source", "project")}
                )
        hits = list(groups.values())
    skip = max(0, int(args.get("skip", 0)))
    limit = max(1, min(100, int(args.get("limit", 20))))
    return {
        "total": len(hits),
        "cards": standalone[skip : skip + limit],
        "cardTotal": len(standalone),
        "rows": hits[skip : skip + limit],
        "indexed": bool(indexed),
    }


def context(db, args):
    result = search(db, args)
    import json

    budget = max(256, min(20000, int(args.get("budget", 4000))))
    excerpts = []
    used = 2
    cards = []
    for card in result["cards"]:
        item = {k: card[k] for k in ("key", "kind", "title", "status")}
        if card.get("expired"):
            item["expired"] = True
        item["snippet"] = snippet(card["body"], args.get("q", ""))
        length = len(json.dumps(item, ensure_ascii=False)) + 2
        if used + length <= budget:
            cards.append(item)
            used += length
    for row in result["rows"]:
        item = {
            k: row[k]
            for k in (
                "id",
                "project",
                "chineseName",
                "field",
                "line",
                "snippet",
                "staleEvidence",
            )
        }
        length = len(json.dumps(item, ensure_ascii=False)) + 2
        if used + length > budget:
            break
        used += length
        excerpts.append(item)
    return {
        "total": result["total"],
        "rows": excerpts,
        "characters": used,
        "cards": cards,
        "cardTotal": result["cardTotal"],
    }
