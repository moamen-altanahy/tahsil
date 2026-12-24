"""The offline queue, checked where it broke.

The queue store keeps its key inside the record (`keyPath: 'client_uuid'`), so a put that also
passes a key throws and the payment is lost with no error on screen. These tests read the shipped
JavaScript and hold the two sides of that contract together: the store's key mode, and how the page
writes to it. A browser is the only place to see the throw, so the assertions are on the code that
decides it.
"""
import re

from app import ui


def _fn(name, source=None):
    """The body of one JS function, from its declaration to its closing brace."""
    source = ui.PAGE if source is None else source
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


def test_queue_store_carries_its_own_key():
    assert "createObjectStore('queue', { keyPath: 'client_uuid' })" in ui.PAGE
    # the cache store has no key path, so it must still take an explicit key
    assert "createObjectStore('cache')" in ui.PAGE


def test_idb_put_respects_the_key_mode_of_the_store():
    body = _fn("idbPut")
    assert "os.keyPath" in body and "os.put(value)" in body and "os.put(value, key)" in body
    assert ".put(value, key)" not in body.replace("os.put(value, key)", "")


def test_queued_payment_carries_the_key_the_store_uses():
    body = _fn("sendOrQueue")
    assert re.search(r"const record = \{[^}]*client_uuid: payload\.client_uuid", body)
    assert "idbPut('queue', record" in body


def test_a_synced_record_is_deleted_by_the_same_key():
    body = _fn("syncNow")
    assert "idbDel('queue', record.client_uuid" in body


def test_the_queue_is_flushed_when_the_signal_returns():
    assert "addEventListener('online'" in ui.PAGE
    assert "syncNow()" in ui.PAGE
