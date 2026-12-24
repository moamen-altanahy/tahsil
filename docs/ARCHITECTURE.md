# Architecture

```
phone (app/ui.py: one page + service worker)
   |  fetch with X-Rep-Token
   v
FastAPI on Vercel (app/main.py)
   |  app/logic.py  (aging, money, receipts: pure functions)
   v
app/db.py  ->  Postgres (Neon) in production, SQLite in a local run
```

## The phone

One HTML document, no framework, no build step. It has to download fast on a bad line and it has to
run from the cache when there is no line at all.

- **Shell cache.** The service worker keeps `/`, the manifest and the icon, so a cold start with no
  network still opens the app.
- **Data cache.** The last `/api/route` and the last customer page are cached, so the rep can read
  them in a basement. The page says when it is showing a cached copy.
- **Queue.** A payment or a visit is written to IndexedDB first. If the POST succeeds it leaves the
  queue; if the network is down it stays, with a badge in the header. `online` and a manual button
  both flush it, and where the browser supports Background Sync the worker wakes the page to flush.
- **Camera and location.** The receipt photo is taken with an input that opens the camera, resized on
  the phone to 900 px and JPEG-compressed before it is sent, so a photo is tens of kilobytes, not
  megabytes. The location is read once per customer and attached to the payment; if the rep refuses
  it, the payment is still recorded, without coordinates.

## The API

| Route | Who | What |
|---|---|---|
| POST /api/auth/token | anyone with a code | exchanges the rep code for the token the phone keeps |
| GET /api/route | rep | every customer with money outstanding, worst first |
| GET /api/customers/{id} | rep | the customer, the open invoices, the last payments and visits |
| POST /api/payments | rep | records a payment; idempotent on client_uuid |
| POST /api/visits | rep | records a visit that did not produce money |
| GET /api/receipt/{client_uuid} | rep | the receipt text to share with the customer |
| GET /api/summary | manager | collected today by method, buckets, worst debtors, per-rep totals |
| GET /api/audit | manager | who did what, from which IP, under which request id |
| GET /api/health | anyone | opens the database and counts rows |
| GET /api/status | anyone | the numbers behind the status page |

## The database

`reps`, `customers`, `invoices`, `payments`, `visits`, plus the kit's `audit_log` and `errors`.
Indexes: `invoices(customer_id, due_on)`, `invoices(due_on)`, `payments(customer_id, recorded_at)`,
`payments(rep_id, recorded_at)`, `visits(customer_id, at)`. `payments.client_uuid` and
`visits.client_uuid` are unique, which is what makes a retry safe.

A payment and the invoice's new `paid` value are written inside one transaction, so a failure between
them cannot leave money recorded against an unchanged balance.

## Why serverless fits and where it does not

The app is read-mostly with short writes, which suits a serverless function. The cost is that the
per-instance timing window in `app/perf.py` starts empty on a cold instance; the status page says how
many requests the p95 is based on rather than presenting it as a global number. Background sync is
the phone's, not the server's, so there is no worker fleet to run.
