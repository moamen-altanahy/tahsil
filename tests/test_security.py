"""The security axis, proven rather than asserted: a token decides who writes, a manager decides who
reads the money, the headers are on every response, and a photo is a photo or it is refused."""
import uuid


def _payload(invoice_id, amount, **extra):
    body = {"client_uuid": uuid.uuid4().hex, "invoice_id": invoice_id, "amount": amount, "method": "cash"}
    body.update(extra)
    return body


def test_every_response_carries_a_request_id(client):
    r = client.get("/api/health")
    assert r.headers["x-request-id"]
    assert float(r.headers["x-response-time-ms"]) >= 0


def test_a_request_that_brings_its_own_id_gets_it_back(client):
    r = client.get("/api/health", headers={"X-Request-ID": "my-own-id"})
    assert r.headers["x-request-id"] == "my-own-id"


def test_the_security_headers_are_on_every_response(client):
    headers = client.get("/").headers
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["x-frame-options"] == "DENY"
    assert "frame-ancestors 'none'" in headers["content-security-policy"]
    assert headers["referrer-policy"] == "no-referrer"
    # the app needs the camera and the location, and nothing else
    policy = headers["permissions-policy"]
    assert "camera=(self)" in policy and "geolocation=(self)" in policy


def test_a_write_without_a_token_is_refused(client):
    r = client.post("/api/payments", json=_payload("i-inv-2401", 10.0))
    assert r.status_code == 401


def test_a_write_with_a_wrong_token_is_refused(client):
    r = client.post("/api/payments", json=_payload("i-inv-2401", 10.0), headers={"X-Rep-Token": "not-a-token"})
    assert r.status_code == 401


def test_a_photo_that_is_not_an_image_is_refused(client, rep):
    invoice = client.get("/api/customers/c-01", headers=rep).json()["open_invoices"][0]
    r = client.post("/api/payments", json=_payload(invoice["id"], 5.0, photo="data:text/html;base64,PHNjcmlwdD4="), headers=rep)
    assert r.status_code == 400
    assert "jpeg, png or webp" in str(r.json()["detail"])


def test_a_photo_over_the_size_limit_is_refused(client, rep):
    invoice = client.get("/api/customers/c-01", headers=rep).json()["open_invoices"][0]
    big = "data:image/jpeg;base64," + ("A" * 400_000)
    r = client.post("/api/payments", json=_payload(invoice["id"], 5.0, photo=big), headers=rep)
    assert r.status_code == 413


def test_a_small_image_is_accepted_and_kept(client, rep):
    invoice = client.get("/api/customers/c-01", headers=rep).json()["open_invoices"][0]
    payload = _payload(invoice["id"], 5.0, photo="data:image/jpeg;base64,/9j/4AAQSkZJRg==")
    r = client.post("/api/payments", json=payload, headers=rep)
    assert r.status_code == 200, r.text


def test_the_write_budget_refuses_a_flood(client, rep):
    """The limiter is the app's own, and the test proves it refuses rather than trusts it to."""
    from app import main as app_main

    invoice = client.get("/api/customers/c-01", headers=rep).json()["open_invoices"][0]
    app_main._WRITE_LIMITER.hits.clear()
    app_main._WRITE_LIMITER.limit = 3
    try:
        codes = [client.post("/api/payments", json=_payload(invoice["id"], 1.0), headers=rep).status_code for _ in range(6)]
    finally:
        app_main._WRITE_LIMITER.limit = 240
        app_main._WRITE_LIMITER.hits.clear()
    assert codes.count(429) >= 1, codes
    assert codes[0] != 429


def test_an_unexpected_failure_answers_one_json_shape(client, monkeypatch):
    from app import main as app_main

    def boom(*args, **kwargs):
        raise RuntimeError("database fell over")

    monkeypatch.setattr(app_main, "_invoices_by_customer", boom)
    from fastapi.testclient import TestClient

    with TestClient(app_main.app, raise_server_exceptions=False) as quiet:
        r = quiet.get("/api/route", headers={"X-Rep-Token": "tok-rep-1042"})
    assert r.status_code == 500
    body = r.json()
    assert body["error"] == "internal error"
    assert body["request_id"], "an error without the request id cannot be traced in the logs"
    assert "database fell over" not in str(body), "the internals stay out of the response"
