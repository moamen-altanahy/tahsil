"""Trial sessions: a visitor gets their own book inside the real app.

The rule is one column. Every row a visitor can see carries a `demo_id`; the real book leaves it
NULL. Every query reads `demo_id IS NOT DISTINCT FROM ?`, so one set of routes serves both a
signed-in collector (NULL) and a visitor (their session id), and a visitor's rows can never appear
in the real book or the other way round. There is no second set of tables to keep in step.

Cheap on purpose: the session is an opaque id in a cookie, the book is twelve customers and their
invoices, a session expires after two hours, and it allows a capped number of writes.
"""
from __future__ import annotations

import re
import secrets
from datetime import date, datetime, timedelta, timezone

COOKIE = "tfdemo"
TTL_MINUTES = 120
MAX_WRITES = 40

_ID = re.compile(r"^[a-f0-9]{20}$")

# The visitor signs in as this collector, so every screen the product has (the route, a customer,
# the manager summary) is reachable without an account. The code carries the session, because a
# collector code is unique and every session needs its own.
TRIAL_CODE = "TRIAL"


# ------------------------------------------------------------------ the cookie

def read(request) -> str | None:
    """The session id in the request's cookie, or None. Never raises on a malformed cookie."""
    raw = ""
    if request is not None:
        try:
            raw = str(request.headers.get("cookie") or "")
        except Exception:  # noqa: BLE001 - a request without headers is simply not a session
            raw = ""
    for part in raw.split(";"):
        name, _, value = part.strip().partition("=")
        if name == COOKIE:
            value = value.strip()
            return value if _ID.match(value) else None
    return None


def set_cookie(response, session_id: str | None) -> None:
    """Attach the session cookie. An empty id clears it."""
    if session_id:
        value = f"{COOKIE}={session_id}; Path=/; Max-Age={TTL_MINUTES * 60}; SameSite=Lax; HttpOnly"
    else:
        value = f"{COOKIE}=; Path=/; Max-Age=0; SameSite=Lax; HttpOnly"
    response.headers.append("set-cookie", value)


# ------------------------------------------------------------------ schema

def _add_column(db, table: str) -> None:
    """Add demo_id where it is missing. SQLite and Postgres both refuse a second add, so ask once."""
    try:
        db.execute(f"ALTER TABLE {table} ADD COLUMN demo_id TEXT")
    except Exception:  # noqa: BLE001 - already there is the normal case after the first session
        pass


def ensure_schema(db) -> None:
    db.execute(
        """CREATE TABLE IF NOT EXISTS demo_sessions (
            id TEXT PRIMARY KEY,
            created_at TEXT NOT NULL,
            expires_at TEXT NOT NULL,
            writes INTEGER NOT NULL DEFAULT 0
        )"""
    )
    for table in ("reps", "customers", "invoices", "payments", "visits"):
        _add_column(db, table)
    for statement in (
        "CREATE INDEX IF NOT EXISTS customers_demo_idx ON customers (demo_id)",
        "CREATE INDEX IF NOT EXISTS invoices_demo_idx ON invoices (demo_id)",
        "CREATE INDEX IF NOT EXISTS payments_demo_idx ON payments (demo_id)",
        "CREATE INDEX IF NOT EXISTS visits_demo_idx ON visits (demo_id)",
    ):
        try:
            db.execute(statement)
        except Exception:  # noqa: BLE001
            pass


# ------------------------------------------------------------------ lifecycle

def _now() -> datetime:
    return datetime.now(timezone.utc)


def alive(db, session_id: str | None) -> bool:
    if not session_id:
        return False
    ensure_schema(db)
    rows = db.query("SELECT expires_at FROM demo_sessions WHERE id = ?", (session_id,))
    if not rows:
        return False
    try:
        return datetime.fromisoformat(rows[0]["expires_at"]) > _now()
    except (TypeError, ValueError):
        return False


def sweep(db) -> None:
    """Drop expired sessions and every row they made. It only ever looks at demo rows."""
    ensure_schema(db)
    cutoff = _now().isoformat(timespec="seconds")
    expired = db.query("SELECT id FROM demo_sessions WHERE expires_at < ?", (cutoff,))
    for row in expired:
        clear(db, row["id"])
        db.execute("DELETE FROM demo_sessions WHERE id = ?", (row["id"],))


def clear(db, session_id: str) -> None:
    for table in ("payments", "visits", "invoices", "customers", "reps"):
        try:
            db.execute(f"DELETE FROM {table} WHERE demo_id = ?", (session_id,))
        except Exception:  # noqa: BLE001 - a table that does not exist holds nothing to clear
            pass


def create(db) -> str:
    """Start a session with its own seeded book and its own collector, and return its id."""
    ensure_schema(db)
    sweep(db)
    session_id = secrets.token_hex(10)
    now = _now()
    db.execute(
        "INSERT INTO demo_sessions (id, created_at, expires_at, writes) VALUES (?,?,?,0)",
        (session_id, now.isoformat(timespec="seconds"),
         (now + timedelta(minutes=TTL_MINUTES)).isoformat(timespec="seconds")),
    )
    seed(db, session_id)
    return session_id


def reset(db, session_id: str) -> bool:
    """Empty the visitor's book and seed it again, keeping the same session."""
    if not alive(db, session_id):
        return False
    clear(db, session_id)
    db.execute(
        "UPDATE demo_sessions SET writes = 0, expires_at = ? WHERE id = ?",
        ((_now() + timedelta(minutes=TTL_MINUTES)).isoformat(timespec="seconds"), session_id),
    )
    seed(db, session_id)
    return True


