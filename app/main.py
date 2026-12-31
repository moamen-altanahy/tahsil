"""FastAPI app for Tahsil: the collector's phone app, its JSON API and the manager's summary.

Every number the app shows comes from these routes. Nothing is typed into the page.
"""
from __future__ import annotations

import base64
import os
from pathlib import Path
import uuid
from datetime import datetime, timezone

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse, Response
from pydantic import BaseModel

from . import demo as trial
from . import hardening, logic, perf, portfolio_kit
from .db import Database, init_db
from .ui import PAGE, MANIFEST, SERVICE_WORKER, ICON, DEMO, ICON_192_B64, ICON_512_B64

app = FastAPI(title="Tahsil - field collections", docs_url="/docs", redoc_url=None)


# Fluid CPU is spent on every request that reaches a function. The portfolio and our own monitors
# ask these two endpoints the same question over and over, and the answer is the same for minutes,
# so let the edge answer it instead of waking a function: a cached response is no CPU at all.
_CACHEABLE = ("/api/status", "/api/health")


@app.middleware("http")
async def cache_the_status_answers(request, call_next):
    response = await call_next(request)
    if request.method == "GET" and request.url.path in _CACHEABLE and response.status_code == 200:
        response.headers["Cache-Control"] = "public, s-maxage=300, stale-while-revalidate=600"
    return response

# request id, timing, security headers, one error shape and a write budget per client
_WRITE_LIMITER = hardening.WindowLimiter(limit=240, window_seconds=3600)
hardening.install(app, write_limiter=_WRITE_LIMITER, write_paths=("/api/payments", "/api/visits", "/api/auth/token"))

_db = None


def db() -> Database:
    global _db
    if _db is None:
        _db = Database()
        init_db(_db)
    return _db


def _query(sql, params=()):
    return db().query(sql, params)


def _execute(sql, params=()):
    return db().execute(sql, params)


portfolio_kit.init(
    app,
    query=_query,
    execute=_execute,
    app_name="tahsil",
    name_ar="تحصيل",
    status_path="/api/status",
    perf=perf.report,
    # Tahsil has its own user model (a rep code becomes a token), so the shared admin-token write
    # guard would refuse every real write. tests/test_security.py covers the permissions instead.
    guard_writes=False,
)

# The kit's own audit route is guarded by a shared admin token this app does not use; the manager
# view below is the one the app exposes.
app.router.routes = [r for r in app.router.routes if getattr(r, "path", "") != "/api/audit"]

from fastapi.middleware.gzip import GZipMiddleware  # noqa: E402

app.add_middleware(GZipMiddleware, minimum_size=600)
# times every /api request in this process, so /api/status can publish a p95 the app measured
app.add_middleware(perf.TimingMiddleware)


# ---------------------------------------------------------------- pages and app assets

@app.get("/dashboard", response_class=HTMLResponse)
def dashboard():
    """The dashboard built from the star export: one self-contained file, no CDN."""
    return (Path(__file__).resolve().parent.parent / "dashboard" / "dashboard.html").read_text(encoding="utf-8")


@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    """The app. Inside a trial session it says so, and the page signs itself in as that session."""
    if trial.alive(db(), trial.read(request)):
        return PAGE.replace('data-trial="0"', 'data-trial="1"', 1)
    return PAGE


@app.get("/demo")
def demo_entry():
    """The portfolio's entry point: start a trial session and open the app on the visitor's own book.

    Nothing is installed and nothing is typed: the session id rides in a cookie, the book is seeded,
    and every screen the product has works against it. Expired sessions are swept on the way in.
    """
    session_id = trial.create(db())
    response = RedirectResponse("/?trial=1", status_code=303)
    trial.set_cookie(response, session_id)
    return response


@app.get("/walkthrough", response_class=HTMLResponse)
def walkthrough():
    """The four-step tour, kept for someone who wants to read before touching anything."""
    return DEMO


@app.get("/manifest.webmanifest")
def manifest():
    return Response(MANIFEST, media_type="application/manifest+json",
                    headers={"Cache-Control": "public, max-age=3600"})


