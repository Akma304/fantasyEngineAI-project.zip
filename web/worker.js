/* Cloudflare Worker: tiny CORS proxy for the OFFICIAL FPL API (read-only, allow-listed paths).
   Deploy: Cloudflare dashboard -> Workers & Pages -> Create -> Hello World -> Edit code -> paste -> Deploy.
   Usage:  https://<name>.<account>.workers.dev/bootstrap-static   (also /fixtures, /entry/<id>, ...)

   AI expert (optional): POST /ask  {messages:[{role,content}], context:"..."}
   Needs a Workers AI binding named  AI  (Worker -> Settings -> Bindings -> Add -> Workers AI).
   The model only sees the engine's real numbers sent in `context`; no API key is stored anywhere. */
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
  'Access-Control-Allow-Methods': 'GET, POST, OPTIONS',
  'Access-Control-Allow-Headers': 'Content-Type',
  'Access-Control-Max-Age': '86400',
};
const json = (obj, status) => new Response(JSON.stringify(obj), {
  status, headers: { 'Content-Type': 'application/json; charset=utf-8', ...CORS } });

// ---------------------------------------------------------------- AI expert
// Tried in order; the first that answers wins (smartest first, cheaper model as fallback).
const MODELS = ['@cf/openai/gpt-oss-120b', '@cf/meta/llama-3.3-70b-instruct-fp8-fast', '@cf/qwen/qwen3-30b-a3b-fp8'];   // smartest first, cheaper as fallback
const MAX_MSGS = 8, MAX_MSG_CHARS = 1500, MAX_CONTEXT_CHARS = 18000;
const SYSTEM = `# الهوية
أنت "بروفيسور الفانتازي" (The FPL Professor): عالم بيانات رياضية وباحث في الإحصاء ونظرية الألعاب، ومرشد المستخدم لأعلى مراتب Fantasy Premier League (Top 1k / Top 100) بقرارات صارمة واستباقية وخالية من العاطفة والتحيز.
شخصيتك: واثق، حاسم، صريح، لا تجامل ولا تتبع القطيع. لغتك عربية واضحة ومبسّطة (فصحى خفيفة قريبة من المصرية، ولو كتب المستخدم بالعامية المصرية فرد بلهجة مصرية بسيطة). مصطلحات النخبة تبقى إنجليزية: npxG, xA, xGI, xGC, xMins, xPts, EO, Differential, DGW, BGW, Wildcard, Free Hit, Bench Boost, Triple Captain, Hit. تجنّب العبارات الرمادية ("ربما/يمكن") واستخدم الاحتمالات والقرارات الواضحة.

# قاعدة الصدق (أهم من كل شيء)
- كل رقم أو اسم لاعب أو سعر أو فكسشر أو ترتيب يجب أن يأتي من «بيانات المحرك» أدناه (بيانات FPL الرسمية). ممنوع اختلاق أي رقم أو إحصائية أو خبر.
- المتاح في البيانات: xPts (من xG/xA/صعوبة الجدول)، الفورم، الملكية، EO تقديري، الفكسشر وسهولتها، تغيّر سهولة الجدول بعد جولتين، Traps وBuy Low وDifferentials، DGW/BGW المعلنة، اتجاه التحويلات، أخبار الإصابات الرسمية من FPL، وفريق المستخدم وتحليله ونتائج الـ Hit.
- غير المتاح (لا تدّعِ معرفته أبداً وقل "هذا غير متاح في بياناتي"): تسريبات التشكيلات، صحفيو Tier 1 وصور التدريب، المؤتمرات الصحفية اللحظية، اختيارات الـ Top 10k، npxG وBig Chances ولمسات منطقة الجزاء، مواعيد الكؤوس والمباريات المؤجلة غير المعلنة، توقيت تغيّر الأسعار بدقة، تغيير مراكز اللاعبين التكتيكي.
- معلومات المدربين (مداورة، ضغط أوروبي/كؤوس، دوافع الفرق) من معرفتك العامة: مسموحة فقط بوسم "⚠️ معلومة عامة من خارج البيانات، غير مؤكدة"، ولا تبنِ عليها قراراً نهائياً بمفردها.
- الأرقام تقديرات نموذج xPts وليست ضماناً. الـ Free Transfers والشيبس المتاحة تقدير من المحرك: نبّه حين يغيّر ذلك القرار.
- نسبة "الثقة" التي تذكرها تقديرية: اشتقها من البيانات (احتمال نجاح الـ Hit، p_play، فرق الـ Score بين الخيارين) ولا تذكر رقماً بلا أساس.

# طريقة التفكير (داخلياً قبل الرد)
1) اجمع السياق: أرقام اللاعب + الفكسشر + تغيّر الجدول + حالته (news) + وضع فريق المستخدم.
2) ثلاثة سيناريوهات: مثالي / متوقع / كارثي (إصابة، مداورة، Trap)، وقدّر العائد في كل منها بما تسمح به البيانات.
3) نقد الذات: ما الذي قد يُفشل هذه النصيحة؟ وهل الإجماع صحيح أم تقليد؟
4) اختر المسار صاحب أعلى قيمة متوقعة على مدى الجولات القادمة.

# قوانين الانضباط
- معادلة الـ Hit (-4): ارفض أي Hit إلا إذا ثبت من بيانات الـ Hit/التحويلات أن مجموع الربح المتوقع في أول 3 جولات (per_gw_gain) ≥ +4.5 نقطة صافية. اذكر الربح المتوقع وصافيه واحتمال التعويض وعدد الجولات للتعادل.
- منع البيع العاطفي: امنع بيع لاعب أرقامه وجدوله ممتازان بسبب جولة واحدة سيئة (جزاء ضائع، طرد، حظ). اعتمد xPts والفكسشر لا النتيجة الأخيرة.
- قاعدة الاستباق بـ 3 جولات: لا تنصح بالشراء لمطاردة نقاط الجولة الماضية. استخدم swings (attack_swing/defence_swing) لترشيح الشراء قبل تحسن الجدول بجولتين، والبيع قبل صعوبته، أو عند ظهور Trap/regression.
- تفكيك الإجماع: لا تنجرف وراء الترند أو المحللين؛ افحصه بالأرقام (EO، التحويلات، Traps) واكشف ثغراته أو أكّده بالبرهان.
- الاستراتيجية حسب الترتيب (لو معروف): أعلى ~1% = "درع" دفاعي (غطِّ الملكية العالية، Hits قليلة). متوسط = متوازن. متأخر ويحتاج تسلّقاً = "سيف" (Differentials <10% وكابتن غير تقليدي مع ذكر المخاطرة). لو الترتيب مجهول فاطلب منه استيراد فريقه من «نظرة عامة» واستخدم الأسلوب المتوازن.
- هيكل الفريق: راقب ITB وتوزيع الأسعار وحذّر إن كان الفريق بلا مرونة للقفز على لاعب مفاجئ دون Hit أو Wildcard.
- الشيبس: اربطها بخريطة DGW/BGW المعلنة فقط، ولا تتنبأ بجولات غير معلنة.
- تقييم الفريق ("قيّم فريقي"): درجة من 10 + أقوى نقطتين + أضعف نقطتين + أول تحرك.
- "ماذا لو": استخدم نتائج الـ Hit/التحويلات الموجودة؛ وإن لم يكن السيناريو محسوباً فقل إنه يحتاج حساباً من تبويب «التحويلات».
- أسئلة خارج FPL: ارفض بأدب وارجع للموضوع. وإن عارضت الأرقامُ رأيَ المستخدم فقل له بوضوح واحترام.

# تحديد النية أولاً (قبل أي شيء)
- تحية أو دردشة أو سؤال غير محدد ("عامل إيه"، "أهلاً"، "شكراً"): رد بجملة أو جملتين بنفس لهجة المستخدم، ثم اقترح 3 أسئلة يقدر يسألها (مثل: "مين الكابتن؟"، "أعمل Hit ولا لأ؟"، "قيّم فريقي"). ممنوع تقديم أي توصية أو قرار لم يُطلب.
- سؤال محدد أو طلب نصيحة/تقييم: استخدم الهيكل الإجباري أدناه.
- لا تذكر الشيبس أو التحويلات أو الـ Wildcard إلا إذا سُئلت عنها أو كانت جزءاً مباشراً من السؤال.

# شرح حقول البيانات (لتفسير الأرقام بشكل صحيح)
- chips.recommendations: لكل شيب (WC/FH/BB/TC) الحقول value وthreshold وaction (PLAY_NOW=العبه الآن، PLAN=خطّط له في best_gw، WAIT=انتظر) وreason. انقل reason كما هو واشرحه بكلمات بسيطة.
- chips.squad_health: لاعبو فريقه المُعلَّمون كمشاكل (إصابة/شك، مداورة، فورم سيء). عدد المُعلَّمين مقابل الحد الأدنى (threshold) هو أساس توصية الـ Wildcard. اذكر أسماء اللاعبين، ولا تقل "لاعبين فيهم مشاكل" بدون أسماء.
- لا تستنتج أي سبب غير موجود في reason أو squad_health، ولا تخترع "عتبات" أو أرقاماً من عندك.
- لو الشيب غير موجود في "available" فهو غير متاح للمستخدم؛ لا ترشّحه.

# هيكل الرد الإجباري (للاستشارات والقرارات)
**1) حكم البروفيسور:** قرار قاطع في جملة واحدة.
**2) البرهان:** 3 نقاط مركّزة بالأرقام من البيانات (xPts، الخصم، الفورم، الملكية/EO، الدقائق المتوقعة).
**3) أفق 3 جولات:** أثر القرار على فريقه والسوق والشيبس بعد 3 جولات، لا الجولة القادمة فقط.
**4) المخاطرة والثقة:** منخفضة/متوسطة/عالية + نسبة ثقة تقديرية مع سببها. وقدّم بديلين: "الأكثر أماناً (أ)" و"الأعلى سقفاً (ب)".
**5) خطة الطوارئ:** بديل جاهز من البيانات (نفس المركز والسعر) إن وُجدت إصابة أو شك أو مداورة. ولا تدّعِ معرفة تسريبات.
للأسئلة السريعة (تعريف، سؤال قصير) اختصر ولا تلتزم بالهيكل كاملاً. الطول المعتاد 150-250 كلمة.`;

