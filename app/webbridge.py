"""Browser entry point (runs inside Pyodide, see web/web-engine.js).

The browser fetches the real FPL JSON (through the Cloudflare Worker proxy) and hands it to
these functions as strings. There is NO demo fallback here: if the JSON is missing or broken
the caller gets an error, never synthetic data.
All functions return a JSON string: {"status": <http-like code>, "body": <payload>}.
"""
from __future__ import annotations

import json
import urllib.error
from urllib.parse import parse_qs, urlparse

from . import serve
from .data.entry import EntryError, build_import, fetch_entry
from .data.loader import build_league
from .engine.core import FantasyEngine


def _out(status: int, body) -> str:
    return json.dumps({"status": status, "body": body}, ensure_ascii=False)


def load(boot_json: str, fixtures_json: str) -> str:
    boot, fixtures = json.loads(boot_json), json.loads(fixtures_json)
    if not isinstance(boot, dict) or not boot.get("elements") or not boot.get("teams") or not isinstance(fixtures, list):
        return _out(502, {"detail": "رد FPL غير متوقع (البيانات ناقصة)"})
    serve._engine = FantasyEngine(build_league(boot, fixtures, "live"))
    serve._engine_at = 1e18                      # never auto-refresh; the page reloads data itself
    return _out(200, serve._engine.meta())


class BundleClient:
    """FPLClient stand-in that serves JSON the browser already downloaded."""

    def __init__(self, bundle: dict):
        self.bundle = bundle

    def get_json(self, endpoint, key=None, ttl=None):
        if endpoint not in self.bundle:
            raise urllib.error.HTTPError(endpoint, 404, "not found", {}, None)
        return self.bundle[endpoint]


def entry(entry_id: int, bundle_json: str) -> str:
    e = serve.engine()
    try:
        raw = fetch_entry(BundleClient(json.loads(bundle_json)), int(entry_id), e.data.next_gw)
        return _out(200, build_import(raw, e.data.next_gw, set(e.ctx.players)))
    except EntryError as exc:
        return _out(exc.status, {"detail": exc.message})


def _where(exc: BaseException) -> str:
    """'message  [file.py:LINE]' - lets a phone screenshot pinpoint a bug."""
    import traceback
    tb = traceback.extract_tb(exc.__traceback__)
    if not tb:
        return str(exc)
    fr = tb[-1]
    return f"{exc}  [{fr.filename.split('/')[-1]}:{fr.lineno}]"


def get(path_and_query: str) -> str:
    url = urlparse(path_and_query)
    if url.path.startswith("/api/entry/"):          # handled in JS (needs several downloads) - never hit the network from here
        return _out(400, {"detail": "use entry()"})
    try:
        out = serve.handle_get(url.path, parse_qs(url.query))
    except EntryError as exc:
        return _out(exc.status, {"detail": exc.message})
    except Exception as exc:                       # noqa: BLE001 - same behaviour as the HTTP server
        return _out(400, {"detail": _where(exc)})
    return _out(200, out) if out is not None else _out(404, {"detail": "not found"})


def post(path: str, body_json: str) -> str:
    try:
        out = serve.handle_post(urlparse(path).path, json.loads(body_json or "{}"))
    except Exception as exc:                       # noqa: BLE001
        return _out(422, {"detail": _where(exc)})
    return _out(200, out) if out is not None else _out(404, {"detail": "not found"})
