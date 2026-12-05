/* Service worker (web build). Shell: network-first (updates show up at once); Pyodide runtime / app.zip: not touched by the SW. FPL/proxy requests are cross-origin and never touched. */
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
