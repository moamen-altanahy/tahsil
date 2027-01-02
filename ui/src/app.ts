/* The collector app's client script, in TypeScript.
 *
 * Compiled to ui/dist/app.js by `npm run build` and inlined into the page by app/ui.py, so the
 * browser runs this file's output and nothing else. The payload shapes below are the ones
 * /api/auth/token, /api/route, /api/customers/:id, /api/payments, /api/visits, /api/summary and
 * /api/demo/session return on this deployment, so a change on either side breaks the typecheck
 * instead of the collector's phone.
 */

interface Window {
  deferredPrompt?: unknown;
}
interface SyncRegistration extends ServiceWorkerRegistration {
  sync?: { register(tag: string): Promise<void> };
}

interface Rep { name: string; role: string }
interface Customer { id: string; name: string; area?: string | null; phone?: string | null }
interface RouteCustomer { customer: Customer; outstanding: number; invoices: number; days_overdue: number }
interface RoutePayload { count: number; outstanding: number; today: string; customers: RouteCustomer[] }
interface OpenInvoice { id: string; number: string; outstanding: number; due_on: string }
interface PaymentRow { amount: number; method: string; recorded_at: string; note?: string | null }
interface VisitRow { outcome: string; at: string }
interface CustomerPayload { customer: Customer; open_invoices: OpenInvoice[]; payments: PaymentRow[]; visits: VisitRow[] }
interface TokenPayload { token: string; rep: Rep }
interface SummaryPayload {
  collected_today: number;
  payments_today: number;
  outstanding: number;
  open_invoices: number;
  by_method: { cash: number; cheque: number; transfer: number; wallet: number };
  worst_debtors: Array<{ name: string; outstanding: number; bucket: string }>;
  reps: Array<{ name: string; collected: number; payments: number }>;
}

type View = "login" | "route" | "customer" | "queue" | "summary";
type QueueKind = "payment" | "visit";
interface QueueRecord {
  client_uuid: string;
  kind: QueueKind;
  payload: Record<string, unknown>;
  queued_at: string;
  error: string | null;
}
interface Geo { lat: number; lon: number }

const API = {
  token: "/api/auth/token",
  route: "/api/route",
  customer: (id: string) => "/api/customers/" + id,
  payment: "/api/payments",
  visit: "/api/visits",
  summary: "/api/summary",
  receipt: (uuid: string) => "/api/receipt/" + uuid,
};

const state = {
  token: localStorage.getItem("tahsil.token") || "",
  rep: JSON.parse(localStorage.getItem("tahsil.rep") || "null") as Rep | null,
  customer: null as string | null,
  photo: null as string | null,
  route: null as RoutePayload | null,
  geo: null as Geo | null,
  view: "route" as View,
};

let db: IDBDatabase | null = null;

/* ---------- local storage for the queue and the last data the phone saw ---------- */
function openDb(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    if (db) return resolve(db);
    const req = indexedDB.open("tahsil", 1);
    req.onupgradeneeded = () => {
      const d = req.result;
      if (!d.objectStoreNames.contains("queue")) d.createObjectStore("queue", { keyPath: "client_uuid" });
      if (!d.objectStoreNames.contains("cache")) d.createObjectStore("cache");
    };
    req.onsuccess = () => {
      db = req.result;
      resolve(db);
    };
    req.onerror = () => reject(req.error);
  });
}

async function idbPut(store: string, value: unknown, key?: string): Promise<boolean> {
  const d = await openDb();
  return new Promise((res, rej) => {
    const tx = d.transaction(store, "readwrite");
    const os = tx.objectStore(store);
    // the queue store carries its key in the record (keyPath); the cache store needs it passed
    if (os.keyPath) os.put(value);
    else os.put(value, key);
    tx.oncomplete = () => res(true);
    tx.onerror = () => rej(tx.error);
  });
}

async function idbAll(store: string): Promise<QueueRecord[]> {
  const d = await openDb();
  return new Promise((res, rej) => {
    const tx = d.transaction(store, "readonly");
    const rq = tx.objectStore(store).getAll();
    rq.onsuccess = () => res((rq.result || []) as QueueRecord[]);
    rq.onerror = () => rej(rq.error);
  });
}

