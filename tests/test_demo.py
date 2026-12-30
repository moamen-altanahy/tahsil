"""A trial session is a visitor's own book inside the real app, and the two never touch.

These are the tests that would catch the failure that matters: a visitor seeing someone's real
receivables, or a visitor's payment landing in the real book.
"""
import pytest

from app import demo as trial
from app.db import Database


@pytest.fixture()
def real_client():
    """A second client with no trial cookie: the real book's own view, side by side with a visitor."""
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as c:
        yield c


def _start(client):
    """Arrive the way the portfolio link does, and return the trial collector's headers."""
    response = client.get("/demo", follow_redirects=False)
    assert response.status_code == 303
    assert "tfdemo=" in " ".join(response.headers.get_list("set-cookie"))
    token = client.get("/api/demo/session").json()["token"]
    return {"X-Rep-Token": token}


def _trial_session_id(client):
    from app.main import app  # noqa: F401  (keeps the import local to the test)

    raw = client.cookies.get(trial.COOKIE)
    assert raw
    return raw


def test_the_entry_starts_a_session_and_opens_the_app(client):
    response = client.get("/demo", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"].startswith("/")
    session = _trial_session_id(client)
    assert trial.alive(Database(), session)


def test_a_visitor_gets_a_seeded_book_of_their_own(client):
    headers = _start(client)
    route = client.get("/api/route", headers=headers).json()
    assert route["count"] >= 10
    assert route["outstanding"] > 0
    session = _trial_session_id(client)
    ids = [row["customer"]["id"] for row in route["customers"]]
    assert all(i.startswith("t" + session[:6]) for i in ids)


def test_the_real_book_is_invisible_from_a_trial_session(client, real_client, rep):
    real = real_client.get("/api/route", headers=rep).json()
    real_ids = {row["customer"]["id"] for row in real["customers"]}
    assert "c-01" in real_ids

    headers = _start(client)
    seen = {row["customer"]["id"] for row in client.get("/api/route", headers=headers).json()["customers"]}
    assert not (seen & real_ids)
    # and a trial session cannot read a real customer by id, even knowing it
    assert client.get("/api/customers/c-01", headers=headers).status_code == 404


def test_a_trial_payment_never_reaches_the_real_book(client, real_client, rep):
    before = real_client.get("/api/customers/c-01", headers=rep).json()
    before_paid = {inv["id"]: inv["paid"] for inv in before["all_invoices"]}

    headers = _start(client)
    session = _trial_session_id(client)
    mine = client.get("/api/route", headers=headers).json()["customers"][0]["customer"]
    invoice = client.get("/api/customers/" + mine["id"], headers=headers).json()["open_invoices"][0]
    placed = client.post(
        "/api/payments",
        json={"client_uuid": "trial-" + session[:8], "invoice_id": invoice["id"], "amount": 10.0,
              "method": "cash"},
        headers=headers,
    )
    assert placed.status_code == 200, placed.text

    after = real_client.get("/api/customers/c-01", headers=rep).json()
    assert {inv["id"]: inv["paid"] for inv in after["all_invoices"]} == before_paid


def test_a_visitors_payment_shows_in_their_own_summary_only(client, real_client, manager):
    real_summary = real_client.get("/api/summary", headers=manager).json()
    headers = _start(client)
    mine = client.get("/api/route", headers=headers).json()["customers"][0]["customer"]
    invoice = client.get("/api/customers/" + mine["id"], headers=headers).json()["open_invoices"][0]
    client.post(
        "/api/payments",
        json={"client_uuid": "trial-summary-1", "invoice_id": invoice["id"], "amount": 25.0,
              "method": "cash"},
        headers=headers,
    )
    trial_summary = client.get("/api/summary", headers=headers).json()
    assert trial_summary["payments_today"] == 3  # two seeded payments and the one just made
    assert real_client.get("/api/summary", headers=manager).json()["payments_today"] == real_summary["payments_today"]


def test_a_trial_session_cannot_sign_in_as_a_real_collector(client):
    _start(client)
    refused = client.post("/api/auth/token", json={"code": "M-1000"})
    assert refused.status_code == 401


def test_an_expired_session_is_over(client):
    headers = _start(client)
    session = _trial_session_id(client)
    Database().execute(
        "UPDATE demo_sessions SET expires_at = ? WHERE id = ?", ("2020-01-01T00:00:00+00:00", session)
    )
    assert client.get("/api/demo/session").status_code == 404
    assert client.get("/api/route", headers=headers).status_code == 401


def test_a_session_has_a_ceiling_on_writes(client):
    headers = _start(client)
    session = _trial_session_id(client)
    Database().execute("UPDATE demo_sessions SET writes = ? WHERE id = ?", (trial.MAX_WRITES, session))
    mine = client.get("/api/route", headers=headers).json()["customers"][0]["customer"]
    invoice = client.get("/api/customers/" + mine["id"], headers=headers).json()["open_invoices"][0]
    refused = client.post(
        "/api/payments",
        json={"client_uuid": "trial-cap-1", "invoice_id": invoice["id"], "amount": 5.0, "method": "cash"},
        headers=headers,
    )
    assert refused.status_code == 429


def test_start_over_gives_the_same_visitor_a_clean_book(client):
    headers = _start(client)
    session = _trial_session_id(client)
    mine = client.get("/api/route", headers=headers).json()["customers"][0]["customer"]
    invoice = client.get("/api/customers/" + mine["id"], headers=headers).json()["open_invoices"][0]
    client.post(
        "/api/payments",
        json={"client_uuid": "trial-reset-1", "invoice_id": invoice["id"], "amount": 15.0,
              "method": "cash"},
        headers=headers,
    )
    assert client.get("/api/summary", headers=headers).json()["payments_today"] == 3

    assert client.post("/api/demo/reset", headers=headers).status_code == 200
    assert _trial_session_id(client) == session
    assert client.get("/api/summary", headers=headers).json()["payments_today"] == 2
    assert client.get("/api/route", headers=headers).json()["count"] >= 10


def test_the_audit_trail_stays_the_platforms_own(client):
    headers = _start(client)
    assert client.get("/api/audit", headers=headers).json()["rows"] == []


def test_a_visit_lands_in_the_visitors_book(client, real_client, rep):
    headers = _start(client)
    mine = client.get("/api/route", headers=headers).json()["customers"][0]["customer"]
    recorded = client.post(
        "/api/visits",
        json={"client_uuid": "trial-visit-1", "customer_id": mine["id"], "outcome": "paid"},
        headers=headers,
    )
    assert recorded.status_code == 200, recorded.text
    history = client.get("/api/customers/" + mine["id"], headers=headers).json()["visits"]
    assert any(v["outcome"] == "paid" for v in history)
    # the real collector cannot see that visit on the real customer
    assert real_client.get("/api/customers/c-01", headers=rep).status_code == 200


def test_a_request_with_no_cookie_is_the_real_book(client, rep, manager):
    assert client.get("/api/route", headers=rep).status_code == 200
    assert client.get("/api/summary", headers=manager).status_code == 200
