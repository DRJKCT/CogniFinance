"""
test_ledger_mark_many.py -- the batch reconciled-flag entry point.

``mark_reconciled_many`` is the one write path Simple Review's Mark and Undo
use: one owner check, per-row outcomes, one UPDATE/COMMIT, in-memory flags
only after the commit, and merchant/recurring work only when marking reviewed.
``mark_reconciled`` keeps its single-row contract by mapping one outcome.
"""
from unittest.mock import MagicMock

import pytest

import ledger_messages
from ledger import GeneralLedger
from period_lock import PeriodLockedError

DEK = "ab" * 32


def _fresh(path):
    gl = GeneralLedger(str(path), DEK)
    assert gl.set_base_currency("CAD")[0]
    for name, kind in (("Chequing", "Asset"),):
        ok, msg = gl.create_account(name, kind)
        assert ok, msg
    return gl


def _post(gl, day, desc, amount):
    ok, msg = gl.record_transaction(
        day, desc,
        [("Groceries", str(amount), "0"), ("Chequing", "0", str(amount))])
    assert ok, msg
    return next(t for t in gl.transactions if t.description == desc)


def _by_id(gl, tx_id):
    return next(t for t in gl.transactions if t.id == tx_id)


def _db_flag(gl, tx_id):
    conn, cur = gl._connect()
    try:
        cur.execute("SELECT reconciled FROM sql_transactions WHERE id = ?", (tx_id,))
        return cur.fetchone()[0]
    finally:
        conn.close()


# --------------------------------------------------------------- outcomes

def test_a_valid_id_is_marked_and_the_flag_reaches_the_database(tmp_path):
    gl = _fresh(tmp_path / "valid.db")
    tx = _post(gl, "2026-01-01", "Coffee", 4)

    outcomes = gl.mark_reconciled_many([tx.id], True)

    assert outcomes == [(tx.id, True, "")]
    assert _by_id(gl, tx.id).reconciled is True
    assert _db_flag(gl, tx.id) == 1


def test_each_row_gets_its_own_outcome(tmp_path):
    gl = _fresh(tmp_path / "mixed.db")
    valid = _post(gl, "2026-02-01", "valid", 4)
    voided = _post(gl, "2026-02-02", "voided", 5)
    gl.void_transaction(voided.id)
    locked = _post(gl, "2026-01-15", "locked", 6)
    ok, msg = gl.lock_period("Chequing", "2026-01-31")
    assert ok, msg
    missing_id = 999999

    outcomes = dict((tx_id, (ok, message)) for tx_id, ok, message
                    in gl.mark_reconciled_many(
                        [valid.id, voided.id, locked.id, missing_id], True))

    assert outcomes[valid.id][0] is True
    assert outcomes[voided.id][0] is False
    assert "voided" in outcomes[voided.id][1].lower()
    assert outcomes[missing_id] == (False, "Transaction not found.")
    locked_ok, locked_message = outcomes[locked.id]
    assert locked_ok is False
    assert "Period is locked" in locked_message
    assert ledger_messages.LOCK_ADVICE_PRO in locked_message
    assert _db_flag(gl, valid.id) == 1
    assert _db_flag(gl, voided.id) == 0


def test_one_update_and_one_commit_for_the_batch(tmp_path, monkeypatch):
    gl = _fresh(tmp_path / "one_commit.db")
    a = _post(gl, "2026-01-01", "a", 4)
    b = _post(gl, "2026-01-02", "b", 5)
    c = _post(gl, "2026-01-03", "c", 6)
    monkeypatch.setattr(gl, "confirm_merchant_draft", MagicMock(return_value=(True, "")))
    monkeypatch.setattr(gl, "refresh_recurring_candidates", MagicMock(return_value=[]))

    commits = {"n": 0}
    real_connect = gl._connect

    class _CountingConnection:
        def __init__(self, conn):
            self._conn = conn

        def __getattr__(self, name):
            return getattr(self._conn, name)

        def commit(self):
            commits["n"] += 1
            return self._conn.commit()

    def counted_connect():
        conn, cur = real_connect()
        return _CountingConnection(conn), cur

    monkeypatch.setattr(gl, "_connect", counted_connect)

    outcomes = gl.mark_reconciled_many([a.id, b.id, c.id], True)

    assert all(ok for _id, ok, _msg in outcomes)
    assert commits["n"] == 1


def test_in_memory_flags_match_the_database(tmp_path):
    gl = _fresh(tmp_path / "memory.db")
    tx = _post(gl, "2026-01-01", "Coffee", 4)

    gl.mark_reconciled_many([tx.id], True)
    assert _by_id(gl, tx.id).reconciled is True
    assert _db_flag(gl, tx.id) == 1

    gl.mark_reconciled_many([tx.id], False)
    assert _by_id(gl, tx.id).reconciled is False
    assert _db_flag(gl, tx.id) == 0


