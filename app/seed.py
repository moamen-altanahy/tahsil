"""Seed data for Tahsil: a small wholesaler's receivables book and the reps who collect them.

It is deterministic on purpose. The tests and the demo talk about the same customers, and a fresh
database answers the same questions as the deployed one. Nothing here is a real company or person.
"""
from __future__ import annotations

from datetime import date, timedelta

from .db import Database, init_db

REPS = [
    # code, token, name, phone, role
    ("M-1000", "tok-manager-0001", "هدى عبد الرحمن", "01000000001", "manager"),
    ("R-1042", "tok-rep-1042", "محمود السيد", "01000000042", "collector"),
    ("R-1043", "tok-rep-1043", "أميرة فتحي", "01000000043", "collector"),
]

CUSTOMERS = [
    # id, name, phone, area, lat, lon, terms
    ("c-01", "بقالة النور", "01111111101", "سمنود", 30.9622, 31.2436, 30),
    ("c-02", "سوبر ماركت الأمانة", "01111111102", "المحلة الكبرى", 30.9706, 31.1667, 30),
    ("c-03", "مخبز الصفا", "01111111103", "سمنود", 30.9588, 31.2401, 15),
    ("c-04", "محل البركة للأدوات", "01111111104", "طنطا", 30.7885, 31.0019, 45),
    ("c-05", "جملة الوفاء", "01111111105", "المحلة الكبرى", 30.9741, 31.1702, 60),
    ("c-06", "سوبر ماركت الرحمة", "01111111106", "سمنود", 30.9655, 31.2510, 30),
    ("c-07", "بقالة الشرقاوي", "01111111107", "بسيون", 30.9500, 30.9300, 30),
    ("c-08", "محل الهدى", "01111111108", "طنطا", 30.7900, 31.0050, 30),
    ("c-09", "أسواق النيل", "01111111109", "المحلة الكبرى", 30.9680, 31.1620, 45),
    ("c-10", "بقالة الحاج سعيد", "01111111110", "سمنود", 30.9601, 31.2470, 30),
    ("c-11", "مخازن الدلتا", "01111111111", "طنطا", 30.7800, 30.9950, 60),
    ("c-12", "سوبر ماركت الصداقة", "01111111112", "بسيون", 30.9450, 30.9250, 30),
]

# customer, invoice number, days ago issued, terms, total, paid
INVOICES = [
    ("c-01", "INV-2401", 95, 30, 12450.00, 0),
    ("c-01", "INV-2455", 40, 30, 3120.50, 1000.00),
    ("c-02", "INV-2402", 70, 30, 28750.75, 5000.00),
    ("c-02", "INV-2461", 25, 30, 6400.00, 0),
    ("c-03", "INV-2403", 55, 15, 1875.25, 0),
    ("c-04", "INV-2404", 120, 45, 43200.00, 12000.00),
    ("c-05", "INV-2405", 100, 60, 76800.00, 20000.00),
    ("c-05", "INV-2470", 30, 60, 15400.00, 0),
    ("c-06", "INV-2406", 65, 30, 9870.40, 0),
    ("c-07", "INV-2407", 20, 30, 2450.00, 0),
    ("c-08", "INV-2408", 10, 30, 11200.00, 0),
    ("c-09", "INV-2409", 88, 45, 33600.00, 3600.00),
    ("c-10", "INV-2410", 45, 30, 5120.75, 0),
    ("c-11", "INV-2411", 130, 60, 92000.00, 30000.00),
    ("c-12", "INV-2412", 5, 30, 3300.00, 0),
    ("c-02", "INV-2380", 150, 30, 8800.00, 8800.00),  # settled, so it never appears on the route
]


def seed(db: Database | None = None, today: date | None = None) -> dict:
    db = db or Database()
    init_db(db)
    today = today or date.today()

    for code, token, name, phone, role in REPS:
        _upsert(db, "reps", {"id": code.lower().replace("-", ""), "code": code, "token": token,
                             "name": name, "phone": phone, "role": role, "active": 1})

    for cid, name, phone, area, lat, lon, terms in CUSTOMERS:
        _upsert(db, "customers", {"id": cid, "name": name, "phone": phone, "area": area,
                                  "lat": lat, "lon": lon, "terms_days": terms})

    for cid, number, days_ago, terms, total, paid in INVOICES:
        issued = today - timedelta(days=days_ago)
        due = issued + timedelta(days=terms)
        _upsert(db, "invoices", {"id": "i-" + number.lower(), "customer_id": cid, "number": number,
                                 "issued_on": issued.isoformat(), "due_on": due.isoformat(),
                                 "total": total, "paid": paid})

    # Two payments already recorded, so the manager summary is not empty on the first day.
    existing = db.query("SELECT COUNT(*) AS n FROM payments")[0]["n"]
    if not existing:
        db.execute(
            "INSERT INTO payments (id, client_uuid, invoice_id, customer_id, rep_id, amount, method, note,"
            " captured_at, recorded_at, device) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            ("p-seed-1", "seed-0001", "i-inv-2455", "c-01", "r1042", 1000.00, "cash", "دفعة مقدمة",
             today.isoformat(), today.isoformat() + "T09:20:00+00:00", "seed"),
        )
        db.execute(
            "INSERT INTO payments (id, client_uuid, invoice_id, customer_id, rep_id, amount, method, note,"
            " captured_at, recorded_at, device) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            ("p-seed-2", "seed-0002", "i-inv-2404", "c-04", "r1043", 12000.00, "transfer", "تحويل بنكي",
             today.isoformat(), today.isoformat() + "T10:05:00+00:00", "seed"),
        )

    return {
        "reps": db.query("SELECT COUNT(*) AS n FROM reps")[0]["n"],
        "customers": db.query("SELECT COUNT(*) AS n FROM customers")[0]["n"],
        "invoices": db.query("SELECT COUNT(*) AS n FROM invoices")[0]["n"],
        "payments": db.query("SELECT COUNT(*) AS n FROM payments")[0]["n"],
    }


def _upsert(db: Database, table: str, row: dict) -> None:
    """Insert or replace by id, so running the seed twice leaves the same book, not a doubled one."""
    columns = ", ".join(row)
    marks = ", ".join("?" for _ in row)
    updates = ", ".join("%s = ?" % c for c in row if c != "id")
    values = list(row.values())
    db.execute(
        "INSERT INTO %s (%s) VALUES (%s) ON CONFLICT (id) DO UPDATE SET %s" % (table, columns, marks, updates)
        if getattr(db, "pg", False)
        else "INSERT OR REPLACE INTO %s (%s) VALUES (%s)" % (table, columns, marks),
        tuple(values + values[1:]) if getattr(db, "pg", False) else tuple(values),
    )


if __name__ == "__main__":
    print(seed())
