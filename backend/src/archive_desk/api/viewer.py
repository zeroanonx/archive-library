"""Local manager for the current Archive Desk index."""

import json
import secrets
import sqlite3
import webbrowser
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, urlsplit

from archive_desk.integrations import sources
from archive_desk.paths import WEB, WORKSPACE_ROUTES
from archive_desk.services import (
    ai_queue,
    collection,
    documents,
    host_tasks,
    maintenance,
    manage,
    pictures,
    review_queue,
    uploads,
)
from archive_desk.services.library import query


class Handler(BaseHTTPRequestHandler):
    # Let in-flight writes finish when closing the CLI, without hanging on idle sockets.
    timeout = 5

    def log_message(self, *args):
        # Search terms and session IDs must stay out of access logs.
        pass

    def send(self, status, body=b"", mime="text/plain", *, filename=None):
        nonce = secrets.token_urlsafe(16)
        if mime == "text/html":
            # Allow only bootstrap scripts emitted by the local Next build.
            body = body.replace(b"<script", f'<script nonce="{nonce}"'.encode())
        self.send_response(status)
        if mime == "text/html":
            pref = manage.appearance()
            if pref["shared"]:
                self.send_header(
                    "Set-Cookie",
                    f"archiveDeskAppearance={pref['mode']}-{pref['accent']}; Path=/; Max-Age=31536000; SameSite=Strict",
                )
        if filename:
            self.send_header(
                "Content-Disposition",
                "attachment; filename*=UTF-8''" + quote(filename, safe=""),
            )
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header(
            "Content-Security-Policy",
            f"default-src 'none'; script-src 'self' 'nonce-{nonce}'; style-src 'self'; img-src blob: data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
        )
        try:
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            # Navigation can cancel a response after the request has completed.
            self.close_connection = True

    def do_POST(self):
        host = f"127.0.0.1:{self.server.server_port}"
        if (
            self.path not in ("/manage", "/import-document")
            or self.headers.get("Host") != host
            or self.headers.get("Origin") != "http://" + host
            or self.headers.get("Authorization") != "Bearer " + self.server.token
            or self.headers.get_content_type() != "application/json"
        ):
            return self.send(403)
        try:
            size = int(self.headers.get("Content-Length", "0"))
            # Bound the payload by bytes, without truncating a confirmed selection to 500 IDs.
            limit = (
                2 * documents.MAX_BYTES
                if self.path == "/import-document"
                else 4 * 1024 * 1024
            )
            if not 0 < size <= limit:
                return self.send(400)
            payload = json.loads(self.rfile.read(size))
            if (
                not isinstance(payload, dict)
                or self.path == "/import-document"
                and payload.get("action")
                not in ("stage_document", "import_document", "personal_write")
            ):
                return self.send(400)

            def progress(done, total):
                self.server.progress = {
                    "done": done,
                    "total": total,
                    "request": payload.get("request", ""),
                }

            if payload.get("action") == "import_document":
                payload["action"] = "stage_document"
            if payload.get("action") == "queue_handoff":
                result = self.server.queue.transfer(
                    payload, lambda: manage.execute(self.server.database, payload, progress)
                )
            elif payload.get("action") in ("claim_tasks", "queue_prompt"):
                with closing(sources.readonly(self.server.database)) as db:
                    db.row_factory = sqlite3.Row
                    result = self.server.queue.start(db, payload)
            else:
                result = manage.execute(self.server.database, payload, progress)
                if payload.get("action") == "cancel_tasks":
                    self.server.queue.stop(result["taskIds"])
            if result.get("updated") and hasattr(self.server, "restart"):
                try:
                    self.server.restart()
                    result["message"] = (
                        "更新已安装，正在打开新版网页。请重启 AI 客户端加载新版工具。"
                    )
                except OSError:
                    result["message"] = (
                        "更新已安装，网页未能自动重启，请运行 archive-desk restart。"
                    )
            status = 200
        except sources.ERRORS as exc:
            status = 409
            result = {
                "message": "已有操作正在执行，请稍后重试"
                if isinstance(exc, BlockingIOError)
                else str(exc)[:200]
            }
        self.send(
            status, json.dumps(result, ensure_ascii=False).encode(), "application/json"
        )

    def do_GET(self):
        server = self.server
        if self.headers.get("Host") != f"127.0.0.1:{server.server_port}":
            return self.send(403)
        url = urlsplit(self.path)
        if url.path in WORKSPACE_ROUTES:
            page = WEB / (url.path[1:] + ".html")
            return (
                self.send(200, page.read_bytes(), "text/html")
                if page.is_file()
                else self.send(404)
            )
        # Only workspace navigation uses the static error page. API auth stays unchanged.
        if url.path.startswith("/workspace/"):
            return self.send(404, (WEB / "404.html").read_bytes(), "text/html")
        if url.path == "/":
            return self.send(200, (WEB / "index.html").read_bytes(), "text/html")
        if url.path.startswith("/_next/static/"):
            asset = (WEB / url.path[1:]).resolve()
            if not asset.is_relative_to(WEB / "_next/static") or not asset.is_file():
                return self.send(404)
            mime = {".js": "text/javascript", ".css": "text/css"}.get(asset.suffix)
            if not mime:
                return self.send(404)
            return self.send(200, asset.read_bytes(), mime)
        if self.headers.get("Authorization") != "Bearer " + server.token:
            return self.send(403)
        if url.path == "/progress":
            return self.send(
                200,
                json.dumps(getattr(server, "progress", {})).encode(),
                "application/json",
            )
        try:
            params = {
                k: v[0] for k, v in parse_qs(url.query, keep_blank_values=True).items()
            }
            with closing(sources.readonly(server.database)) as db:
                db.row_factory = sqlite3.Row
                if url.path == "/uploads":
                    return self.send(
                        200,
                        json.dumps(
                            uploads.listing(server.database.parent, params),
                            ensure_ascii=False,
                        ).encode(),
                        "application/json",
                    )
                if url.path == "/messages":
                    # 同一读取快照内合并正文及已确认的阅读版，避免并行同步错配段落。
                    db.execute("BEGIN")
                if url.path in ("/ai-queue", "/ai-count"):
                    return self.send(
                        200,
                        json.dumps(
                            server.queue.listing(db, summary=url.path == "/ai-count")
                        ).encode(),
                        "application/json",
                    )
                if url.path == "/jobs":
                    return self.send(
                        200,
                        json.dumps(host_tasks.jobs(db, server.database)).encode(),
                        "application/json",
                    )
                if url.path == "/handoff":
                    return self.send(
                        200,
                        json.dumps(
                            host_tasks.public_task(db, server.database, params["kind"])
                        ).encode(),
                        "application/json",
                    )
                if url.path == "/review-status":
                    db.execute("BEGIN")
                    return self.send(
                        200,
                        json.dumps(
                            review_queue.status(db, params.get("kind", "cleanup"))
                        ).encode(),
                        "application/json",
                    )
                if url.path in ("/dashboard", "/health", "/sensitive"):
                    result = (
                        maintenance.dashboard(db, server.database)
                        if url.path == "/dashboard"
                        else maintenance.health(
                            db,
                            server.database.parent,
                            url.path == "/sensitive",
                            params.get("full") == "1",
                        )
                    )
                    return self.send(
                        200,
                        json.dumps(result, ensure_ascii=False).encode(),
                        "application/json",
                    )
                if url.path == "/export":
                    try:
                        if (
                            params.get("format") == "original"
                            and params.get("redact") != "1"
                        ):
                            data = documents.original(
                                db, server.database.parent, params["id"]
                            )
                            name = db.execute(
                                "SELECT title FROM tasks WHERE id=?", (params["id"],)
                            ).fetchone()[0]
                            return self.send(
                                200, data, "application/octet-stream", filename=name
                            )
                        else:
                            data, mime = collection.export(db, params)
                    except ValueError as exc:
                        return self.send(409, str(exc).encode(), "text/plain")
                    return self.send(200, data, mime)
                if url.path == "/candidates":
                    return self.send(
                        200,
                        json.dumps(
                            collection.candidates(db, server.database.parent),
                            ensure_ascii=False,
                        ).encode(),
                        "application/json",
                    )
                if url.path == "/picture":
                    try:
                        data, mime = pictures.get(db, params)
                    except sources.ERRORS:
                        return self.send(204)
                    return self.send(200, data, mime)
                result = (
                    manage.overview(db, server.database)
                    if url.path == "/overview"
                    else query(db, url.path, params, server.library)
                )
            self.send(
                200, json.dumps(result, ensure_ascii=False).encode(), "application/json"
            )
        except KeyError:
            self.send(404)
        except ValueError as exc:
            if url.path == "/explore" and params.get("semantic") == "1":
                return self.send(409, str(exc).encode(), "text/plain")
            self.send(503)
        except sources.ERRORS:
            self.send(503)


def create_server(path, name):
    if path.is_symlink() or not path.is_file():
        raise ValueError("请选择有效的本地归档索引")
    with closing(sources.readonly(path)) as db:
        if db.execute("PRAGMA application_id").fetchone()[0] != 1095910212:
            raise ValueError("索引不属于 Archive Desk")
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = False
    server.token = secrets.token_urlsafe(32)
    server.database = path
    server.queue = ai_queue.Queue(path)
    server.library = name
    return server


def serve(path, name):
    if not (WEB / "index.html").is_file():
        raise SystemExit(f"请先进入 {WEB.parent} 执行 pnpm install 和 pnpm build")
    try:
        server = create_server(path, name)
    except (ValueError, OSError, sqlite3.Error) as exc:
        raise SystemExit(str(exc)) from exc
    with server:
        url = f"http://127.0.0.1:{server.server_port}/#{server.token}"
        print("本机归档管理 · 请勿分享此临时链接 · Ctrl+C 停止", url, flush=True)
        webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
