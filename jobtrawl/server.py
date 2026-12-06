"""HTTP JSON API, RSS feed and the bundled web UI, on the standard library."""

import json
import logging
import mimetypes
import sqlite3
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from jobtrawl import feed, query

log = logging.getLogger("server")

# Installed package ships the UI in jobtrawl/web_dist; a source checkout has web/dist.
_PKG_DIST = Path(__file__).parent / "web_dist"
_REPO_DIST = Path(__file__).parent.parent / "web" / "dist"


def _dist_dir() -> Path | None:
    for d in (_PKG_DIST, _REPO_DIST):
        if (d / "index.html").is_file():
            return d
    return None


def _int(value: str | None, default: int | None = None) -> int | None:
    try:
        return int(value) if value not in (None, "") else default
    except ValueError:
        return default


def make_handler(db_path: str):
    dist = _dist_dir()

    class Handler(BaseHTTPRequestHandler):
        server_version = "jobtrawl"

        def log_message(self, format, *args):
            log.debug(format, *args)

        def do_GET(self):
            url = urlparse(self.path)
            params = {k: v[-1] for k, v in parse_qs(url.query).items()}
            try:
                if url.path.startswith("/api/"):
                    return self._api(url.path[5:].strip("/"), params)
                if url.path == "/feed.xml":
                    filters = _filters(params) | {"days": _int(params.get("days"), 3)}
                    with self._conn() as conn:
                        body = feed.rss(conn, link=self._origin(), **filters)
                    return self._send(200, body.encode(), "application/rss+xml; charset=utf-8")
                return self._static(url.path)
            except Exception:
                log.exception("request failed: %s", self.path)
                return self._json(500, {"error": "internal error"})

        def _conn(self) -> closing[sqlite3.Connection]:
            conn = sqlite3.connect(db_path)
            conn.row_factory = sqlite3.Row
            return closing(conn)

        def _api(self, path: str, p: dict):
            with self._conn() as conn:
                if path == "stats":
                    return self._json(200, query.stats(conn))
                if path == "jobs":
                    total, jobs = query.search_jobs(
                        conn,
                        sort=p.get("sort", ""),
                        limit=min(_int(p.get("limit")) or 50, 500),
                        offset=_int(p.get("offset")) or 0,
                        **_filters(p),
                    )
                    return self._json(200, {"total": total, "jobs": jobs})
                if path.startswith("jobs/"):
                    job = query.get_job(conn, path[5:])
                    return self._json(200, job) if job else self._json(404, {"error": "job not found"})
                if path == "health":
                    return self._json(200, query.source_health(conn, runs=_int(p.get("runs"), 10)))
                if path == "diff":
                    return self._json(200, query.diff(conn, _int(p.get("run"))))
            return self._json(404, {"error": "unknown endpoint"})

        def _static(self, path: str):
            if dist is None:
                return self._send(404, b"Web UI not built: run `npm run build` in web/.", "text/plain")
            target = (dist / path.lstrip("/")).resolve()
            if not target.is_relative_to(dist.resolve()) or not target.is_file():
                target = dist / "index.html"
            ctype = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
            return self._send(200, target.read_bytes(), ctype)

        def _origin(self) -> str:
            return f"http://{self.headers.get('Host', 'localhost')}/"

        def _json(self, status: int, data) -> None:
            self._send(status, json.dumps(data, default=str).encode(), "application/json")

        def _send(self, status: int, body: bytes, ctype: str) -> None:
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    return Handler


def _filters(p: dict) -> dict:
    return {
        "q": p.get("q", ""),
        "country": p.get("country", ""),
        "remote": p.get("remote", ""),
        "source": p.get("source", ""),
        "skill": p.get("skill", ""),
        "days": _int(p.get("days"), 0),
        "min_score": _int(p.get("min_score")),
        "hide_ghost": p.get("hide_ghost") in ("1", "true"),
        "include_closed": p.get("include_closed") in ("1", "true"),
        "new_only": p.get("new_only") in ("1", "true"),
    }


def serve(db_path: str, host: str = "127.0.0.1", port: int = 8787) -> None:
    query.connect(db_path).close()  # create and migrate the schema once
    httpd = ThreadingHTTPServer((host, port), make_handler(db_path))
    log.info("Serving %s on http://%s:%d", db_path, host, port)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
