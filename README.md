# Tahsil · تحصيل

A field-collection app for receivables. The rep opens it on a phone in the morning, gets the day's
route ordered by how late the money is and how much of it there is, and records cash or cheque
payments at the customer's counter: amount, method, a photo of the receipt from the camera, and the
GPS point where it happened. It keeps working with no signal, and syncs when the phone is back
online. The manager gets the day's collections by method, the worst debtors, and an audit trail.

- Live: https://tahsil-nine.vercel.app (app) · /demo (a trial session on the visitor's own book) · /walkthrough (the four-step tour) · /status (the nine sections)
- Staging: https://tahsil-staging.vercel.app - the same commit as production, on its own database
- API docs: /docs
- Sign in for a look: rep code `R-1042`, manager code `M-1000`

It is an installable web app (PWA), not a store binary: it installs to the home screen, runs offline,
uses the camera and the location, and syncs in the background. Nothing here pretends otherwise.

## Why it exists

A collector with a paper list collects what he remembers. A collector with this app collects what the
list says, in the order the list says, and the office knows the same minute the money moves. The
interesting part is not the screen, it is what happens when the network is not there: the payment is
written to the phone first and the server second, and the same payment can be retried without
collecting it twice.

## The nine things this project proves

| # | What | Where |
|---|------|-------|
| 1 | Real Postgres and a real API behind every number | `app/db.py`, `app/main.py` |
| 2 | Unit, API, integration and walkthrough tests with coverage | `tests/`, `/status` |
| 3 | CI that deploys itself, and a staging deployment on its own database (same commit, separate Neon project) | `.github/workflows/ci.yml`, staging URL in `/status` |
| 4 | Rep tokens, manager-only views, rate limit, audit log, image validation | `app/portfolio_kit.py`, `tests/test_security.py` |
| 5 | Indexes, a measured p95 from a load test, a per-instance timing window | `app/perf.py`, `scripts/load-test.mjs` |
| 6 | Structured logs, health with a database check, a restore drill | `app/portfolio_kit.py`, `scripts/backup-restore-drill.mjs` |
| 7 | Architecture, decisions, runbook, API docs, case study | `docs/` |
| 8 | A seeded book with every aging bucket and the cases that break naive code | `app/seed.py` |
| 9 | A walkthrough and a case study | `/demo` (a trial session), `/walkthrough`, `docs/CASE-STUDY.md` |

## Run it locally

```bash
pip install -r requirements.txt uvicorn pytest httpx
python -m app.seed                 # builds tahsil.db and loads the demo book
uvicorn app.main:app --port 3000   # http://127.0.0.1:3000
python -m pytest -q                # 46 tests, integration skipped without DATABASE_URL
BASE_URL=http://127.0.0.1:3000 python tests/e2e.py
```

With `DATABASE_URL=postgresql://...` the same code uses Postgres instead of SQLite; on Vercel a
missing `DATABASE_URL` is a hard error rather than a silent fallback to a file that is not there.

## The rules the app lives by

- The aging bucket decides the order of the route, the amount orders inside the bucket
  (`app/logic.py`, pinned by tests).
- A payment can never take an invoice below zero or above its total.
- `client_uuid` is generated once per payment on the phone; the database has a unique index on it, so
  a retry is the same payment.
- A rep sees the route and the customers; only a manager sees the money summary and the audit log.

## Layout

```
app/db.py            the database layer and the schema (SQLite locally, Postgres deployed)
app/logic.py         the money and aging rules, as pure functions
app/main.py          the API: auth, route, customer, payments, visits, receipts, summary, audit
app/ui.py            the phone app, the manifest, the service worker, the icon, /demo and /walkthrough
app/hardening.py     request id, security headers, one error shape, a write budget
app/perf.py          server-side timing, published at /api/status
app/portfolio_kit.py the status page, JSON logs, the error sink and the audit writer
app/seed.py          the demo book
tests/               unit, API, security, integration, walkthrough, status-writer tests
scripts/             status writer, load test, backup and restore drill
```
