"use strict";
/* The collector app's client script, in TypeScript.
 *
 * Compiled to ui/dist/app.js by `npm run build` and inlined into the page by app/ui.py, so the
 * browser runs this file's output and nothing else. The payload shapes below are the ones
 * /api/auth/token, /api/route, /api/customers/:id, /api/payments, /api/visits, /api/summary and
 * /api/demo/session return on this deployment, so a change on either side breaks the typecheck
 * instead of the collector's phone.
 */
const API = {
    token: "/api/auth/token",
    route: "/api/route",
    customer: (id) => "/api/customers/" + id,
    payment: "/api/payments",
    visit: "/api/visits",
    summary: "/api/summary",
    receipt: (uuid) => "/api/receipt/" + uuid,
};
const state = {
    token: localStorage.getItem("tahsil.token") || "",
    rep: JSON.parse(localStorage.getItem("tahsil.rep") || "null"),
    customer: null,
    photo: null,
    route: null,
    geo: null,
    view: "route",
};
let db = null;
/* ---------- local storage for the queue and the last data the phone saw ---------- */
function openDb() {
    return new Promise((resolve, reject) => {
        if (db)
            return resolve(db);
        const req = indexedDB.open("tahsil", 1);
        req.onupgradeneeded = () => {
            const d = req.result;
            if (!d.objectStoreNames.contains("queue"))
                d.createObjectStore("queue", { keyPath: "client_uuid" });
            if (!d.objectStoreNames.contains("cache"))
                d.createObjectStore("cache");
        };
        req.onsuccess = () => {
            db = req.result;
            resolve(db);
        };
        req.onerror = () => reject(req.error);
    });
}
async function idbPut(store, value, key) {
    const d = await openDb();
    return new Promise((res, rej) => {
        const tx = d.transaction(store, "readwrite");
        const os = tx.objectStore(store);
        // the queue store carries its key in the record (keyPath); the cache store needs it passed
        if (os.keyPath)
            os.put(value);
        else
            os.put(value, key);
        tx.oncomplete = () => res(true);
        tx.onerror = () => rej(tx.error);
    });
}
async function idbAll(store) {
    const d = await openDb();
    return new Promise((res, rej) => {
        const tx = d.transaction(store, "readonly");
        const rq = tx.objectStore(store).getAll();
        rq.onsuccess = () => res((rq.result || []));
        rq.onerror = () => rej(rq.error);
    });
}
async function idbDel(store, key) {
    const d = await openDb();
    return new Promise((res, rej) => {
        const tx = d.transaction(store, "readwrite");
        tx.objectStore(store).delete(key);
        tx.oncomplete = () => res(true);
        tx.onerror = () => rej(tx.error);
    });
}
async function idbGet(store, key) {
    const d = await openDb();
    return new Promise((res, rej) => {
        const tx = d.transaction(store, "readonly");
        const rq = tx.objectStore(store).get(key);
        rq.onsuccess = () => res((rq.result || null));
        rq.onerror = () => rej(rq.error);
    });
}
/* ---------- small helpers ---------- */
function el(id) {
    const node = document.getElementById(id);
    if (node === null)
        throw new Error("the page is missing #" + id);
    return node;
}
/* The page opens in English, so a figure on it is written in Latin digits; Arabic keeps its own.
   The language is read from the URL and the cookie the switch sets, not from a value that may not
   have run yet when the first screen renders. */