async function idbDel(store: string, key: string): Promise<boolean> {
  const d = await openDb();
  return new Promise((res, rej) => {
    const tx = d.transaction(store, "readwrite");
    tx.objectStore(store).delete(key);
    tx.oncomplete = () => res(true);
    tx.onerror = () => rej(tx.error);
  });
}

async function idbGet<T>(store: string, key: string): Promise<T | null> {
  const d = await openDb();
  return new Promise((res, rej) => {
    const tx = d.transaction(store, "readonly");
    const rq = tx.objectStore(store).get(key);
    rq.onsuccess = () => res((rq.result || null) as T | null);
    rq.onerror = () => rej(rq.error);
  });
}

/* ---------- small helpers ---------- */
function el<T extends HTMLElement>(id: string): T {
  const node = document.getElementById(id);
  if (node === null) throw new Error("the page is missing #" + id);
  return node as unknown as T;
}

/* The page opens in English, so a figure on it is written in Latin digits; Arabic keeps its own.
   The language is read from the URL and the cookie the switch sets, not from a value that may not
   have run yet when the first screen renders. */
function moneyLocale(): string {
  const q = new URLSearchParams(location.search).get("lang");
  const c = (document.cookie.match(/(?:^|; )tahsil_lang=([^;]*)/) || [])[1];
  return (q || c || "en").toLowerCase() === "ar" ? "ar-EG" : "en-EG";
}
const money = (n: number | null | undefined): string =>
  Number(n || 0).toLocaleString(moneyLocale(), { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const isArabic = (): boolean => moneyLocale() === "ar-EG";
/* A count of invoices, in the page's own language. Written here rather than left to the dictionary:
   "2 invoice" is not English, and the order of the words around a name has to stay put. */
const invoicesLabel = (n: number): string => (isArabic() ? n + " فاتورة" : n + (Number(n) === 1 ? " invoice" : " invoices"));

function banner(text: string, kind?: string): void {
  const b = el<HTMLElement>("banner");
  b.textContent = text;
  b.className = "banner " + (kind || "ok");
  if (!text) b.classList.add("hidden");
}

function go(view: View): void {
  state.view = view;
  (["login", "route", "customer", "queue", "summary"] as View[]).forEach((v) => {
    const node = document.getElementById("view-" + v);
    if (node) node.classList.toggle("hidden", v !== view);
  });
  document.querySelectorAll<HTMLElement>("nav button").forEach((b) => b.setAttribute("aria-current", String(b.dataset.view === view)));
  if (view === "route") void loadRoute();
  if (view === "queue") void renderQueue();
  if (view === "summary") void loadSummary();
}

/* ---------- auth ---------- */
async function signIn(): Promise<void> {
  const code = el<HTMLInputElement>("code").value.trim();
  if (!code) return;
  try {
    const r = await fetch(API.token, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ code }) });
    if (!r.ok) {
      banner("الكود غير معروف أو موقوف", "bad");
      return;
    }
    const data = (await r.json()) as TokenPayload;
    state.token = data.token;
    state.rep = data.rep;
    localStorage.setItem("tahsil.token", state.token);
    localStorage.setItem("tahsil.rep", JSON.stringify(state.rep));
    el<HTMLElement>("whoami").textContent = data.rep.name + " · " + (data.rep.role === "manager" ? "مدير" : "مندوب");
    banner("");
    go("route");
  } catch (e) {
    banner("لا يوجد اتصال: لا يمكن تسجيل الدخول أول مرة بدون إنترنت", "offline");
  }
}

async function api(path: string, options: RequestInit = {}): Promise<Response> {
  const headers = Object.assign({}, options.headers || {}, { "X-Rep-Token": state.token }) as Record<string, string>;
  if (options.body) headers["Content-Type"] = "application/json";
  const r = await fetch(path, Object.assign({}, options, { headers }));
  if (r.status === 401) {
    banner("انتهت الجلسة، سجّل الدخول مرة أخرى", "bad");
    go("login");
    throw new Error("unauthorized");
  }
  return r;
}

