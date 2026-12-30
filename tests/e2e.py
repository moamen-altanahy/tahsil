"""A walkthrough against a running server, in the order a rep does it on a phone.

    BASE_URL=http://127.0.0.1:3000 python tests/e2e.py

Prints one line per check and ends with "RESULT: N passed, M failed", which the status writer reads.
"""
import json
import os
import sys
import urllib.error
import urllib.request
import uuid

BASE = os.environ.get("BASE_URL", "http://127.0.0.1:3000").rstrip("/")
PASSED = 0
FAILED = 0


def check(name, condition, detail=""):
    global PASSED, FAILED
    if condition:
        PASSED += 1
        print("  PASS", name)
    else:
        FAILED += 1
        print("  FAIL", name, detail)


def call(method, path, body=None, token=None, expect=200):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method)
    if data:
        req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("X-Rep-Token", token)
    try:
        with urllib.request.urlopen(req, timeout=20) as res:
            raw = res.read().decode()
            return res.status, (json.loads(raw) if raw.startswith(("{", "[")) else raw)
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode()
        try:
            return exc.code, json.loads(raw)
        except Exception:  # noqa: BLE001
            return exc.code, raw


def main():
    print("== 1. the app shell")
    status, html = call("GET", "/")
    check("the shell answers 200", status == 200)
    # The shell opens in English; the Arabic it was written in is still served behind the switch.
    check("the shell opens in English and still carries the Arabic",
          isinstance(html, str) and 'dir="ltr"' in html and "btn-lang" in html and "تسجيل الدخول" in html)
    status, manifest = call("GET", "/manifest.webmanifest")
    check("the manifest makes it installable", status == 200 and manifest.get("display") == "standalone")
    status, _ = call("GET", "/sw.js")
    check("the service worker is served", status == 200)

    print("== 2. health")
    status, health = call("GET", "/api/health")
    check("health is ok", status == 200 and health.get("status") == "ok")
    check("health names the database", bool(health.get("database_host")))

    print("== 3. sign in")
    status, token_body = call("POST", "/api/auth/token", {"code": "R-1042"})
    check("a rep signs in with a code", status == 200 and token_body.get("token") == "tok-rep-1042")
    token = token_body.get("token")
    status, _ = call("POST", "/api/auth/token", {"code": "WRONG"})
    check("a wrong code is refused", status == 401)

    print("== 4. the route")
    status, route = call("GET", "/api/route", token=token)
    check("the route comes back", status == 200 and route.get("count", 0) > 0)
    priorities = [row["priority"] for row in route.get("customers", [])]
    check("the route is ordered worst first", priorities == sorted(priorities, reverse=True))

    print("== 5. one customer")
    customer_id = route["customers"][0]["customer"]["id"]
    status, detail = call("GET", "/api/customers/" + customer_id, token=token)
    check("the customer opens with its invoices", status == 200 and detail.get("open_invoices"))
    invoice = detail["open_invoices"][0]

    print("== 6. recording money")
    client_uuid = uuid.uuid4().hex
    payload = {"client_uuid": client_uuid, "invoice_id": invoice["id"], "amount": 10.0, "method": "cash",
               "note": "e2e", "captured_at": "2026-06-01"}
    status, paid = call("POST", "/api/payments", payload, token=token)
    check("a payment is accepted", status == 200 and paid.get("ok"))
    status, again = call("POST", "/api/payments", payload, token=token)
    check("the retry is the same payment, not a second one", status == 200 and again.get("duplicate") is True)
    status, receipt = call("GET", "/api/receipt/" + client_uuid, token=token)
    check("the receipt is readable", status == 200 and invoice["number"] in receipt)

    print("== 7. a visit and a refusal")
    status, visit = call("POST", "/api/visits", {"client_uuid": uuid.uuid4().hex, "customer_id": customer_id,
                                                 "outcome": "promised", "note": "e2e"}, token=token)
    check("a visit is recorded", status == 200 and visit.get("ok"))
    status, refused = call("POST", "/api/payments", {"client_uuid": uuid.uuid4().hex, "invoice_id": invoice["id"],
                                                     "amount": 10 ** 6, "method": "cash"}, token=token)
    check("an overpayment is refused", status == 400)

    print("== 8. the manager")
    status, manager = call("POST", "/api/auth/token", {"code": "M-1000"})
    mtoken = manager.get("token")
    status, summary = call("GET", "/api/summary", token=mtoken)
    check("the summary adds up", status == 200 and "collected_today" in summary and "worst_debtors" in summary)
    status, _ = call("GET", "/api/summary", token=token)
    check("a collector cannot read the summary", status == 403)
    status, audit = call("GET", "/api/audit?limit=5", token=mtoken)
    check("the audit log names the actor", status == 200 and audit["rows"] and audit["rows"][0].get("actor"))

    print("== 9. the status page")
    status, page = call("GET", "/status")
    check("the status page renders", status == 200)
    status, numbers = call("GET", "/api/status")
    check("the status numbers come from the API", status == 200 and "axes" in numbers)

    print()
    print("RESULT: %d passed, %d failed" % (PASSED, FAILED))
    return 0 if FAILED == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