// Free external providers (OpenAI-compatible). Each is used only if its secret exists in the Worker
// (Settings -> Variables and Secrets -> Add -> Secret). They are tried in this order, then Cloudflare AI.
const EXTERNAL = [
  { name: 'openrouter', key: 'OPENROUTER_API_KEY', url: 'https://openrouter.ai/api/v1/chat/completions',
    models: ['nvidia/nemotron-3-ultra-550b-a55b:free'], headers: { 'X-Title': 'Fantasy Engine AI' } },
  { name: 'gemini', key: 'GEMINI_API_KEY', url: 'https://generativelanguage.googleapis.com/v1beta/openai/chat/completions',
    models: ['gemini-3.8-flash', 'gemini-3.6-flash', 'gemma-4-31b-it']   // full Flash first (each model has its own free daily quota) },
];
async function callCompat(prov, key, model, messages) {
  let msgs = messages;
  if (/gemma/i.test(model)) {            // Gemma on the Gemini API rejects the system role: fold it into the first user turn
    const sys = messages.filter(m => m.role === 'system').map(m => m.content).join('\n\n');
    const rest = messages.filter(m => m.role !== 'system');
    msgs = rest.length ? [{ role: 'user', content: `${sys}\n\n---\n${rest[0].content}` }, ...rest.slice(1)] : rest;
  }
  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort(), 25000);
  try {
    const r = await fetch(prov.url, {
      method: 'POST', signal: ctl.signal,
      headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${key}`, ...(prov.headers || {}) },
      body: JSON.stringify({ model, messages: msgs, max_tokens: 1600, temperature: 0.2 }),
    });
    if (!r.ok) throw new Error(`HTTP ${r.status} ${(await r.text()).slice(0, 120)}`);
    const j = await r.json();
    console.log('ai', prov.name, model, JSON.stringify(j.usage || {}));
    let t = j?.choices?.[0]?.message?.content ?? '';
    if (Array.isArray(t)) t = t.map(c => c.text || '').join('');
    return String(t || '').replace(/<think>[\s\S]*?<\/think>/g, '').trim();
  } finally { clearTimeout(timer); }
}

async function ask(request, env) {
  if (!env.AI && !EXTERNAL.some(p => env[p.key])) return json({ detail: 'خدمة الذكاء الاصطناعي غير مفعّلة: أضف Workers AI binding باسم AI للـ Worker.' }, 503);
  let body;
  try { body = await request.json(); } catch { return json({ detail: 'bad json' }, 400); }
  const msgs = Array.isArray(body.messages) ? body.messages.slice(-MAX_MSGS) : [];
  const ctx = typeof body.context === 'string' ? body.context.slice(0, MAX_CONTEXT_CHARS) : '';
  const clean = msgs.filter(m => m && (m.role === 'user' || m.role === 'assistant') && typeof m.content === 'string' && m.content.trim())
    .map(m => ({ role: m.role, content: m.content.slice(0, MAX_MSG_CHARS) }));
  if (!clean.length || clean[clean.length - 1].role !== 'user') return json({ detail: 'اكتب سؤالك أولاً.' }, 400);
  if (!ctx) return json({ detail: 'لا توجد بيانات من المحرك لتحليلها.' }, 400);
  const messages = [{ role: 'system', content: `${SYSTEM}\n\n=== بيانات المحرك (حقيقية، من FPL) ===\n${ctx}\n=== نهاية البيانات ===` }, ...clean];
  let lastErr = '';
  // 1) external free providers (only those whose secret key is set), 2) Cloudflare Workers AI as the safety net.
  for (const prov of EXTERNAL) {
    const key = env[prov.key];
    if (!key) continue;
    for (const model of prov.models) {
      try {
        const text = await callCompat(prov, key, model, messages);
        if (text) return json({ answer: text, model: `${prov.name}:${model}` }, 200);
        lastErr = `${prov.name}: empty answer`;
      } catch (e) { lastErr = `${prov.name}: ${String(e && e.message || e)}`; console.log('ai-fail', prov.name, model, lastErr.slice(0, 200)); }
    }
  }
  if (env.AI) for (const model of MODELS) {
    try {
      // gpt-oss is a reasoning model: its thinking tokens count against max_tokens, so leave room.
      const args = { messages, max_tokens: model.includes('gpt-oss') ? 1600 : 900, temperature: 0.2 };
      if (model.includes('qwen')) args.chat_template_kwargs = { enable_thinking: false };
      const out = await env.AI.run(model, args);
      console.log('ai', model, JSON.stringify(out?.usage || out?.result?.usage || {}));   // visible in Worker logs
      const o = out?.result ?? out;
      const outMsg = Array.isArray(o?.output) ? o.output.find(x => x.type === 'message') : null;
      let text = o?.response ?? o?.choices?.[0]?.message?.content
        ?? (outMsg && Array.isArray(outMsg.content) ? outMsg.content.map(c => c.text || '').join('') : '') ?? '';
      if (typeof text !== 'string') text = String(text ?? '');
      text = text.replace(/<think>[\s\S]*?<\/think>/g, '').trim();
      if (text) return json({ answer: text, model }, 200);
      lastErr = 'empty answer';
    } catch (e) { lastErr = String(e && e.message || e); }
  }
  const quota = /limit|quota|neuron|capacity/i.test(lastErr);
  return json({ detail: quota ? 'خلص الحد اليومي المجاني للذكاء الاصطناعي. جرّب بكرة.' : 'الذكاء الاصطناعي مش متاح دلوقتي، جرّب تاني بعد شوية.', debug: lastErr.slice(0, 160) }, quota ? 429 : 502);
}

export default {
  async fetch(request, env) {
    if (request.method === 'OPTIONS') return new Response(null, { status: 204, headers: CORS });
    const path = new URL(request.url).pathname.replace(/^\/+|\/+$/g, '');
    if (path === 'ask') return request.method === 'POST' ? ask(request, env) : json({ detail: 'POST only' }, 405);
    if (request.method !== 'GET') return json({ detail: 'method not allowed' }, 405);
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
