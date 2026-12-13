"""Slice 1 #10: reconciliation error matching in cents, with the correct sign."""
from decimal import Decimal as D

import pytest

import reconciliation_errors
from ledger import GeneralLedger


@pytest.fixture
def gl(tmp_path):
    ledger = GeneralLedger(str(tmp_path / "recon.db"), "00" * 32)
    assert ledger.set_base_currency("CAD")[0]
    return ledger


def _tx(ledger, date, description, lines):
    ok, msg = ledger.record_transaction(date, description, lines)
    assert ok, msg
    return ledger.transactions[-1]


def _reconciled(ledger, tx):
    ledger.mark_reconciled(tx.id, True)


def test_cent_transposition_on_an_inflow(gl):
    tx = _tx(gl, "2026-01-05", "in",
             [("Checking Account", "12.34", "0"), ("Salary Income", "0", "12.34")])
    _reconciled(gl, tx)

    txs, _reversals = reconciliation_errors.find_error_candidates(
        gl, "Checking Account", D("9.00"), "2026-01-31")

    assert [str(new) for _tx, new in txs] == ["21.34"]


def test_cents_only_transposition(gl):
    tx = _tx(gl, "2026-01-05", "in",
             [("Checking Account", "0.19", "0"), ("Salary Income", "0", "0.19")])
    _reconciled(gl, tx)

    txs, _reversals = reconciliation_errors.find_error_candidates(
        gl, "Checking Account", D("0.72"), "2026-01-31")

    assert [str(new) for _tx, new in txs] == ["0.91"]


def test_outflow_transposition_keeps_the_sign(gl):
    tx = _tx(gl, "2026-01-05", "out",
             [("Groceries", "123", "0"), ("Checking Account", "0", "123")])
    _reconciled(gl, tx)

    txs, _reversals = reconciliation_errors.find_error_candidates(
        gl, "Checking Account", D("-90.00"), "2026-01-31")

    assert [str(new) for _tx, new in txs] == ["213.00"]


def test_half_dollar_sign_reversal_is_found(gl):
    tx = _tx(gl, "2026-01-05", "out",
             [("Groceries", "10.50", "0"), ("Checking Account", "0", "10.50")])
    _reconciled(gl, tx)

    _txs, reversals = reconciliation_errors.find_error_candidates(
        gl, "Checking Account", D("-21.00"), "2026-01-31")

    assert [item.id for item in reversals] == [tx.id]


def test_fallback_pattern_uses_cents():
    assert reconciliation_errors.matches_error_pattern(D("0.09")) is True
    assert reconciliation_errors.matches_error_pattern(D("-21.00")) is True
    assert reconciliation_errors.matches_error_pattern(D("0.07")) is False
