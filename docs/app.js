'use strict';
/* FANTASY ENGINE AI - dashboard (vanilla JS, no build step). Talks to /api/*. */

const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
async function api(path, opts) {
  const r = await fetch(path, opts);
  let j = {};
  try { j = await r.json(); } catch { /* non-JSON error body */ }
  if (!r.ok) throw new Error(typeof j.detail === 'string' ? j.detail : 'HTTP ' + r.status);
  return j;
}
const post = (p, b) => api(p, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(b) });
const store = {
  get(k, d) { try { const v = localStorage.getItem(k); return v ? JSON.parse(v) : d; } catch { return d; } },
  set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch { /* private mode */ } },
};

const NEED = { GK: 2, DEF: 5, MID: 5, FWD: 3 };
const COMP_LABEL = { form: 'الفورم', opponent: 'ضعف الخصم', venue: 'الملعب', set_piece: 'الكرات الثابتة', ceiling: 'السقف (xGI)' };
const VERDICT = { TAKE: ['b-green', 'نفّذ ✅'], HOLD: ['b-gray', 'احتفظ'], FORCED: ['b-amber', 'إجباري'],
  TRAP: ['b-red', 'TRAP'], WATCH: ['b-amber', 'WATCH'], BUY_LOW: ['b-green', 'BUY LOW'] };

const S = { entry: store.get('fe_rank', null), chat: [], ctxCache: null, meta: null, players: new Map(), squad: store.get('fe_squad', []), analysis: null, strategy: 'balanced', gw: null };

const posB = p => `<span class="pos ${esc(p)}">${esc(p)}</span>`;
const badge = v => { const [c, t] = VERDICT[v] || ['b-gray', v]; return `<span class="badge ${c}">${esc(t)}</span>`; };
const meter = v => `<div class="meter"><span style="width:${Math.max(0, Math.min(100, v))}%"></span></div>`;
const runBars = run => `<div class="bars" title="سهولة الفكسشر (أعلى = أسهل)">${(run || []).map(r =>
  `<i style="height:${r.ease == null ? 2 : Math.max(2, r.ease * .26)}px;${r.ease == null ? 'background:#52628a' : ''}" title="GW${r.gw} ${esc(r.opp || 'BGW')}"></i>`).join('')}</div>`;
const n = v => `<bdi dir="ltr">${esc(v)}</bdi>`;          // keeps signs/decimals intact inside RTL text
const empty = msg => `<div class="card empty">${msg}</div>`;
const setHTML = (id, html) => { $('#' + id).innerHTML = html; };
const loading = id => setHTML(id, empty('جارٍ التحليل…'));
const fail = (id, e) => setHTML(id, `<div class="card err">تعذّر التحميل: ${esc(e.message)}</div>`);

/* ------------------------------------------------------------------ boot */
async function boot() {
  try {
    S.meta = await api('/api/meta');
    const list = await api('/api/players?limit=1000');
    list.forEach(p => S.players.set(p.id, p));
  } catch (e) {
    document.body.insertAdjacentHTML('afterbegin', `<div class="banner">${esc(e.message.startsWith('HTTP') ? 'الخادم غير متصل: ' + e.message : e.message)} — <a href="" style="color:inherit">إعادة المحاولة</a></div>`);
    return;
  }
  S.gw = S.meta.next_gw;
  $('#gwLabel').textContent = `الجولة القادمة GW${S.gw} · المصدر: ${S.meta.source}`;
  if (S.meta.is_demo) {
    const b = $('#demoBanner');
    b.hidden = false;
    b.textContent = '⚠️ بيانات تجريبية مولَّدة عشوائياً (لاعبون وهميون) — لا تعتمد عليها في قرارات حقيقية. ' + (S.meta.notes[0] || '');
  }
  $('#tabs').addEventListener('click', e => { const b = e.target.closest('button'); if (b) showTab(b.dataset.tab); });
  initSquadUI();
  showTab(location.hash.slice(1) || 'overview');
}

const loaders = { expert: loadExpert, overview: loadOverview, captain: loadCaptain, traps: loadTraps, chips: loadChips, matches: loadMatches, transfers: loadTransfers };
function showTab(name) {
  if (!$('#tab-' + name)) name = 'overview';
  $$('#tabs button').forEach(b => b.classList.toggle('on', b.dataset.tab === name));
  $$('.tab').forEach(t => { t.hidden = t.id !== 'tab-' + name; });
  history.replaceState(null, '', '#' + name);
  if (loaders[name]) loaders[name]();
}

