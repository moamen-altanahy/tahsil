"""The app the rep holds: one HTML file, a manifest and a service worker.

It is a single page because a phone on a bad connection should download one document, and it keeps
working with the network off: the last route it fetched is cached, and every payment or visit it
records goes into a queue on the device until the server confirms it.
"""
from __future__ import annotations

from pathlib import Path

PAGE = r"""<!doctype html>
<html lang="en" dir="ltr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="theme-color" content="#0d6b4f">
<title>Tahsil</title>
<link rel="manifest" href="/manifest.webmanifest">
<link rel="icon" href="/icon.svg" type="image/svg+xml">
<link rel="apple-touch-icon" href="/icon-192.png">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
<style>
  :root{
    --ink:#10231c; --muted:#5d6f68; --line:#dbe5e0; --bg:#f6f8f7; --card:#fff;
    --brand:#0d6b4f; --brand-soft:#e6f2ed; --warn:#a8641a; --bad:#a32626; --good:#1c7a4d;
    --radius:14px;
  }
  *{box-sizing:border-box; -webkit-tap-highlight-color:transparent}
  html,body{margin:0; padding:0; background:var(--bg); color:var(--ink);
    font-family:"Segoe UI",Tahoma,"Noto Naskh Arabic",system-ui,sans-serif; font-size:16px}
  body{padding-bottom:84px}
  header{position:sticky; top:0; z-index:20; background:var(--brand); color:#fff;
    padding:14px 16px; display:flex; align-items:center; justify-content:space-between; gap:8px}
  header h1{font-size:18px; margin:0; font-weight:700; letter-spacing:.2px}
  header .sub{font-size:12px; opacity:.85}
  header button{background:rgba(255,255,255,.16); color:#fff; border:0; border-radius:10px;
    padding:8px 10px; font-size:13px; font-family:inherit}
  main{padding:14px; max-width:640px; margin:0 auto}
  .card{background:var(--card); border:1px solid var(--line); border-radius:var(--radius); padding:14px; margin-bottom:12px}
  .card h2{font-size:15px; margin:0 0 10px}
  .muted{color:var(--muted); font-size:13px}
  .row{display:flex; align-items:center; justify-content:space-between; gap:10px}
  .btn{display:inline-flex; align-items:center; justify-content:center; gap:6px; border:0;
    background:var(--brand); color:#fff; padding:12px 16px; border-radius:12px; font-size:15px;
    font-family:inherit; font-weight:600; min-height:46px; width:100%}
  .btn.secondary{background:var(--brand-soft); color:var(--brand)}
  .btn.ghost{background:transparent; color:var(--muted); border:1px solid var(--line)}
  .btn:disabled{opacity:.5}
  .customer{background:var(--card); border:1px solid var(--line); border-radius:var(--radius);
    padding:12px 14px; margin-bottom:10px; display:flex; flex-direction:column; gap:6px}
  .customer .top{display:flex; justify-content:space-between; align-items:baseline; gap:8px}
  html[dir="ltr"] th, html[dir="ltr"] td{text-align:left}
  .langswitch{position:fixed; inset-inline-end:12px; top:12px; z-index:999; background:rgba(13,107,79,.92); color:#fff;
    border:1px solid rgba(255,255,255,.5); border-radius:999px; padding:7px 13px; font:600 12.5px/1 "Segoe UI",Tahoma,sans-serif; cursor:pointer}
  .langswitch:hover{background:#0d6b4f}
  .customer .name{font-weight:700; font-size:16px}
  .customer .amount{font-weight:700; color:var(--bad); white-space:nowrap}
  .chip{font-size:12px; padding:3px 8px; border-radius:999px; background:var(--brand-soft); color:var(--brand)}
  .chip.late{background:#fdecec; color:var(--bad)}
  .chip.warn{background:#fdf3e5; color:var(--warn)}
  .stat{display:grid; grid-template-columns:1fr 1fr; gap:10px}
  .stat div{background:var(--bg); border-radius:12px; padding:10px}
  .stat b{display:block; font-size:18px; margin-top:2px}
  label{display:block; font-size:13px; color:var(--muted); margin:10px 0 4px}
  input,select,textarea{width:100%; padding:12px; border:1px solid var(--line); border-radius:12px;
    font-size:16px; font-family:inherit; background:#fff; color:var(--ink)}
  textarea{min-height:64px}
  nav{position:fixed; inset-inline:0; bottom:0; background:#fff; border-top:1px solid var(--line);
    display:flex; padding:6px 4px calc(6px + env(safe-area-inset-bottom)); z-index:30}
  nav button{flex:1; background:none; border:0; font-family:inherit; font-size:12px; color:var(--muted);
    display:flex; flex-direction:column; align-items:center; gap:3px; padding:8px 2px; min-height:52px}
  nav button[aria-current="true"]{color:var(--brand); font-weight:700}
  nav .ico{font-size:18px; line-height:1}
  .banner{border-radius:12px; padding:10px 12px; font-size:13px; margin-bottom:10px}
  .banner.offline{background:#fdf3e5; color:var(--warn)}
  .banner.ok{background:var(--brand-soft); color:var(--brand)}
  .banner.bad{background:#fdecec; color:var(--bad)}
  .hidden{display:none !important}
  .invoice{border:1px solid var(--line); border-radius:12px; padding:10px; margin-bottom:8px}
  .invoice .meta{font-size:12px; color:var(--muted)}
  .photo{max-width:100%; border-radius:10px; margin-top:8px}
  .queue-item{font-size:13px; padding:8px 0; border-bottom:1px dashed var(--line)}
  .queue-item:last-child{border-bottom:0}
  footer{text-align:center; color:var(--muted); font-size:12px; padding:8px 0 4px}
  a{color:var(--brand)}
  .trialbar{display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;
    background:#0f2a33;color:#d8ecef;border-radius:10px;padding:9px 12px;margin:0 0 12px;font-size:13.5px}
  .trialbar b{font-weight:600}
  .trialbar button{background:#1d4753;color:#eaf6f8;border:0;border-radius:8px;padding:7px 11px;
    font:inherit;font-size:13px;cursor:pointer}
  .trialbar button:hover{background:#276070}
</style>
</head>
<body data-trial="0">
<header>
  <div>
    <h1>Tahsil · تحصيل</h1>
    <div class="sub" id="whoami">تطبيق التحصيل الميداني</div>
  </div>
  <button id="syncBtn" onclick="syncNow()" title="مزامنة">مزامنة <span id="queueBadge">0</span></button>
</header>

<main>
  <div id="trialbar" class="trialbar hidden">
    <span><b>جلسة تجريبية</b> · كتابك الخاص، لا يمسّ كتاب أحد</span>
    <button type="button" onclick="startOver()">ابدأ من جديد</button>
  </div>
  <div id="banner" class="banner hidden"></div>

  <!-- sign in -->
  <section id="view-login" class="hidden">
    <div class="card">
      <h2>تسجيل الدخول</h2>
      <p class="muted">أدخل كود المندوب الذي أعطاه لك المدير. يعمل التطبيق بعدها بدون إنترنت.</p>
      <label for="code">كود المندوب</label>
      <input id="code" inputmode="text" autocomplete="username" placeholder="R-1042">
      <div style="height:12px"></div>
      <button class="btn" onclick="signIn()">دخول</button>
      <p class="muted" style="margin-top:10px">للتجربة: <b data-raw>R-1042</b> مندوب، و<b data-raw>M-1000</b> مدير.</p>
    </div>
  </section>

  <!-- route -->
  <section id="view-route" class="hidden">
    <div class="card">
      <div class="row">
        <h2 style="margin:0">خط سير اليوم</h2>
        <span class="muted" id="routeStamp"></span>
      </div>
      <div class="stat" style="margin-top:10px">
        <div><span class="muted">عملاء مستحقون</span><b id="statCount">-</b></div>
        <div><span class="muted">إجمالي المستحق</span><b id="statTotal">-</b></div>
      </div>
    </div>
    <div id="routeList"></div>
  </section>

  <!-- customer -->
  <section id="view-customer" class="hidden">
    <button class="btn ghost" onclick="go('route')">→ رجوع للخط</button>
    <div class="card" id="customerCard"></div>
    <div class="card">
      <h2>تسجيل تحصيل</h2>
      <label for="invoice">الفاتورة</label>
      <select id="invoice"></select>
      <label for="amount">المبلغ</label>
      <input id="amount" inputmode="decimal" placeholder="0.00">
      <label for="method">طريقة الدفع</label>
      <select id="method">
        <option value="cash">نقدي</option>
        <option value="cheque">شيك</option>
        <option value="transfer">تحويل</option>
        <option value="wallet">محفظة إلكترونية</option>
      </select>
      <label for="note">ملاحظة</label>
      <textarea id="note" placeholder="اختياري"></textarea>
      <label for="photo">صورة الإيصال (اختياري)</label>
      <input id="photo" type="file" accept="image/*" capture="environment" onchange="attachPhoto(this)">
      <div id="photoWrap"></div>
      <p class="muted" id="geoNote" style="margin-top:8px"></p>
      <div style="height:10px"></div>
      <button class="btn" onclick="recordPayment()">تسجيل الدفعة</button>
    </div>
    <div class="card">
      <h2>زيارة بدون دفع</h2>
      <select id="outcome">
        <option value="promised">وعد بالدفع</option>
        <option value="refused">رفض</option>
        <option value="not_home">غير موجود</option>
        <option value="closed">مغلق</option>
      </select>
      <div style="height:8px"></div>
      <button class="btn secondary" onclick="recordVisit()">تسجيل الزيارة</button>
    </div>
    <div class="card" id="historyCard"></div>
  </section>

  <!-- queue -->
  <section id="view-queue" class="hidden">
    <div class="card">
      <h2>ما ينتظر المزامنة</h2>
      <p class="muted">كل ما سجلته على الجهاز ولم يؤكده الخادم بعد. يبقى هنا حتى يوصل الإنترنت، ولا يضيع بإغلاق التطبيق.</p>
      <div id="queueList"></div>
      <div style="height:10px"></div>
      <button class="btn" onclick="syncNow()">مزامنة الآن</button>
    </div>
  </section>

  <!-- summary -->
  <section id="view-summary" class="hidden">
    <div class="card">
      <h2>ملخص المدير</h2>
      <div class="stat">
        <div><span class="muted">محصّل اليوم</span><b id="sumToday">-</b></div>
        <div><span class="muted">عدد الدفعات</span><b id="sumCount">-</b></div>
        <div><span class="muted">إجمالي المستحق</span><b id="sumOutstanding">-</b></div>
        <div><span class="muted">فواتير مفتوحة</span><b id="sumOpen">-</b></div>
      </div>
      <p class="muted" id="sumMethods" style="margin-top:10px"></p>
    </div>
    <div class="card"><h2>أعلى المديونيات</h2><div id="sumWorst"></div></div>
    <div class="card"><h2>المحصّلون</h2><div id="sumReps"></div></div>
  </section>

  <footer>Tahsil · <span id="version">v1.0</span> · <a href="/status">صفحة الحالة</a></footer>
</main>

<nav>
  <button data-view="route" onclick="go('route')"><span class="ico">☰</span>الخط</button>
  <button data-view="queue" onclick="go('queue')"><span class="ico">⇅</span>المزامنة</button>
  <button data-view="summary" onclick="go('summary')"><span class="ico">◔</span>الملخص</button>
</nav>

<script id="app-script"></script>
<script>
/* The interface opens in English; Arabic is one click away and is the original text of every string.
   Whole phrases only, so a customer name or a note a collector typed is never rewritten. */
(function(){
  var EN = {
"Tahsil · تحصيل": "Tahsil",
"Tahsil - تحصيل": "Tahsil",
"Tahsil - جولة سريعة": "Tahsil - a quick tour",
"تطبيق التحصيل الميداني": "Field collection app",
"مزامنة": "Sync",
"تسجيل الدخول": "Sign in",
"جلسة تجريبية": "Trial session",
"· كتابك الخاص، لا يمسّ كتاب أحد": "· your own book, no one else's",
"ابدأ من جديد": "Start over",
"كتاب جديد جاهز": "A fresh book is ready",
"تعذر بدء كتاب جديد": "Could not start a fresh book",
"Trial collector · مدير": "Trial collector · manager",
"أدخل كود المندوب الذي أعطاه لك المدير. يعمل التطبيق بعدها بدون إنترنت.": "Enter the collector code your manager gave you. The app works offline from then on.",
"كود المندوب": "Collector code",
"دخول": "Sign in",
"للتجربة:": "To try it:",
"مندوب، و": "a collector, and",
"مدير.": "a manager.",
"خط سير اليوم": "Today's route",
"عملاء مستحقون": "customers with a balance",
"إجمالي المستحق": "Total due",
"→ رجوع للخط": "→ Back to the route",
"تسجيل تحصيل": "Record a collection",
"الفاتورة": "Invoice",
"المبلغ": "Amount",
"طريقة الدفع": "Payment method",
"نقدي": "Cash",
"شيك": "Cheque",
"تحويل": "Transfer",
"محفظة إلكترونية": "Mobile wallet",
"محفظة": "Wallet",
"متأخر": "Overdue",
"يوم": "days",
"غير مستحق بعد": "Not due yet",
"فاتورة مفتوحة": "open invoices",
"فاتورة": "invoice",
"إجمالي": "total",
"متبقي": "remaining",
"استحقاق": "due",
"دفعة": "payments",
"دفعات": "payments",
"آخر الحركة": "Latest activity",
"الزيارات": "Visits",
"لا دفعات مسجلة بعد.": "No payments recorded yet.",
"لا فواتير مفتوحة": "No open invoices",
"لا مديونيات.": "No debts.",
"لا توجد مديونيات اليوم.": "No debts today.",
"لا شيء ينتظر المزامنة.": "Nothing is waiting to sync.",
"لا شيء ينتظر المزامنة": "Nothing is waiting to sync",
"لم يتم السماح بالموقع: ستُسجل الدفعة بدونه.": "Location not allowed: the payment is recorded without it.",
"لم يتم السماح بالموقع: ستُسجل الدفعة بدونه": "Location not allowed: the payment is recorded without it",
"الموقع:": "Location:",
"لا توجد فاتورة مفتوحة": "No open invoice",
"الملخص يحتاج حساب مدير": "The summary needs a manager account",
"ملاحظة": "Note",
"صورة الإيصال (اختياري)": "Receipt photo (optional)",
"تسجيل الدفعة": "Record the payment",
"تم تسجيل الدفعة على الخادم": "Payment recorded on the server",
"بدون اتصال: الدفعة محفوظة على الجهاز وستُرسل تلقائياً": "Offline: the payment is saved on this device and will be sent automatically",
"تم تسجيل الزيارة": "Visit recorded",
"بدون اتصال: الزيارة محفوظة على الجهاز": "Offline: the visit is saved on this device",
"زيارة بدون دفع": "Visit without payment",
"وعد بالدفع": "Promise to pay",
"رفض": "Refused",
"غير موجود": "Not there",
"مغلق": "Closed",
"تسجيل الزيارة": "Record the visit",
"ما ينتظر المزامنة": "Waiting to sync",
"كل ما سجلته على الجهاز ولم يؤكده الخادم بعد. يبقى هنا حتى يوصل الإنترنت، ولا يضيع بإغلاق التطبيق.": "Everything you recorded on the device that the server has not confirmed yet. It stays here until the connection returns, and closing the app does not lose it.",
"مزامنة الآن": "Sync now",
"ملخص المدير": "Manager summary",
"محصّل اليوم": "Collected today",
"عدد الدفعات": "Number of payments",
"فواتير مفتوحة": "Open invoices",
"أعلى المديونيات": "Largest debts",
"المحصّلون": "Collectors",
"صفحة الحالة": "Status page",
"الخط": "Route",
"المزامنة": "Sync",
"الملخص": "Summary",
"اختياري": "optional",
"تطبيق المندوب الذي يحصّل الفواتير في الشارع، ويعمل عندما لا يوجد إنترنت.": "The collector's app for collecting invoices in the street, working when there is no internet.",
"الصباح: خط سير مرتب": "Morning: a route in order",
"يفتح المندوب التطبيق فيجد كل عميل عليه مبلغ، مرتباً بقدم الدين أولاً ثم بالمبلغ. لا يبحث في كشف، ولا يقرر من يزور أولاً من ذاكرته.": "The collector opens the app and finds every customer who owes money, oldest debt first and then by amount. No hunting through a sheet, and no deciding from memory who to visit first.",
"في المحل: دفعة في ثلاث ثوانٍ": "In the shop: a payment in three seconds",
"يفتح العميل، يختار الفاتورة، يكتب المبلغ، ويصوّر الإيصال بالكاميرا إن أراد. الإيصال النصي جاهز للمشاركة مع العميل في نفس اللحظة.": "Open the customer, pick the invoice, type the amount, and photograph the receipt with the camera if you want. A text receipt is ready to share with the customer at that moment.",
"في الشارع بدون شبكة": "In the street, with no network",
"لو النت مقطوع، الدفعة تُحفظ على الجهاز وتظهر في قائمة «ما ينتظر المزامنة». أول ما يرجع الاتصال تُرسل وحدها. كل دفعة تحمل معرّفاً واحداً، فإعادة الإرسال لا تحسب المبلغ مرتين.": "If the network drops, the payment is saved on the device and appears under \"waiting to sync\". The moment the connection returns it is sent on its own. Every payment carries one identifier, so a resend never counts the amount twice.",
"آخر النهار: شاشة المدير": "End of day: the manager's screen",
"محصّل اليوم بطريقة الدفع، إجمالي المستحق، أعلى المديونيات، أداء كل مندوب، وسجل تدقيق بكل عملية: من فعلها، من أي IP، وتحت أي رقم طلب.": "Collected today by payment method, total due, the largest debts, how each collector did, and an audit log of every action: who did it, from which IP, under which request id.",
"افتح التطبيق": "Open the app",
"للتجربة: كود المندوب": "To try it: the collector code",
"وكود المدير": "and the manager code",
". البيانات تجريبية بالكامل.   التطبيق يُثبَّت على الشاشة من المتصفح، ويعمل بدون إنترنت، ويستخدم الكاميرا والموقع. وهو تطبيق ويب قابل للتثبيت (PWA) وليس نسخة من متجر التطبيقات.": ". All data is demo data. The app installs to the home screen from the browser, works offline, and uses the camera and location. It is an installable web app (PWA), not a copy from an app store."
};
  var KEYS = Object.keys(EN).sort(function(a,b){ return b.length - a.length; });
  var AR_LETTER = /[ء-ي]/;
  function tr(s){
    var res = "", i = 0;
    while (i < s.length){
      var hit = null;
      for (var k = 0; k < KEYS.length; k++){
        var key = KEYS[k];
        if (s.startsWith(key, i)){
          var before = i > 0 ? s.charAt(i - 1) : "";
          var after = s.charAt(i + key.length);
          if (!AR_LETTER.test(before) && !AR_LETTER.test(after)){ hit = key; break; }
        }
      }
      if (hit){ res += EN[hit]; i += hit.length; } else { res += s.charAt(i); i++; }
    }
    return res;
  }
  var FLAT = {};
  Object.keys(EN).forEach(function(k){ FLAT[k.replace(/\s+/g, " ").trim()] = EN[k]; });
  function trFlat(s){
    var flat = s.replace(/\s+/g, " ").trim();
    if (FLAT[flat] !== undefined) return FLAT[flat];
    return tr(flat);
  }
  function cookie(n){ var m = document.cookie.match(new RegExp("(?:^|; )" + n + "=([^;]*)")); return m ? decodeURIComponent(m[1]) : ""; }
  var q = new URLSearchParams(location.search).get("lang");
  var LANG = (q || cookie("tahsil_lang") || "en").toLowerCase();
  if (LANG !== "ar") LANG = "en";
  if (q) document.cookie = "tahsil_lang=" + LANG + ";path=/;max-age=31536000;samesite=lax";
  window.TAHSIL_LANG = LANG;
  var AR_TITLE = document.title === "Tahsil" ? "Tahsil - تحصيل" : "Tahsil - جولة سريعة";
  var EN_TITLE = document.title === "Tahsil" ? "Tahsil" : "Tahsil - a quick tour";

  function translateDom(){
    if (LANG !== "en" || !document.body) return;
    var w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT), n;
    while ((n = w.nextNode())){
      var p = n.parentNode;
      if (!p || p.nodeName === "SCRIPT" || p.nodeName === "STYLE") continue;
      if (p.closest && p.closest("[data-raw]")) continue;
      var t = n.nodeValue;
      if (t && /[؀-ۿ]/.test(t)){
        var wide = /\s{2,}|\n/.test(t);
        var e = wide ? trFlat(t) : tr(t);
        if (e === t) e = wide ? tr(t) : trFlat(t);
        if (e !== t) n.nodeValue = e;
      }
    }
    var els = document.body.querySelectorAll("*");
    for (var i = 0; i < els.length; i++){
      if (els[i].closest && els[i].closest("[data-raw]")) continue;
      var at = els[i].attributes;
      for (var j = 0; j < at.length; j++){
        var a = at[j];
        if (/^(placeholder|title|aria-label|alt)$/.test(a.name) && /[؀-ۿ]/.test(a.value)){
          var v = tr(a.value);
          if (v !== a.value) a.value = v;
        }
      }
    }
  }
  var busy = false, timer = null;
  // Arabic counts in Arabic-Indic digits. Amounts go through the formatter with the Arabic locale,
  // but a counter like the sync badge is written straight into the page, so it stayed Western.
  // Text marked data-raw is left alone: the collector codes are typed by hand, so they stay Latin.
  var AR_DIGITS = "٠١٢٣٤٥٦٧٨٩";
  function arabicDigits(){
    if (LANG !== "ar" || !document.body) return;
    var w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT), n;
    while ((n = w.nextNode())){
      var p = n.parentNode, t = n.nodeValue;
      if (!t || !/[0-9]/.test(t) || !p) continue;
      if (p.nodeName === "SCRIPT" || p.nodeName === "STYLE" || p.nodeName === "INPUT" || p.nodeName === "TEXTAREA") continue;
      if (p.closest && p.closest("[data-raw]")) continue;
      n.nodeValue = t.replace(/[0-9]/g, function(d){ return AR_DIGITS.charAt(+d); });
    }
  }
  function run(){
    if (LANG !== "en") { arabicDigits(); return; }
    if (busy) return;
    busy = true;
    try { translateDom(); } finally { setTimeout(function(){ busy = false; }, 0); }
  }
  function later(){ if (timer) clearTimeout(timer); timer = setTimeout(run, 20); }
  function paint(){
    document.documentElement.lang = LANG;
    document.documentElement.dir = LANG === "ar" ? "rtl" : "ltr";
    document.title = LANG === "ar" ? AR_TITLE : EN_TITLE;
    var b = document.getElementById("btn-lang");
    if (b){
      b.textContent = LANG === "ar" ? "English" : "العربية";
      b.setAttribute("aria-label", LANG === "ar" ? "Switch the interface to English" : "Switch the interface to Arabic");
    }
  }
  function start(){
    if (!document.getElementById("btn-lang")){
      var b = document.createElement("button");
      b.id = "btn-lang"; b.type = "button"; b.className = "langswitch";
      b.addEventListener("click", function(){
        var next = LANG === "ar" ? "en" : "ar";
        document.cookie = "tahsil_lang=" + next + ";path=/;max-age=31536000;samesite=lax";
        location.href = location.pathname + "?lang=" + next;
      });
      document.body.appendChild(b);
    }
    paint();
    run();
    if (window.MutationObserver) new MutationObserver(later).observe(document.body, {childList:true, subtree:true, characterData:true, attributes:true, attributeFilter:["placeholder","title","aria-label"]});
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start); else start();
})();
</script>
</body>
</html>
"""

