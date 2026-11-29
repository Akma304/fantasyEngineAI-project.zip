"""Server tests: real http.server on an ephemeral port, FPL network mocked out."""
import json
import os
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from unittest import mock

os.environ["FEAI_OFFLINE"] = "1"

from app import config as C                                    # noqa: E402
from app import serve                                          # noqa: E402
from app.data.loader import FPLClient, LiveDataError, load_league   # noqa: E402
from app.engine.core import FantasyEngine                      # noqa: E402


class Srv:
    def __enter__(self):
        self.s = ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler)
        self.s.daemon_threads = True
        threading.Thread(target=self.s.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.s.server_address[1]}"
        return self

    def __exit__(self, *a):
        self.s.shutdown()
        self.s.server_close()

    def get(self, path):
        try:
            with urllib.request.urlopen(self.base + path, timeout=5) as r:
                return r.status, dict(r.headers), r.read()
        except urllib.error.HTTPError as e:
            return e.code, dict(e.headers), e.read()


class ServeTests(unittest.TestCase):
    def setUp(self):
        serve._engine = FantasyEngine(load_league(offline=True, require_live=False))
        serve._engine_at = 1e18                       # never refresh during the test
        serve.RATE.hits.clear(); serve.ENTRY_RATE.hits.clear()

    def test_healthz_and_static_and_manifest(self):
        with Srv() as s:
            self.assertEqual(s.get("/healthz")[0], 200)
            st, h, body = s.get("/")
            self.assertEqual(st, 200); self.assertIn(b"FANTASY ENGINE AI", body)
            st, h, _ = s.get("/manifest.webmanifest")
            self.assertEqual(st, 200); self.assertIn("manifest+json", h["Content-Type"])
            self.assertEqual(s.get("/icons/icon-512.png")[0], 200)
            self.assertEqual(s.get("/sw.js")[1]["Cache-Control"], "no-cache")

    def test_path_traversal_blocked(self):
        with Srv() as s:
            self.assertEqual(s.get("/..%2fapp%2fconfig.py")[0], 404)
            self.assertEqual(s.get("/%2e%2e/app/config.py")[0], 404)

    def test_api_meta_and_bad_entry_id(self):
        with Srv() as s:
            st, _, b = s.get("/api/meta")
            self.assertEqual(st, 200); self.assertTrue(json.loads(b)["is_demo"])
            self.assertEqual(s.get("/api/entry/abc")[0], 404)

    def test_entry_rate_limit(self):
        old = serve.ENTRY_RATE.limit
        serve.ENTRY_RATE.limit = 2
        try:
            with Srv() as s:
                codes = [s.get("/api/entry/123")[0] for _ in range(4)]
            self.assertEqual(codes[:2], [200, 200]); self.assertEqual(codes[2:], [429, 429])
        finally:
            serve.ENTRY_RATE.limit = old

    def test_rate_limiter_window(self):
        r = serve.RateLimiter(2, 10)
        self.assertTrue(r.allow("a", 0)); self.assertTrue(r.allow("a", 1))
        self.assertFalse(r.allow("a", 2)); self.assertTrue(r.allow("a", 11.5))
        self.assertTrue(r.allow("b", 2))

    def test_require_live_returns_503_not_demo(self):
        serve._engine = None
        with mock.patch.object(serve, "FantasyEngine", side_effect=LiveDataError("down")):
            with Srv() as s:
                st, h, b = s.get("/api/meta")
                self.assertEqual(st, 503); self.assertTrue(json.loads(b)["live_required"])
                self.assertEqual(s.get("/healthz")[0], 200)           # health check must not depend on FPL

    def test_failed_refresh_keeps_old_real_data(self):
        old = FantasyEngine(load_league(offline=True, require_live=False))
        serve._engine, serve._engine_at = old, 0.0                    # expired
        with mock.patch.object(serve, "FantasyEngine", side_effect=LiveDataError("down")):
            self.assertIs(serve.engine(), old)


class RequireLiveTests(unittest.TestCase):
    def test_load_league_raises_instead_of_demo(self):
        class Boom:
            def bootstrap(self): raise OSError("blocked")
        with self.assertRaises(LiveDataError):
            load_league(offline=False, client=Boom(), require_live=True)
        with self.assertRaises(LiveDataError):
            load_league(offline=True, require_live=True)
        self.assertEqual(load_league(offline=False, client=Boom(), require_live=False).source, "demo")


class ClientTests(unittest.TestCase):
    def test_real_client_paths(self):
        import tempfile, io
        calls = []

        def fake_urlopen(req, timeout=0):
            calls.append(req.full_url)
            return io.BytesIO(json.dumps({"ok": len(calls)}).encode())
        with tempfile.TemporaryDirectory() as d:
            c = FPLClient(base="https://x/api", cache_dir=d, ttl=1000)
            with mock.patch("urllib.request.urlopen", fake_urlopen):
                self.assertEqual(c.get_json("entry/1", "e1"), {"ok": 1})
                self.assertEqual(c.get_json("entry/1", "e1"), {"ok": 1})      # fresh cache
                self.assertEqual(len(calls), 1)
                self.assertEqual(c._get("bootstrap-static", "b")[1], "live")
            def boom(req, timeout=0): raise OSError("net")
            with mock.patch("urllib.request.urlopen", boom):
                self.assertEqual(c._get("bootstrap-static", "b", ttl=-1)[1], "cache")   # stale OK for league data
                with self.assertRaises(OSError):
                    c.get_json("entry/1", "e1", ttl=-1)                        # never stale for managers


if __name__ == "__main__":
    unittest.main()
