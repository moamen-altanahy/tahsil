"""The rules of the app, as pure functions: no database, no framework, easy to test.

Money is kept in pounds with two decimals and every operation rounds once, at the end, so a
payment of 250.75 on an invoice of 1,000.50 leaves exactly 749.75 outstanding.
"""
from __future__ import annotations

from datetime import date, datetime

METHODS = ("cash", "cheque", "transfer", "wallet")

# The route is ordered by what is worth doing first. The aging bucket decides, the amount orders
# inside the bucket: a manager works the 90+ list before the 1-30 list whatever the amounts are, and
# inside one bucket the biggest balance comes first. These are the only knobs, and the tests pin them.
BUCKET_WEIGHT = 10 ** 12


def today_iso() -> str:
    return date.today().isoformat()


def money(value) -> float:
    return round(float(value or 0) + 1e-9, 2)


def parse_day(value: str) -> date:
    return datetime.strptime(str(value)[:10], "%Y-%m-%d").date()


def days_overdue(due_on: str, today: str | None = None) -> int:
    """Positive when the invoice is late, zero on the due date, negative while it is still early."""
    today = today or today_iso()
    return (parse_day(today) - parse_day(due_on)).days


def aging_bucket(days: int) -> str:
    """The buckets a collections manager actually works with."""
    if days <= 0:
        return "current"
    if days <= 30:
        return "1-30"
    if days <= 60:
        return "31-60"
    if days <= 90:
        return "61-90"
    return "90+"


def bucket_rank(days: int) -> int:
    """How late, as a step: the buckets the manager works in, from current up to 90+."""
    return {"current": 1, "1-30": 2, "31-60": 3, "61-90": 4, "90+": 5}[aging_bucket(days)]


def priority_score(overdue_days: int, outstanding: float) -> int:
    """One number to sort a route by: the aging bucket dominates, the amount orders inside it."""
    return int(bucket_rank(overdue_days) * BUCKET_WEIGHT + round(max(0.0, outstanding) * 100))  # piastres


def outstanding(invoice: dict) -> float:
    return money(float(invoice["total"]) - float(invoice.get("paid") or 0))


def open_invoices(invoices: list[dict], today: str | None = None) -> list[dict]:
    """Only the invoices with money left on them, each with its own age and bucket."""
    today = today or today_iso()
    rows = []
    for inv in invoices:
        left = outstanding(inv)
        if left <= 0:
            continue
        days = days_overdue(inv["due_on"], today)
        rows.append(
            {
                "id": inv["id"],
                "number": inv["number"],
                "issued_on": inv["issued_on"],
                "due_on": inv["due_on"],
                "total": money(inv["total"]),
                "paid": money(inv.get("paid")),
                "outstanding": left,
                "days_overdue": days,
                "bucket": aging_bucket(days),
                "priority": priority_score(days, left),
            }
        )
    rows.sort(key=lambda r: (-r["priority"], r["due_on"], r["number"]))
    return rows


def route(customers: list[dict], invoices_by_customer: dict, today: str | None = None) -> list[dict]:
    """Today's route: one row per customer that owes something, worst first."""
    today = today or today_iso()
    rows = []
    for customer in customers:
        open_rows = open_invoices(invoices_by_customer.get(customer["id"], []), today)
        if not open_rows:
            continue
        owed = money(sum(r["outstanding"] for r in open_rows))
        oldest = min(r["due_on"] for r in open_rows)
        days = days_overdue(oldest, today)
        rows.append(
            {
                "customer": {
                    "id": customer["id"],
                    "name": customer["name"],
                    "phone": customer.get("phone"),
                    "area": customer.get("area"),
                    "lat": customer.get("lat"),
                    "lon": customer.get("lon"),
                },
                "invoices": len(open_rows),
                "outstanding": owed,
                "oldest_due": oldest,
                "days_overdue": days,
                "bucket": aging_bucket(days),
                "priority": priority_score(days, owed),
            }
        )
    rows.sort(key=lambda r: (-r["priority"], r["customer"]["name"]))
    return rows


