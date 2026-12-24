"""Against a real Postgres: the schema, the transaction around a payment, and the indexes the
route query needs. Skipped without DATABASE_URL, which is what the local run does."""
import os
import uuid

import pytest

pytestmark = pytest.mark.integration

DB_URL = os.environ.get("DATABASE_URL", "")
needs_pg = pytest.mark.skipif(not DB_URL.startswith("postgres"), reason="needs a real Postgres in DATABASE_URL")


@needs_pg
def test_the_schema_and_the_seed_load_into_postgres():
    from app.db import Database
    from app.seed import seed

    db = Database(DB_URL)
    counts = seed(db)
    assert counts["customers"] >= 12
    assert counts["invoices"] >= 15
    engine = db.query("SELECT version() AS v")[0]["v"]
    assert "PostgreSQL" in engine


@needs_pg
def test_seeding_twice_does_not_double_the_book():
    from app.db import Database
    from app.seed import seed

    db = Database(DB_URL)
    first = seed(db)
    second = seed(db)
    assert first["invoices"] == second["invoices"]
    assert first["customers"] == second["customers"]


@needs_pg
def test_a_payment_is_written_once_and_the_balance_moves_in_one_transaction():
    from app.db import Database
    from app.seed import seed

    db = Database(DB_URL)
    seed(db)
    invoice = db.query("SELECT * FROM invoices WHERE paid < total ORDER BY due_on LIMIT 1")[0]
    before = float(invoice["paid"])
    client_uuid = "integration-" + uuid.uuid4().hex

    with db.transaction() as tx:
        tx.execute(
            "INSERT INTO payments (id, client_uuid, invoice_id, customer_id, rep_id, amount, method, recorded_at)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (uuid.uuid4().hex[:16], client_uuid, invoice["id"], invoice["customer_id"], "r1042", 10.0, "cash",
             "2026-06-01T10:00:00+00:00"),
        )
        tx.execute("UPDATE invoices SET paid = paid + ? WHERE id = ?", (10.0, invoice["id"]))

    after = db.query("SELECT paid FROM invoices WHERE id = ?", (invoice["id"],))[0]["paid"]
    assert round(float(after), 2) == round(before + 10.0, 2)

    # the unique constraint is what stops a retry collecting twice, so it has to exist in Postgres
    with pytest.raises(Exception):
        db.execute(
            "INSERT INTO payments (id, client_uuid, invoice_id, customer_id, rep_id, amount, method, recorded_at)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (uuid.uuid4().hex[:16], client_uuid, invoice["id"], invoice["customer_id"], "r1042", 10.0, "cash",
             "2026-06-01T10:00:00+00:00"),
        )
    db.execute("DELETE FROM payments WHERE client_uuid = ?", (client_uuid,))
    db.execute("UPDATE invoices SET paid = ? WHERE id = ?", (before, invoice["id"]))


@needs_pg
def test_the_route_query_has_the_index_it_needs():
    from app.db import Database

    db = Database(DB_URL)
    indexes = {row["indexname"] for row in db.query("SELECT indexname FROM pg_indexes WHERE schemaname = 'public'")}
    assert {"invoices_customer_idx", "invoices_due_idx", "payments_customer_idx", "payments_rep_idx"} <= indexes
