"""Build ONE self-contained HTML file that runs the dashboard with no server (double-click to open).

How: the Python engine runs here at build time on the synthetic demo data; every API answer the
dashboard can ask for is pre-computed and embedded, and a tiny `fetch` shim serves them from the page.
Limits (by design - a static file can't run Python): analysis works for the built-in demo squad only,
and the hit calculator for the top candidates per player.

    python tools/build_static_demo.py  ->  dist/FantasyEngineAI-demo.html
"""
import json
import re
import os
import sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
os.environ["FEAI_OFFLINE"] = "1"

from app import serve                                   # noqa: E402

FE = os.path.join(ROOT, "frontend")
read = lambda n: open(os.path.join(FE, n), encoding="utf-8").read()


def build() -> str:
    e = serve.engine()
    ctx, nxt = e.ctx, e.data.next_gw
    get = lambda path: serve.handle_get(path.split("?")[0], serve.parse_qs(path.partition("?")[2]))
    data: dict[str, object] = {}

    def add(url):
        data[url] = get(url)

    add("/api/meta"); add("/api/players?limit=1000"); add("/api/autosquad"); add("/api/matches")
    add("/api/traps?top=3"); add("/api/traps?top=8"); add("/api/differentials?top=3")
    for strat in ("balanced", "protect", "chase"):
        add(f"/api/captain?top=5&strategy={strat}")
        for gw in range(nxt, 39):
            add(f"/api/captain?top=12&strategy={strat}&gw={gw}")
    for gw in range(nxt, 39):
        add(f"/api/matches?gw={gw}")
    for own in (10, 5):
        for pos in ("", 1, 2, 3, 4):
            add(f"/api/differentials?top=12&max_ownership={own}" + (f"&pos={pos}" if pos else ""))

    squad = e.auto_squad()
    body = {"squad_ids": squad, "bank": 0.5, "free_transfers": 1, "available_chips": ["WC", "FH", "BB", "TC"]}
    posts = {"squad": serve.handle_post("/api/squad", {**body, "horizon": 5}),
             "chips": serve.handle_post("/api/chips", {**body, "horizon": 8}),
             "entry": get("/api/entry/1")}
    hits = {}
    for out_id in squad:
        out = ctx.players[out_id]
        cands = sorted((p for p in ctx.players.values() if p.pos == out.pos and p.id not in squad
                        and p.price <= out.price + 0.5), key=lambda p: -p.points)[:10]
        for c in cands:
            for h in (3, 5, 8):
                hits[f"{out_id}:{c.id}:{h}"] = serve.handle_post(
                    "/api/hit", {"moves": [{"out_id": out_id, "in_id": c.id}], "free_transfers": 1, "horizon": h})

    shim = """
const DEMO = JSON.parse(document.getElementById('demo-data').textContent);
const NOPE = 'غير متاح في الديمو الثابت (ملف بدون خادم). شغّل المشروع الكامل بـ python -m app.serve لاستخدام كل الميزات.';
window.fetch = async (url, opts = {}) => {
  let out, ok = true;
  const body = opts.body ? JSON.parse(opts.body) : null;
  if (url.startsWith('/api/entry/')) out = DEMO.posts.entry;
  else if (url === '/api/squad') { const same = JSON.stringify(body.squad_ids) === JSON.stringify(DEMO.posts.squad_ids); out = same ? DEMO.posts.squad : null; }
  else if (url === '/api/chips') { const same = JSON.stringify(body.squad_ids) === JSON.stringify(DEMO.posts.squad_ids); out = same ? DEMO.posts.chips : null; }
  else if (url === '/api/hit') { const m = body.moves[0]; out = DEMO.hits[`${m.out_id}:${m.in_id}:${body.horizon}`] ?? null; }
  else out = DEMO.get[url] ?? null;
  if (out === null || out === undefined) { ok = false; out = { detail: NOPE }; }
  return { ok, status: ok ? 200 : 404, json: async () => out };
};
"""
    payload = {"get": data, "posts": {**posts, "squad_ids": squad}, "hits": hits}
    blob = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    html = read("index.html")
    html = re.sub(r'<link rel="(?:manifest|apple-touch-icon|icon)"[^>]*>\n?', "", html)   # single file: no PWA assets
    js = re.sub(r"if \('serviceWorker' in navigator.*?\n}\n", "", read("app.js"), flags=re.S)
    html = html.replace('<link rel="stylesheet" href="style.css">', "<style>\n" + read("style.css") + "\n</style>")
    banner = ('<div class="banner" style="background:#12325c;color:#cfe3ff;border-color:#1f4a85">'
              "ديمو ثابت: ملف واحد بدون خادم وببيانات وهمية. التحليل متاح للفريق الجاهز (زر «بناء تلقائي» أو «جلب فريقي» بأي رقم).</div>")
    html = html.replace('<div id="demoBanner"', banner + '\n<div id="demoBanner"', 1)
    html = html.replace('<script src="app.js"></script>',
                        '<script type="application/json" id="demo-data">' + blob + "</script>\n<script>" + shim + "</script>\n<script>\n" + js + "\n</script>")
    return html


if __name__ == "__main__":
    out = os.path.join(ROOT, "dist")
    os.makedirs(out, exist_ok=True)
    path = os.path.join(out, "FantasyEngineAI-demo.html")
    html = build()
    open(path, "w", encoding="utf-8").write(html)
    print(path, f"{len(html) / 1e6:.2f} MB")