/* -------------------------------------------------------------- overview */
async function loadOverview() {
  loading('tab-overview');
  try {
    const [cap, tr, diffs, matches] = await Promise.all([
      api(`/api/captain?top=5&strategy=${S.strategy}`), api('/api/traps?top=3'),
      api('/api/differentials?top=3'), api('/api/matches'),
    ]);
    const c = cap.captain, v = cap.vice, t = tr.traps[0], d = diffs[0];
    const best = S.analysis?.transfer_options?.[0];
    const tactical = matches.filter(m => m.tags.length).slice(0, 3);
    setHTML('tab-overview', `
      <div class="grid two">
        <div class="card hero"><span class="tag">🎯 التوصية · The Verdict</span>
          ${c ? `<div class="big">Captain: ${esc(c.name)} <small class="muted">${esc(c.team)} · ${esc(c.opponents.join(', '))}</small></div>
          <p>Vice: <b>${esc(v?.name ?? '-')}</b> · xPts ${n(c.xpts)} (كابتن ≈ ${n(c.captain_ev)}) · EO ≈ ${n(c.eo + '%')}</p>` : '<p>لا توجد مباريات.</p>'}
          ${best ? `<p>أفضل تحويل: ${esc(best.moves[0].out.name)} ← <b>${esc(best.moves[0].in.name)}</b> ${badge(best.verdict)}<br><small class="muted">${esc(best.summary)}</small></p>`
            : '<p class="muted">أضف فريقك من تبويب «فريقي» لتظهر توصيات التحويلات.</p>'}
        </div>
        <div class="card"><span class="tag">📊 تفصيل البيانات · Data Breakdown</span>
          ${c ? Object.entries(c.components).map(([k, val]) => `<div class="comp"><span>${COMP_LABEL[k]} <small class="muted">${Math.round(cap.weights[k] * 100)}%</small></span>${meter(val)}<b>${Math.round(val)}</b></div>`).join('') : ''}
        </div>
        <div class="card"><span class="tag">⚠️ الفخ · Trap / Reality Check</span>
          ${t ? `<div class="big">${esc(t.name)} ${badge(t.verdict)}</div><small class="muted">${esc(t.team)} · ملكية ${t.ownership}% · £${t.price}</small>
          <ul class="reasons">${t.reasons.map(r => `<li>${esc(r)}</li>`).join('')}</ul>` : '<p class="muted">لا توجد Traps واضحة هذه الجولة.</p>'}
        </div>
        <div class="card"><span class="tag">🔮 Differential of the Week</span>
          ${d ? `<div class="big">${esc(d.name)} ${posB(d.pos)}</div><small class="muted">${esc(d.team)} · ملكية ${d.ownership}% · £${d.price}</small>
          <p>xPts (4 جولات): <b>${d['xpts_next4']}</b> · Score ${d.score}</p>${runBars(d.run)}` : '<p class="muted">لا يوجد.</p>'}
        </div>
      </div>
      <div class="card" style="margin-top:16px"><span class="tag">💡 السياق التكتيكي · Tactical Context</span>
        ${tactical.length ? tactical.map(m => `<p><b>${esc(m.home)} – ${esc(m.away)}</b> · xG ${n(m.xg_home + ' - ' + m.xg_away)} · ${m.tags.map(esc).join(' · ')}</p>`).join('')
          : '<p class="muted">لا توجد مباريات بإشارات قوية.</p>'}
      </div>`);
  } catch (e) { fail('tab-overview', e); }
}

