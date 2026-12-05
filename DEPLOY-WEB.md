# النسخة بدون خادم ولا كارت (GitHub Pages + Cloudflare Worker)

المحرك يشتغل داخل المتصفح (Pyodide)، وبيانات FPL الحقيقية تأتي عبر وسيط صغير مجاني على Cloudflare
(لأن FPL لا تسمح للمتصفح بالاتصال بها مباشرة). **لا توجد بيانات وهمية**: لو فشل الجلب تظهر رسالة خطأ.

## 1) نشر الوسيط على Cloudflare (مجاني، بدون كارت)
1. سجّل في dash.cloudflare.com ← **Workers & Pages** ← **Create** ← **Create Worker** ← **Deploy**.
2. اضغط **Edit code**، امسح الكود، والصق محتوى الملف `web/worker.js`، ثم **Deploy**.
3. انسخ رابطه: `https://xxxx.اسمك.workers.dev`. جرّب `الرابط/bootstrap-static` في المتصفح: لو ظهر JSON كبير فهو شغال.

## 2) ربط التطبيق بالوسيط
افتح الملف `docs/config.js` على GitHub (أيقونة القلم) وغيّر السطر إلى:
`window.FEAI_PROXY = "https://xxxx.اسمك.workers.dev";` ثم **Commit changes**.

## 3) تفعيل GitHub Pages
المستودع ← **Settings** ← **Pages** ← Source: **Deploy from a branch** ← Branch: `main` والمجلد `/docs` ← **Save**.
بعد دقيقة يظهر الرابط: `https://اسمك.github.io/اسم-المستودع/`.

## 4) على التليفون
افتح الرابط في Chrome ← ⋮ ← **تثبيت التطبيق**. (أول فتح يحمّل المحرك ~14MB ثم يُحفظ.)
للـ APK: Actions ← **Build Android APK** ← الصق نفس الرابط (راجع DEPLOY.md).

## ما لم يُختبر
- جُرّب بالكامل في متصفح بخادم FPL **مقلَّد**؛ لم أستطع الوصول لـ FPL الحقيقية.
- قد تحجب FPL عناوين Cloudflare؛ ساعتها تظهر رسالة «رفض/تعذّر الاتصال».
- تحديث الملفات: `python tools/build_web.py` يعيد بناء `docs/` (ويحتفظ برابط الوسيط في config.js).
