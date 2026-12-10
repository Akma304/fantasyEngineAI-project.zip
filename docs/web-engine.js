/* FANTASY ENGINE AI - in-browser engine.
   Intercepts the dashboard's /api/* calls and answers them with the Python engine running in
   Pyodide (WebAssembly). Real FPL data only: it comes through the Worker proxy (config.js);
   if that fails the user sees an error - there is no demo fallback. */
(() => {
  'use strict';
  const origFetch = window.fetch.bind(window);
  const PROXY = String(window.FEAI_PROXY || '').replace(/\/+$/, '');
  const MSG = {
    noProxy: 'لم يتم ضبط رابط الوسيط (Worker) في config.js بعد',
    net: 'تعذّر الاتصال بـ FPL (عبر الوسيط) — جرّب لاحقاً',
  };
  const statusMsg = s => ({ 404: 'Team ID غير موجود', 403: 'FPL رفض الطلب (403) - جرّب لاحقاً',
    429: 'طلبات كثيرة - انتظر دقيقة وأعد المحاولة', 503: 'FPL API قيد التحديث حالياً - جرّب لاحقاً' }[s] || `خطأ من FPL (HTTP ${s})`);

  class ApiError extends Error { constructor(message, status) { super(message); this.status = status; } }

  async function fpl(path) {
    if (!PROXY) throw new ApiError(MSG.noProxy, 503);
    let r;
    try { r = await origFetch(`${PROXY}/${path}`); } catch { throw new ApiError(MSG.net, 502); }
    if (!r.ok) throw new ApiError(statusMsg(r.status), r.status === 404 ? 404 : r.status === 429 ? 429 : 502);
    try { return await r.json(); } catch { throw new ApiError('رد FPL غير صالح', 502); }
  }

  const show = (text, isErr) => {
    let el = document.getElementById('engineStatus');
    if (!el) {
      el = document.createElement('div');
      el.id = 'engineStatus';
      el.setAttribute('role', 'status');
      el.style.cssText = 'position:fixed;inset:auto 12px 12px 12px;z-index:50;padding:10px 14px;border-radius:12px;' +
        'background:#17233d;color:#e9eefb;border:1px solid #243253;text-align:center;font:14px system-ui,sans-serif';
      document.body.appendChild(el);
    }
    el.textContent = text;
    el.style.borderColor = isErr ? '#ff5d6c' : '#243253';
    el.hidden = !text;
  };

  // Root cause of the "Program terminated with exit(1)" on Arabic phones (reproduced with Playwright locale=ar-EG):
  // Emscripten's tzset() takes the time-zone name from date.toLocaleTimeString(undefined,{timeZoneName:'short'}).split(' ')[1].
  // In an Arabic locale that string has Arabic digits / no such space, CPython's start-up then aborts. Force en-US for that call only.
  const _tlts = Date.prototype.toLocaleTimeString;
  Date.prototype.toLocaleTimeString = function (loc, opts) {
    return _tlts.call(this, loc === undefined && opts && opts.timeZoneName ? 'en-US' : loc, opts);
  };

  let py = null, ready = null, stage = '', errLog = [];
  const diag = e => {                                           // readable failure text for the banner
    const base = (e && e.message) ? e.message : String(e);   // note: Pyodide's ExitStatus has .status=1, it is NOT an HTTP status
    const tail = errLog.slice(-6).join(' | ');
    return `[${stage || 'init'}] ${base}${tail ? ' — ' + tail : ''}`;
  };
  function loadScript(src) {
    return new Promise((res, rej) => {
      const s = document.createElement('script');
      s.src = src; s.onload = res; s.onerror = () => rej(new Error('تعذّر تحميل ' + src));
      document.head.appendChild(s);
    });
  }

  // Fail with a precise message if the host serves an HTML error page (or garbage) instead of an engine file.
  async function preflight() {
    const checks = [['pyodide/pystdlib.bin', [0x50, 0x4b, 0x03, 0x04], 'zip'],
                    ['pyodide/pyodide.asm.wasm', [0x00, 0x61, 0x73, 0x6d], 'wasm'],
                    ['pyodide/pyodide-lock.json', [0x7b], 'json'],
                    ['app.zip', [0x50, 0x4b, 0x03, 0x04], 'zip']];
    for (const [path, magic, kind] of checks) {
      let r;
      try { r = await origFetch(path, { cache: 'no-cache' }); }
      catch { throw new Error(`تعذّر تحميل ${path} (انقطاع شبكة؟)`); }
      if (!r.ok) throw new Error(`${path} غير موجود على الموقع (HTTP ${r.status})`);
      let head;
      if (r.body && r.body.getReader) {                          // first decoded bytes only, then stop downloading
        const rd = r.body.getReader();
        const { value } = await rd.read();
        rd.cancel().catch(() => {});
        head = (value || new Uint8Array()).slice(0, magic.length);
      } else {
        head = new Uint8Array((await r.arrayBuffer()).slice(0, magic.length));
      }
      if (!magic.every((b, i) => head[i] === b))
        throw new Error(`${path} وصل تالفاً (النوع ${r.headers.get('content-type') || '?'}، ليس ملف ${kind} صحيحاً)`);
    }
  }

  function init() {
    if (ready) return ready;
    ready = (async () => {
      if (!PROXY) throw new ApiError(MSG.noProxy, 503);
      show('جارٍ تحميل المحرك (أول مرة قد تأخذ دقيقة)…');
      stage = 'تحميل pyodide.js';
      await loadScript('pyodide/pyodide.js');
      stage = 'فحص ملفات المحرك';
      await preflight();
      stage = 'تشغيل بايثون';
      py = await loadPyodide({
        indexURL: new URL('pyodide/', location.href).href,
        stdLibURL: new URL('pyodide/pystdlib.bin', location.href).href,
        stdout: l => console.log(l),
        stderr: l => { errLog.push(l); if (errLog.length > 30) errLog.shift(); console.error(l); },
      });
      stage = 'فك ملفات المحرك';
      const zr = await origFetch('app.zip', { cache: 'no-cache' });
      if (!zr.ok) throw new Error('تعذّر تحميل app.zip (HTTP ' + zr.status + ')');
      py.unpackArchive(await zr.arrayBuffer(), 'zip', { extractDir: '/py' });
      py.runPython("import sys; sys.path.insert(0, '/py')");
      stage = 'جلب بيانات FPL الحقيقية';
      show('جارٍ جلب بيانات FPL الحقيقية…');
      const [boot, fixtures] = await Promise.all([fpl('bootstrap-static'), fpl('fixtures')]);
      stage = 'تحميل البيانات في المحرك';
      py.globals.set('_boot', JSON.stringify(boot));
      py.globals.set('_fx', JSON.stringify(fixtures));
      const r = JSON.parse(py.runPython('import app.webbridge as wb\nwb.load(_boot, _fx)'));
      py.globals.delete('_boot'); py.globals.delete('_fx');
      if (r.status !== 200) throw new ApiError(r.body.detail || 'فشل تحميل البيانات', r.status);
      window.__nextGw = r.body.next_gw;
      show('');
      return r.body;
    })();
    ready.catch(e => { show('⚠️ ' + (e instanceof ApiError ? e.message : diag(e)), true); ready = null; });   // allow retry on next call
    return ready;
  }

  async function importEntry(id) {
    const next = window.__nextGw;
    if (!(id >= 1 && id <= 99999999)) throw new ApiError('Team ID غير صالح', 422);
    if (next < 2) throw new ApiError('الموسم لم يبدأ بعد - لا توجد تشكيلة لاستيرادها', 422);
    const b = {};
    const [info, history, transfers] = await Promise.all([
      fpl(`entry/${id}`), fpl(`entry/${id}/history`), fpl(`entry/${id}/transfers`)]);
    b[`entry/${id}`] = info; b[`entry/${id}/history`] = history; b[`entry/${id}/transfers`] = transfers;
    for (let gw = next - 1; gw >= 1; gw--) {                       // walk back past Free-Hit weeks
      const picks = await fpl(`entry/${id}/event/${gw}/picks`);
      b[`entry/${id}/event/${gw}/picks`] = picks;
      if (picks.active_chip !== 'freehit') break;
    }
    py.globals.set('_b', JSON.stringify(b));
    return JSON.parse(py.runPython(`wb.entry(${id}, _b)`));
  }

  const reply = (status, body) => new Response(JSON.stringify(body), {
    status: Number.isInteger(status) && status >= 200 && status <= 599 ? status : 500,
    headers: { 'Content-Type': 'application/json; charset=utf-8' } });

  window.fetch = async (input, opts = {}) => {
    const url = new URL(typeof input === 'string' ? input : input.url, location.href);
    const i = url.pathname.indexOf('/api/');
    if (i < 0) return origFetch(input, opts);
    const path = url.pathname.slice(i) + url.search;
    try {
      await init();
      const m = /^\/api\/entry\/(\d+)$/.exec(url.pathname.slice(i));
      let r;
      if (m) r = await importEntry(+m[1]);
      else if ((opts.method || 'GET').toUpperCase() === 'POST') {
        py.globals.set('_pb', typeof opts.body === 'string' ? opts.body : '{}');
        py.globals.set('_pp', path);
        r = JSON.parse(py.runPython('wb.post(_pp, _pb)'));
      } else {
        py.globals.set('_pp', path);
        r = JSON.parse(py.runPython('wb.get(_pp)'));
      }
      return reply(r.status, r.body);
    } catch (e) {
      return reply(e instanceof ApiError ? e.status : 500, { detail: e instanceof ApiError ? e.message : diag(e) });
    }
  };
})();