def count_write(db, session_id: str) -> bool:
    """Count one payment or visit against the session's cap. False means the visitor is done for now."""
    ensure_schema(db)
    rows = db.query("SELECT writes FROM demo_sessions WHERE id = ?", (session_id,))
    if not rows:
        return False
    if int(rows[0]["writes"]) >= MAX_WRITES:
        return False
    db.execute("UPDATE demo_sessions SET writes = writes + 1 WHERE id = ?", (session_id,))
    return True


def writes_left(db, session_id: str) -> int:
    rows = db.query("SELECT writes FROM demo_sessions WHERE id = ?", (session_id,))
    return max(0, MAX_WRITES - int(rows[0]["writes"])) if rows else 0


# ------------------------------------------------------------------ the seeded book

# A small wholesaler's receivables book, the same shape as the real seed, so every screen has rows
# to show on the first second of a visit. Names are the demo names the rest of the app already uses.
_CUSTOMERS = [
    ("01", "بقالة النور", "01111111101", "سمنود", 30.9622, 31.2436, 30),
    ("02", "سوبر ماركت الأمانة", "01111111102", "المحلة الكبرى", 30.9706, 31.1667, 30),
    ("03", "مخبز الصفا", "01111111103", "سمنود", 30.9588, 31.2401, 15),
    ("04", "محل البركة للأدوات", "01111111104", "طنطا", 30.7885, 31.0019, 45),
    ("05", "جملة الوفاء", "01111111105", "المحلة الكبرى", 30.9741, 31.1702, 60),
    ("06", "سوبر ماركت الرحمة", "01111111106", "سمنود", 30.9655, 31.2510, 30),
    ("07", "بقالة الشرقاوي", "01111111107", "بسيون", 30.9500, 30.9300, 30),
    ("08", "محل الهدى", "01111111108", "طنطا", 30.7900, 31.0050, 30),
    ("09", "أسواق النيل", "01111111109", "المحلة الكبرى", 30.9680, 31.1620, 45),
    ("10", "بقالة الحاج سعيد", "01111111110", "سمنود", 30.9601, 31.2470, 30),
    ("11", "مخازن الدلتا", "01111111111", "طنطا", 30.7800, 30.9950, 60),
    ("12", "سوبر ماركت الصداقة", "01111111112", "بسيون", 30.9450, 30.9250, 30),
]

# customer, number, days ago issued, terms, total, paid
_INVOICES = [
    ("01", "T-2401", 95, 30, 12450.00, 0),
    ("01", "T-2455", 40, 30, 3120.50, 1000.00),
    ("02", "T-2402", 70, 30, 28750.75, 5000.00),
    ("02", "T-2461", 25, 30, 6400.00, 0),
    ("03", "T-2403", 55, 15, 1875.25, 0),
    ("04", "T-2404", 120, 45, 43200.00, 12000.00),
    ("05", "T-2405", 100, 60, 76800.00, 20000.00),
    ("05", "T-2470", 30, 60, 15400.00, 0),
    ("06", "T-2406", 65, 30, 9870.40, 0),
    ("07", "T-2407", 20, 30, 2450.00, 0),
    ("08", "T-2408", 10, 30, 11200.00, 0),
    ("09", "T-2409", 88, 45, 33600.00, 3600.00),
    ("10", "T-2410", 45, 30, 5120.75, 0),
    ("11", "T-2411", 130, 60, 92000.00, 30000.00),
    ("12", "T-2412", 5, 30, 3300.00, 0),
]


def seed(db, session_id: str, today: date | None = None) -> dict:
    """Fill the session's book: one collector, twelve customers, their invoices, two payments."""
    today = today or date.today()
    prefix = "t" + session_id[:6]
    now = _now().isoformat(timespec="seconds")

    db.execute(
        "INSERT INTO reps (id, code, token, name, phone, role, active, demo_id) VALUES (?,?,?,?,?,?,1,?)",
        (f"{prefix}-rep", f"{TRIAL_CODE}-{session_id[:6].upper()}", f"trial-{session_id}",
         "Trial collector", "01000000000", "manager", session_id),
    )

    for cid, name, phone, area, lat, lon, terms in _CUSTOMERS:
        db.execute(
            "INSERT INTO customers (id, name, phone, area, lat, lon, terms_days, demo_id)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (f"{prefix}-c{cid}", name, phone, area, lat, lon, terms, session_id),
        )

    for cid, number, days_ago, terms, total, paid in _INVOICES:
        issued = today - timedelta(days=days_ago)
        due = issued + timedelta(days=terms)
        db.execute(
            "INSERT INTO invoices (id, customer_id, number, issued_on, due_on, total, paid, demo_id)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (f"{prefix}-{number.lower()}", f"{prefix}-c{cid}", number, issued.isoformat(),
             due.isoformat(), total, paid, session_id),
        )

    # Two payments already recorded, so the manager summary and a customer's history are not empty
    # on the first screen the visitor opens.
    for index, (number, cid, amount, method, note, hour) in enumerate((
        ("T-2455", "01", 1000.00, "cash", "دفعة مقدمة", "09:20"),
        ("T-2404", "04", 12000.00, "transfer", "تحويل بنكي", "10:05"),
    ), start=1):
        db.execute(
            "INSERT INTO payments (id, client_uuid, invoice_id, customer_id, rep_id, amount, method, note,"
            " captured_at, recorded_at, device, demo_id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (f"{prefix}-p{index}", f"{prefix}-seed-{index}", f"{prefix}-{number.lower()}",
             f"{prefix}-c{cid}", f"{prefix}-rep", amount, method, note, today.isoformat(),
             f"{today.isoformat()}T{hour}:00+00:00", "seed", session_id),
        )

    return {
        "customers": len(_CUSTOMERS),
        "invoices": len(_INVOICES),
        "payments": 2,
    }
