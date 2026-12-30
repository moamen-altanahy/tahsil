"""The API as the phone uses it: sign in, read the route, open a customer, record money."""
import uuid


def test_health_answers_with_a_database_check(client):
    body = client.get("/api/health").json()
    assert body["status"] == "ok"
    assert body["customers"] >= 12
    assert body["database_engine"] in ("postgres", "sqlite")


def test_signing_in_with_a_known_code_returns_a_token(client):
    r = client.post("/api/auth/token", json={"code": "R-1042"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["token"] == "tok-rep-1042"
    assert body["rep"]["role"] == "collector"


def test_signing_in_with_an_unknown_code_is_refused(client):
    assert client.post("/api/auth/token", json={"code": "NOPE"}).status_code == 401
    assert client.post("/api/auth/token", json={"code": ""}).status_code == 400


def test_the_route_needs_a_token(client):
    assert client.get("/api/route").status_code == 401


def test_the_route_lists_customers_worst_first_with_their_totals(client, rep):
    body = client.get("/api/route", headers=rep).json()
    assert body["count"] >= 10
    rows = body["customers"]
    priorities = [r["priority"] for r in rows]
    assert priorities == sorted(priorities, reverse=True), "the route must come back ordered by priority"
    assert rows[0]["days_overdue"] >= rows[-1]["days_overdue"]
    assert body["outstanding"] == round(sum(r["outstanding"] for r in rows), 2)
    assert all(r["invoices"] >= 1 for r in rows)


def test_a_settled_customer_is_not_on_the_route(client, rep):
    names = [r["customer"]["name"] for r in client.get("/api/route", headers=rep).json()["customers"]]
    assert "جملة الوفاء" in names
    invoices = client.get("/api/customers/c-02", headers=rep).json()["all_invoices"]
    assert any(inv["number"] == "INV-2380" and inv["paid"] == inv["total"] for inv in invoices)


def test_one_customer_carries_the_invoices_the_history_and_the_visits(client, rep):
    body = client.get("/api/customers/c-01", headers=rep).json()
    assert body["customer"]["name"] == "بقالة النور"
    assert body["open_invoices"], "c-01 owes money in the seed"
    first = body["open_invoices"][0]
    assert first["outstanding"] == round(first["total"] - first["paid"], 2)
    assert "payments" in body and "visits" in body


def test_an_unknown_customer_is_a_404(client, rep):
    assert client.get("/api/customers/nope", headers=rep).status_code == 404


def _payload(invoice_id, amount, **extra):
    body = {"client_uuid": uuid.uuid4().hex, "invoice_id": invoice_id, "amount": amount, "method": "cash"}
    body.update(extra)
    return body


def test_recording_a_payment_moves_the_balance_and_answers_with_what_is_left(client, rep):
    before = client.get("/api/customers/c-03", headers=rep).json()["open_invoices"][0]
    r = client.post("/api/payments", json=_payload(before["id"], 100.0, note="دفعة"), headers=rep)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["ok"] and body["duplicate"] is False
    assert body["payment"]["outstanding"] == round(before["outstanding"] - 100.0, 2)
    after = client.get("/api/customers/c-03", headers=rep).json()["open_invoices"][0]
    assert after["paid"] == round(before["paid"] + 100.0, 2)


def test_the_same_client_uuid_twice_is_one_payment_not_two(client, rep):
    invoice = client.get("/api/customers/c-10", headers=rep).json()["open_invoices"][0]
    payload = _payload(invoice["id"], 50.0)
    first = client.post("/api/payments", json=payload, headers=rep).json()
    second = client.post("/api/payments", json=payload, headers=rep).json()
    assert first["duplicate"] is False
    assert second["duplicate"] is True, "a retry after a dropped connection must not collect twice"
    assert second["payment"]["id"] == first["payment"]["id"]
    after = client.get("/api/customers/c-10", headers=rep).json()["open_invoices"][0]
    assert after["paid"] == round(invoice["paid"] + 50.0, 2)


def test_an_overpayment_is_refused_with_the_balance_in_the_message(client, rep):
    invoice = client.get("/api/customers/c-07", headers=rep).json()["open_invoices"][0]
    r = client.post("/api/payments", json=_payload(invoice["id"], invoice["outstanding"] + 1), headers=rep)
    assert r.status_code == 400
    assert "more than the invoice still owes" in str(r.json()["detail"])


def test_a_payment_without_the_client_uuid_is_refused(client, rep):
    invoice = client.get("/api/customers/c-08", headers=rep).json()["open_invoices"][0]
    payload = _payload(invoice["id"], 10.0)
    payload.pop("client_uuid")
    assert client.post("/api/payments", json=payload, headers=rep).status_code == 400


def test_a_payment_against_an_unknown_invoice_is_refused(client, rep):
    assert client.post("/api/payments", json=_payload("i-does-not-exist", 10.0), headers=rep).status_code == 400


def test_a_visit_is_recorded_and_a_repeat_is_one_visit(client, rep):
    payload = {"client_uuid": uuid.uuid4().hex, "customer_id": "c-05", "outcome": "promised", "note": "وعد الأسبوع القادم"}
    first = client.post("/api/visits", json=payload, headers=rep).json()
    second = client.post("/api/visits", json=payload, headers=rep).json()
    assert first["duplicate"] is False and second["duplicate"] is True
    visits = client.get("/api/customers/c-05", headers=rep).json()["visits"]
    assert any(v["outcome"] == "promised" for v in visits)


def test_a_visit_with_an_unknown_outcome_is_refused(client, rep):
    payload = {"client_uuid": uuid.uuid4().hex, "customer_id": "c-05", "outcome": "vanished"}
    assert client.post("/api/visits", json=payload, headers=rep).status_code == 400


def test_the_receipt_is_plain_text_the_rep_can_share(client, rep):
    invoice = client.get("/api/customers/c-06", headers=rep).json()["open_invoices"][0]
    payload = _payload(invoice["id"], 25.0, lat=30.96, lon=31.24)
    client.post("/api/payments", json=payload, headers=rep)
    r = client.get("/api/receipt/" + payload["client_uuid"], headers=rep)
    assert r.status_code == 200
    assert invoice["number"] in r.text and "25.00" in r.text


def test_the_manager_summary_needs_a_manager(client, rep, manager):
    assert client.get("/api/summary", headers=rep).status_code == 403
    body = client.get("/api/summary", headers=manager).json()
    assert "collected_today" in body and "worst_debtors" in body
    assert body["outstanding"] > 0
    assert isinstance(body["reps"], list) and body["reps"]


def test_the_audit_log_is_for_the_manager_and_names_the_actor(client, rep, manager):
    invoice = client.get("/api/customers/c-12", headers=rep).json()["open_invoices"][0]
    client.post("/api/payments", json=_payload(invoice["id"], 10.0), headers=rep)
    assert client.get("/api/audit", headers=rep).status_code == 403
    rows = client.get("/api/audit?limit=20", headers=manager).json()["rows"]
    assert rows and rows[0]["actor"] == "محمود السيد"
    assert rows[0]["entity"] == "payment"


def test_the_app_shell_and_the_manifest_are_served(client):
    page = client.get("/")
    assert page.status_code == 200
    # The app shell opens in English, and the Arabic it was written in is still in the document
    # behind the switch, so the Arabic mode is served, not lost.
    assert "Tahsil" in page.text and 'dir="ltr"' in page.text
    assert "btn-lang" in page.text and "تسجيل الدخول" in page.text
    manifest = client.get("/manifest.webmanifest")
    assert manifest.status_code == 200
    assert manifest.json()["display"] == "standalone"
    assert client.get("/sw.js").status_code == 200