@app.get("/sw.js")
def service_worker():
    # The worker must not be cached, or a phone keeps an old one forever.
    return Response(SERVICE_WORKER, media_type="application/javascript",
                    headers={"Cache-Control": "no-cache"})


@app.get("/icon-{size}.png")
def icon_png(size: str):
    """The icons a phone wants: Android asks for a PNG, and iOS ignores an SVG touch icon."""
    if size not in ("192", "512"):
        raise HTTPException(status_code=404, detail="no such icon")
    raw = base64.b64decode(ICON_192_B64 if size == "192" else ICON_512_B64)
    return Response(raw, media_type="image/png", headers={"Cache-Control": "public, max-age=86400"})


@app.get("/icon.svg")
def icon():
    return Response(ICON, media_type="image/svg+xml", headers={"Cache-Control": "public, max-age=86400"})


# ---------------------------------------------------------------- health

@app.get("/api/health")
def health():
    try:
        db().query("SELECT 1")
        row = db().query("SELECT COUNT(*) AS n FROM customers WHERE demo_id IS NULL")[0]
        payments = db().query("SELECT COUNT(*) AS n FROM payments WHERE demo_id IS NULL")[0]
    except Exception as exc:  # noqa: BLE001
        return JSONResponse({"status": "degraded", "error": str(exc)[:200]}, status_code=503)
    engine, host = _engine()
    return {
        "status": "ok",
        "customers": int(row["n"]),
        "payments": int(payments["n"]),
        "database_engine": engine,
        "database_host": host,
        "commit": os.environ.get("VERCEL_GIT_COMMIT_SHA") or os.environ.get("GIT_COMMIT") or None,
        "branch": os.environ.get("VERCEL_GIT_COMMIT_REF") or None,
    }


@app.get("/api/demo/session")
def demo_session(request: Request):
    """The trial collector's token for this cookie, so the app opens signed in."""
    session_id = trial.read(request)
    if not session_id or not trial.alive(db(), session_id):
        raise HTTPException(status_code=404, detail="no trial session")
    rows = db().query(
        "SELECT token, name, role FROM reps WHERE demo_id = ? ORDER BY id LIMIT 1", (session_id,)
    )
    if not rows:
        raise HTTPException(status_code=404, detail="no trial session")
    return {"token": rows[0]["token"], "rep": {"name": rows[0]["name"], "role": rows[0]["role"]},
            "writes_left": trial.writes_left(db(), session_id)}


@app.post("/api/demo/reset")
def demo_reset(request: Request):
    """Empty the visitor's book and seed it again, keeping the same session."""
    session_id = trial.read(request)
    if not session_id or not trial.reset(db(), session_id):
        raise HTTPException(status_code=404, detail="no trial session")
    return {"ok": True, "writes_left": trial.writes_left(db(), session_id)}


def _engine():
    from urllib.parse import urlparse

    handle = db()
    if getattr(handle, "pg", False):
        try:
            return "postgres", (urlparse(handle.url).hostname or "")
        except Exception:  # noqa: BLE001
            return "postgres", ""
    return "sqlite", os.path.basename(getattr(handle, "sqlite_path", "") or "")


# ---------------------------------------------------------------- auth

class TokenIn(BaseModel):
    code: str


@app.post("/api/auth/token")
def token(body: TokenIn, request: Request):
    """The rep signs in with the code their manager gave them; the token is what the phone keeps."""
    code = body.code.strip()
    if not code:
        raise HTTPException(status_code=400, detail="code is required")
    demo = scope(request)
    rows = db().query(
        "SELECT id, code, token, name, role, active FROM reps WHERE code = ? AND demo_id IS NOT DISTINCT FROM ?",
        (code, demo),
    )
    if not rows or not int(rows[0]["active"]):
        raise HTTPException(status_code=401, detail="unknown or inactive code")
    rep = rows[0]
    portfolio_kit.audit(_execute, actor=rep["name"], entity="rep", action="sign_in", entity_id=rep["id"])
    return {"token": rep["token"], "rep": {"id": rep["id"], "name": rep["name"], "role": rep["role"]}}


