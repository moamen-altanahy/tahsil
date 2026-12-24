"""FastAPI app for Tahsil: the collector's phone app, its JSON API and the manager's summary.

Every number the app shows comes from these routes. Nothing is typed into the page.
"""
from __future__ import annotations

import os
from pathlib import Path
import uuid
from datetime import datetime, timezone

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, Response
from pydantic import BaseModel

from . import hardening, logic, perf, portfolio_kit
from .db import Database, init_db
from .ui import PAGE, MANIFEST, SERVICE_WORKER, ICON, DEMO

app = FastAPI(title="Tahsil - field collections", docs_url="/docs", redoc_url=None)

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

@app.get("/", response_class=HTMLResponse)
def index():
    return PAGE


@app.get("/demo", response_class=HTMLResponse)
def demo_page():
    """A four-step walkthrough for someone who will not install anything: what the rep sees, in order."""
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
    path = Path(__file__).parent / "static" / ("icon-%s.png" % size)
    if size not in ("192", "512") or not path.exists():
        raise HTTPException(status_code=404, detail="no such icon")
    return Response(path.read_bytes(), media_type="image/png",
                    headers={"Cache-Control": "public, max-age=86400"})


@app.get("/icon.svg")
def icon():
    return Response(ICON, media_type="image/svg+xml", headers={"Cache-Control": "public, max-age=86400"})


# ---------------------------------------------------------------- health

@app.get("/api/health")
def health():
    try:
        db().query("SELECT 1")
        row = db().query("SELECT COUNT(*) AS n FROM customers")[0]
        payments = db().query("SELECT COUNT(*) AS n FROM payments")[0]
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
def token(body: TokenIn):
    """The rep signs in with the code their manager gave them; the token is what the phone keeps."""
    code = body.code.strip()
    if not code:
        raise HTTPException(status_code=400, detail="code is required")
    rows = db().query("SELECT id, code, token, name, role, active FROM reps WHERE code = ?", (code,))
    if not rows or not int(rows[0]["active"]):
        raise HTTPException(status_code=401, detail="unknown or inactive code")
    rep = rows[0]
    portfolio_kit.audit(_execute, actor=rep["name"], entity="rep", action="sign_in", entity_id=rep["id"])
    return {"token": rep["token"], "rep": {"id": rep["id"], "name": rep["name"], "role": rep["role"]}}


def current_rep(x_rep_token: str = Header(default="", alias="X-Rep-Token")) -> dict:
    if not x_rep_token:
        raise HTTPException(status_code=401, detail="missing X-Rep-Token")
    rows = db().query("SELECT id, name, role, active FROM reps WHERE token = ?", (x_rep_token,))
    if not rows or not int(rows[0]["active"]):
        raise HTTPException(status_code=401, detail="unknown or inactive token")
    return rows[0]


def manager(rep: dict = Depends(current_rep)) -> dict:
    if rep["role"] != "manager":
        raise HTTPException(status_code=403, detail="this view needs a manager")
    return rep


# ---------------------------------------------------------------- the route

def _invoices_by_customer(customer_id: str | None = None) -> dict:
    sql = "SELECT * FROM invoices"
    params: tuple = ()
    if customer_id:
        sql += " WHERE customer_id = ?"
        params = (customer_id,)
    grouped: dict = {}
    for inv in db().query(sql + " ORDER BY due_on", params):
        grouped.setdefault(inv["customer_id"], []).append(inv)
    return grouped


@app.get("/api/route")
def get_route(rep: dict = Depends(current_rep)):
    """Today's list: every customer with money outstanding, worst first."""
    customers = db().query("SELECT * FROM customers ORDER BY name")
    rows = logic.route(customers, _invoices_by_customer())
    return {
        "rep": {"id": rep["id"], "name": rep["name"]},
        "today": logic.today_iso(),
        "count": len(rows),
        "outstanding": logic.money(sum(r["outstanding"] for r in rows)),
        "customers": rows,
    }