/* ----------------------------------------------------------------- squad */
function counts() {
  const c = { GK: 0, DEF: 0, MID: 0, FWD: 0 }, clubs = {};
  S.squad.forEach(id => { const p = S.players.get(id); if (p) { c[p.pos]++; clubs[p.team] = (clubs[p.team] || 0) + 1; } });
  return { c, clubs };
}
function canAdd(p) {
  const { c, clubs } = counts();
  if (S.squad.includes(p.id)) return 'موجود';
  if (c[p.pos] >= NEED[p.pos]) return `اكتمل ${p.pos}`;
  if ((clubs[p.team] || 0) >= 3) return '3 من نفس النادي';
  return '';
}
function saveSquad() { store.set('fe_squad', S.squad); renderSlots(); renderResults(); }
function renderSlots() {
  $('#count').textContent = `${S.squad.length}/15`;
  $('#slots').innerHTML = Object.keys(NEED).map(pos => {
    const mine = S.squad.map(id => S.players.get(id)).filter(p => p && p.pos === pos);
    const cells = mine.map(p => `<span class="slot">${esc(p.name)} <small class="muted">£${p.price}</small><button data-rm="${p.id}" aria-label="حذف">×</button></span>`);
    for (let i = mine.length; i < NEED[pos]; i++) cells.push('<span class="slot empty">فارغ</span>');
    return `<div>${posB(pos)}<div class="grp">${cells.join('')}</div></div>`;
  }).join('');
  $('#analyzeBtn').disabled = S.squad.length !== 15;
}
function renderResults() {
  const q = $('#q').value.trim().toLowerCase(), pos = $('#posFilter').value;
  const rows = [...S.players.values()].filter(p => (!q || p.name.toLowerCase().includes(q) || p.team.toLowerCase() === q) && (!pos || p.pos === ['', 'GK', 'DEF', 'MID', 'FWD'][pos]))
    .sort((a, b) => b.points - a.points).slice(0, 40);
  $('#results').innerHTML = rows.map(p => { const why = canAdd(p);
    return `<li><span>${posB(p.pos)}${esc(p.name)} <small>${esc(p.team)} · £${p.price} · ${p.ownership}% · ${p.points} pts</small></span>
      <button data-add="${p.id}" ${why ? 'disabled' : ''} title="${esc(why)}">${why ? esc(why) : '+'}</button></li>`; }).join('') || '<li class="muted">لا نتائج</li>';
}
function initSquadUI() {
  S.squad = S.squad.filter(id => S.players.has(id));
  $('#q').addEventListener('input', renderResults);
  $('#posFilter').addEventListener('change', renderResults);
  $('#results').addEventListener('click', e => { const b = e.target.closest('[data-add]'); if (b) { S.squad.push(+b.dataset.add); saveSquad(); } });
  $('#slots').addEventListener('click', e => { const b = e.target.closest('[data-rm]'); if (b) { S.squad = S.squad.filter(i => i !== +b.dataset.rm); saveSquad(); } });
  $('#clearBtn').onclick = () => { S.squad = []; S.analysis = null; $('#analysis').innerHTML = ''; saveSquad(); };
  $('#autoBtn').onclick = async () => { try { S.squad = await api('/api/autosquad'); saveSquad(); $('#squadMsg').textContent = 'تم بناء فريق تجريبي — عدّله أو اضغط تحليل.'; } catch (e) { $('#squadMsg').textContent = e.message; } };
  $('#analyzeBtn').onclick = analyze;
  $('#importBtn').onclick = importEntry;
  $('#entryId').value = store.get('fe_entry', '');
  $('#entryId').addEventListener('keydown', e => { if (e.key === 'Enter') importEntry(); });
  renderSlots(); renderResults();
}
async function importEntry() {
  const id = $('#entryId').value.trim(), msg = $('#importMsg'), btn = $('#importBtn');
  if (!/^\d{1,9}$/.test(id)) { msg.innerHTML = '<p class="err">أدخل Team ID رقمياً فقط.</p>'; return; }
  btn.disabled = true; msg.innerHTML = '<p class="muted">جارٍ جلب فريقك من FPL…</p>';
  try {
    const r = await api('/api/entry/' + id);
    store.set('fe_entry', id); S.entry = r.entry; store.set('fe_rank', r.entry);
    S.squad = r.squad_ids; S.analysis = null; $('#analysis').innerHTML = '';
    $('#bank').value = r.bank; $('#ft').value = r.free_transfers;
    $$('.chipset input').forEach(i => { i.checked = r.chips_available.includes(i.value); });
    saveSquad();
    const nm = id => esc(S.players.get(id)?.name ?? id);
    msg.innerHTML = `<div class="card" style="background:var(--panel2);margin-top:8px">
      <b>${esc(r.entry.name)}</b> <span class="muted">${esc(r.entry.manager)} · الترتيب ${n(r.entry.overall_rank ?? '-')} · ${n(r.entry.overall_points ?? '-')} نقطة</span>
      <p>الكابتن: <b>${nm(r.captain_id)}</b> · النائب: ${nm(r.vice_id)} · ITB £${n(r.bank)} · FT ≈ ${n(r.free_transfers)} · شيبس متاحة: ${esc(r.chips_available.join(' ') || 'لا شيء')}</p>
      <ul class="reasons">${r.warnings.map(w => `<li>${esc(w)}</li>`).join('')}</ul>
      <button class="primary" id="goAnalyze" style="margin-top:10px">حلّل فريقي الآن 🔍</button></div>`;
    $('#goAnalyze').onclick = analyze;
  } catch (e) { msg.innerHTML = `<p class="err">${esc(e.message)}</p>`; }
  btn.disabled = false;
}
const chipsAvail = () => $$('.chipset input:checked').map(i => i.value);
async function analyze() {
  $('#squadMsg').textContent = '';
  loading('analysis');
  try {
    S.analysis = await post('/api/squad', { squad_ids: S.squad, bank: +$('#bank').value || 0,
      free_transfers: +$('#ft').value || 0, available_chips: chipsAvail(), horizon: 5 });
    renderAnalysis();
  } catch (e) { fail('analysis', e); }
}
function plBox(p, cap) {
  const tag = cap.c === p.id ? '<span class="cap">C</span>' : cap.v === p.id ? '<span class="cap v">V</span>' : '';
  const cls = p.p_play < .25 ? 'out' : p.p_play < .75 ? 'low' : '';
  return `<div class="pl ${cls}">${tag}<b>${esc(p.name)}</b><small>${esc(p.team)} · xP ${p.xpts}</small></div>`;
}
function renderAnalysis() {
  const a = S.analysis, cap = { c: a.captain?.id, v: a.vice?.id };
  if (!a.valid) { setHTML('analysis', `<div class="card err">${a.errors.map(esc).join('<br>')}</div>`); return; }
  const line = pos => `<div class="line">${a.xi.filter(p => p.pos === pos).map(p => plBox(p, cap)).join('')}</div>`;
  setHTML('analysis', `
    <div class="grid three" style="margin:16px 0">
      <div class="card"><span class="tag">xPts للتشكيلة (GW${a.gw})</span><div class="big">${a.xi_xpts}</div><small class="muted">تشكيل ${esc(a.formation)}</small></div>
      <div class="card"><span class="tag">الكابتن / النائب</span><div class="big">${esc(a.captain?.name ?? '-')}</div><small class="muted">Vice: ${esc(a.vice?.name ?? '-')}</small></div>
      <div class="card"><span class="tag">قيمة الفريق · ITB</span><div class="big">£${a.total_value}</div><small class="muted">ITB £${a.bank}</small></div>
    </div>
    <div class="pitch">${['FWD', 'MID', 'DEF', 'GK'].map(line).join('')}
      <div class="bench">${a.bench.map(p => plBox(p, cap)).join('')}</div></div>
    ${a.traps_in_squad.length ? `<div class="card" style="margin-top:16px"><h2>⚠️ Traps في فريقك</h2>${a.traps_in_squad.map(t =>
      `<p>${badge(t.verdict)} <b>${esc(t.name)}</b> — ${esc(t.reasons[0])}</p>`).join('')}</div>` : ''}
    <p style="margin-top:14px"><button class="primary" onclick="showTab('transfers')">عرض توصيات التحويلات ←</button>
    <button class="ghost" onclick="showTab('chips')">استراتيجية الشيبس ←</button></p>`);
}

