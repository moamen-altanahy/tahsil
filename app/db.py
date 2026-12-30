"""Tiny database layer: Postgres in production, SQLite for local dev and tests.

The same SQL is written with `?` placeholders; on Postgres they are rewritten to `%s`.
Every query returns plain dicts so the logic layer never touches a driver object.
"""
import os
import sqlite3
from contextlib import contextmanager


class Database:
    def __init__(self, url=None, sqlite_path=None):
        self.url = url if url is not None else os.environ.get("DATABASE_URL", "")
        self.pg = self.url.startswith(("postgres://", "postgresql://"))
        self.sqlite_path = sqlite_path or os.environ.get("SQLITE_PATH", "tahsil.db")
        # A deployed instance without a database is an app reading a file that is not there.
        if not self.pg and not sqlite_path and not os.environ.get("SQLITE_PATH") and (
            os.environ.get("VERCEL") or os.environ.get("VERCEL_ENV")
        ):
            raise RuntimeError("DATABASE_URL is required on Vercel; refusing to fall back to SQLite")

    def _connect(self):
        if self.pg:
            import psycopg
            from psycopg.rows import dict_row

            return psycopg.connect(self.url, row_factory=dict_row, connect_timeout=15)
        con = sqlite3.connect(self.sqlite_path)
        con.row_factory = sqlite3.Row
        return con

    def _sql(self, sql):
        if self.pg:
            return sql.replace("?", "%s")
        # A trial session and the real book are told apart by `demo_id IS NOT DISTINCT FROM ?`, which
        # SQLite only learned in 3.39; `IS` is the same comparison there and has always been there.
        return sql.replace("IS NOT DISTINCT FROM ?", "IS ?")

    def query(self, sql, params=()):
        con = self._connect()
        try:
            cur = con.cursor()
            cur.execute(self._sql(sql), params)
            if cur.description is None:
                con.commit()
                return []
            return [dict(row) for row in cur.fetchall()]
        finally:
            con.close()

    def execute(self, sql, params=()):
        con = self._connect()
        try:
            cur = con.cursor()
            cur.execute(self._sql(sql), params)
            con.commit()
        finally:
            con.close()

    @contextmanager
    def transaction(self):
        """One connection, committed at the end or rolled back on any error."""
        con = self._connect()
        try:
            yield _Tx(con, self._sql)
            con.commit()
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()

    def executemany(self, sql, rows):
        rows = list(rows)
        if not rows:
            return
        con = self._connect()
        try:
            cur = con.cursor()
            cur.executemany(self._sql(sql), rows)
            con.commit()
        finally:
            con.close()


SCHEMA = [
    # A rep is the person holding the phone: a code to sign in, a role, and an active flag so
    # someone who leaves stops collecting without their rows disappearing from the audit trail.
    """CREATE TABLE IF NOT EXISTS reps (
        id TEXT PRIMARY KEY,
        code TEXT NOT NULL UNIQUE,
        token TEXT NOT NULL UNIQUE,
        name TEXT NOT NULL,
        phone TEXT,
        role TEXT NOT NULL DEFAULT 'collector',
        active INTEGER NOT NULL DEFAULT 1,
        demo_id TEXT
    )""",
    """CREATE TABLE IF NOT EXISTS customers (
        id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        phone TEXT,
        area TEXT,
        lat REAL,
        lon REAL,
        terms_days INTEGER NOT NULL DEFAULT 30,
        demo_id TEXT
    )""",
    """CREATE TABLE IF NOT EXISTS invoices (
        id TEXT PRIMARY KEY,
        customer_id TEXT NOT NULL,
        number TEXT NOT NULL,
        issued_on TEXT NOT NULL,
        due_on TEXT NOT NULL,
        total REAL NOT NULL,
        paid REAL NOT NULL DEFAULT 0,
        demo_id TEXT
    )""",
    # client_uuid is what the phone generates once per payment, so a retry after a dropped
    # connection lands on the same row instead of collecting the money twice.
    """CREATE TABLE IF NOT EXISTS payments (
        id TEXT PRIMARY KEY,
        client_uuid TEXT NOT NULL UNIQUE,
        invoice_id TEXT NOT NULL,
        customer_id TEXT NOT NULL,
        rep_id TEXT NOT NULL,
        amount REAL NOT NULL,
        method TEXT NOT NULL,
        note TEXT,
        photo TEXT,
        lat REAL,
        lon REAL,
        captured_at TEXT,
        recorded_at TEXT NOT NULL,
        device TEXT,
        demo_id TEXT
    )""",
    """CREATE TABLE IF NOT EXISTS visits (
        id TEXT PRIMARY KEY,
        client_uuid TEXT NOT NULL UNIQUE,
        customer_id TEXT NOT NULL,
        rep_id TEXT NOT NULL,
        outcome TEXT NOT NULL,
        note TEXT,
        lat REAL,
        lon REAL,
        at TEXT NOT NULL,
        recorded_at TEXT NOT NULL,
        demo_id TEXT
    )""",
    """CREATE INDEX IF NOT EXISTS invoices_customer_idx ON invoices (customer_id, due_on)""",
    """CREATE INDEX IF NOT EXISTS invoices_due_idx ON invoices (due_on)""",
    """CREATE INDEX IF NOT EXISTS payments_customer_idx ON payments (customer_id, recorded_at)""",
    """CREATE INDEX IF NOT EXISTS payments_rep_idx ON payments (rep_id, recorded_at)""",
    """CREATE INDEX IF NOT EXISTS visits_customer_idx ON visits (customer_id, at)""",
    # A trial session: the id a visitor's cookie carries, when it expires, and how many writes it
    # has spent. app/demo.py owns every row here.
    """CREATE TABLE IF NOT EXISTS demo_sessions (
        id TEXT PRIMARY KEY,
        created_at TEXT NOT NULL,
        expires_at TEXT NOT NULL,
        writes INTEGER NOT NULL DEFAULT 0
    )""",
]


def init_db(db):
    for statement in SCHEMA:
        db.execute(statement)
    _ensure_demo_columns(db)


# The trial book added a `demo_id` to five tables that already existed in a deployed database.
# `CREATE TABLE IF NOT EXISTS` leaves an existing table alone, so the column never appeared there
# and the live app answered 503 with `column "demo_id" does not exist`. This is the same repair
# every start now makes, idempotently, on both engines.
DEMO_TABLES = ("reps", "customers", "invoices", "payments", "visits")


def _ensure_demo_columns(db):
    for table in DEMO_TABLES:
        if getattr(db, "pg", False):
            db.execute(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS demo_id TEXT")
            continue
        columns = [row["name"] for row in db.query(f"PRAGMA table_info({table})")]
        if "demo_id" not in columns:
            db.execute(f"ALTER TABLE {table} ADD COLUMN demo_id TEXT")


class _Tx:
    def __init__(self, con, sql):
        self.con = con
        self._sql = sql

    def execute(self, sql, params=()):
        cur = self.con.cursor()
        cur.execute(self._sql(sql), params)
        return cur
