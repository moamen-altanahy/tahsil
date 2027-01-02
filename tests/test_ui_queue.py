"""The offline queue, checked where it broke.

The queue store keeps its key inside the record (`keyPath: 'client_uuid'`), so a put that also
passes a key throws and the payment is lost with no error on screen. These tests read the shipped
JavaScript and hold the two sides of that contract together: the store's key mode, and how the page
writes to it. A browser is the only place to see the throw, so the assertions are on the code that
decides it.

The app's client script is TypeScript now (ui/src/app.ts), compiled to ui/dist/app.js and inlined
into the page by app/ui.py. These tests read the compiled file, which is the code the phone runs,
and check that the page inlines that same file rather than a copy. Patterns allow either quote
style, because the compiler picks them; what must not change is the key the store and the writer
agree on.
"""
import re
from pathlib import Path

from app import ui

SCRIPT = (Path(__file__).resolve().parents[1] / "ui" / "dist" / "app.js").read_text(encoding="utf-8")


def _fn(name, source=None):
    """The body of one JS function, from its declaration to its closing brace."""
    source = SCRIPT if source is None else source
    start = source.index("function " + name + "(")
    depth = 0
    for i in range(start, len(source)):
        if source[i] == "{":
            depth += 1
        elif source[i] == "}":
            depth -= 1
            if depth == 0:
                return source[start:i + 1]
    raise AssertionError("unterminated function " + name)


def test_the_page_inlines_the_compiled_script():
    # the tested file has to be the one the browser gets: no placeholder left, and the page carries
    # the compiled body
    assert '<script id="app-script"></script>' not in ui.PAGE
    marker = "function openDb("
    assert marker in SCRIPT and marker in ui.PAGE


def test_queue_store_carries_its_own_key():
    assert re.search(r"createObjectStore\([\"']queue[\"'],\s*\{\s*keyPath:\s*[\"']client_uuid[\"']\s*\}\)", SCRIPT)
    # the cache store has no key path, so it must still take an explicit key
    assert re.search(r"createObjectStore\([\"']cache[\"']\)", SCRIPT)


def test_idb_put_respects_the_key_mode_of_the_store():
    body = _fn("idbPut")
    assert "os.keyPath" in body and "os.put(value)" in body and "os.put(value, key)" in body
    assert ".put(value, key)" not in body.replace("os.put(value, key)", "")


def test_queued_payment_carries_the_key_the_store_uses():
    body = _fn("sendOrQueue")
    # the record's client_uuid comes from the payload, so the store's key and the queued record agree
    assert re.search(r"client_uuid:\s*(String\()?payload\.client_uuid", body)
    assert re.search(r"idbPut\([\"']queue[\"'], record", body)


def test_a_synced_record_is_deleted_by_the_same_key():
    body = _fn("syncNow")
    assert re.search(r"idbDel\([\"']queue[\"'], record\.client_uuid", body)


def test_the_queue_is_flushed_when_the_signal_returns():
    assert re.search(r"addEventListener\([\"']online[\"']", SCRIPT)
    assert "syncNow()" in SCRIPT
