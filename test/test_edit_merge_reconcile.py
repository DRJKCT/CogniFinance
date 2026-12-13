"""Slice 1 #2: edit_transaction returns its replacement id; the merge uses it."""
from PyQt6.QtWidgets import QWidget

import import_manager
from ledger import GeneralLedger


def _fresh(path):
    gl = GeneralLedger(str(path), "00" * 32)
    assert gl.set_base_currency("CAD")[0]
    return gl


def _manual(gl, date, description, amount):
    ok, msg = gl.record_transaction(
        date, description,
        [("Checking Account", str(amount), "0"), ("Groceries", "0", str(amount))])
    assert ok, msg
    return next(tx for tx in gl.transactions if tx.description == description)


def test_edit_transaction_returns_the_replacement_id(tmp_path):
    gl = _fresh(tmp_path / "edit.db")
    tx = _manual(gl, "2026-01-01", "manual", 10)

    ok, msg, new_id = gl.edit_transaction(
        tx.id, "2026-01-02", "edited", [(line.id, line.account_name, line.dr, line.cr)
                                        for line in tx.lines])

    assert ok, msg
    assert new_id is not None
    assert any(t.id == new_id and t.description == "edited" for t in gl.transactions)


def test_merge_reconciles_the_replacement_not_an_unrelated_row(tmp_path):
    gl = _fresh(tmp_path / "merge.db")
    first = _manual(gl, "2026-01-01", "manual A", 10)
    pending = _manual(gl, "2026-02-01", "manual B", 20)
    first_id = first.id
    pending_id = pending.id

    manager = import_manager.ImportManager(gl, QWidget())
    manager._process_confirmed_matches([{
        "pending_id": pending_id,
        "parsed_tx": {"date": "2026-02-02", "description": "bank text"},
        "match_type": "mobile_to_bank",
    }])

    replacement = next(tx for tx in gl.transactions
                       if tx.description == "bank text" and not tx.is_voided)
    assert replacement.reconciled is True

    untouched = next(tx for tx in gl.transactions if tx.id == first_id)
    assert untouched.reconciled is False

    original = next(tx for tx in gl.transactions if tx.id == pending_id)
    assert original.is_voided is True