/* ------------------------------------------------------------- transfers */
const need15 = id => setHTML(id, empty('أضف 15 لاعباً في «فريقي» ثم اضغط «حلّل» لتظهر النتائج هنا.'));
const draft = { out: null, in: null };
function loadTransfers() {
  const a = S.analysis;
  if (!a || !a.valid) return need15('tab-transfers');
  const rows = a.transfer_options.map(o => { const m = o.moves[0]; return `<tr>
    <td>${esc(m.out.name)} <small class="muted">£${m.out.price}</small></td><td>←</td><td><b>${esc(m.in.name)}</b> <small class="muted">£${m.in.price}</small></td>
    <td>${n((o.expected_gain > 0 ? '+' : '') + o.expected_gain)}</td><td>${n(o.net_vs_rolling_ft)}</td><td>${n(Math.round(o.prob_positive * 100) + '%')}</td><td>${badge(o.verdict)}</td></tr>
    <tr><td colspan="7"><small class="muted">${esc(o.summary)}</small></td></tr>`; }).join('');
  setHTML('tab-transfers', `
    <div class="card"><h2>أفضل الحركات المقترحة (FT ${$('#ft').value})</h2>
      <div class="scroll"><table><thead><tr><th>خارج</th><th></th><th>داخل</th><th>ربح xPts</th><th>الصافي</th><th>احتمال الربح</th><th>القرار</th></tr></thead>
      <tbody>${rows || '<tr><td colspan="7" class="muted">لا توجد حركات مجدية.</td></tr>'}</tbody></table></div></div>
    <div class="card" style="margin-top:16px"><h2>حاسبة الـ Hit (-4)</h2>
      <div class="row wrap"><select id="hOut">${a.xi.concat(a.bench).map(p => `<option value="${p.id}">${esc(p.pos)} · ${esc(p.name)}</option>`).join('')}</select>
      <input id="hQ" type="search" placeholder="ابحث عن اللاعب البديل…"><select id="hH"><option value="3">3 جولات</option><option value="5" selected>5 جولات</option><option value="8">8 جولات</option></select></div>
      <ul id="hRes" class="plist"></ul><div id="hOutBox"></div></div>`);
  draft.in = null;
  const refresh = () => {
    const out = S.players.get(+$('#hOut').value), q = $('#hQ').value.trim().toLowerCase(), bank = +$('#bank').value || 0;
    const rows = [...S.players.values()].filter(p => p.pos === out.pos && !S.squad.includes(p.id) && p.price <= out.price + bank && (!q || p.name.toLowerCase().includes(q)))
      .sort((x, y) => y.points - x.points).slice(0, 8);
    $('#hRes').innerHTML = rows.map(p => `<li><span>${esc(p.name)} <small>${esc(p.team)} · £${p.price} · ${p.ownership}%</small></span><button data-hin="${p.id}">قيّم</button></li>`).join('') || '<li class="muted">لا بدائل ضمن الميزانية</li>';
  };
  $('#hOut').onchange = refresh; $('#hQ').oninput = refresh; refresh();
  $('#hRes').onclick = async e => {
    const b = e.target.closest('[data-hin]'); if (!b) return;
    $('#hOutBox').innerHTML = '<p class="muted">جارٍ الحساب…</p>';
    try {
      const r = await post('/api/hit', { moves: [{ out_id: +$('#hOut').value, in_id: +b.dataset.hin }],
        free_transfers: +$('#ft').value || 0, horizon: +$('#hH').value });
      const mx = Math.max(1, ...r.per_gw_gain.map(Math.abs));
      $('#hOutBox').innerHTML = `<div class="card" style="margin-top:10px;background:var(--panel2)"><p>${badge(r.verdict)} <b>${esc(r.summary)}</b></p>
        <p class="muted">ربح متوقع ${n(r.expected_gain)} − Hit ${n(r.hit_cost)} = صافي ${n(r.net_after_hit)} · احتمال الربح ${n(Math.round(r.prob_positive * 100) + '%')}${r.breakeven_gws ? ' · تعادل بعد ' + r.breakeven_gws + ' جولة' : ''}</p>
        <div class="bars" style="height:46px">${r.per_gw_gain.map(g => `<i title="${g}" style="height:${Math.max(2, Math.abs(g) / mx * 44)}px;background:${g >= 0 ? 'var(--accent)' : 'var(--bad)'}"></i>`).join('')}</div></div>`;
    } catch (err) { $('#hOutBox').innerHTML = `<p class="err">${esc(err.message)}</p>`; }
  };
}

