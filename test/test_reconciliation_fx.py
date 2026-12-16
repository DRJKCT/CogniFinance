"""P1-4: FX reconciliation must use one currency -- the account's own (native).

``reconciliation_errors.account_amount()`` used each line's BASE amount while
``cleared_balance_as_of()`` and the statement balance the user keys in are
NATIVE. On a foreign account that mixed two currencies in the PDF summary
(cleared native + uncleared base) and made find-errors search for
transpositions in the wrong currency. Native is what a statement shows, so
every reconciliation figure here must be the account's own currency.
"""
from decimal import Decimal as D

import pdfplumber
import pytest

import reconciliation_errors
import report_engine
from ledger import GeneralLedger

RATE = D("1.30")


@pytest.fixture
def gl(tmp_path):
    ledger = GeneralLedger(str(tmp_path / "recon_fx.db"), "00" * 32)
    assert ledger.set_base_currency("CAD")[0]
    ok, msg = ledger.create_account("US Savings", "Asset", currency="USD")
    assert ok, msg
    ok, msg = ledger.set_fx_rate("2026-01-01", "USD", "CAD", str(RATE))
    assert ok, msg
    return ledger


def _post(ledger, date, description, amount, credit, debit):
    ok, msg = ledger.post_simple_transaction(date, description, credit, debit, amount)
    assert ok, msg
    return ledger.transactions[-1]


def _usd_book(ledger):
    """Three USD transactions at 1.30: two cleared, one outstanding.

    The 12.34 deposit was keyed from a statement that actually said 21.34, so
    the statement is 9.00 USD above the cleared ledger balance.
    """
    opening = _post(ledger, "2026-01-05", "opening deposit", "1000.00",
                    "Salary Income", "US Savings")
    typo = _post(ledger, "2026-01-10", "deposit, digits swapped", "12.34",
                 "Salary Income", "US Savings")
    outstanding = _post(ledger, "2026-01-20", "US groceries", "50.00",
                        "US Savings", "Groceries")
    ledger.mark_reconciled(opening.id, True)
    ledger.mark_reconciled(typo.id, True)
    return opening, typo, outstanding


def test_account_amount_is_in_the_account_currency(gl):
    _opening, typo, _outstanding = _usd_book(gl)

    # USD, not the 1.30-converted 16.04 CAD.
    assert reconciliation_errors.account_amount(gl, typo, "US Savings") == D("12.34")


def test_pdf_totals_are_all_native_and_add_up(gl):
    _opening, _typo, _outstanding = _usd_book(gl)

    uncleared, cleared = report_engine.reconciliation_pdf_totals(
        gl, "US Savings", "2026-01-01", "2026-01-31")

    # Both figures are USD, exactly as the statement shows them.
    assert uncleared == D("-50.00")
    assert cleared == D("1012.34")
    # cleared + outstanding == the ledger's own native balance at period end.
    assert cleared + uncleared == gl.running_balance_as_of(
        "US Savings", "2026-01-31", native=True) == D("962.34")
    # The base-currency figures must not leak back into the summary.
    assert uncleared != D("-65.00")
    assert cleared != gl.cleared_balance_as_of("US Savings", "2026-01-31", in_base=True)


def test_find_errors_finds_a_transposition_on_an_fx_account(gl):
    _opening, typo, _outstanding = _usd_book(gl)

    statement_balance = D("1021.34")          # the USD statement's ending balance
    cleared = gl.cleared_balance_as_of("US Savings", "2026-01-31")
    delta = statement_balance - cleared
    assert delta == D("9.00")

    transpositions, reversals = reconciliation_errors.find_error_candidates(
        gl, "US Savings", delta, "2026-01-31")

    assert [(tx.id, new_amt) for tx, new_amt in transpositions] == [(typo.id, D("21.34"))]
    assert reversals == []


def test_pdf_prints_the_same_native_figures(gl, tmp_path):
    _usd_book(gl)

    pdf_path = tmp_path / "recon_fx.pdf"
    assert report_engine.ReportEngine.generate_reconciliation_pdf(
        gl, "US Savings", "2026-01-01", "2026-01-31", D("1021.34"), str(pdf_path))

    with pdfplumber.open(pdf_path) as pdf:
        text = "\n".join(page.extract_text() or "" for page in pdf.pages)
    assert "$1,021.34" in text       # statement ending balance, USD
    assert "($50.00)" in text        # outstanding transaction, USD
    assert "$1,012.34" in text       # cleared ledger balance, USD
    assert "($65.00)" not in text    # the stale base-currency figure must never show


def test_base_currency_account_amounts_are_unchanged(gl):
    """For a base-currency account native == base, so the fix is a no-op there."""
    ok, msg = gl.record_transaction(
        "2026-01-05", "base deposit",
        [("Checking Account", "10.00", "0"), ("Salary Income", "0", "10.00")])
    assert ok, msg
    tx = gl.transactions[-1]
    gl.mark_reconciled(tx.id, True)

    assert reconciliation_errors.account_amount(gl, tx, "Checking Account") == D("10.00")
    uncleared, cleared = report_engine.reconciliation_pdf_totals(
        gl, "Checking Account", "2026-01-01", "2026-01-31")
    assert uncleared == D("0.00")
    assert cleared == gl.cleared_balance_as_of("Checking Account", "2026-01-31") == D("10.00")