def scope(request: Request) -> str | None:
    """The trial session this request belongs to, or None for the real book.

    One value decides every query in the app: a visitor's cookie names their session, and a request
    without one is the real book (demo_id IS NULL).
    """
    session_id = trial.read(request)
    return session_id if trial.alive(db(), session_id) else None


def current_rep(request: Request, x_rep_token: str = Header(default="", alias="X-Rep-Token")) -> dict:
    if not x_rep_token:
        raise HTTPException(status_code=401, detail="missing X-Rep-Token")
    demo = scope(request)
    rows = db().query(
        "SELECT id, name, role, active FROM reps WHERE token = ? AND demo_id IS NOT DISTINCT FROM ?",
        (x_rep_token, demo),
    )
    if not rows or not int(rows[0]["active"]):
        raise HTTPException(status_code=401, detail="unknown or inactive token")
    return rows[0]


def manager(rep: dict = Depends(current_rep)) -> dict:
    if rep["role"] != "manager":
        raise HTTPException(status_code=403, detail="this view needs a manager")
    return rep


# ---------------------------------------------------------------- the route

def _invoices_by_customer(customer_id: str | None = None, demo: str | None = None) -> dict:
    sql = "SELECT * FROM invoices WHERE demo_id IS NOT DISTINCT FROM ?"
    params: tuple = (demo,)
    if customer_id:
        sql += " AND customer_id = ?"
        params = params + (customer_id,)
    grouped: dict = {}
    for inv in db().query(sql + " ORDER BY due_on", params):
        grouped.setdefault(inv["customer_id"], []).append(inv)
    return grouped


@app.get("/api/route")
def get_route(rep: dict = Depends(current_rep), demo: str | None = Depends(scope)):
    """Today's list: every customer with money outstanding, worst first."""
    customers = db().query(
        "SELECT * FROM customers WHERE demo_id IS NOT DISTINCT FROM ? ORDER BY name", (demo,)
    )
    rows = logic.route(customers, _invoices_by_customer(demo=demo))
    return {
        "rep": {"id": rep["id"], "name": rep["name"]},
        "today": logic.today_iso(),
        "count": len(rows),
        "outstanding": logic.money(sum(r["outstanding"] for r in rows)),
        "customers": rows,
    }


@app.get("/api/customers/{customer_id}")
def get_customer(customer_id: str, rep: dict = Depends(current_rep), demo: str | None = Depends(scope)):
    rows = db().query(
        "SELECT * FROM customers WHERE id = ? AND demo_id IS NOT DISTINCT FROM ?", (customer_id, demo)
    )
    if not rows:
        raise HTTPException(status_code=404, detail="customer not found")
    invoices = _invoices_by_customer(customer_id, demo).get(customer_id, [])
    payments = db().query(
        "SELECT id, client_uuid, invoice_id, amount, method, note, captured_at, recorded_at, lat, lon "
        "FROM payments WHERE customer_id = ? AND demo_id IS NOT DISTINCT FROM ?"
        " ORDER BY recorded_at DESC LIMIT 20",
        (customer_id, demo),
    )
    visits = db().query(
        "SELECT outcome, note, at FROM visits WHERE customer_id = ? AND demo_id IS NOT DISTINCT FROM ?"
        " ORDER BY at DESC LIMIT 10",
        (customer_id, demo),
    )
    return {
        "customer": rows[0],
        "open_invoices": logic.open_invoices(invoices),
        "all_invoices": invoices,
        "payments": payments,
        "visits": visits,
    }


# ---------------------------------------------------------------- recording money

class PaymentIn(BaseModel):
    # optional in the model so a phone that forgets it gets the app's own explanation, not a 422
    client_uuid: str | None = None
    invoice_id: str
    amount: float
    method: str
    note: str | None = None
    photo: str | None = None
    lat: float | None = None
    lon: float | None = None
    captured_at: str | None = None
    device: str | None = None