def validate_payment(payload: dict, invoice: dict | None, today: str | None = None) -> dict:
    """Every reason a payment must be refused, in one place, before anything is written."""
    errors = []
    amount = payload.get("amount")
    try:
        amount = float(amount)
    except (TypeError, ValueError):
        errors.append("amount must be a number")
        amount = 0.0
    if amount <= 0:
        errors.append("amount must be greater than zero")
    if invoice is None:
        errors.append("invoice not found")
        return {"ok": False, "errors": errors, "amount": 0.0}
    left = outstanding(invoice)
    if amount - left > 0.009:
        errors.append("amount is more than the invoice still owes (%.2f left)" % left)
    if payload.get("method") not in METHODS:
        errors.append("method must be one of: " + ", ".join(METHODS))
    client_uuid = str(payload.get("client_uuid") or "").strip()
    if not client_uuid:
        errors.append("client_uuid is required, it is what stops a retry collecting twice")
    elif len(client_uuid) > 64:
        errors.append("client_uuid is too long")
    captured_at = payload.get("captured_at")
    if captured_at:
        try:
            when = parse_day(captured_at)
        except ValueError:
            errors.append("captured_at must be an ISO date")
        else:
            today_date = parse_day(today or today_iso())
            if when > today_date:
                errors.append("captured_at cannot be in the future")
    for coord, name in ((payload.get("lat"), "lat"), (payload.get("lon"), "lon")):
        if coord in (None, ""):
            continue
        try:
            float(coord)
        except (TypeError, ValueError):
            errors.append("%s must be a number" % name)
    return {"ok": not errors, "errors": errors, "amount": money(amount)}


def apply_payment(invoice: dict, amount: float) -> dict:
    """The new paid total and status after a payment. Never negative, never over the total."""
    paid = money(float(invoice.get("paid") or 0) + float(amount))
    total = money(invoice["total"])
    if paid > total:
        paid = total
    return {"paid": paid, "outstanding": money(total - paid), "settled": paid >= total}


def receipt_text(payment: dict, customer: dict, invoice: dict, rep: dict) -> str:
    """The text the rep shares from the phone the moment the payment is recorded."""
    lines = [
        "إيصال تحصيل - Tahsil",
        "العميل: %s" % customer["name"],
        "الفاتورة: %s" % invoice["number"],
        "المبلغ: %.2f" % money(payment["amount"]),
        "طريقة الدفع: %s" % payment["method"],
        "التاريخ: %s" % str(payment.get("captured_at") or payment["recorded_at"])[:10],
        "المحصّل: %s" % rep["name"],
        "المتبقي على الفاتورة: %.2f" % money(float(invoice["total"]) - float(invoice.get("paid") or 0)),
    ]
    if payment.get("lat") and payment.get("lon"):
        lines.append("الموقع: %.5f, %.5f" % (float(payment["lat"]), float(payment["lon"])))
    lines.append("رقم العملية: %s" % payment["client_uuid"])
    return "\n".join(lines)


def collection_summary(payments: list[dict], invoices: list[dict], today: str | None = None) -> dict:
    """What the manager wants at the end of the day, computed from rows, never typed in."""
    today = today or today_iso()
    todays = [p for p in payments if str(p["recorded_at"])[:10] == today]
    by_method = {m: money(sum(float(p["amount"]) for p in todays if p["method"] == m)) for m in METHODS}
    open_rows = open_invoices(invoices, today)
    buckets = {}
    for row in open_rows:
        buckets[row["bucket"]] = money(buckets.get(row["bucket"], 0) + row["outstanding"])
    return {
        "today": today,
        "collected_today": money(sum(float(p["amount"]) for p in todays)),
        "payments_today": len(todays),
        "by_method": by_method,
        "outstanding": money(sum(r["outstanding"] for r in open_rows)),
        "open_invoices": len(open_rows),
        "buckets": buckets,
    }


def validate_visit(payload: dict) -> dict:
    errors = []
    if not str(payload.get("client_uuid") or "").strip():
        errors.append("client_uuid is required")
    if payload.get("outcome") not in ("paid", "promised", "refused", "closed", "not_home"):
        errors.append("outcome must be one of: paid, promised, refused, closed, not_home")
    return {"ok": not errors, "errors": errors}
