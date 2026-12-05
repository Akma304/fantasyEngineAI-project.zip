/* Cloudflare Worker: tiny CORS proxy for the OFFICIAL FPL API (read-only, allow-listed paths).
   Deploy: Cloudflare dashboard -> Workers & Pages -> Create -> Hello World -> Edit code -> paste -> Deploy.
   Usage:  https://<name>.<account>.workers.dev/bootstrap-static   (also /fixtures, /entry/<id>, ...) */
const UPSTREAM = 'https://fantasy.premierleague.com/api/';
const ALLOWED = [
  /^bootstrap-static$/,
  /^fixtures$/,
  /^entry\/\d{1,8}$/,
  /^entry\/\d{1,8}\/history$/,
  /^entry\/\d{1,8}\/transfers$/,
  /^entry\/\d{1,8}\/event\/\d{1,2}\/picks$/,
];
const CORS = {
  'Access-Control-Allow-Origin': '*',
  'Access-Control-Allow-Methods': 'GET, OPTIONS',
  'Access-Control-Allow-Headers': 'Content-Type',
  'Access-Control-Max-Age': '86400',
};
const json = (obj, status) => new Response(JSON.stringify(obj), {
  status, headers: { 'Content-Type': 'application/json; charset=utf-8', ...CORS } });

export default {
  async fetch(request) {
    if (request.method === 'OPTIONS') return new Response(null, { status: 204, headers: CORS });
    if (request.method !== 'GET') return json({ detail: 'method not allowed' }, 405);
    const path = new URL(request.url).pathname.replace(/^\/+|\/+$/g, '');
    if (path === '' || path === 'healthz') return json({ ok: true }, 200);
    if (!ALLOWED.some(re => re.test(path))) return json({ detail: 'path not allowed' }, 403);
    const ttl = path.startsWith('entry/') ? 60 : 300;       // seconds, cached at Cloudflare's edge
    let up;
    try {
      up = await fetch(`${UPSTREAM}${path}/`, {
        headers: { 'User-Agent': 'Mozilla/5.0 (FantasyEngineAI)', 'Accept': 'application/json' },
        cf: { cacheTtl: ttl, cacheEverything: true },
      });
    } catch (e) {
      return json({ detail: 'upstream unreachable' }, 502);
    }
    const headers = new Headers(CORS);
    headers.set('Content-Type', up.headers.get('Content-Type') || 'application/json');
    headers.set('Cache-Control', `public, max-age=${ttl}`);
    return new Response(up.body, { status: up.status, headers });
  },
};