PHOTO_PREFIXES = ("data:image/jpeg;base64,", "data:image/png;base64,", "data:image/webp;base64,")
PHOTO_MAX_BYTES = 300_000


def _check_photo(photo: str | None) -> str | None:
    """A photo is optional, but if it is there it has to be a small image, not an arbitrary blob."""
    if not photo:
        return None
    if not photo.startswith(PHOTO_PREFIXES):
        raise HTTPException(status_code=400, detail="photo must be a jpeg, png or webp data URL")
    if len(photo.encode()) > PHOTO_MAX_BYTES:
        raise HTTPException(status_code=413, detail="photo is larger than 300 KB")
    return photo


@app.post("/api/payments")
def create_payment(payment: PaymentIn, rep: dict = Depends(current_rep), request: Request = None,
                   demo: str | None = Depends(scope)):
    """Record a payment. The phone sends the same client_uuid on every retry, so a payment is never doubled."""
    payload = payment.model_dump()
    existing = db().query(
        "SELECT id, client_uuid, amount FROM payments WHERE client_uuid = ? AND demo_id IS NOT DISTINCT FROM ?",
        (payload["client_uuid"], demo),
    )
    if existing:
        # A retry after a dropped connection: answer with the row that is already there.
        return {"ok": True, "duplicate": True, "payment": existing[0]}

    invoices = db().query(
        "SELECT * FROM invoices WHERE id = ? AND demo_id IS NOT DISTINCT FROM ?", (payload["invoice_id"], demo)
    )
    invoice = invoices[0] if invoices else None
    check = logic.validate_payment(payload, invoice)
    if not check["ok"]:
        raise HTTPException(status_code=400, detail=check["errors"])
    photo = _check_photo(payload.get("photo"))

    if demo and not trial.count_write(db(), demo):
        raise HTTPException(status_code=429, detail="this trial session has recorded enough for now")

    after = logic.apply_payment(invoice, check["amount"])
    payment_id = uuid.uuid4().hex[:16]
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with db().transaction() as tx:
        tx.execute(
            "INSERT INTO payments (id, client_uuid, invoice_id, customer_id, rep_id, amount, method, note, photo,"
            " lat, lon, captured_at, recorded_at, device, demo_id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (payment_id, payload["client_uuid"], invoice["id"], invoice["customer_id"], rep["id"],
             check["amount"], payload["method"], (payload.get("note") or "").strip()[:400], photo,
             payload.get("lat"), payload.get("lon"), payload.get("captured_at") or now, now,
             (payload.get("device") or "")[:120], demo),
        )
        tx.execute("UPDATE invoices SET paid = ? WHERE id = ?", (after["paid"], invoice["id"]))
    if not demo:
        # the audit trail is the platform's own; a visitor's trial write is not a real collection
        portfolio_kit.audit(
            _execute, actor=rep["name"], entity="payment", action="create", entity_id=payment_id,
            request_id=getattr(getattr(request, "state", None), "request_id", ""),
            detail={"invoice": invoice["number"], "amount": check["amount"], "method": payload["method"]},
            ip=_client_ip(request),
        )
    return {"ok": True, "duplicate": False, "payment": {"id": payment_id, "amount": check["amount"],
            "outstanding": after["outstanding"], "settled": after["settled"]}}


class VisitIn(BaseModel):
    client_uuid: str | None = None
    customer_id: str
    outcome: str
    note: str | None = None
    lat: float | None = None
    lon: float | None = None
    at: str | None = None


