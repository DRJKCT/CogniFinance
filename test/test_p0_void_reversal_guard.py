"""P0-7: reversal rows are system entries and must not be voided or edited.

void_transaction() guarded only on ``is_voided = 0``, so the reversal row
created by a void (which carries ``reverses_tx_id``) could itself be voided.
That posts a reversal-of-reversal, cancelling the offset and resurrecting the
original amount -- while get_transactions_for_account(), the reconciliation
matcher and Home/Money all hide rows carrying ``reverses_tx_id``, so the
resurrected balance is invisible in the reconciliation surface.

A reversal is the correction for a row that is already voided; the correcting
action is to edit/void the original before it is voided, never to touch the
machine-generated reversal. Both void_transaction() and edit_transaction()
must refuse it without writing anything, and the normal void/edit paths must
keep working.
"""
from decimal import Decimal

from ledger import GeneralLedger

D = Decimal


def _fresh(path):
    gl = GeneralLedger(str(path), "00" * 32)
    assert gl.set_base_currency("CAD")[0]
    return gl


def _post(gl, date, description, amount):
    ok, msg = gl.record_transaction(
        date, description,
        [("Checking Account", str(amount), "0"), ("Groceries", "0", str(amount))])
    assert ok, msg
    return next(tx for tx in gl.transactions if tx.description == description)


def _snapshot(gl):
    """Everything an accidental write would disturb: rows and every balance."""
    return {
        "transactions": [
            (t.id, t.date, t.description, t.is_voided,
             t.reverses_tx_id, t.reversed_by_tx_id)
            for t in gl.transactions
        ],
        "balances": {name: acc.get_balance() for name, acc in gl.accounts.items()},
        "history": gl.get_recent_history(limit=1000),
    }


def _voided_pair(gl):
    original = _post(gl, "2026-01-05", "original", 10)
    ok, msg = gl.void_transaction(original.id)
    assert ok, msg
    reversal = next(t for t in gl.transactions if t.reverses_tx_id == original.id)
    return original, reversal


def test_void_of_reversal_is_refused_and_leaves_books_untouched(tmp_path):
    path = tmp_path / "void_reversal.db"
    gl = _fresh(path)
    original, reversal = _voided_pair(gl)
    assert gl.running_balance_as_of("Checking Account", "2026-01-31") == D("0")
    before = _snapshot(gl)

    ok, msg = gl.void_transaction(reversal.id)

    assert ok is False
    assert "reversal" in msg.lower()
    assert _snapshot(gl) == before

    # The original is still voided and points at the untouched reversal; no
    # reversal-of-reversal row was created to resurrect the amount.
    original_after = next(t for t in gl.transactions if t.id == original.id)
    reversal_after = next(t for t in gl.transactions if t.id == reversal.id)
    assert original_after.is_voided is True
    assert original_after.reversed_by_tx_id == reversal.id
    assert reversal_after.is_voided is False
    assert not any(t.reverses_tx_id == reversal.id for t in gl.transactions)
    assert len(gl.transactions) == len(before["transactions"])
    assert gl.running_balance_as_of("Checking Account", "2026-01-31") == D("0")

    # Nothing reached the database either: reopening the encrypted DB shows
    # exactly the same rows and balances.
    reopened = _fresh(path)
    assert _snapshot(reopened) == before
    assert reopened.running_balance_as_of("Checking Account", "2026-01-31") == D("0")


def test_edit_of_reversal_is_refused_and_leaves_books_untouched(tmp_path):
    path = tmp_path / "edit_reversal.db"
    gl = _fresh(path)
    _original, reversal = _voided_pair(gl)
    before = _snapshot(gl)

    ok, msg, new_id = gl.edit_transaction(
        reversal.id, "2026-01-06", "edited reversal",
        [(line.id, line.account_name, line.dr, line.cr) for line in reversal.lines])

    assert ok is False
    assert new_id is None
    assert "reversal" in msg.lower()
    assert _snapshot(gl) == before
    reopened = _fresh(path)
    assert _snapshot(reopened) == before


def test_normal_void_and_edit_paths_are_unaffected(tmp_path):
    gl = _fresh(tmp_path / "normal_paths.db")

    to_void = _post(gl, "2026-01-05", "void me", 10)
    ok, msg = gl.void_transaction(to_void.id)
    assert ok, msg
    assert next(t for t in gl.transactions if t.id == to_void.id).is_voided is True
    assert any(t.reverses_tx_id == to_void.id for t in gl.transactions)

    to_edit = _post(gl, "2026-01-06", "edit me", 20)
    ok, msg, new_id = gl.edit_transaction(
        to_edit.id, "2026-01-07", "edited",
        [(line.id, line.account_name, line.dr, line.cr) for line in to_edit.lines])
    assert ok, msg
    assert new_id is not None
    replacement = next(t for t in gl.transactions if t.id == new_id)
    assert replacement.description == "edited"
    assert replacement.reverses_tx_id is None
    assert next(t for t in gl.transactions if t.id == to_edit.id).is_voided is True


def test_void_of_an_edit_reversal_is_refused_too(tmp_path):
    """edit_transaction() also creates a reversal row; it is equally protected."""
    gl = _fresh(tmp_path / "edit_pair.db")
    original = _post(gl, "2026-01-05", "original", 10)
    ok, msg, new_id = gl.edit_transaction(
        original.id, "2026-01-06", "edited",
        [(line.id, line.account_name, line.dr, line.cr) for line in original.lines])
    assert ok, msg
    assert new_id is not None
    reversal = next(t for t in gl.transactions if t.reverses_tx_id == original.id)
    before = _snapshot(gl)

    ok, msg = gl.void_transaction(reversal.id)

    assert ok is False
    assert "reversal" in msg.lower()
    assert _snapshot(gl) == before