/* --------------------------------------------------------------- captain */
async function loadCaptain() {
  loading('tab-captain');
  try {
    const r = await api(`/api/captain?top=12&strategy=${S.strategy}&gw=${S.gw}`);
    const strat = (k, t) => `<button data-s="${k}" class="${S.strategy === k ? 'primary' : ''}">${t}</button>`;
    setHTML('tab-captain', `
      <div class="row wrap">${strat('balanced', 'متوازن')}${strat('protect', 'حماية الرتبة (High EO)')}${strat('chase', 'مطاردة (Differential)')}
        <label>GW <input id="gwIn" type="number" min="${S.meta.next_gw}" max="38" value="${S.gw}" style="width:70px"></label></div>
      <div class="grid two"><div class="card hero"><span class="tag">Captain</span><div class="big">${esc(r.captain?.name ?? '-')}</div>
        <small class="muted">${esc(r.captain?.team ?? '')} · ${esc((r.captain?.opponents || []).join(', '))} · EO≈${r.captain?.eo ?? '-'}%</small></div>
        <div class="card"><span class="tag">Vice</span><div class="big">${esc(r.vice?.name ?? '-')}</div><small class="muted">${esc(r.vice?.team ?? '')} · ${esc((r.vice?.opponents || []).join(', '))}</small></div></div>
      <div class="card scroll" style="margin-top:16px"><table><thead><tr><th>#</th><th>اللاعب</th><th>الخصم</th><th>Score</th><th>xPts</th><th>EO%</th>${Object.values(COMP_LABEL).map(l => `<th>${l}</th>`).join('')}</tr></thead><tbody>
      ${r.ranking.map((p, i) => `<tr><td>${i + 1}</td><td>${posB(p.pos)}<b>${esc(p.name)}</b> <small class="muted">${esc(p.team)}</small> ${p.flags.map(f => `<span class="badge b-blue">${esc(f)}</span>`).join(' ')}</td>
        <td>${esc(p.opponents.join(' + '))}</td><td><b>${p.score_norm}</b></td><td>${p.xpts}</td><td>${p.eo}</td>
        ${Object.keys(COMP_LABEL).map(k => `<td>${meter(p.components[k])}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`);
    $$('[data-s]', $('#tab-captain')).forEach(b => b.onclick = () => { S.strategy = b.dataset.s; loadCaptain(); });
    $('#gwIn').onchange = e => { S.gw = Math.min(38, Math.max(S.meta.next_gw, +e.target.value || S.meta.next_gw)); loadCaptain(); };
  } catch (e) { fail('tab-captain', e); }
}

/* ------------------------------------------------------------ traps/gems */
const dFilter = { pos: '', own: 10 };
async function loadTraps() {
  loading('tab-traps');
  try {
    const [t, d] = await Promise.all([api('/api/traps?top=8'),
      api(`/api/differentials?top=12&max_ownership=${dFilter.own}${dFilter.pos ? '&pos=' + dFilter.pos : ''}`)]);
    const item = x => `<div style="border-bottom:1px solid #1a2745;padding:8px 0"><b>${esc(x.name)}</b> ${posB(x.pos)} ${badge(x.verdict)}
      <small class="muted"> ${esc(x.team)} · ${x.ownership}% · £${x.price} · Score ${x.score}</small><ul class="reasons">${x.reasons.map(r => `<li>${esc(r)}</li>`).join('')}</ul></div>`;
    setHTML('tab-traps', `<div class="grid two">
      <div class="card"><h2>⚠️ Hype Traps</h2>${t.traps.map(item).join('') || '<p class="muted">لا شيء.</p>'}</div>
      <div class="card"><h2>💎 Buy Low (Underperformers)</h2>${t.buy_low.map(item).join('') || '<p class="muted">لا لاعبين بإشارة قوية حالياً.</p>'}</div></div>
      <div class="card" style="margin-top:16px"><h2>🔮 Differentials</h2>
      <div class="row wrap"><select id="dPos"><option value="">كل المراكز</option>${['GK', 'DEF', 'MID', 'FWD'].map((n, i) => `<option value="${i + 1}" ${dFilter.pos == i + 1 ? 'selected' : ''}>${n}</option>`).join('')}</select>
      <select id="dOwn"><option value="10" ${dFilter.own == 10 ? 'selected' : ''}>&lt; 10%</option><option value="5" ${dFilter.own == 5 ? 'selected' : ''}>&lt; 5%</option></select></div>
      <div class="scroll"><table><thead><tr><th>اللاعب</th><th>ملكية</th><th>سعر</th><th>xPts 4GW</th><th>Score</th><th>الفكسشر</th><th>Set-pieces</th></tr></thead><tbody>
      ${d.map(x => `<tr><td>${posB(x.pos)}<b>${esc(x.name)}</b> <small class="muted">${esc(x.team)}</small></td><td>${x.ownership}%</td><td>£${x.price}</td><td>${x['xpts_next4']}</td><td><b>${x.score}</b></td><td>${runBars(x.run)}</td>
        <td><small class="muted">${x.set_pieces.pen ? 'P' + x.set_pieces.pen + ' ' : ''}${x.set_pieces.corner ? 'C' + x.set_pieces.corner + ' ' : ''}${x.set_pieces.dfk ? 'FK' : ''}</small></td></tr>`).join('')}</tbody></table></div></div>`);
    $('#dPos').onchange = e => { dFilter.pos = e.target.value; loadTraps(); };
    $('#dOwn').onchange = e => { dFilter.own = +e.target.value; loadTraps(); };
  } catch (e) { fail('tab-traps', e); }
}

/* ----------------------------------------------------------------- chips */
async function loadChips() {
  if (S.squad.length !== 15) return need15('tab-chips');
  loading('tab-chips');
  try {
    const r = S.analysis?.chips ?? await post('/api/chips', { squad_ids: S.squad, available_chips: chipsAvail(), horizon: 8 });
    const NAME = { WC: 'Wildcard', FH: 'Free Hit', BB: 'Bench Boost', TC: 'Triple Captain' };
    const ACT = { PLAY_NOW: ['b-green', 'العب الآن'], PLAN: ['b-blue', 'خطّط'], WAIT: ['b-gray', 'انتظر'] };
    setHTML('tab-chips', `<div class="grid two">${Object.entries(r.recommendations).map(([k, v]) => `
      <div class="card chipcard"><h3>${NAME[k]} <span class="badge ${ACT[v.action][0]}">${ACT[v.action][1]}</span></h3>
      <div class="big">GW${v.best_gw} <small class="muted">${k === 'WC' ? v.value + ' لاعبين مشكلة' : '+' + v.value + ' xPts'}</small></div><p class="muted">${esc(v.reason)}</p></div>`).join('')}</div>
      <div class="card" style="margin-top:16px"><h2>قيمة الشيبس لكل جولة</h2>${timeline(r.timeline)}
      ${r.squad_health.length ? `<h3>لاعبون يحتاجون انتباه</h3><p>${r.squad_health.map(h => `<span class="badge b-amber">${esc(h.name)}: ${esc(h.issues.join('، '))}</span>`).join(' ')}</p>` : ''}
      <p class="muted">${r.notes.map(esc).join(' ')}</p></div>`);
  } catch (e) { fail('tab-chips', e); }
}
function timeline(tl) {
  const keys = [['bb_value', 'BB', '#35e07a'], ['tc_value', 'TC', '#ffb020'], ['fh_value', 'FH', '#5aa9ff']];
  const mx = Math.max(10, ...tl.flatMap(r => keys.map(k => r[k[0]]))), W = 720, H = 190, bw = Math.min(14, W / tl.length / 4);
  const gx = i => 40 + (i + .5) * ((W - 50) / tl.length);
  return `<svg viewBox="0 0 ${W} ${H + 52}" width="100%" role="img" aria-label="قيمة الشيبس لكل جولة">
    ${[0, .5, 1].map(f => `<line x1="40" x2="${W}" y1="${H - f * H + 6}" y2="${H - f * H + 6}" stroke="#243253"/><text x="34" y="${H - f * H + 10}" text-anchor="end">${Math.round(mx * f)}</text>`).join('')}
    ${tl.map((r, i) => keys.map((k, j) => { const h = r[k[0]] / mx * H;
      return `<rect x="${gx(i) + (j - 1) * (bw + 2) - bw / 2}" y="${H - h + 6}" width="${bw}" height="${Math.max(1, h)}" rx="2" fill="${k[2]}"><title>GW${r.gw} ${k[1]}: ${r[k[0]]}</title></rect>`; }).join('')
      + `<text x="${gx(i)}" y="${H + 24}" text-anchor="middle">${r.gw}${r.league_double_teams ? ' D' : ''}${r.league_blank_teams ? ' B' : ''}</text>`).join('')}
    ${keys.map((k, j) => `<rect x="${60 + j * 70}" y="${H + 38}" width="9" height="9" fill="${k[2]}"/><text x="${74 + j * 70}" y="${H + 47}">${k[1]}</text>`).join('')}</svg>
    <p class="muted">D = جولة مزدوجة لبعض الأندية · B = جولة بلا مباريات لبعض الأندية</p>`;
}

/* --------------------------------------------------------------- matches */
async function loadMatches() {
  loading('tab-matches');
  try {
    const ms = await api(`/api/matches?gw=${S.gw}`);
    setHTML('tab-matches', `<div class="row"><label>GW <input id="mGw" type="number" min="${S.meta.next_gw}" max="38" value="${S.gw}" style="width:70px"></label></div>
      <div class="grid two">${ms.map(m => `<div class="card"><div class="match"><div class="t">${esc(m.home)}<div class="xg">${m.xg_home}</div><small class="muted">CS ${Math.round(m.cs_home * 100)}%</small></div>
        <span class="muted">xG<br>vs</span><div class="t">${esc(m.away)}<div class="xg">${m.xg_away}</div><small class="muted">CS ${Math.round(m.cs_away * 100)}%</small></div></div>
        <div class="prob" title="فوز المضيف / تعادل / فوز الضيف"><i class="h" style="width:${m.p_home * 100}%"></i><i class="d" style="width:${m.p_draw * 100}%"></i><i class="a" style="width:${m.p_away * 100}%"></i></div>
        <small class="muted">${Math.round(m.p_home * 100)}% · ${Math.round(m.p_draw * 100)}% · ${Math.round(m.p_away * 100)}% — إجمالي xG ${m.total_xg}</small>
        <div style="margin-top:6px">${m.tags.map(t => `<span class="badge b-blue">${esc(t)}</span>`).join(' ')}</div></div>`).join('') || '<div class="card empty">لا مباريات في هذه الجولة (BGW)</div>'}</div>`);
    $('#mGw').onchange = e => { S.gw = Math.min(38, Math.max(S.meta.next_gw, +e.target.value || S.meta.next_gw)); loadMatches(); };
  } catch (e) { fail('tab-matches', e); }
}


/* ------------------------------------------------------------ AI expert */
/* The model never sees the open web: the browser sends ONLY the engine's real numbers as context. */
const slim = {
  cap: x => ({ name: x.name, team: x.team, pos: x.pos, price: x.price, own: x.ownership, eo: x.eo, opp: x.opponents, score: x.score, xpts: x.xpts, p_play: x.p_play, flags: x.flags }),
  trap: x => ({ name: x.name, team: x.team, pos: x.pos, price: x.price, own: x.ownership, verdict: x.verdict, score: x.score, z: x.gap_z, reasons: x.reasons?.slice(0, 2) }),
  diff: x => ({ name: x.name, team: x.team, pos: x.pos, price: x.price, own: x.ownership, xpts4: x.xpts_next4, score: x.score }),
};
async function expertContext() {
  const key = JSON.stringify([S.squad, S.gw, S.strategy, $('#bank')?.value, $('#ft')?.value, chipsAvail()]);
  if (S.ctxCache && S.ctxCache.key === key && Date.now() - S.ctxCache.t < 120000) return S.ctxCache.text;
  const haveSquad = S.squad.length === 15;
  const [cap, tr, df, out, an] = await Promise.all([
    api(`/api/captain?top=6&strategy=balanced&gw=${S.gw}`), api('/api/traps?top=5'),
    api('/api/differentials?top=6&max_ownership=10'),
    api(`/api/outlook?gw=${S.gw}${haveSquad ? '&squad=' + S.squad.join(',') : ''}`),
    haveSquad ? post('/api/squad', { squad_ids: S.squad, bank: +$('#bank')?.value || 0, free_transfers: +$('#ft')?.value || 1,
      available_chips: chipsAvail(), horizon: 5 }).catch(() => null) : Promise.resolve(null),
  ]);
  const parts = [`الجولة القادمة: GW${S.gw} | مصدر البيانات: ${S.meta.source} (FPL الرسمي)`];
  if (S.entry) parts.push(`المستخدم: ترتيب عام ${S.entry.overall_rank ?? 'غير معروف'} من حوالي 11 مليون لاعب (تقدير)، نقاط ${S.entry.overall_points ?? '-'}`);
  else parts.push('ترتيب المستخدم: غير معروف (لم يستورد فريقه).');
  parts.push('## ترشيحات الكابتن (متوازن)\n' + JSON.stringify({ captain: slim.cap(cap.captain || {}), vice: cap.vice?.name, ranking: cap.ranking.map(slim.cap) }));
  parts.push('## Traps و Buy Low\n' + JSON.stringify({ traps: tr.traps.map(slim.trap), buy_low: tr.buy_low.map(slim.trap) }));
  parts.push('## Differentials (ملكية <10%)\n' + JSON.stringify(df.map(slim.diff)));
  parts.push('## نظرة مستقبلية (تغير سهولة الفكسشر: الأرقام أعلى = أسهل)\n' + JSON.stringify(out.swings));
  parts.push('## خريطة DGW/BGW المعلنة حتى الآن\n' + JSON.stringify(out.gw_map));
  parts.push('## حركة التحويلات هذه الجولة (مؤشر ضغط الأسعار فقط)\n' + JSON.stringify(out.market));
  parts.push(`## أخبار الإصابات/الشك الرسمية من FPL ${haveSquad ? '(للاعبي فريقه)' : '(للأكثر ملكية)'}\n` + JSON.stringify(out.news));
  if (an && an.valid) {
    parts.push('## فريق المستخدم\n' + JSON.stringify({
      formation: an.formation, xi_xpts: an.xi_xpts, bank: an.bank, free_transfers_estimate: +$('#ft')?.value || 1, total_value: an.total_value,
      xi: an.xi.map(p => `${p.name}(${p.team},${p.pos},xP${p.xpts},play${p.p_play})`), bench: an.bench.map(p => `${p.name}(${p.team},xP${p.xpts})`),
      captain: an.captain?.name, vice: an.vice?.name, traps_in_squad: an.traps_in_squad.map(slim.trap),
      transfer_options: an.transfer_options.slice(0, 4).map(o => ({ moves: o.moves.map(m => `${m.out.name}->${m.in.name}`), expected_gain: o.expected_gain, per_gw_gain: o.per_gw_gain, hit_cost: o.hit_cost, net_after_hit: o.net_after_hit,
        net_vs_rolling_ft: o.net_vs_rolling_ft, prob_positive: o.prob_positive, breakeven_gws: o.breakeven_gws, verdict: o.verdict })),
      chips: an.chips }));
  } else if (haveSquad) parts.push('## فريق المستخدم\nالفريق غير صالح أو لم يُحلَّل بعد (اطلب منه الضغط على «حلّل» في «فريقي»).');
  else parts.push('## فريق المستخدم\nلم يضف فريقه بعد. اطلب منه استيراده من «نظرة عامة» لتحليل شخصي.');
  const text = parts.join('\n\n').slice(0, 17000);
  S.ctxCache = { key, t: Date.now(), text };
  return text;
}
const mdLite = t => esc(t).replace(/\*\*(.+?)\*\*/g, '<b>$1</b>').replace(/^#{1,3}\s*(.+)$/gm, '<b>$1</b>').replace(/\n/g, '<br>');
function chatRender() {
  $('#chatLog').innerHTML = S.chat.map(m => `<div class="msg ${m.role === 'user' ? 'user' : m.err ? 'err' : 'bot'}">${mdLite(m.content)}</div>`).join('')
    || '<div class="muted">اسألني عن الكابتن، الـ Hit، الشيبس، أو اطلب «قيّم فريقي». كل إجاباتي من أرقام المحرك الحقيقية.</div>';
  const log = $('#chatLog'); log.lastElementChild?.scrollIntoView({ block: 'end' });
}
async function sendAsk(text) {
  text = (text || '').trim().slice(0, 1500);
  if (!text || S.asking) return;
  const proxy = (window.FEAI_PROXY || '').replace(/\/+$/, '');
  S.chat.push({ role: 'user', content: text }); $('#askIn').value = ''; chatRender();
  if (!proxy) { S.chat.push({ role: 'assistant', err: 1, content: 'الخبير يحتاج الـ Worker على Cloudflare (FEAI_PROXY غير مضبوط).' }); chatRender(); return; }
  S.asking = true; $('#askBtn').disabled = true;
  S.chat.push({ role: 'assistant', content: '…جارٍ التحليل', tmp: 1 }); chatRender();
  try {
    const context = await expertContext();
    const hist = S.chat.filter(m => !m.err && !m.tmp).slice(-7).map(m => ({ role: m.role, content: m.content }));
    const r = await fetch(proxy + '/ask', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ messages: hist, context }) });
    let j = {}; try { j = await r.json(); } catch { /* non-JSON */ }
    S.chat = S.chat.filter(m => !m.tmp);
    if (!r.ok) throw new Error(j.detail || 'HTTP ' + r.status);
    S.chat.push({ role: 'assistant', content: j.answer });
  } catch (e) {
    S.chat = S.chat.filter(m => !m.tmp);
    S.chat.push({ role: 'assistant', err: 1, content: 'تعذّر الرد: ' + e.message });
  }
  S.asking = false; $('#askBtn').disabled = false; chatRender();
}
function loadExpert() {
  const quick = ['مين الكابتن الأفضل؟', 'قيّم فريقي', 'أعمل Hit ولا لأ؟', 'مين Differential يستاهل؟', 'أي فريق جدوله هيسهل؟', 'خطة الشيبس'];
  setHTML('tab-expert', `<div class="card"><h2>🤖 الخبير</h2>
    <p class="muted">بيحلل بأرقام المحرك الحقيقية فقط، وبيقولك "مش عندي" لو المعلومة مش موجودة. الأرقام تقديرات مش ضمان.</p>
    <div class="quick">${quick.map(q => `<button data-q="${esc(q)}">${esc(q)}</button>`).join('')}</div>
    <div id="chatLog" class="chat"></div>
    <div class="askrow"><textarea id="askIn" placeholder="اكتب سؤالك…" maxlength="1500"></textarea><button id="askBtn" class="primary">إرسال</button></div></div>`);
  chatRender();
  $('#askBtn').onclick = () => sendAsk($('#askIn').value);
  $('#askIn').addEventListener('keydown', e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); sendAsk($('#askIn').value); } });
  $$('[data-q]', $('#tab-expert')).forEach(b => b.onclick = () => sendAsk(b.dataset.q));
}

if ('serviceWorker' in navigator && /^https?:$/.test(location.protocol)) {
  window.addEventListener('load', () => navigator.serviceWorker.register('sw.js').catch(() => {}));
}
boot();