MANIFEST = r"""{
  "name": "Tahsil - تحصيل",
  "short_name": "Tahsil",
  "description": "تطبيق التحصيل الميداني: خط السير، تسجيل الدفعات بدون إنترنت، وإيصال فوري",
  "lang": "ar",
  "dir": "rtl",
  "start_url": "/",
  "scope": "/",
  "display": "standalone",
  "background_color": "#f6f8f7",
  "theme_color": "#0d6b4f",
  "icons": [
    { "src": "/icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any" },
    { "src": "/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any" },
    { "src": "/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable" },
    { "src": "/icon.svg", "sizes": "any", "type": "image/svg+xml", "purpose": "any" }
  ]
}
"""

SERVICE_WORKER = r"""// Keeps the app usable with no signal: the shell is cached, the last GET answers are cached,
// and anything the rep recorded while offline is sent as soon as the phone is back online.
const SHELL = 'tahsil-shell-v1';
const DATA = 'tahsil-data-v1';
const SHELL_FILES = ['/', '/manifest.webmanifest', '/icon.svg'];

self.addEventListener('install', event => {
  event.waitUntil(caches.open(SHELL).then(c => c.addAll(SHELL_FILES)).then(() => self.skipWaiting()));
});

self.addEventListener('activate', event => {
  event.waitUntil(caches.keys().then(keys => Promise.all(
    keys.filter(k => k !== SHELL && k !== DATA).map(k => caches.delete(k))
  )).then(() => self.clients.claim()));
});

self.addEventListener('fetch', event => {
  const url = new URL(event.request.url);
  if (event.request.method !== 'GET' || url.origin !== location.origin) return;
  if (url.pathname.startsWith('/api/')) {
    // Network first for data, the cached answer when the network is not there.
    event.respondWith(fetch(event.request).then(res => {
      const copy = res.clone();
      caches.open(DATA).then(c => c.put(event.request, copy));
      return res;
    }).catch(() => caches.match(event.request)));
    return;
  }
  event.respondWith(caches.match(event.request).then(hit => hit || fetch(event.request).then(res => {
    const copy = res.clone();
    caches.open(SHELL).then(c => c.put(event.request, copy));
    return res;
  })));
});

// Background sync where the browser supports it: the page posts to the queue, the worker wakes up
// and asks the open page to flush it. Without support the page syncs on the online event instead.
self.addEventListener('sync', event => {
  if (event.tag === 'tahsil-sync') {
    event.waitUntil(self.clients.matchAll({ includeUncontrolled: true }).then(list => {
      list.forEach(client => client.postMessage('sync'));
    }));
  }
});
"""

