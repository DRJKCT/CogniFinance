"""Slice 4 #15: ledger posting identity and batch thread ownership."""
import threading

import pytest

from ledger import GeneralLedger


def _fresh(path):
    gl = GeneralLedger(str(path), "00" * 32)
    assert gl.set_base_currency("CAD")[0]
    return gl


def _post(gl, date="2026-01-05", amount="10"):
    ok, msg = gl.record_transaction(
        date, "row",
        [("Groceries", amount, "0"), ("Checking Account", "0", amount)])
    assert ok, msg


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