/* ---------- the route ---------- */
async function loadRoute(): Promise<void> {
  try {
    const r = await api(API.route);
    const data = (await r.json()) as RoutePayload;
    state.route = data;
    await idbPut("cache", data, "route");
    renderRoute(data, false);
  } catch (e) {
    const cached = await idbGet<RoutePayload>("cache", "route");
    if (cached) {
      renderRoute(cached, true);
      banner("بدون اتصال: تعرض آخر خط تم تنزيله", "offline");
    } else banner("لا يوجد اتصال ولا نسخة محفوظة بعد", "bad");
  }
}

function renderRoute(data: RoutePayload, fromCache: boolean): void {
  el<HTMLElement>("statCount").textContent = String(data.count);
  el<HTMLElement>("statTotal").textContent = money(data.outstanding);
  el<HTMLElement>("routeStamp").textContent = (fromCache ? "محفوظ · " : "") + data.today;
  const list = el<HTMLElement>("routeList");
  if (!data.customers.length) {
    list.innerHTML = '<div class="card muted">لا توجد مديونيات اليوم.</div>';
    return;
  }
  list.innerHTML = data.customers
    .map((c) => {
      const chip =
        c.days_overdue > 0
          ? '<span class="chip ' + (c.days_overdue > 60 ? "late" : "warn") + '">متأخر ' + c.days_overdue + " يوم</span>"
          : '<span class="chip">غير مستحق بعد</span>';
      return (
        '<div class="customer" onclick="openCustomer(\'' + c.customer.id + "')\">" +
        '<div class="top"><span class="name" data-raw>' + escapeHtml(c.customer.name) + "</span>" +
        '<span class="amount">' + money(c.outstanding) + "</span></div>" +
        '<div class="row"><span class="muted" dir="' + (isArabic() ? "rtl" : "ltr") + '">' +
        /* English reads the count first ("2 invoices · El Mahalla El Kubra"); Arabic reads the place
           first. Each half is isolated, so the separator cannot swap sides on its own. */
        (isArabic()
          ? '<span data-raw dir="auto">' + escapeHtml(c.customer.area || "") + "</span> · " + '<span dir="rtl">' + escapeHtml(invoicesLabel(c.invoices)) + "</span>"
          : '<span dir="ltr">' + escapeHtml(invoicesLabel(c.invoices)) + "</span> · " + '<span data-raw dir="auto">' + escapeHtml(c.customer.area || "") + "</span>") +
        "</span>" + chip + "</div>" +
        "</div>"
      );
    })
    .join("");
}

