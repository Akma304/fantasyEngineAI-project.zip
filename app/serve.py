"""Zero-dependency server (stdlib only): `python -m app.serve [--port 8000]`

Same JSON endpoints as app/api.py (FastAPI) + serves /frontend. No pip install needed.
Has a per-IP rate limiter, /healthz, and honours PORT / HOST (Render, Docker, ...).
"""
from __future__ import annotations

import argparse
import json
import mimetypes
import os
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from . import config as C
from .data.entry import EntryError
from .data.loader import LiveDataError
from .engine.core import FantasyEngine

FRONTEND = os.path.realpath(os.path.join(os.path.dirname(__file__), "..", "frontend"))
_engine: FantasyEngine | None = None
_engine_at = 0.0
_engine_lock = threading.Lock()
TRUST_PROXY = os.environ.get("FEAI_TRUST_PROXY", "0") == "1"
MAX_BODY = 256 * 1024


class RateLimiter:
    """Sliding-window limiter per key (client IP). limit<=0 disables it."""

    def __init__(self, limit: int, window: float = 60.0):
        self.limit, self.window, self.hits, self.lock = limit, window, {}, threading.Lock()

    def allow(self, key: str, now: float | None = None) -> bool:
        if self.limit <= 0:
            return True
        now = time.time() if now is None else now
        with self.lock:
            q = [t for t in self.hits.get(key, []) if now - t < self.window]
            ok = len(q) < self.limit
            if ok:
                q.append(now)
            self.hits[key] = q
            if len(self.hits) > 5000:                         # bound memory
                self.hits = {k: v for k, v in self.hits.items() if v and now - v[-1] < self.window}
            return ok


RATE = RateLimiter(int(os.environ.get("FEAI_RATE_LIMIT", "120")))
ENTRY_RATE = RateLimiter(int(os.environ.get("FEAI_ENTRY_RATE_LIMIT", "12")))


def engine() -> FantasyEngine:
    """Singleton, refreshed every FEAI_REFRESH seconds. A failed refresh keeps the old
    *real* data; with FEAI_REQUIRE_LIVE=1 and no data at all it raises LiveDataError."""
    global _engine, _engine_at
    with _engine_lock:
        if _engine is None or time.time() - _engine_at > C.ENGINE_REFRESH_SECONDS:
            try:
                _engine = FantasyEngine()
                _engine_at = time.time()
            except LiveDataError:
                if _engine is None:
                    raise
                _engine_at = time.time() - C.ENGINE_REFRESH_SECONDS + 60   # retry in a minute
        return _engine


def _q(qs, key, cast=str, default=None):
    v = qs.get(key, [None])[0]
    return default if v in (None, "") else cast(v)


def handle_get(path: str, qs: dict):
    e = engine()
    if path == "/api/meta":
        return e.meta()
    if path == "/api/players":
        text, pos, limit = _q(qs, "q", str, ""), _q(qs, "pos", int), _q(qs, "limit", int, 30)
        rows = [p for p in e.ctx.players.values()
                if (not text or text.lower() in p.name.lower()) and (pos is None or p.pos == pos)]
        rows.sort(key=lambda p: -p.points)
        return [{"id": p.id, "name": p.name, "team": e.ctx.teams[p.team_id].short, "pos": p.pos_name,
                 "price": p.price, "ownership": p.ownership, "points": p.points, "form": p.form}
                for p in rows[:limit]]
    if path == "/api/captain":
        return e.captain(_q(qs, "gw", int), _q(qs, "top", int, 10), _q(qs, "strategy", str, "balanced"))
    if path == "/api/traps":
        return e.traps(_q(qs, "gw", int), _q(qs, "horizon", int, 4), _q(qs, "top", int, 15))
    if path == "/api/differentials":
        return e.differentials(gw=_q(qs, "gw", int), horizon=_q(qs, "horizon", int, 4),
                               max_ownership=_q(qs, "max_ownership", float, 10.0),
                               pos=_q(qs, "pos", int), max_price=_q(qs, "max_price", float),
                               top=_q(qs, "top", int, 15))
    m = re.fullmatch(r"/api/entry/(\d{1,8})", path)
    if m and int(m.group(1)) >= 1:
        return e.import_entry(int(m.group(1)))            # EntryError carries its own HTTP status
    if path == "/api/outlook":
        ids = [int(x) for x in _q(qs, "squad", str, "").split(",") if x.strip().isdigit()]
        return e.outlook(_q(qs, "gw", int), ids or None)
    if path == "/api/matches":
        return e.matches(_q(qs, "gw", int))
    if path == "/api/autosquad":
        return e.auto_squad()
    return None


