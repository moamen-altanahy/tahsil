# Runbook

## Deploy

1. Push to `main`. CI runs the tests, the walkthrough, the load test and the restore drill, then
   writes `status.json` to the `status` branch (no deployment spent on numbers).
2. Vercel builds the project from `main`; `api/index.py` is the single function.
3. Check `GET /api/health` on the live domain: `status: ok`, a `database_host`, and the commit.
4. The staging project (tahsil-staging) tracks `main` and builds the same commit against its own Neon
database, so a change can be tried on a copy of the book before it reaches the real one.

## The database

`python -m app.seed` is idempotent: it upserts by id, so running it twice leaves the same book. On a
new database it creates the schema first.

## When something is wrong

- **`/api/health` answers 503.** The database is unreachable. Read the `error` field; check the Neon
  project and the `DATABASE_URL` on the project. The app refuses to fall back to SQLite on Vercel, so
  a missing variable is a loud failure, not a silent one.
- **A rep cannot sign in.** Their code is wrong or `active = 0` in `reps`. Set it back to 1; the audit
  log keeps the history either way.
- **A payment is in the queue and will not leave.** Read the refusal shown in the app. A 400 saying
  the amount is more than the invoice still owes means the balance moved on the server (someone else
  collected); the rep re-reads the invoice. A 401 means the token was revoked.
- **A payment was recorded twice.** It cannot be: `client_uuid` is unique. If two payments look the
  same they are two entries with two uuids, and the audit log names who sent each.

## Backup and restore

CI runs `scripts/backup-restore-drill.mjs` on every push: dump, restore into a scratch database,
compare every table's row count, drop the scratch. A backup that has never been restored is not a
backup. On Neon, point-in-time restore is available per branch in the console.

## Limits worth knowing

- The per-instance timing window resets when a serverless instance is recycled; the status page says
  how many requests the p95 covers.
- The write budget is per instance and per client IP (240 writes an hour). A very large team would
  need a shared counter; this app does not have one.
