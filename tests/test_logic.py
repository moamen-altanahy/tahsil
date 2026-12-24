"""The rules, tested where they live: no server, no database, just the arithmetic a collector relies on."""
from datetime import date, timedelta

from app import logic


def invoice(due_days_ago, total=1000.0, paid=0.0, number="INV-1"):
    """An invoice that was due `due_days_ago` days before TODAY."""
    due = date(2026, 6, 1) - timedelta(days=due_days_ago)
    return {"id": "i-" + number, "number": number, "issued_on": "2026-01-01",
            "due_on": due.isoformat(), "total": total, "paid": paid}


TODAY = "2026-06-01"


def test_aging_buckets_are_the_ones_a_manager_asks_for():
    assert logic.aging_bucket(-5) == "current"
    assert logic.aging_bucket(0) == "current"
    assert logic.aging_bucket(1) == "1-30"
    assert logic.aging_bucket(30) == "1-30"
    assert logic.aging_bucket(31) == "31-60"
    assert logic.aging_bucket(60) == "31-60"
    assert logic.aging_bucket(61) == "61-90"
    assert logic.aging_bucket(90) == "61-90"
    assert logic.aging_bucket(91) == "90+"


def test_days_overdue_counts_from_the_due_date_not_the_invoice_date():
    assert logic.days_overdue("2026-05-02", TODAY) == 30
    assert logic.days_overdue("2026-06-01", TODAY) == 0
    assert logic.days_overdue("2026-06-10", TODAY) == -9


def test_an_invoice_is_open_until_the_last_piastre_is_paid():
    assert logic.outstanding({"total": 1000.0, "paid": 999.99}) == 0.01
    assert logic.open_invoices([{"id": "a", "number": "A", "issued_on": "2026-01-01", "due_on": "2026-05-01",
                                 "total": 500.0, "paid": 500.0}], TODAY) == []


def test_priority_puts_the_oldest_money_first_and_the_amount_breaks_ties():
    old_small = logic.priority_score(90, 500)
    new_big = logic.priority_score(5, 40000)
    assert old_small > new_big, "90 days late on a small balance outranks 5 days on a large one"
    assert logic.priority_score(30, 1000) > logic.priority_score(30, 900)


def test_route_is_ordered_by_priority_and_totals_every_open_invoice():
    customers = [{"id": "c1", "name": "أ", "phone": None, "area": None, "lat": None, "lon": None},
                 {"id": "c2", "name": "ب", "phone": None, "area": None, "lat": None, "lon": None}]
    invoices = {"c1": [invoice(90, 5000.0), invoice(10, 1000.0, 400.0, "INV-2")],
                "c2": [invoice(2, 60000.0, number="INV-3")]}
    rows = logic.route(customers, invoices, TODAY)
    assert [r["customer"]["id"] for r in rows] == ["c1", "c2"]
    assert rows[0]["outstanding"] == 5600.0
    assert rows[0]["invoices"] == 2
    assert rows[0]["days_overdue"] == 90


def test_a_customer_whose_invoices_are_all_paid_is_not_on_the_route():
    customers = [{"id": "c1", "name": "أ", "phone": None, "area": None, "lat": None, "lon": None}]
    assert logic.route(customers, {"c1": [invoice(30, 900.0, 900.0)]}, TODAY) == []


def test_payment_validation_refuses_everything_it_should():
    inv = {"id": "i1", "total": 1000.0, "paid": 250.0}
    base = {"amount": 100.0, "method": "cash", "client_uuid": "uuid-1", "captured_at": TODAY}

    assert logic.validate_payment(base, inv, TODAY)["ok"]

    over = dict(base, amount=800.0)
    assert not logic.validate_payment(over, inv, TODAY)["ok"], "800 on a 750 balance is an overpayment"

    assert not logic.validate_payment(dict(base, amount=0), inv, TODAY)["ok"]
    assert not logic.validate_payment(dict(base, amount=-5), inv, TODAY)["ok"]
    assert not logic.validate_payment(dict(base, amount="abc"), inv, TODAY)["ok"]
    assert not logic.validate_payment(dict(base, method="bitcoin"), inv, TODAY)["ok"]
    assert not logic.validate_payment(dict(base, client_uuid=""), inv, TODAY)["ok"], "without the uuid a retry doubles the money"
    assert not logic.validate_payment(dict(base, captured_at="2026-12-31"), inv, TODAY)["ok"], "a payment cannot be captured tomorrow"
    assert not logic.validate_payment(base, None, TODAY)["ok"]


def test_a_payment_exactly_clearing_the_invoice_is_allowed():
    inv = {"id": "i1", "total": 1000.0, "paid": 250.0}
    check = logic.validate_payment({"amount": 750.0, "method": "cash", "client_uuid": "u"}, inv, TODAY)
    assert check["ok"] and check["amount"] == 750.0


def test_applying_a_payment_never_leaves_a_negative_balance():
    after = logic.apply_payment({"total": 1000.0, "paid": 900.0}, 500.0)
    assert after == {"paid": 1000.0, "outstanding": 0.0, "settled": True}


def test_money_rounds_once_and_keeps_two_decimals():
    assert logic.money(0.1 + 0.2) == 0.3
    assert logic.apply_payment({"total": 1000.5, "paid": 0}, 250.75)["outstanding"] == 749.75


def test_the_receipt_says_what_the_customer_needs_to_check():
    text = logic.receipt_text(
        {"amount": 250.0, "method": "cash", "captured_at": "2026-06-01", "recorded_at": "2026-06-01T10:00:00",
         "client_uuid": "uuid-9", "lat": 30.96, "lon": 31.24},
        {"name": "بقالة النور"},
        {"number": "INV-2401", "total": 1000.0, "paid": 500.0},
        {"name": "محمود السيد"},
    )
    assert "INV-2401" in text and "250.00" in text and "محمود السيد" in text
    assert "uuid-9" in text, "the receipt carries the same id the server stores"
    assert "30.96000" in text


def test_the_daily_summary_adds_up_by_method_and_bucket():
    payments = [
        {"amount": 100.0, "method": "cash", "recorded_at": "2026-06-01T09:00:00"},
        {"amount": 250.5, "method": "cash", "recorded_at": "2026-06-01T11:00:00"},
        {"amount": 400.0, "method": "cheque", "recorded_at": "2026-06-01T12:00:00"},
        {"amount": 999.0, "method": "cash", "recorded_at": "2026-05-31T12:00:00"},
    ]
    invoices = [invoice(40, 1000.0), invoice(70, 2000.0, number="INV-2")]
    summary = logic.collection_summary(payments, invoices, "2026-06-01")
    assert summary["collected_today"] == 750.5
    assert summary["payments_today"] == 3
    assert summary["by_method"]["cash"] == 350.5
    assert summary["outstanding"] == 3000.0
    assert summary["buckets"] == {"31-60": 1000.0, "61-90": 2000.0}