def test_a_write_failure_returns_refusals_and_changes_nothing(tmp_path, monkeypatch):
    gl = _fresh(tmp_path / "write_failure.db")
    tx = _post(gl, "2026-01-01", "Coffee", 4)

    def broken_connect():
        raise RuntimeError("disk full")

    monkeypatch.setattr(gl, "_connect", broken_connect)

    outcomes = gl.mark_reconciled_many([tx.id], True)

    assert outcomes == [(tx.id, False, "disk full")]
    assert _by_id(gl, tx.id).reconciled is False


def test_a_foreign_batch_is_refused_per_id(tmp_path, monkeypatch):
    gl = _fresh(tmp_path / "foreign.db")
    tx = _post(gl, "2026-01-01", "Coffee", 4)
    monkeypatch.setattr(gl, "_active_transaction_conn", object())
    monkeypatch.setattr(gl, "_active_transaction_owner", -1)

    outcomes = gl.mark_reconciled_many([tx.id], True)

    assert outcomes == [(tx.id, False, "The ledger batch is owned by another thread.")]
    assert _by_id(gl, tx.id).reconciled is False


# ------------------------------------------------- side effects only on mark

def test_merchant_drafts_are_confirmed_per_line_only_when_marking(tmp_path, monkeypatch):
    gl = _fresh(tmp_path / "merchant.db")
    tx = _post(gl, "2026-01-01", "Coffee", 4)
    confirm = MagicMock(return_value=(True, "Pattern updated."))
    monkeypatch.setattr(gl, "confirm_merchant_draft", confirm)
    monkeypatch.setattr(gl, "refresh_recurring_candidates", MagicMock(return_value=[]))

    gl.mark_reconciled_many([tx.id], True)
    # One call per line that has a database id -- the bank leg included.
    assert confirm.call_count == len([line for line in _by_id(gl, tx.id).lines
                                      if line.id is not None])
    assert confirm.call_count == 2

    confirm.reset_mock()
    gl.mark_reconciled_many([tx.id], False)
    assert confirm.call_count == 0


def test_recurring_refresh_runs_once_only_when_marking(tmp_path, monkeypatch):
    gl = _fresh(tmp_path / "recurring.db")
    a = _post(gl, "2026-01-01", "a", 4)
    b = _post(gl, "2026-01-02", "b", 5)
    refresh = MagicMock(return_value=[])
    monkeypatch.setattr(gl, "confirm_merchant_draft", MagicMock(return_value=(True, "")))
    monkeypatch.setattr(gl, "refresh_recurring_candidates", refresh)

    gl.mark_reconciled_many([a.id, b.id], True)
    assert refresh.call_count == 1

    refresh.reset_mock()
    gl.mark_reconciled_many([a.id, b.id], False)
    assert refresh.call_count == 0


# --------------------------------------------------- single-row delegation

def test_mark_reconciled_delegates_to_the_batch_helper(tmp_path, monkeypatch):
    gl = _fresh(tmp_path / "delegate.db")
    calls = []

    def fake_many(tx_ids, reconciled):
        calls.append((list(tx_ids), reconciled))
        return [(tx_ids[0], True, "")]

    monkeypatch.setattr(gl, "mark_reconciled_many", fake_many)

    assert gl.mark_reconciled(7, True) is True
    assert calls == [([7], True)]


def test_mark_reconciled_maps_a_voided_outcome_to_false(tmp_path):
    gl = _fresh(tmp_path / "single_void.db")
    tx = _post(gl, "2026-01-01", "Coffee", 4)
    gl.void_transaction(tx.id)
    reversal = next(t for t in gl.transactions if t.reverses_tx_id == tx.id)

    assert gl.mark_reconciled(tx.id, True) is False
    assert gl.mark_reconciled(reversal.id, True) is False


def test_mark_reconciled_raises_for_a_missing_id(tmp_path):
    gl = _fresh(tmp_path / "single_missing.db")

    with pytest.raises(ValueError, match="Transaction not found."):
        gl.mark_reconciled(999999, True)


def test_mark_reconciled_raises_period_locked_for_a_locked_row(tmp_path):
    gl = _fresh(tmp_path / "single_locked.db")
    tx = _post(gl, "2026-01-15", "Coffee", 4)
    ok, msg = gl.lock_period("Chequing", "2026-01-31")
    assert ok, msg

    with pytest.raises(PeriodLockedError):
        gl.mark_reconciled(tx.id, True)


def test_mark_reconciled_returns_true_once_then_false_for_the_same_row(tmp_path):
    gl = _fresh(tmp_path / "single_twice.db")
    tx = _post(gl, "2026-01-01", "Coffee", 4)

    assert gl.mark_reconciled(tx.id, True) is True
    assert gl.mark_reconciled(tx.id, False) is True
    assert _db_flag(gl, tx.id) == 0
