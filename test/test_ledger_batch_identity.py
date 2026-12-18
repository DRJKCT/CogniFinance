"""Slice 4 #15: ledger posting identity and batch thread ownership.

The batch (begin/commit/rollback) is the sync server's atomic unit. Its
connection belongs to the thread that began it: a post from any other thread
must be refused with a clear message instead of joining the batch, and the
"reprocess held" button must run its own begin/post/commit on one worker
thread rather than letting the Qt UI thread own a batch.
"""
import threading

import pytest

from desktop_sync_server import SyncContext
from ledger import GeneralLedger, Transaction, TransactionLine, money
from protocol import DesktopLedger


def _fresh(path):
    gl = GeneralLedger(str(path), "00" * 32)
    assert gl.set_base_currency("CAD")[0]
    return gl


def _post(gl, date="2026-01-05", amount="10"):
    ok, msg = gl.record_transaction(
        date, "row",
        [("Groceries", amount, "0"), ("Checking Account", "0", amount)])
    assert ok, msg


def _lines(amount="10"):
    return [("Groceries", amount, "0"), ("Checking Account", "0", amount)]


def _on_thread(fn):
    """Run fn on a fresh thread; return {"value": ...} or {"error": exc}."""
    outcome = {}

    def run():
        try:
            outcome["value"] = fn()
        except BaseException as exc:  # noqa: BLE001 - re-raised in the test
            outcome["error"] = exc

    thread = threading.Thread(target=run)
    thread.start()
    thread.join()
    return outcome


def _capture(fn):
    try:
        fn()
    except BaseException as exc:  # noqa: BLE001 - asserted in the test
        return exc
    return None


_HELD_TX = {
    "transaction_id": "held-1",
    "date": "2026-01-07",
    "description": "Held coffee",
    "lines": [
        {"account": "Groceries", "type": "DEBIT", "amount": "12.00"},
        {"account": "Checking Account", "type": "CREDIT", "amount": "12.00"},
    ],
}


def _sync_context(gl, held):
    ctx = SyncContext.__new__(SyncContext)
    ctx.gl = gl
    ctx._state_lock = threading.Lock()
    ctx.held_transactions = dict(held)
    ctx.desktop_ledger = DesktopLedger()
    return ctx


def test_normal_post_exposes_its_id(tmp_path):
    gl = _fresh(tmp_path / "a.db")
    _post(gl)
    assert gl.last_posted_id == gl.get_last_transaction().id


def test_batch_post_exposes_its_id_before_commit(tmp_path):
    gl = _fresh(tmp_path / "b.db")
    gl.begin_transaction()
    try:
        _post(gl)
        new_id = gl.last_posted_id
        assert new_id is not None
        assert all(tx.id != new_id for tx in gl.transactions)
        gl.commit_transaction()
    finally:
        if gl._active_transaction_conn is not None:
            gl.rollback_transaction()
    assert any(tx.id == new_id for tx in gl.transactions)


def test_commit_from_another_thread_is_rejected(tmp_path):
    gl = _fresh(tmp_path / "c.db")
    gl.begin_transaction()
    errors = []

    def other():
        try:
            gl.commit_transaction()
        except RuntimeError as exc:
            errors.append(str(exc))

    thread = threading.Thread(target=other)
    thread.start()
    thread.join()
    assert errors
    gl.rollback_transaction()


def test_require_batch_connection_guards_owner(tmp_path):
    gl = _fresh(tmp_path / "d.db")
    with pytest.raises(RuntimeError):
        gl.require_batch_connection()

    gl.begin_transaction()
    try:
        assert gl.require_batch_connection() is gl.active_connection
    finally:
        gl.rollback_transaction()


def test_batch_context_commits_and_rolls_back(tmp_path):
    gl = _fresh(tmp_path / "e.db")

    with gl.batch():
        _post(gl)
        assert gl.transactions == []
    assert len(gl.transactions) == 1

    with pytest.raises(ValueError):
        with gl.batch():
            _post(gl)
            raise ValueError("boom")
    assert len(gl.transactions) == 1


# --- P2-2: a foreign thread may not post into (or read) an owned batch --------


def test_foreign_thread_post_is_refused_and_not_absorbed(tmp_path):
    gl = _fresh(tmp_path / "f.db")
    gl.begin_transaction()
    try:
        outcome = _on_thread(lambda: gl.record_transaction(
            "2026-01-06", "foreign post", _lines()))
        assert "error" not in outcome, outcome.get("error")
        ok, msg = outcome["value"]
        assert ok is False
        assert "another thread" in msg

        # The owner thread still posts normally into its own batch.
        ok, msg = gl.record_transaction("2026-01-06", "owner post", _lines())
        assert ok, msg
        assert len(gl._active_transaction_pending) == 1
    finally:
        gl.commit_transaction()

    assert [tx.description for tx in gl.transactions] == ["owner post"]