const HTML_ESCAPES: Record<string, string> = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
function escapeHtml(s: unknown): string {
  return String(s === null || s === undefined ? "" : s).replace(/[&<>"']/g, (m: string) => HTML_ESCAPES[m]);
}

/* ---------- one customer ---------- */
async function openCustomer(id: string): Promise<void> {
  state.customer = id;
  state.photo = null;
  el<HTMLElement>("photoWrap").innerHTML = "";
  go("customer");
  let data: CustomerPayload | null = null;
  try {
    const r = await api(API.customer(id));
    data = (await r.json()) as CustomerPayload;
    await idbPut("cache", data, "customer:" + id);
  } catch (e) {
    data = await idbGet<CustomerPayload>("cache", "customer:" + id);
    if (!data) {
      banner("لا يوجد اتصال ولا نسخة محفوظة لهذا العميل", "bad");
      return;
    }
    banner("بدون اتصال: تعرض آخر بيانات محفوظة", "offline");
  }
  renderCustomer(data);
  locate();
}

function renderCustomer(data: CustomerPayload): void {
  const c = data.customer;
  el<HTMLElement>("customerCard").innerHTML =
    "<h2 data-raw>" + escapeHtml(c.name) + "</h2>" +
    '<p class="muted" data-raw>' + (c.area || "") + (c.phone ? " · " + escapeHtml(c.phone) : "") + "</p>" +
    '<p class="muted" dir="' + (isArabic() ? "rtl" : "ltr") + '">' +
    escapeHtml(
      isArabic()
        ? data.open_invoices.length + " فاتورة مفتوحة · إجمالي "
        : data.open_invoices.length + (data.open_invoices.length === 1 ? " open invoice · total " : " open invoices · total "),
    ) +
    '<span dir="ltr">' + money(data.open_invoices.reduce((s, i) => s + i.outstanding, 0)) + "</span></p>";
  const select = el<HTMLSelectElement>("invoice");
  select.innerHTML =
    data.open_invoices
      .map((i) => '<option value="' + i.id + '" data-left="' + i.outstanding + '">' + escapeHtml(i.number) + " · متبقي " + money(i.outstanding) + " · استحقاق " + i.due_on + "</option>")
      .join("") || '<option value="">لا فواتير مفتوحة</option>';
  const first = data.open_invoices[0];
  el<HTMLInputElement>("amount").value = first ? first.outstanding.toFixed(2) : "";
  el<HTMLElement>("historyCard").innerHTML =
    "<h2>آخر الحركة</h2>" +
    (data.payments.length
      ? data.payments
          .map(
            (p) =>
              '<div class="invoice"><div class="row"><span>' + money(p.amount) + '</span><span class="muted">' + p.method + " · " + String(p.recorded_at).slice(0, 10) + "</span></div>" +
              (p.note ? '<div class="meta" data-raw>' + escapeHtml(p.note) + "</div>" : "") +
              "</div>",
          )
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
function attachPhoto(input: HTMLInputElement): void {
  const file = input.files && input.files[0];
  if (!file) return;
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
      if (ctx) ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
      state.photo = canvas.toDataURL("image/jpeg", 0.6);
      el<HTMLElement>("photoWrap").innerHTML = '<img class="photo" src="' + state.photo + '" alt="صورة الإيصال">';
    };
    img.src = String(reader.result);
  };
  reader.readAsDataURL(file);
}

function locate(): void {
  if (!navigator.geolocation) {
    el<HTMLElement>("geoNote").textContent = "الجهاز لا يدعم تحديد الموقع.";
    return;
  }
  navigator.geolocation.getCurrentPosition(
    (pos) => {
      state.geo = { lat: pos.coords.latitude, lon: pos.coords.longitude };
      el<HTMLElement>("geoNote").textContent = "الموقع: " + state.geo.lat.toFixed(5) + ", " + state.geo.lon.toFixed(5);
    },
    () => {
      state.geo = null;
      el<HTMLElement>("geoNote").textContent = "لم يتم السماح بالموقع: ستُسجل الدفعة بدونه.";
    },
    { timeout: 8000, maximumAge: 60000 },
  );
}

/* ---------- recording ---------- */
async function recordPayment(): Promise<void> {
  const invoiceId = el<HTMLSelectElement>("invoice").value;
  if (!invoiceId) {
    banner("لا توجد فاتورة مفتوحة", "bad");
    return;
  }
  const payload = {
    client_uuid: crypto.randomUUID(),
    invoice_id: invoiceId,
    amount: Number(el<HTMLInputElement>("amount").value),
    method: el<HTMLSelectElement>("method").value,
    note: el<HTMLInputElement>("note").value.trim() || null,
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
  el<HTMLInputElement>("amount").value = "";
  el<HTMLInputElement>("note").value = "";
  el<HTMLElement>("photoWrap").innerHTML = "";
  state.photo = null;
  const sent = await sendOrQueue("payment", payload);
  banner(sent === "sent" ? "تم تسجيل الدفعة على الخادم" : "بدون اتصال: الدفعة محفوظة على الجهاز وستُرسل تلقائياً", sent === "sent" ? "ok" : "offline");
  await refreshQueueBadge();
  if (sent === "sent" && state.customer) void openCustomer(state.customer);
}

async function recordVisit(): Promise<void> {
  if (!state.customer) return;
  const payload = {
    client_uuid: crypto.randomUUID(),
    customer_id: state.customer,
    outcome: el<HTMLSelectElement>("outcome").value,
    note: null,
    lat: state.geo ? state.geo.lat : null,
    lon: state.geo ? state.geo.lon : null,
    at: new Date().toISOString().slice(0, 10),
  };
  const sent = await sendOrQueue("visit", payload);
  banner(sent === "sent" ? "تم تسجيل الزيارة" : "بدون اتصال: الزيارة محفوظة على الجهاز", sent === "sent" ? "ok" : "offline");
  await refreshQueueBadge();
}

async function sendOrQueue(kind: QueueKind, payload: Record<string, unknown>): Promise<"sent" | "queued"> {
  const record: QueueRecord = { client_uuid: String(payload.client_uuid), kind: kind, payload: payload, queued_at: new Date().toISOString(), error: null };
  try {
    const r = await api(kind === "payment" ? API.payment : API.visit, { method: "POST", body: JSON.stringify(payload) });
    if (r.ok) return "sent";
    const body = (await r.json().catch(() => ({}))) as { detail?: unknown };
    const detail = body.detail ? JSON.stringify(body.detail) : "";
    record.error = detail || "HTTP " + r.status;
  } catch (e) {
    record.error = "network";
  }
  await idbPut("queue", record, record.client_uuid);
  if ("serviceWorker" in navigator && "SyncManager" in window && record.error === "network") {
    try {
      const reg = (await navigator.serviceWorker.ready) as SyncRegistration;
      if (reg.sync) await reg.sync.register("tahsil-sync");
    } catch (e) {
      /* a browser without background sync still keeps the record; the online listener sends it */
    }
  }
  return "queued";
}

/* ---------- the queue ---------- */
async function refreshQueueBadge(): Promise<number> {
  const rows = await idbAll("queue");
  el<HTMLElement>("queueBadge").textContent = String(rows.length);
  return rows.length;
}

async function renderQueue(): Promise<void> {
  const rows = await idbAll("queue");
  const list = el<HTMLElement>("queueList");
  if (!rows.length) {
    list.innerHTML = '<p class="muted">لا شيء ينتظر المزامنة.</p>';
    return;
  }
  list.innerHTML = rows
    .map(
      (r) =>
        '<div class="queue-item">' +
        (r.kind === "payment" ? "دفعة " + money(Number(r.payload.amount)) : "زيارة " + String(r.payload.outcome)) +
        " · " + String(r.queued_at).slice(0, 16).replace("T", " ") +
        (r.error && r.error !== "network" ? '<div class="muted">رفض الخادم: ' + escapeHtml(r.error) + "</div>" : "") +
        "</div>",
    )
    .join("");
}

async function syncNow(): Promise<void> {
  const rows = await idbAll("queue");
  if (!rows.length) {
    banner("لا شيء ينتظر المزامنة", "ok");
    return;
  }
  let ok = 0,
    failed = 0;
  for (const record of rows) {
    try {
      const r = await api(record.kind === "payment" ? API.payment : API.visit, { method: "POST", body: JSON.stringify(record.payload) });
      if (r.ok) {
        await idbDel("queue", record.client_uuid || String(record.payload.client_uuid));
        ok++;
      } else {
        failed++;
        const body = (await r.json().catch(() => ({}))) as { detail?: unknown };
        record.error = JSON.stringify(body.detail || body);
        await idbPut("queue", record, record.client_uuid);
      }
    } catch (e) {
      failed++;
      record.error = "network";
      await idbPut("queue", record, record.client_uuid);
      break;
    }
  }
  await refreshQueueBadge();
  await renderQueue();
  banner(ok + " تم إرسالها" + (failed ? " · " + failed + " ما زالت محفوظة" : ""), failed ? "offline" : "ok");
  if (state.view === "route") void loadRoute();
}

/* ---------- manager ---------- */
async function loadSummary(): Promise<void> {
  try {
    const r = await api(API.summary);
    if (!r.ok) {
      banner("الملخص يحتاج حساب مدير", "bad");
      return;
    }
    const d = (await r.json()) as SummaryPayload;
    el<HTMLElement>("sumToday").textContent = money(d.collected_today);
    el<HTMLElement>("sumCount").textContent = String(d.payments_today);
    el<HTMLElement>("sumOutstanding").textContent = money(d.outstanding);
    el<HTMLElement>("sumOpen").textContent = String(d.open_invoices);
    el<HTMLElement>("sumMethods").textContent =
      "نقدي " + money(d.by_method.cash) + " · شيك " + money(d.by_method.cheque) + " · تحويل " + money(d.by_method.transfer) + " · محفظة " + money(d.by_method.wallet);
    el<HTMLElement>("sumWorst").innerHTML =
      d.worst_debtors
        .map(
          (w) =>
            '<div class="invoice"><div class="row"><span data-raw>' + escapeHtml(w.name) + '</span><span class="amount">' + money(w.outstanding) + '</span></div><div class="meta">' + w.bucket + "</div></div>",
        )
        .join("") || '<p class="muted">لا مديونيات.</p>';
    el<HTMLElement>("sumReps").innerHTML = d.reps
      .map(
        (r2) =>
          '<div class="invoice"><div class="row"><span data-raw>' + escapeHtml(r2.name) + "</span><span>" + money(r2.collected) + '</span></div><div class="meta">' + r2.payments + " دفعة</div></div>",
      )
      .join("");
  } catch (e) {
    banner("تعذر تحميل الملخص", "bad");
  }
}

/* ---------- the trial session ---------- */
/* A visitor arrives with a session cookie and no account: the app signs in as that session's own
   collector, so every screen works on their own seeded book. Nothing to install, nothing to type. */
function inTrial(): boolean {
  return document.body.dataset.trial === "1";
}

async function trialSignIn(): Promise<boolean> {
  if (!inTrial()) return false;
  try {
    const r = await fetch("/api/demo/session");
    if (!r.ok) return false;
    const data = (await r.json()) as TokenPayload;
    state.token = data.token;
    state.rep = data.rep;
    localStorage.setItem("tahsil.token", state.token);
    localStorage.setItem("tahsil.rep", JSON.stringify(state.rep));
    el<HTMLElement>("trialbar").classList.remove("hidden");
    return true;
  } catch (e) {
    return false;
  }
}

async function startOver(): Promise<void> {
  try {
    const r = await fetch("/api/demo/reset", { method: "POST" });
    if (!r.ok) {
      banner("تعذر بدء كتاب جديد", "bad");
      return;
    }
    await refreshQueueBadge();
    banner("كتاب جديد جاهز", "ok");
    go("route");
  } catch (e) {
    banner("لا يوجد اتصال", "offline");
  }
}

/* ---------- boot ---------- */
async function boot(): Promise<void> {
  await openDb();
  await refreshQueueBadge();
  if ("serviceWorker" in navigator) {
    try {
      await navigator.serviceWorker.register("/sw.js");
    } catch (e) {
      /* the app works without the worker; only offline reloads need it */
    }
    navigator.serviceWorker.addEventListener("message", (ev) => {
      if (ev.data === "sync") void syncNow();
    });
  }
  window.addEventListener("online", () => {
    banner("عاد الاتصال: تتم المزامنة", "ok");
    void syncNow();
  });
  window.addEventListener("offline", () => banner("بدون اتصال: التطبيق يعمل والبيانات تُحفظ على الجهاز", "offline"));
  if (!navigator.onLine) banner("بدون اتصال: التطبيق يعمل والبيانات تُحفظ على الجهاز", "offline");
  if (!state.token) await trialSignIn();
  if (state.token) {
    el<HTMLElement>("whoami").textContent = (state.rep ? state.rep.name : "") + (state.rep && state.rep.role === "manager" ? " · مدير" : "");
    go("route");
  } else {
    go("login");
  }
  if (!window.matchMedia("(display-mode: standalone)").matches && window.deferredPrompt) {
    banner("يمكنك تثبيت التطبيق على الشاشة من قائمة المتصفح", "ok");
  }
}
void boot();