def handle_post(path: str, body: dict):
    e = engine()
    known = e.ctx.players
    ids = list(body.get("squad_ids", [])) + [i for m in body.get("moves", []) for i in (m["out_id"], m["in_id"])]
    bad = [i for i in ids if i not in known]
    if bad:
        raise ValueError(f"unknown player ids: {bad}")
    if path == "/api/hit":
        return e.hit([(m["out_id"], m["in_id"]) for m in body["moves"]],
                     int(body.get("free_transfers", 1)), int(body.get("horizon", 5)))
    if path == "/api/chips":
        return e.chips(body["squad_ids"], body.get("available_chips"), None, int(body.get("horizon", 8)))
    if path == "/api/squad":
        return e.analyze_squad(body["squad_ids"], float(body.get("bank", 0)), int(body.get("free_transfers", 1)),
                               body.get("available_chips"), int(body.get("horizon", 5)))
    return None


class Handler(BaseHTTPRequestHandler):
    server_version = "FEAI"

    def _ip(self) -> str:
        if TRUST_PROXY:
            fwd = self.headers.get("X-Forwarded-For", "")
            if fwd:
                return fwd.split(",")[0].strip()
        return self.client_address[0]

    def _headers(self, status, ctype, length, extra=None):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(length))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Access-Control-Allow-Origin", "*")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()

    def _json(self, obj, status=200, extra=None):
        raw = json.dumps(obj, ensure_ascii=False).encode()
        self._headers(status, "application/json; charset=utf-8", len(raw), {"Cache-Control": "no-store", **(extra or {})})
        self.wfile.write(raw)

    def do_OPTIONS(self):
        self._headers(204, "text/plain", 0, {"Access-Control-Allow-Methods": "GET, POST, OPTIONS",
                                              "Access-Control-Allow-Headers": "Content-Type"})

    def _guard(self, path):
        """Rate limit; returns True if the request may proceed."""
        ip = self._ip()
        limiter = ENTRY_RATE if path.startswith("/api/entry/") else RATE
        if limiter.allow(ip) and (limiter is RATE or RATE.allow(ip)):
            return True
        self._json({"detail": "طلبات كثيرة - انتظر دقيقة وأعد المحاولة"}, 429, {"Retry-After": "60"})
        return False

    def do_GET(self):
        url = urlparse(self.path)
        if url.path == "/healthz":                       # never touches FPL; safe for platform health checks
            return self._json({"ok": True})
        if url.path.startswith("/api/"):
            if not self._guard(url.path):
                return
            try:
                out = handle_get(url.path, parse_qs(url.query))
            except LiveDataError as exc:
                return self._json({"detail": str(exc), "live_required": True}, 503, {"Retry-After": "30"})
            except EntryError as exc:
                return self._json({"detail": exc.message}, exc.status)
            except Exception as exc:
                return self._json({"detail": str(exc)}, 400)
            return self._json(out if out is not None else {"detail": "not found"}, 200 if out is not None else 404)
        rel = "index.html" if url.path in ("", "/") else url.path.lstrip("/")
        full = os.path.realpath(os.path.join(FRONTEND, rel))
        if not full.startswith(FRONTEND + os.sep) or not os.path.isfile(full):   # no path traversal
            self.send_error(404)
            return
        with open(full, "rb") as fh:
            data = fh.read()
        ctype = mimetypes.guess_type(full)[0] or "application/octet-stream"
        if full.endswith(".webmanifest"):
            ctype = "application/manifest+json"
        if ctype.startswith("text/") or ctype in ("application/javascript", "application/manifest+json"):
            ctype += "; charset=utf-8"
        cache = "no-cache" if full.endswith(("sw.js", "index.html", ".webmanifest")) else "public, max-age=3600"
        self._headers(200, ctype, len(data), {"Cache-Control": cache})
        self.wfile.write(data)

    def do_POST(self):
        url = urlparse(self.path)
        if not self._guard(url.path):
            return
        try:
            n = int(self.headers.get("Content-Length", 0) or 0)
            if n > MAX_BODY:
                return self._json({"detail": "الطلب كبير جداً"}, 413)
            body = json.loads(self.rfile.read(n) or "{}")
            out = handle_post(url.path, body)
        except LiveDataError as exc:
            return self._json({"detail": str(exc), "live_required": True}, 503)
        except Exception as exc:
            return self._json({"detail": str(exc)}, 422)
        self._json(out if out is not None else {"detail": "not found"}, 200 if out is not None else 404)

    def log_message(self, *a):
        pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default=os.environ.get("HOST", "127.0.0.1"))
    ap.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8000")))
    a = ap.parse_args()
    try:
        src = engine().meta()["source"]
    except LiveDataError as exc:                         # keep serving; requests retry and return 503 meanwhile
        src = f"لا توجد بيانات حقيقية بعد: {exc}"
    print(f"FANTASY ENGINE AI -> http://{a.host}:{a.port}  (data: {src})", flush=True)
    srv = ThreadingHTTPServer((a.host, a.port), Handler)
    srv.daemon_threads = True
    srv.serve_forever()


if __name__ == "__main__":
    main()