function moneyLocale() {
    const q = new URLSearchParams(location.search).get("lang");
    const c = (document.cookie.match(/(?:^|; )tahsil_lang=([^;]*)/) || [])[1];
    return (q || c || "en").toLowerCase() === "ar" ? "ar-EG" : "en-EG";
}
const money = (n) => Number(n || 0).toLocaleString(moneyLocale(), { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const isArabic = () => moneyLocale() === "ar-EG";
/* A count of invoices, in the page's own language. Written here rather than left to the dictionary:
   "2 invoice" is not English, and the order of the words around a name has to stay put. */
const invoicesLabel = (n) => (isArabic() ? n + " فاتورة" : n + (Number(n) === 1 ? " invoice" : " invoices"));
function banner(text, kind) {
    const b = el("banner");
    b.textContent = text;
    b.className = "banner " + (kind || "ok");
    if (!text)
        b.classList.add("hidden");
}
function go(view) {
    state.view = view;
    ["login", "route", "customer", "queue", "summary"].forEach((v) => {
        const node = document.getElementById("view-" + v);
        if (node)
            node.classList.toggle("hidden", v !== view);
    });
    document.querySelectorAll("nav button").forEach((b) => b.setAttribute("aria-current", String(b.dataset.view === view)));
    if (view === "route")
        void loadRoute();
    if (view === "queue")
        void renderQueue();
    if (view === "summary")
        void loadSummary();
}
/* ---------- auth ---------- */
async function signIn() {
    const code = el("code").value.trim();
    if (!code)
        return;
    try {
        const r = await fetch(API.token, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ code }) });
        if (!r.ok) {
            banner("الكود غير معروف أو موقوف", "bad");
            return;
        }
        const data = (await r.json());
        state.token = data.token;
        state.rep = data.rep;
        localStorage.setItem("tahsil.token", state.token);
        localStorage.setItem("tahsil.rep", JSON.stringify(state.rep));
        el("whoami").textContent = data.rep.name + " · " + (data.rep.role === "manager" ? "مدير" : "مندوب");
        banner("");
        go("route");
    }
    catch (e) {
        banner("لا يوجد اتصال: لا يمكن تسجيل الدخول أول مرة بدون إنترنت", "offline");
    }
}
async function api(path, options = {}) {
    const headers = Object.assign({}, options.headers || {}, { "X-Rep-Token": state.token });
    if (options.body)
        headers["Content-Type"] = "application/json";
    const r = await fetch(path, Object.assign({}, options, { headers }));
    if (r.status === 401) {
        banner("انتهت الجلسة، سجّل الدخول مرة أخرى", "bad");
        go("login");
        throw new Error("unauthorized");
    }
    return r;
}
/* ---------- the route ---------- */
async function loadRoute() {
    try {
        const r = await api(API.route);
        const data = (await r.json());
        state.route = data;
        await idbPut("cache", data, "route");
        renderRoute(data, false);
    }
    catch (e) {
        const cached = await idbGet("cache", "route");
        if (cached) {
            renderRoute(cached, true);
            banner("بدون اتصال: تعرض آخر خط تم تنزيله", "offline");
        }
        else
            banner("لا يوجد اتصال ولا نسخة محفوظة بعد", "bad");
    }
}
function renderRoute(data, fromCache) {
    el("statCount").textContent = String(data.count);
    el("statTotal").textContent = money(data.outstanding);
    el("routeStamp").textContent = (fromCache ? "محفوظ · " : "") + data.today;
    const list = el("routeList");
    if (!data.customers.length) {
        list.innerHTML = '<div class="card muted">لا توجد مديونيات اليوم.</div>';
        return;
    }
    list.innerHTML = data.customers
        .map((c) => {
        const chip = c.days_overdue > 0
            ? '<span class="chip ' + (c.days_overdue > 60 ? "late" : "warn") + '">متأخر ' + c.days_overdue + " يوم</span>"
            : '<span class="chip">غير مستحق بعد</span>';
        return ('<div class="customer" onclick="openCustomer(\'' + c.customer.id + "')\">" +
            '<div class="top"><span class="name" data-raw>' + escapeHtml(c.customer.name) + "</span>" +
            '<span class="amount">' + money(c.outstanding) + "</span></div>" +
            '<div class="row"><span class="muted" dir="' + (isArabic() ? "rtl" : "ltr") + '">' +
            /* English reads the count first ("2 invoices · El Mahalla El Kubra"); Arabic reads the place
               first. Each half is isolated, so the separator cannot swap sides on its own. */
            (isArabic()
                ? '<span data-raw dir="auto">' + escapeHtml(c.customer.area || "") + "</span> · " + '<span dir="rtl">' + escapeHtml(invoicesLabel(c.invoices)) + "</span>"
                : '<span dir="ltr">' + escapeHtml(invoicesLabel(c.invoices)) + "</span> · " + '<span data-raw dir="auto">' + escapeHtml(c.customer.area || "") + "</span>") +
            "</span>" + chip + "</div>" +
            "</div>");
    })
        .join("");
}
const HTML_ESCAPES = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
function escapeHtml(s) {
    return String(s === null || s === undefined ? "" : s).replace(/[&<>"']/g, (m) => HTML_ESCAPES[m]);
}
/* ---------- one customer ---------- */
async function openCustomer(id) {
    state.customer = id;
    state.photo = null;
    el("photoWrap").innerHTML = "";
    go("customer");
    let data = null;
    try {
        const r = await api(API.customer(id));
        data = (await r.json());
        await idbPut("cache", data, "customer:" + id);
    }
    catch (e) {
        data = await idbGet("cache", "customer:" + id);
        if (!data) {
            banner("لا يوجد اتصال ولا نسخة محفوظة لهذا العميل", "bad");
            return;
        }
        banner("بدون اتصال: تعرض آخر بيانات محفوظة", "offline");
    }
    renderCustomer(data);
    locate();
}
function renderCustomer(data) {
    const c = data.customer;
    el("customerCard").innerHTML =
        "<h2 data-raw>" + escapeHtml(c.name) + "</h2>" +
            '<p class="muted" data-raw>' + (c.area || "") + (c.phone ? " · " + escapeHtml(c.phone) : "") + "</p>" +
            '<p class="muted" dir="' + (isArabic() ? "rtl" : "ltr") + '">' +
            escapeHtml(isArabic()
                ? data.open_invoices.length + " فاتورة مفتوحة · إجمالي "
                : data.open_invoices.length + (data.open_invoices.length === 1 ? " open invoice · total " : " open invoices · total ")) +
            '<span dir="ltr">' + money(data.open_invoices.reduce((s, i) => s + i.outstanding, 0)) + "</span></p>";
    const select = el("invoice");
    select.innerHTML =
        data.open_invoices
            .map((i) => '<option value="' + i.id + '" data-left="' + i.outstanding + '">' + escapeHtml(i.number) + " · متبقي " + money(i.outstanding) + " · استحقاق " + i.due_on + "</option>")
            .join("") || '<option value="">لا فواتير مفتوحة</option>';
    const first = data.open_invoices[0];
    el("amount").value = first ? first.outstanding.toFixed(2) : "";
    el("historyCard").innerHTML =
        "<h2>آخر الحركة</h2>" +
            (data.payments.length
                ? data.payments
                    .map((p) => '<div class="invoice"><div class="row"><span>' + money(p.amount) + '</span><span class="muted">' + p.method + " · " + String(p.recorded_at).slice(0, 10) + "</span></div>" +
                    (p.note ? '<div class="meta" data-raw>' + escapeHtml(p.note) + "</div>" : "") +
                    "</div>")
                    .join("")
                : '<p class="muted">لا دفعات مسجلة بعد.</p>') +
            (data.visits.length
                ? '<h2 style="margin-top:12px">الزيارات</h2>' +
                    data.visits
                        .map((v) => '<div class="invoice"><div class="row"><span>' + v.outcome + '</span><span class="muted">' + String(v.at).slice(0, 10) + "</span></div></div>")
                        .join("")
                : "");
}
/* ---------- camera and location ---------- */
function attachPhoto(input) {
    const file = input.files && input.files[0];
    if (!file)
        return;
    const reader = new FileReader();
    reader.onload = () => {
        const img = new Image();
        img.onload = () => {
            const max = 900;
            const scale = Math.min(1, max / Math.max(img.width, img.height));
            const canvas = document.createElement("canvas");
            canvas.width = Math.round(img.width * scale);
            canvas.height = Math.round(img.height * scale);
            const ctx = canvas.getContext("2d");
            if (ctx)
                ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
            state.photo = canvas.toDataURL("image/jpeg", 0.6);
            el("photoWrap").innerHTML = '<img class="photo" src="' + state.photo + '" alt="صورة الإيصال">';
        };
        img.src = String(reader.result);
    };
    reader.readAsDataURL(file);
}
function locate() {
    if (!navigator.geolocation) {
        el("geoNote").textContent = "الجهاز لا يدعم تحديد الموقع.";
        return;
    }
    navigator.geolocation.getCurrentPosition((pos) => {
        state.geo = { lat: pos.coords.latitude, lon: pos.coords.longitude };
        el("geoNote").textContent = "الموقع: " + state.geo.lat.toFixed(5) + ", " + state.geo.lon.toFixed(5);
    }, () => {
        state.geo = null;
        el("geoNote").textContent = "لم يتم السماح بالموقع: ستُسجل الدفعة بدونه.";
    }, { timeout: 8000, maximumAge: 60000 });
}
/* ---------- recording ---------- */
async function recordPayment() {
    const invoiceId = el("invoice").value;
    if (!invoiceId) {
        banner("لا توجد فاتورة مفتوحة", "bad");
        return;
    }
    const payload = {
        client_uuid: crypto.randomUUID(),
        invoice_id: invoiceId,
        amount: Number(el("amount").value),
        method: el("method").value,
        note: el("note").value.trim() || null,
        photo: state.photo,
        lat: state.geo ? state.geo.lat : null,
        lon: state.geo ? state.geo.lon : null,
        captured_at: new Date().toISOString().slice(0, 10),
        device: navigator.userAgent.slice(0, 120),
    };
    if (!(payload.amount > 0)) {
        banner("أدخل مبلغاً أكبر من صفر", "bad");
        return;
    }
    el("amount").value = "";
    el("note").value = "";
    el("photoWrap").innerHTML = "";
    state.photo = null;
    const sent = await sendOrQueue("payment", payload);
    banner(sent === "sent" ? "تم تسجيل الدفعة على الخادم" : "بدون اتصال: الدفعة محفوظة على الجهاز وستُرسل تلقائياً", sent === "sent" ? "ok" : "offline");
    await refreshQueueBadge();
    if (sent === "sent" && state.customer)
        void openCustomer(state.customer);
}
async function recordVisit() {
    if (!state.customer)
        return;
    const payload = {
        client_uuid: crypto.randomUUID(),
        customer_id: state.customer,
        outcome: el("outcome").value,
        note: null,
        lat: state.geo ? state.geo.lat : null,
        lon: state.geo ? state.geo.lon : null,
        at: new Date().toISOString().slice(0, 10),
    };
    const sent = await sendOrQueue("visit", payload);
    banner(sent === "sent" ? "تم تسجيل الزيارة" : "بدون اتصال: الزيارة محفوظة على الجهاز", sent === "sent" ? "ok" : "offline");
    await refreshQueueBadge();
}
async function sendOrQueue(kind, payload) {
    const record = { client_uuid: String(payload.client_uuid), kind: kind, payload: payload, queued_at: new Date().toISOString(), error: null };
    try {
        const r = await api(kind === "payment" ? API.payment : API.visit, { method: "POST", body: JSON.stringify(payload) });
        if (r.ok)
            return "sent";
        const body = (await r.json().catch(() => ({})));
        const detail = body.detail ? JSON.stringify(body.detail) : "";
        record.error = detail || "HTTP " + r.status;
    }
    catch (e) {
        record.error = "network";
    }
    await idbPut("queue", record, record.client_uuid);
    if ("serviceWorker" in navigator && "SyncManager" in window && record.error === "network") {
        try {
            const reg = (await navigator.serviceWorker.ready);
            if (reg.sync)
                await reg.sync.register("tahsil-sync");
        }
        catch (e) {
            /* a browser without background sync still keeps the record; the online listener sends it */
        }
    }
    return "queued";
}
/* ---------- the queue ---------- */
async function refreshQueueBadge() {
    const rows = await idbAll("queue");
    el("queueBadge").textContent = String(rows.length);
    return rows.length;
}
async function renderQueue() {
    const rows = await idbAll("queue");
    const list = el("queueList");
    if (!rows.length) {
        list.innerHTML = '<p class="muted">لا شيء ينتظر المزامنة.</p>';
        return;
    }
    list.innerHTML = rows
        .map((r) => '<div class="queue-item">' +
        (r.kind === "payment" ? "دفعة " + money(Number(r.payload.amount)) : "زيارة " + String(r.payload.outcome)) +
        " · " + String(r.queued_at).slice(0, 16).replace("T", " ") +
        (r.error && r.error !== "network" ? '<div class="muted">رفض الخادم: ' + escapeHtml(r.error) + "</div>" : "") +
        "</div>")
        .join("");
}
async function syncNow() {
    const rows = await idbAll("queue");
    if (!rows.length) {
        banner("لا شيء ينتظر المزامنة", "ok");
        return;
    }
    let ok = 0, failed = 0;
    for (const record of rows) {
        try {
            const r = await api(record.kind === "payment" ? API.payment : API.visit, { method: "POST", body: JSON.stringify(record.payload) });
            if (r.ok) {
                await idbDel("queue", record.client_uuid || String(record.payload.client_uuid));
                ok++;
            }
            else {
                failed++;
                const body = (await r.json().catch(() => ({})));
                record.error = JSON.stringify(body.detail || body);
                await idbPut("queue", record, record.client_uuid);
            }
        }
        catch (e) {
            failed++;
            record.error = "network";
            await idbPut("queue", record, record.client_uuid);
            break;
        }
    }
    await refreshQueueBadge();
    await renderQueue();
    banner(ok + " تم إرسالها" + (failed ? " · " + failed + " ما زالت محفوظة" : ""), failed ? "offline" : "ok");
    if (state.view === "route")
        void loadRoute();
}
/* ---------- manager ---------- */
async function loadSummary() {
    try {
        const r = await api(API.summary);
        if (!r.ok) {
            banner("الملخص يحتاج حساب مدير", "bad");
            return;
        }
        const d = (await r.json());
        el("sumToday").textContent = money(d.collected_today);
        el("sumCount").textContent = String(d.payments_today);
        el("sumOutstanding").textContent = money(d.outstanding);
        el("sumOpen").textContent = String(d.open_invoices);
        el("sumMethods").textContent =
            "نقدي " + money(d.by_method.cash) + " · شيك " + money(d.by_method.cheque) + " · تحويل " + money(d.by_method.transfer) + " · محفظة " + money(d.by_method.wallet);
        el("sumWorst").innerHTML =
            d.worst_debtors
                .map((w) => '<div class="invoice"><div class="row"><span data-raw>' + escapeHtml(w.name) + '</span><span class="amount">' + money(w.outstanding) + '</span></div><div class="meta">' + w.bucket + "</div></div>")
                .join("") || '<p class="muted">لا مديونيات.</p>';
        el("sumReps").innerHTML = d.reps
            .map((r2) => '<div class="invoice"><div class="row"><span data-raw>' + escapeHtml(r2.name) + "</span><span>" + money(r2.collected) + '</span></div><div class="meta">' + r2.payments + " دفعة</div></div>")
            .join("");
    }
    catch (e) {
        banner("تعذر تحميل الملخص", "bad");
    }
}
/* ---------- the trial session ---------- */
/* A visitor arrives with a session cookie and no account: the app signs in as that session's own
   collector, so every screen works on their own seeded book. Nothing to install, nothing to type. */
function inTrial() {
    return document.body.dataset.trial === "1";
}
async function trialSignIn() {
    if (!inTrial())
        return false;
    try {
        const r = await fetch("/api/demo/session");
        if (!r.ok)
            return false;
        const data = (await r.json());
        state.token = data.token;
        state.rep = data.rep;
        localStorage.setItem("tahsil.token", state.token);
        localStorage.setItem("tahsil.rep", JSON.stringify(state.rep));
        el("trialbar").classList.remove("hidden");
        return true;
    }
    catch (e) {
        return false;
    }
}
async function startOver() {
    try {
        const r = await fetch("/api/demo/reset", { method: "POST" });
        if (!r.ok) {
            banner("تعذر بدء كتاب جديد", "bad");
            return;
        }
        await refreshQueueBadge();
        banner("كتاب جديد جاهز", "ok");
        go("route");
    }
    catch (e) {
        banner("لا يوجد اتصال", "offline");
    }
}
/* ---------- boot ---------- */
async function boot() {
    await openDb();
    await refreshQueueBadge();
    if ("serviceWorker" in navigator) {
        try {
            await navigator.serviceWorker.register("/sw.js");
        }
        catch (e) {
            /* the app works without the worker; only offline reloads need it */
        }
        navigator.serviceWorker.addEventListener("message", (ev) => {
            if (ev.data === "sync")
                void syncNow();
        });
    }
    window.addEventListener("online", () => {
        banner("عاد الاتصال: تتم المزامنة", "ok");
        void syncNow();
    });
    window.addEventListener("offline", () => banner("بدون اتصال: التطبيق يعمل والبيانات تُحفظ على الجهاز", "offline"));
    if (!navigator.onLine)
        banner("بدون اتصال: التطبيق يعمل والبيانات تُحفظ على الجهاز", "offline");
    if (!state.token)
        await trialSignIn();
    if (state.token) {
        el("whoami").textContent = (state.rep ? state.rep.name : "") + (state.rep && state.rep.role === "manager" ? " · مدير" : "");
        go("route");
    }
    else {
        go("login");
    }
    if (!window.matchMedia("(display-mode: standalone)").matches && window.deferredPrompt) {
        banner("يمكنك تثبيت التطبيق على الشاشة من قائمة المتصفح", "ok");
    }
}
void boot();