def test_foreign_thread_no_persist_post_is_not_queued(tmp_path):
    gl = _fresh(tmp_path / "g.db")
    gl.begin_transaction()
    try:
        outcome = _on_thread(lambda: gl.record_transaction(
            "2026-01-06", "foreign memory-only post", _lines(), persist=False))
        assert "error" not in outcome, outcome.get("error")
        ok, msg = outcome["value"]
        assert ok is False
        assert "another thread" in msg
        assert gl._active_transaction_pending == []
    finally:
        gl.rollback_transaction()


def test_foreign_thread_batch_write_paths_raise_owner_error(tmp_path):
    gl = _fresh(tmp_path / "h.db")
    gl.begin_transaction()
    tx = Transaction(None, "2026-01-06", "direct", [
        TransactionLine("Groceries", money("1"), money("0")),
        TransactionLine("Checking Account", money("0"), money("1")),
    ])
    errors = {}

    def other():
        errors["persist"] = _capture(lambda: gl._persist_transaction(tx))
        errors["imported_id"] = _capture(lambda: gl._imported_id_exists("android_x"))

    try:
        thread = threading.Thread(target=other)
        thread.start()
        thread.join()
        assert set(errors) == {"persist", "imported_id"}
        for name, exc in errors.items():
            assert isinstance(exc, RuntimeError), f"{name} raised {exc!r}"
            assert "another thread" in str(exc)
    finally:
        gl.rollback_transaction()


# --- P2-2: reprocess held owns its batch on one dedicated worker thread -------


def test_reprocess_held_runs_its_whole_batch_on_one_worker_thread(tmp_path):
    gl = _fresh(tmp_path / "i.db")
    ctx = _sync_context(gl, {"held-1": dict(_HELD_TX)})

    begin_threads = []
    commit_threads = []
    original_begin = gl.begin_transaction
    original_commit = gl.commit_transaction

    def begin():
        begin_threads.append(threading.get_ident())
        return original_begin()

    def commit():
        commit_threads.append(threading.get_ident())
        return original_commit()

    gl.begin_transaction = begin
    gl.commit_transaction = commit

    result = ctx.reprocess_held()

    assert result["posted"] == ["held-1"]
    assert result["still_missing"] == []
    assert result["rejected"] == []
    assert begin_threads and commit_threads
    assert begin_threads[0] == commit_threads[0]
    assert begin_threads[0] != threading.get_ident()
    assert [tx.description for tx in gl.transactions] == ["Held coffee"]
    assert [tx.imported_id for tx in gl.transactions] == ["android_held-1"]


def test_reprocess_held_does_not_join_a_foreign_batch(tmp_path):
    gl = _fresh(tmp_path / "j.db")
    ctx = _sync_context(gl, {"held-1": dict(_HELD_TX)})

    gl.begin_transaction()  # owned by this test thread
    try:
        with pytest.raises(RuntimeError) as excinfo:
            ctx.reprocess_held()
        assert "active" in str(excinfo.value).lower() or "owned" in str(excinfo.value).lower()
        assert gl._active_transaction_pending == []
        assert gl.transactions == []
    finally:
        gl.rollback_transaction()


def test_reprocess_held_rejects_a_failing_id_alone_and_posts_the_rest(tmp_path):
    """One permanently unpostable id must not wedge the held queue.

    Repo history: reprocess_held used to post the whole ready set in one
    all-or-nothing batch and raise on the first failure, leaving every id --
    good and bad -- held. Now each id is posted in its own batch, so the bad id
    is rejected alone (still held for a retry or a discard) and the good id
    still posts.
    """
    gl = _fresh(tmp_path / "k.db")
    bad = {
        "transaction_id": "held-2",
        "date": "2026-01-08",
        "description": "Held bad amount",
        "lines": [
            {"account": "Groceries", "type": "DEBIT", "amount": "not-a-number"},
            {"account": "Checking Account", "type": "CREDIT", "amount": "5.00"},
        ],
    }
    ctx = _sync_context(gl, {"held-1": dict(_HELD_TX), "held-2": bad})

    result = ctx.reprocess_held()

    assert result["posted"] == ["held-1"]
    assert [tx.imported_id for tx in gl.transactions] == ["android_held-1"]
    assert [item["transaction_id"] for item in result["rejected"]] == ["held-2"]
    assert result["rejected"][0]["reason"]
    with ctx._state_lock:
        assert set(ctx.held_transactions) == {"held-2"}

    # The rejected id is never auto-posted again; an explicit discard removes
    # it, and discarding an id that is no longer held reports False.
    assert ctx.discard_held("held-2") is True
    with ctx._state_lock:
        assert ctx.held_transactions == {}
    assert ctx.discard_held("held-2") is False
