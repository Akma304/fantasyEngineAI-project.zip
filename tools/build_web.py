"""Build the serverless browser version into docs/ (publish it with GitHub Pages).

    python tools/build_web.py [--pyodide DIR]     # DIR = unpacked pyodide-core-0.26.4 "pyodide" folder

docs/ = dashboard + app.zip (the Python engine) + pyodide runtime (self-hosted, no CDN) + PWA files.
The FPL proxy URL lives in docs/config.js (see web/worker.js)."""
import argparse
import os
import re
import shutil
import zipfile

ROOT = os.path.realpath(os.path.join(os.path.dirname(__file__), ".."))
FE, WEB, APP, OUT = (os.path.join(ROOT, d) for d in ("frontend", "web", "app", "docs"))
PYODIDE_FILES = ["pyodide.js", "pyodide.asm.js", "pyodide.asm.wasm", "python_stdlib.zip", "pyodide-lock.json"]
STDLIB_SRC, STDLIB_DST = "python_stdlib.zip", "pystdlib.bin"   # renamed: some hosts treat *.zip specially; loaded via stdLibURL
SW = r"""/* Service worker (web build). Shell: network-first (updates show up at once); Pyodide runtime / app.zip: not touched by the SW. FPL/proxy requests are cross-origin and never touched. */
const CACHE = 'fe-web-v2';
const SHELL = ['./', 'index.html', 'style.css', 'app.js', 'web-engine.js', 'config.js', 'manifest.webmanifest',
  'icons/icon-192.png', 'icons/icon-512.png', 'icons/maskable-512.png', 'icons/apple-touch-icon.png'];
self.addEventListener('install', e => e.waitUntil(caches.open(CACHE).then(c => c.addAll(SHELL)).then(() => self.skipWaiting())));
self.addEventListener('activate', e => e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k !== CACHE).map(k => caches.delete(k)))).then(() => self.clients.claim())));
self.addEventListener('fetch', e => {
  const req = e.request, url = new URL(req.url);
  if (req.method !== 'GET' || url.origin !== location.origin) return;
  const put = res => { if (res.ok) { const c = res.clone(); caches.open(CACHE).then(k => k.put(req, c)); } return res; };
  if (url.pathname.includes('/pyodide/') || url.pathname.endsWith('/app.zip')) return;   // big engine files: browser HTTP cache only
  e.respondWith(fetch(req).then(put).catch(() => caches.match(req).then(r => r || caches.match('index.html'))));
});
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pyodide", default=os.path.join(OUT, "pyodide"), help="folder holding the pyodide runtime files")
    a = ap.parse_args()
    keep_cfg = None
    if os.path.exists(os.path.join(OUT, "config.js")):          # keep the proxy URL set in docs/config.js
        keep_cfg = open(os.path.join(OUT, "config.js"), encoding="utf-8").read()
    py_dst = os.path.join(OUT, "pyodide")
    if os.path.realpath(a.pyodide) != os.path.realpath(py_dst):
        shutil.rmtree(py_dst, ignore_errors=True)
        os.makedirs(py_dst)
        for f in PYODIDE_FILES:
            shutil.copy(os.path.join(a.pyodide, f), py_dst)
    if not os.path.exists(os.path.join(py_dst, STDLIB_DST)) and not os.path.exists(os.path.join(py_dst, STDLIB_SRC)):
        raise SystemExit("pyodide stdlib missing in " + py_dst)
    src_std = os.path.join(py_dst, STDLIB_SRC)
    if os.path.exists(src_std):
        os.replace(src_std, os.path.join(py_dst, STDLIB_DST))
    os.makedirs(OUT, exist_ok=True)
    for f in ("style.css", "app.js", "manifest.webmanifest"):
        shutil.copy(os.path.join(FE, f), OUT)
    shutil.copy(os.path.join(WEB, "web-engine.js"), OUT)
    shutil.rmtree(os.path.join(OUT, "icons"), ignore_errors=True)
    shutil.copytree(os.path.join(FE, "icons"), os.path.join(OUT, "icons"))
    shutil.copy(os.path.join(WEB, "config.js"), os.path.join(OUT, "config.js"))
    if keep_cfg and 'FEAI_PROXY = ""' not in keep_cfg:
        open(os.path.join(OUT, "config.js"), "w", encoding="utf-8").write(keep_cfg)
    html = open(os.path.join(FE, "index.html"), encoding="utf-8").read()
    html = html.replace('<script src="app.js"></script>', '<script src="config.js"></script>\n<script src="web-engine.js"></script>\n<script src="app.js"></script>')
    assert "web-engine.js" in html, "index.html must load app.js via <script src=\"app.js\">"
    open(os.path.join(OUT, "index.html"), "w", encoding="utf-8").write(html)
    open(os.path.join(OUT, "sw.js"), "w", encoding="utf-8").write(SW)
    open(os.path.join(OUT, ".nojekyll"), "w").close()
    with zipfile.ZipFile(os.path.join(OUT, "app.zip"), "w", zipfile.ZIP_DEFLATED) as z:
        for d, dirs, files in os.walk(APP):
            dirs[:] = [x for x in dirs if x != "__pycache__"]
            for f in sorted(files):
                if f.endswith(".py"):
                    full = os.path.join(d, f)
                    z.write(full, os.path.join("app", os.path.relpath(full, APP)))
    print("built", OUT)


if __name__ == "__main__":
    main()