@app.get("/api/customers/{customer_id}")
def get_customer(customer_id: str, rep: dict = Depends(current_rep)):
    rows = db().query("SELECT * FROM customers WHERE id = ?", (customer_id,))
    if not rows:
        raise HTTPException(status_code=404, detail="customer not found")
    invoices = _invoices_by_customer(customer_id).get(customer_id, [])
    payments = db().query(
        "SELECT id, client_uuid, invoice_id, amount, method, note, captured_at, recorded_at, lat, lon "
        "FROM payments WHERE customer_id = ? ORDER BY recorded_at DESC LIMIT 20",
        (customer_id,),
    )
    visits = db().query(
        "SELECT outcome, note, at FROM visits WHERE customer_id = ? ORDER BY at DESC LIMIT 10",
        (customer_id,),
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
def create_payment(payment: PaymentIn, rep: dict = Depends(current_rep), request: Request = None):
    """Record a payment. The phone sends the same client_uuid on every retry, so a payment is never doubled."""
    payload = payment.model_dump()
    existing = db().query("SELECT id, client_uuid, amount FROM payments WHERE client_uuid = ?", (payload["client_uuid"],))
    if existing:
        # A retry after a dropped connection: answer with the row that is already there.
        return {"ok": True, "duplicate": True, "payment": existing[0]}

    invoices = db().query("SELECT * FROM invoices WHERE id = ?", (payload["invoice_id"],))
    invoice = invoices[0] if invoices else None
    check = logic.validate_payment(payload, invoice)
    if not check["ok"]:
        raise HTTPException(status_code=400, detail=check["errors"])
    photo = _check_photo(payload.get("photo"))

    after = logic.apply_payment(invoice, check["amount"])
    payment_id = uuid.uuid4().hex[:16]
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with db().transaction() as tx:
        tx.execute(
            "INSERT INTO payments (id, client_uuid, invoice_id, customer_id, rep_id, amount, method, note, photo,"
            " lat, lon, captured_at, recorded_at, device) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (payment_id, payload["client_uuid"], invoice["id"], invoice["customer_id"], rep["id"],
             check["amount"], payload["method"], (payload.get("note") or "").strip()[:400], photo,
             payload.get("lat"), payload.get("lon"), payload.get("captured_at") or now, now,
             (payload.get("device") or "")[:120]),
        )
        tx.execute("UPDATE invoices SET paid = ? WHERE id = ?", (after["paid"], invoice["id"]))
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
def create_visit(visit: VisitIn, rep: dict = Depends(current_rep)):
    payload = visit.model_dump()
    check = logic.validate_visit(payload)
    if not check["ok"]:
        raise HTTPException(status_code=400, detail=check["errors"])
    existing = db().query("SELECT id FROM visits WHERE client_uuid = ?", (payload["client_uuid"],))
    if existing:
        return {"ok": True, "duplicate": True, "visit": existing[0]}
    if not db().query("SELECT id FROM customers WHERE id = ?", (payload["customer_id"],)):
        raise HTTPException(status_code=404, detail="customer not found")
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    visit_id = uuid.uuid4().hex[:16]
    db().execute(
        "INSERT INTO visits (id, client_uuid, customer_id, rep_id, outcome, note, lat, lon, at, recorded_at)"
        " VALUES (?,?,?,?,?,?,?,?,?,?)",
        (visit_id, payload["client_uuid"], payload["customer_id"], rep["id"], payload["outcome"],
         (payload.get("note") or "").strip()[:400], payload.get("lat"), payload.get("lon"),
         payload.get("at") or now, now),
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
def receipt(client_uuid: str, rep: dict = Depends(current_rep)):
    rows = db().query("SELECT * FROM payments WHERE client_uuid = ?", (client_uuid,))
    if not rows:
        raise HTTPException(status_code=404, detail="payment not found")
    payment = rows[0]
    customer = db().query("SELECT * FROM customers WHERE id = ?", (payment["customer_id"],))[0]
    invoice = db().query("SELECT * FROM invoices WHERE id = ?", (payment["invoice_id"],))[0]
    collector = db().query("SELECT * FROM reps WHERE id = ?", (payment["rep_id"],))[0]
    return logic.receipt_text(payment, customer, invoice, collector)


# ---------------------------------------------------------------- the manager's view

@app.get("/api/summary")
def summary(rep: dict = Depends(manager)):
    payments = db().query("SELECT * FROM payments ORDER BY recorded_at DESC LIMIT 2000")
    invoices = db().query("SELECT * FROM invoices")
    data = logic.collection_summary(payments, invoices)
    worst = logic.route(db().query("SELECT * FROM customers"), _invoices_by_customer())[:10]
    data["worst_debtors"] = [
        {"id": r["customer"]["id"], "name": r["customer"]["name"], "outstanding": r["outstanding"],
         "days_overdue": r["days_overdue"], "bucket": r["bucket"]}
        for r in worst
    ]
    data["reps"] = db().query(
        "SELECT r.name, COUNT(p.id) AS payments, COALESCE(SUM(p.amount), 0) AS collected"
        " FROM reps r LEFT JOIN payments p ON p.rep_id = r.id GROUP BY r.name ORDER BY collected DESC"
    )
    return data


@app.get("/api/audit")
def audit_log(rep: dict = Depends(manager), limit: int = 50):
    rows = db().query(
        "SELECT ts AS at, actor, action, entity, entity_id, ip, request_id, detail FROM audit_log"
        " ORDER BY id DESC LIMIT ?", (max(1, min(limit, 200)),)
    )
    return {"rows": rows}