ICON = r"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512" role="img" aria-label="Tahsil">
  <rect width="512" height="512" rx="96" fill="#0d6b4f"/>
  <path d="M128 176h256v48H128z" fill="#ffffff" opacity="0.95"/>
  <path d="M152 248h208c22 0 40 18 40 40v96H112v-96c0-22 18-40 40-40z" fill="#ffffff" opacity="0.18"/>
  <path d="M192 296h128v24H192z" fill="#ffffff"/>
  <circle cx="352" cy="160" r="40" fill="#e6f2ed"/>
  <path d="M336 160l12 12 22-26" stroke="#0d6b4f" stroke-width="12" fill="none" stroke-linecap="round" stroke-linejoin="round"/>
</svg>
"""

DEMO = r"""<!doctype html>
<html lang="en" dir="ltr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Tahsil - a quick tour</title>
<style>
  body{margin:0;background:#f6f8f7;color:#10231c;font-family:"Segoe UI",Tahoma,system-ui,sans-serif;line-height:1.7}
  main{max-width:760px;margin:0 auto;padding:24px 18px 48px}
  h1{font-size:24px;margin:0 0 6px}
  .sub{color:#5d6f68;margin:0 0 22px}
  .step{background:#fff;border:1px solid #dbe5e0;border-radius:14px;padding:16px;margin-bottom:12px}
  .step b{display:block;color:#0d6b4f;font-size:13px;letter-spacing:.4px;margin-bottom:4px}
  .step h2{font-size:17px;margin:0 0 6px}
  .step p{margin:0;color:#31463d}
  a.btn{display:inline-block;background:#0d6b4f;color:#fff;text-decoration:none;padding:12px 18px;border-radius:12px;font-weight:600;margin-top:8px}
  .note{font-size:13px;color:#5d6f68;margin-top:18px}
  code{background:#eef3f1;padding:1px 5px;border-radius:5px}
</style>
</head>
<body>
<main>
  <h1>Tahsil · تحصيل</h1>
  <p class="sub">تطبيق المندوب الذي يحصّل الفواتير في الشارع، ويعمل عندما لا يوجد إنترنت.</p>

  <div class="step"><b>1</b><h2>الصباح: خط سير مرتب</h2>
    <p>يفتح المندوب التطبيق فيجد كل عميل عليه مبلغ، مرتباً بقدم الدين أولاً ثم بالمبلغ. لا يبحث في كشف، ولا يقرر من يزور أولاً من ذاكرته.</p></div>

  <div class="step"><b>2</b><h2>في المحل: دفعة في ثلاث ثوانٍ</h2>
    <p>يفتح العميل، يختار الفاتورة، يكتب المبلغ، ويصوّر الإيصال بالكاميرا إن أراد. الإيصال النصي جاهز للمشاركة مع العميل في نفس اللحظة.</p></div>

  <div class="step"><b>3</b><h2>في الشارع بدون شبكة</h2>
    <p>لو النت مقطوع، الدفعة تُحفظ على الجهاز وتظهر في قائمة «ما ينتظر المزامنة». أول ما يرجع الاتصال تُرسل وحدها. كل دفعة تحمل معرّفاً واحداً، فإعادة الإرسال لا تحسب المبلغ مرتين.</p></div>

  <div class="step"><b>4</b><h2>آخر النهار: شاشة المدير</h2>
    <p>محصّل اليوم بطريقة الدفع، إجمالي المستحق، أعلى المديونيات، أداء كل مندوب، وسجل تدقيق بكل عملية: من فعلها، من أي IP، وتحت أي رقم طلب.</p></div>

  <a class="btn" href="/">افتح التطبيق</a>
  <p class="note">للتجربة: كود المندوب <code>R-1042</code> وكود المدير <code>M-1000</code>. البيانات تجريبية بالكامل.
  التطبيق يُثبَّت على الشاشة من المتصفح، ويعمل بدون إنترنت، ويستخدم الكاميرا والموقع. وهو تطبيق ويب قابل للتثبيت (PWA) وليس نسخة من متجر التطبيقات.</p>
</main>
<script>
/* The interface opens in English; Arabic is one click away and is the original text of every string.
   Whole phrases only, so a customer name or a note a collector typed is never rewritten. */
(function(){
  var EN = {
"Tahsil · تحصيل": "Tahsil",
"Tahsil - تحصيل": "Tahsil",
"Tahsil - جولة سريعة": "Tahsil - a quick tour",
"تطبيق التحصيل الميداني": "Field collection app",
"مزامنة": "Sync",
"تسجيل الدخول": "Sign in",
"أدخل كود المندوب الذي أعطاه لك المدير. يعمل التطبيق بعدها بدون إنترنت.": "Enter the collector code your manager gave you. The app works offline from then on.",
"كود المندوب": "Collector code",
"دخول": "Sign in",
"للتجربة:": "To try it:",
"مندوب، و": "a collector, and",
"مدير.": "a manager.",
"خط سير اليوم": "Today's route",
"عملاء مستحقون": "customers with a balance",
"إجمالي المستحق": "Total due",
"→ رجوع للخط": "→ Back to the route",
"تسجيل تحصيل": "Record a collection",
"الفاتورة": "Invoice",
"المبلغ": "Amount",
"طريقة الدفع": "Payment method",
"نقدي": "Cash",
"شيك": "Cheque",
"تحويل": "Transfer",
"محفظة إلكترونية": "Mobile wallet",
"ملاحظة": "Note",
"صورة الإيصال (اختياري)": "Receipt photo (optional)",
"تسجيل الدفعة": "Record the payment",
"زيارة بدون دفع": "Visit without payment",
"وعد بالدفع": "Promise to pay",
"رفض": "Refused",
"غير موجود": "Not there",
"مغلق": "Closed",
"تسجيل الزيارة": "Record the visit",
"ما ينتظر المزامنة": "Waiting to sync",
"كل ما سجلته على الجهاز ولم يؤكده الخادم بعد. يبقى هنا حتى يوصل الإنترنت، ولا يضيع بإغلاق التطبيق.": "Everything you recorded on the device that the server has not confirmed yet. It stays here until the connection returns, and closing the app does not lose it.",
"مزامنة الآن": "Sync now",
"ملخص المدير": "Manager summary",
"محصّل اليوم": "Collected today",
"عدد الدفعات": "Number of payments",
"فواتير مفتوحة": "Open invoices",
"أعلى المديونيات": "Largest debts",
"المحصّلون": "Collectors",
"صفحة الحالة": "Status page",
"الخط": "Route",
"المزامنة": "Sync",
"الملخص": "Summary",
"اختياري": "optional",
"تطبيق المندوب الذي يحصّل الفواتير في الشارع، ويعمل عندما لا يوجد إنترنت.": "The collector's app for collecting invoices in the street, working when there is no internet.",
"الصباح: خط سير مرتب": "Morning: a route in order",
"يفتح المندوب التطبيق فيجد كل عميل عليه مبلغ، مرتباً بقدم الدين أولاً ثم بالمبلغ. لا يبحث في كشف، ولا يقرر من يزور أولاً من ذاكرته.": "The collector opens the app and finds every customer who owes money, oldest debt first and then by amount. No hunting through a sheet, and no deciding from memory who to visit first.",
"في المحل: دفعة في ثلاث ثوانٍ": "In the shop: a payment in three seconds",
"يفتح العميل، يختار الفاتورة، يكتب المبلغ، ويصوّر الإيصال بالكاميرا إن أراد. الإيصال النصي جاهز للمشاركة مع العميل في نفس اللحظة.": "Open the customer, pick the invoice, type the amount, and photograph the receipt with the camera if you want. A text receipt is ready to share with the customer at that moment.",
"في الشارع بدون شبكة": "In the street, with no network",
"لو النت مقطوع، الدفعة تُحفظ على الجهاز وتظهر في قائمة «ما ينتظر المزامنة». أول ما يرجع الاتصال تُرسل وحدها. كل دفعة تحمل معرّفاً واحداً، فإعادة الإرسال لا تحسب المبلغ مرتين.": "If the network drops, the payment is saved on the device and appears under \"waiting to sync\". The moment the connection returns it is sent on its own. Every payment carries one identifier, so a resend never counts the amount twice.",
"آخر النهار: شاشة المدير": "End of day: the manager's screen",
"محصّل اليوم بطريقة الدفع، إجمالي المستحق، أعلى المديونيات، أداء كل مندوب، وسجل تدقيق بكل عملية: من فعلها، من أي IP، وتحت أي رقم طلب.": "Collected today by payment method, total due, the largest debts, how each collector did, and an audit log of every action: who did it, from which IP, under which request id.",
"افتح التطبيق": "Open the app",
"للتجربة: كود المندوب": "To try it: the collector code",
"وكود المدير": "and the manager code",
". البيانات تجريبية بالكامل.   التطبيق يُثبَّت على الشاشة من المتصفح، ويعمل بدون إنترنت، ويستخدم الكاميرا والموقع. وهو تطبيق ويب قابل للتثبيت (PWA) وليس نسخة من متجر التطبيقات.": ". All data is demo data. The app installs to the home screen from the browser, works offline, and uses the camera and location. It is an installable web app (PWA), not a copy from an app store."
};
  var KEYS = Object.keys(EN).sort(function(a,b){ return b.length - a.length; });
  var AR_LETTER = /[ء-ي]/;
  function tr(s){
    var res = "", i = 0;
    while (i < s.length){
      var hit = null;
      for (var k = 0; k < KEYS.length; k++){
        var key = KEYS[k];
        if (s.startsWith(key, i)){
          var before = i > 0 ? s.charAt(i - 1) : "";
          var after = s.charAt(i + key.length);
          if (!AR_LETTER.test(before) && !AR_LETTER.test(after)){ hit = key; break; }
        }
      }
      if (hit){ res += EN[hit]; i += hit.length; } else { res += s.charAt(i); i++; }
    }
    return res;
  }
  var FLAT = {};
  Object.keys(EN).forEach(function(k){ FLAT[k.replace(/\s+/g, " ").trim()] = EN[k]; });
  function trFlat(s){
    var flat = s.replace(/\s+/g, " ").trim();
    if (FLAT[flat] !== undefined) return FLAT[flat];
    return tr(flat);
  }
  function cookie(n){ var m = document.cookie.match(new RegExp("(?:^|; )" + n + "=([^;]*)")); return m ? decodeURIComponent(m[1]) : ""; }
  var q = new URLSearchParams(location.search).get("lang");
  var LANG = (q || cookie("tahsil_lang") || "en").toLowerCase();
  if (LANG !== "ar") LANG = "en";
  if (q) document.cookie = "tahsil_lang=" + LANG + ";path=/;max-age=31536000;samesite=lax";
  window.TAHSIL_LANG = LANG;
  var AR_TITLE = document.title === "Tahsil" ? "Tahsil - تحصيل" : "Tahsil - جولة سريعة";
  var EN_TITLE = document.title === "Tahsil" ? "Tahsil" : "Tahsil - a quick tour";

  function translateDom(){
    if (LANG !== "en" || !document.body) return;
    var w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT), n;
    while ((n = w.nextNode())){
      var p = n.parentNode;
      if (!p || p.nodeName === "SCRIPT" || p.nodeName === "STYLE") continue;
      if (p.closest && p.closest("[data-raw]")) continue;
      var t = n.nodeValue;
      if (t && /[؀-ۿ]/.test(t)){
        var wide = /\s{2,}|\n/.test(t);
        var e = wide ? trFlat(t) : tr(t);
        if (e === t) e = wide ? tr(t) : trFlat(t);
        if (e !== t) n.nodeValue = e;
      }
    }
    var els = document.body.querySelectorAll("*");
    for (var i = 0; i < els.length; i++){
      if (els[i].closest && els[i].closest("[data-raw]")) continue;
      var at = els[i].attributes;
      for (var j = 0; j < at.length; j++){
        var a = at[j];
        if (/^(placeholder|title|aria-label|alt)$/.test(a.name) && /[؀-ۿ]/.test(a.value)){
          var v = tr(a.value);
          if (v !== a.value) a.value = v;
        }
      }
    }
  }
  var busy = false, timer = null;
  // Arabic counts in Arabic-Indic digits. Amounts go through the formatter with the Arabic locale,
  // but a counter like the sync badge is written straight into the page, so it stayed Western.
  // Text marked data-raw is left alone: the collector codes are typed by hand, so they stay Latin.
  var AR_DIGITS = "٠١٢٣٤٥٦٧٨٩";
  function arabicDigits(){
    if (LANG !== "ar" || !document.body) return;
    var w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT), n;
    while ((n = w.nextNode())){
      var p = n.parentNode, t = n.nodeValue;
      if (!t || !/[0-9]/.test(t) || !p) continue;
      if (p.nodeName === "SCRIPT" || p.nodeName === "STYLE" || p.nodeName === "INPUT" || p.nodeName === "TEXTAREA") continue;
      if (p.closest && p.closest("[data-raw]")) continue;
      n.nodeValue = t.replace(/[0-9]/g, function(d){ return AR_DIGITS.charAt(+d); });
    }
  }
  function run(){
    if (LANG !== "en") { arabicDigits(); return; }
    if (busy) return;
    busy = true;
    try { translateDom(); } finally { setTimeout(function(){ busy = false; }, 0); }
  }
  function later(){ if (timer) clearTimeout(timer); timer = setTimeout(run, 20); }
  function paint(){
    document.documentElement.lang = LANG;
    document.documentElement.dir = LANG === "ar" ? "rtl" : "ltr";
    document.title = LANG === "ar" ? AR_TITLE : EN_TITLE;
    var b = document.getElementById("btn-lang");
    if (b){
      b.textContent = LANG === "ar" ? "English" : "العربية";
      b.setAttribute("aria-label", LANG === "ar" ? "Switch the interface to English" : "Switch the interface to Arabic");
    }
  }
  function start(){
    if (!document.getElementById("btn-lang")){
      var b = document.createElement("button");
      b.id = "btn-lang"; b.type = "button"; b.className = "langswitch";
      b.addEventListener("click", function(){
        var next = LANG === "ar" ? "en" : "ar";
        document.cookie = "tahsil_lang=" + next + ";path=/;max-age=31536000;samesite=lax";
        location.href = location.pathname + "?lang=" + next;
      });
      document.body.appendChild(b);
    }
    paint();
    run();
    if (window.MutationObserver) new MutationObserver(later).observe(document.body, {childList:true, subtree:true, characterData:true, attributes:true, attributeFilter:["placeholder","title","aria-label"]});
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start); else start();
})();
</script>
</body>
</html>
"""


# The PNG icons live in the module: a serverless function only ships the files it imports,
# so a data file on disk would be missing at runtime while passing every local test.
ICON_192_B64 = "iVBORw0KGgoAAAANSUhEUgAAAMAAAADACAYAAABS3GwHAAAE7ElEQVR4nO3dvXEbVxiG0QXHKRU4cwWqwjVINSiVGlAFboBMXQNZg6twBc4ckAXIgQcaCgL2B7uL3e++5yQaiRKAGXzPvXcBgjp0G7r//OHblvfPPrw+Ph+2uu+b3bFhZ4pbRbHqnRh6lrBmDKvcsMFnDWuEsOgNGnxuYckQFrkhg88Wlgjhbu4NGH62ssTszQrA8LO1uTN41RZi8Nmja45Ek3cAw89eXTObkwIw/Ozd1BkdHYDhp4opszoqAMNPNWNndjAAw09VY2Z39vsAUFlvAFZ/qhua4YsBGH5a0TfLZwMw/LTm0ky7BiDaTwFY/WnVudm2AxDthwCs/rTudMbtAET7HoDVnxRvZ90OQDQBEO2u6xx/yHOceTsA0QRANAEQTQBEO7gAJpkdgGgCIJoAiCYAogmAaAIgmgCIJgCiCYBoAiCaAIgmAKIJgGgCINovWz8Atvf3H39e/Nr7r59u+Ehuz+cBQvUN/SUtxiCAMNcM/qmWQnANEGSJ4V/ydvZAACGWHtpWIhBAgLWGtYUIBNC4JYf03Nm/egQCaNgaw99aBAJg0OnQv//6qZlXggTQqLVX5dPbr7oLCIBerR15TgmAi1o55vQRQIPWfLe377Yr7gwCYLSKAz5EAIGGjjatn/vfEkCYvtfzL/15q8PfdQKIcu71/L7fJxBAkHMr+dCO0PLq33UCiNMXwZi/25ryH4h5eXh63fox7NE/r//e93196LiT8okxO0CohNV9DAEEuxRBUhwCaNRv97+OOhoeh/3016kqHn+6TgB084e/MgE0bOwuMFfV1b/rBNC8tSO4VWRrEUCAtYa0+vB3nQBiLD2sLQx/1wkgylJD28rwd50fjhvnOLxD7xT3/duWCCDU22Hui6HFoX9LADQ/5H1cAxBNAEQTANEEQDQBEK38J8JgDjsA0QRANAEQTQBEEwDRBEA0ARBNAERr4tuhXx6eft/6MSR69+XjX1s/hrlKvxNs8PehcgglAzD4+1QxhHLXAIZ/vyo+N+UCgCWVCqDiCpOm2nNUKgBYWpkAqq0sySo9V2UCgDUIgGgCIJoAiCYAogmAaAIgmgCIJgCiCYBoAiBaEx+JXFm5D3mcUeZ7c27NDkA0ARBNAEQTANEEQDQBEE0ARBMA0QRANO8ED/MuasPsAEQTANEEQDQBEE0ARBMA0QRANAEQTQBEEwDRBEA0ARBNAEQTANEEQDQBEE0ARCsTwLsvH1v4GZ0RKj1XZQKANZQKoNLKkqrac1QqAFhauQCqrTBJKj43h/vPH75t/SCu9fLw5EeW7EDFwT8qHcCRELZRefCPmggArlXuGgCWJACiCYBoAiCaAIgmAKIJgGgCIJoAiCYAogmAaAIgmgCIJgCi3b0+Ph+2fhCwhdfH54MdgGgCIJoAiCYAot113f8XA1s/ELil48zbAYgmAKJ9D8AxiBRvZ90OQLQfArAL0LrTGbcDEO2nAOwCtOrcbNsBiHY2ALsArbk00xd3ABHQir5Z7j0CiYDqhmbYNQDRBgOwC1DVmNkdtQOIgGrGzuzoI5AIqGLKrE66BhABezd1RidfBIuAvbpmNmcNs/9hkj2YsyjPehnUbsDW5s7g7PcBRMBWlpi9RYfXkYhbWHLRXWX1FgJrWOO0serxRQgsYc1j9s3O72JgiltdW256ASsKum7bF1L+A0xyaQ/UJqOBAAAAAElFTkSuQmCC"
ICON_512_B64 = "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"

# The footer badge: tests and coverage read from this app's own status file at load, hidden when
# the file is missing. No version number is printed.
FOOTER_BADGE = r"""<div id="footer-badge" hidden style="text-align:center;font-size:12px;line-height:1.5;color:#52636d;padding:16px 12px 20px;font-family:'Segoe UI',Tahoma,Arial,sans-serif"></div>
<script id="footer-badge-script">(function(){var e=document.getElementById('footer-badge');if(!e)return;
function put(s){if(!s)return false;var t=s.tests&&typeof s.tests.total==='number'?s.tests.total:null;var c=s.coverage?(s.coverage.lines!=null?s.coverage.lines:s.coverage.statements):null;if(t==null&&c==null)return false;var p=[];if(t!=null)p.push(t+' tests');if(c!=null)p.push((Math.round(c*10)/10)+'% coverage');e.textContent=p.join(' \u00b7 ');e.hidden=false;return true;}
fetch('/status.json',{cache:'no-store'}).then(function(r){if(!r.ok)throw 0;return r.json();}).then(function(s){if(put(s))return;throw 0;}).catch(function(){fetch('/api/status',{cache:'no-store'}).then(function(r){return r.ok?r.json():null;}).then(function(s){put(s);}).catch(function(){});});})();</script>"""
# The app's client script is TypeScript (ui/src/app.ts), compiled to ui/dist/app.js and inlined here,
# so the phone runs the compiled file and nothing typed by hand. CI fails when the compiled file and
# its source disagree, and this raises rather than serving an app with no script when the build
# output is missing from the deploy bundle.
APP_SCRIPT = Path(__file__).resolve().parents[1] / "ui" / "dist" / "app.js"
PAGE = PAGE.replace('<script id="app-script"></script>', "<script>\n" + APP_SCRIPT.read_text(encoding="utf-8") + "</script>")

PAGE = PAGE.replace('</body>', FOOTER_BADGE + '</body>', 1)