@app.post("/api/visits")
def create_visit(visit: VisitIn, rep: dict = Depends(current_rep), demo: str | None = Depends(scope)):
    payload = visit.model_dump()
    check = logic.validate_visit(payload)
    if not check["ok"]:
        raise HTTPException(status_code=400, detail=check["errors"])
    existing = db().query(
        "SELECT id FROM visits WHERE client_uuid = ? AND demo_id IS NOT DISTINCT FROM ?",
        (payload["client_uuid"], demo),
    )
    if existing:
        return {"ok": True, "duplicate": True, "visit": existing[0]}
    if not db().query(
        "SELECT id FROM customers WHERE id = ? AND demo_id IS NOT DISTINCT FROM ?", (payload["customer_id"], demo)
    ):
        raise HTTPException(status_code=404, detail="customer not found")
    if demo and not trial.count_write(db(), demo):
        raise HTTPException(status_code=429, detail="this trial session has recorded enough for now")
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    visit_id = uuid.uuid4().hex[:16]
    db().execute(
        "INSERT INTO visits (id, client_uuid, customer_id, rep_id, outcome, note, lat, lon, at, recorded_at,"
        " demo_id) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (visit_id, payload["client_uuid"], payload["customer_id"], rep["id"], payload["outcome"],
         (payload.get("note") or "").strip()[:400], payload.get("lat"), payload.get("lon"),
         payload.get("at") or now, now, demo),
    )
    return {"ok": True, "duplicate": False, "visit": {"id": visit_id}}


def _client_ip(request) -> str:
    if request is None:
        return ""
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else ""


@app.get("/api/receipt/{client_uuid}", response_class=PlainTextResponse)
def receipt(client_uuid: str, rep: dict = Depends(current_rep), demo: str | None = Depends(scope)):
    rows = db().query(
        "SELECT * FROM payments WHERE client_uuid = ? AND demo_id IS NOT DISTINCT FROM ?",
        (client_uuid, demo),
    )
    if not rows:
        raise HTTPException(status_code=404, detail="payment not found")
    payment = rows[0]
    customer = db().query("SELECT * FROM customers WHERE id = ?", (payment["customer_id"],))[0]
    invoice = db().query("SELECT * FROM invoices WHERE id = ?", (payment["invoice_id"],))[0]
    collector = db().query("SELECT * FROM reps WHERE id = ?", (payment["rep_id"],))[0]
    return logic.receipt_text(payment, customer, invoice, collector)


# ---------------------------------------------------------------- the manager's view

@app.get("/api/summary")
def summary(rep: dict = Depends(manager), demo: str | None = Depends(scope)):
    payments = db().query(
        "SELECT * FROM payments WHERE demo_id IS NOT DISTINCT FROM ? ORDER BY recorded_at DESC LIMIT 2000",
        (demo,),
    )
    invoices = db().query("SELECT * FROM invoices WHERE demo_id IS NOT DISTINCT FROM ?", (demo,))
    data = logic.collection_summary(payments, invoices)
    customers = db().query("SELECT * FROM customers WHERE demo_id IS NOT DISTINCT FROM ?", (demo,))
    worst = logic.route(customers, _invoices_by_customer(demo=demo))[:10]
    data["worst_debtors"] = [
        {"id": r["customer"]["id"], "name": r["customer"]["name"], "outstanding": r["outstanding"],
         "days_overdue": r["days_overdue"], "bucket": r["bucket"]}
        for r in worst
    ]
    data["reps"] = db().query(
        "SELECT r.name, COUNT(p.id) AS payments, COALESCE(SUM(p.amount), 0) AS collected"
        " FROM reps r LEFT JOIN payments p ON p.rep_id = r.id AND p.demo_id IS NOT DISTINCT FROM ?"
        " WHERE r.demo_id IS NOT DISTINCT FROM ? GROUP BY r.name ORDER BY collected DESC",
        (demo, demo),
    )
    return data


@app.get("/api/audit")
def audit_log(rep: dict = Depends(manager), limit: int = 50, demo: str | None = Depends(scope)):
    if demo:
        # the audit trail is the platform's, not a visitor's; a trial session has nothing to show
        return {"rows": []}
    rows = db().query(
        "SELECT ts AS at, actor, action, entity, entity_id, ip, request_id, detail FROM audit_log"
        " ORDER BY id DESC LIMIT ?", (max(1, min(limit, 200)),)
    )
    return {"rows": rows}
