# API

FastAPI serves the OpenAPI document at `/openapi.json` and a browsable page at `/docs`. This page is
the short version.

All app routes take the token the phone keeps: `X-Rep-Token: <token>`. A missing or unknown token is
`401`; a collector calling a manager route is `403`.

## POST /api/auth/token
`{"code": "R-1042"}` -> `{"token": "...", "rep": {"id": "...", "name": "...", "role": "collector"}}`

## GET /api/route
Every customer with money outstanding, ordered by aging bucket then amount.

```json
{"rep": {...}, "today": "2026-12-24", "count": 12, "outstanding": 401000.65,
 "customers": [{"customer": {"id": "c-11", "name": "مخازن الدلتا", "phone": "...", "area": "طنطا"},
                "invoices": 1, "outstanding": 62000.0, "oldest_due": "2026-08-16",
                "days_overdue": 130, "bucket": "90+", "priority": 500006200000}]}
```

## GET /api/customers/{id}
The customer, `open_invoices` (each with `outstanding`, `days_overdue`, `bucket`), `all_invoices`,
the last 20 `payments` and the last 10 `visits`.

## POST /api/payments

```json
{"client_uuid": "uuid generated once on the phone", "invoice_id": "i-inv-2401", "amount": 250.75,
 "method": "cash", "note": "optional", "photo": "data:image/jpeg;base64,...", "lat": 30.96,
 "lon": 31.24, "captured_at": "2026-12-24", "device": "optional"}
```

- `200 {"ok": true, "duplicate": false, "payment": {"id": "...", "amount": 250.75, "outstanding": 749.75, "settled": false}}`
- a repeat with the same `client_uuid`: `200 {"ok": true, "duplicate": true, ...}` and nothing is written
- `400` with the reasons when the amount is over the balance, the method is unknown, the uuid is
  missing, `captured_at` is in the future, or the photo is not a small jpeg/png/webp
- `413` when the photo is over 300 KB
- `429` when the client is over its write budget, with `Retry-After`

## POST /api/visits
`{"client_uuid": "...", "customer_id": "c-05", "outcome": "promised|refused|not_home|closed|paid", "note": "..."}`

## GET /api/receipt/{client_uuid}
Plain text, the same text the rep shares with the customer.

## GET /api/summary (manager)
`collected_today`, `payments_today`, `by_method`, `outstanding`, `open_invoices`, `buckets`,
`worst_debtors`, `reps`.

## GET /api/audit (manager)
`{"rows": [{"at": "...", "actor": "محمود السيد", "action": "create", "entity": "payment",
"entity_id": "...", "ip": "...", "request_id": "..."}]}`

## GET /api/health
`{"status": "ok", "customers": 12, "payments": 2, "database_engine": "postgres", "database_host":
"ep-...", "commit": "...", "branch": "main"}` and `503` with an `error` when the database is not there.

## GET /api/status
The numbers behind the status page: the axes, the last CI run's tests and coverage, the load test's
p95, the restore drill result, and the timing window this instance measured.
