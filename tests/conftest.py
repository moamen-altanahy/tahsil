"""The suite runs the app the way a deployment does, against a database seeded with the demo book.

Every run gets its own SQLite file: a suite that reuses a file left behind by an earlier run passes
on our machine and fails in a fresh checkout, which is the worst kind of test.
"""
import os
import tempfile

os.environ.setdefault("SQLITE_PATH", os.path.join(tempfile.mkdtemp(prefix="tahsil-tests-"), "suite.db"))

import pytest  # noqa: E402

REP_TOKEN = "tok-rep-1042"
MANAGER_TOKEN = "tok-manager-0001"


@pytest.fixture(scope="session", autouse=True)
def _seeded_database():
    from app.db import Database
    from app.seed import seed

    seed(Database())
    yield


@pytest.fixture(autouse=True)
def _fresh_write_budget():
    """One test spending the write budget must not starve the tests after it."""
    from app import main as app_main

    limiter = getattr(app_main, "_WRITE_LIMITER", None)
    if limiter is not None and hasattr(limiter, "hits"):
        limiter.hits.clear()
    yield


@pytest.fixture()
def client():
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as c:
        yield c


@pytest.fixture()
def rep():
    return {"X-Rep-Token": REP_TOKEN}


@pytest.fixture()
def manager():
    return {"X-Rep-Token": MANAGER_TOKEN}
