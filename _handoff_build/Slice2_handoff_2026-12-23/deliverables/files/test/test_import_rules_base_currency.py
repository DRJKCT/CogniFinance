"""Local AI Slice 2b-1: the base-currency guard in ``import_rules``.

``lines_for_posting`` refuses a row whose ``statement_currency`` differs from
the ledger's base currency when no foreign-currency account conversion applies,
with the canonical message; the existing foreign-account rule (the statement
currency must match the foreign account's currency, then the amount is
converted at the rate on file) is unchanged.  ``preflight_row`` turns the
guard's ``ValueError`` into the row's ``Cannot post`` reason, so the worksheet
shows it verbatim.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal as D

import pytest

from import_rules import lines_for_posting, preflight_row
from ledger import GeneralLedger

EUR_TO_CAD = (
    "This statement is in EUR, but the ledger's base currency is CAD. "
    "Posting would label the amounts with the wrong currency."
)
CAD_TO_USD = (
    "This statement is in CAD, but the ledger's base currency is USD. "
    "Posting would label the amounts with the wrong currency."
)
EUR_VS_USD_ACCOUNT = (
    "This statement is in EUR, but 'US Bank' is a USD account. "
    "Posting would label the amounts with the wrong currency."
)


def _ledger(path, currency="CAD"):
    gl = GeneralLedger(str(path), "00" * 32)
    assert gl.set_base_currency(currency)[0]
    return gl


def _tx(lines, statement_currency=None, **extra):
    """A minimal row: ``lines`` is [(account, dr, cr), ...]."""
    tx = {"lines": lines, "statement_currency": statement_currency}
    tx.update(extra)
    return tx


def _cad_two_line(**extra):
    """A simple two-line outflow: debit Groceries, credit Checking Account."""
    return _tx(
        [("Groceries", D("20.00"), D("0.00")),
         ("Checking Account", D("0.00"), D("20.00"))],
        "CAD", **extra)


# ===========================================================================
# lines_for_posting: the base-currency guard
# ===========================================================================

def test_mismatched_statement_currency_without_a_foreign_account_raises(tmp_path):
    gl = _ledger(tmp_path / "cad.db", "CAD")
    tx = _tx(
        [("Groceries", D("20.00"), D("0.00")),
         ("Checking Account", D("0.00"), D("20.00"))],
        "EUR")
    with pytest.raises(ValueError) as caught:
        lines_for_posting(tx, gl, "2025-11-05")
    assert str(caught.value) == EUR_TO_CAD
    # The row-level guard message, not the foreign-account or ledger message.
    assert "account" not in str(caught.value).lower()


def test_cad_statement_through_a_cad_ledger_is_unchanged(tmp_path):
    gl = _ledger(tmp_path / "cad_ok.db", "CAD")
    tx = _cad_two_line()
    assert lines_for_posting(tx, gl, "2025-11-05") is tx["lines"]
    assert lines_for_posting(tx, gl, "2025-11-05") == [
        ("Groceries", D("20.00"), D("0.00")),
        ("Checking Account", D("0.00"), D("20.00")),
    ]


def test_missing_or_empty_statement_currency_keeps_the_default_behaviour(tmp_path):
    gl = _ledger(tmp_path / "no_ccy.db", "CAD")
    for value in (None, ""):
        tx = _cad_two_line()
        tx["statement_currency"] = value
        assert lines_for_posting(tx, gl, "2025-11-05") is tx["lines"]
    # No statement_currency key at all.
    tx = _tx([("Groceries", D("20.00"), D("0.00")),
              ("Checking Account", D("0.00"), D("20.00"))])
    del tx["statement_currency"]
    assert lines_for_posting(tx, gl, "2025-11-05") is tx["lines"]


def test_cad_statement_through_a_usd_base_ledger_is_refused(tmp_path):
    # Previously a CAD statement posted as base into a USD ledger (mislabelled);
    # the guard now refuses it.
    gl = _ledger(tmp_path / "usd.db", "USD")
    tx = _cad_two_line()
    with pytest.raises(ValueError) as caught:
        lines_for_posting(tx, gl, "2025-11-05")
    assert str(caught.value) == CAD_TO_USD


def test_matching_statement_currency_is_not_refused_on_any_base(tmp_path):
    gl = _ledger(tmp_path / "usd_ok.db", "USD")
    tx = _cad_two_line()
    tx["statement_currency"] = "USD"
    assert lines_for_posting(tx, gl, "2025-11-05") is tx["lines"]


def test_foreign_account_rule_is_unchanged(tmp_path):
    # A foreign-currency account on the row takes the foreign branch: the
    # statement currency must match the account's currency (existing message).
    gl = _ledger(tmp_path / "fx.db", "CAD")
    assert gl.create_account("US Bank", "Asset", currency="USD")[0]
    tx = _tx(
        [("Groceries", D("10.00"), D("0.00")),
         ("US Bank", D("0.00"), D("10.00"))],
        "EUR")
    with pytest.raises(ValueError) as caught:
        lines_for_posting(tx, gl, "2026-01-05")
    assert str(caught.value) == EUR_VS_USD_ACCOUNT
    assert str(caught.value) != EUR_TO_CAD


def test_foreign_account_with_matching_currency_does_not_hit_the_base_guard(tmp_path):
    # A USD statement on a CAD-base ledger is a normal foreign-account posting:
    # the base-currency guard must not fire; the foreign conversion runs and
    # reports the missing rate (the existing behaviour).
    gl = _ledger(tmp_path / "fx2.db", "CAD")
    assert gl.create_account("US Bank", "Asset", currency="USD")[0]
    tx = _tx(
        [("Groceries", D("10.00"), D("0.00")),
         ("US Bank", D("0.00"), D("10.00"))],
        "USD")
    with pytest.raises(ValueError) as caught:
        lines_for_posting(tx, gl, "2026-01-05")
    message = str(caught.value)
    assert "No USD->CAD rate" in message
    assert message != EUR_TO_CAD
    assert "ledger's base currency" not in message


def test_foreign_account_without_statement_currency_is_unchanged(tmp_path):
    # Existing callers that omit statement_currency keep the old conversion
    # path: the foreign-account currency is the statement currency.
    gl = _ledger(tmp_path / "fx3.db", "CAD")
    assert gl.create_account("US Bank", "Asset", currency="USD")[0]
    tx = _tx(
        [("Groceries", D("10.00"), D("0.00")),
         ("US Bank", D("0.00"), D("10.00"))],
        None)
    with pytest.raises(ValueError) as caught:
        lines_for_posting(tx, gl, "2026-01-05")
    assert "No USD->CAD rate" in str(caught.value)


# ===========================================================================
# preflight_row: the guard becomes the row's Cannot post reason
# ===========================================================================

def test_preflight_row_reports_the_base_currency_guard_reason(tmp_path):
    gl = _ledger(tmp_path / "preflight.db", "CAD")
    tx = _tx(
        [("Groceries", D("20.00"), D("0.00")),
         ("Checking Account", D("0.00"), D("20.00"))],
        "EUR")
    lines, reasons = preflight_row(tx, gl, "2025-11-05")
    assert lines is None
    assert reasons == (EUR_TO_CAD,)


def test_preflight_row_reports_the_guard_for_a_cad_statement_on_a_usd_ledger(tmp_path):
    gl = _ledger(tmp_path / "preflight_usd.db", "USD")
    tx = _cad_two_line()
    lines, reasons = preflight_row(tx, gl, "2025-11-05")
    assert lines is None
    assert reasons == (CAD_TO_USD,)


def test_preflight_row_passes_a_matching_statement_currency(tmp_path):
    gl = _ledger(tmp_path / "preflight_ok.db", "CAD")
    tx = _cad_two_line()
    lines, reasons = preflight_row(tx, gl, "2025-11-05")
    assert reasons == ()
    assert lines == tx["lines"]


def test_preflight_row_keeps_the_foreign_account_message_verbatim(tmp_path):
    gl = _ledger(tmp_path / "preflight_fx.db", "CAD")
    assert gl.create_account("US Bank", "Asset", currency="USD")[0]
    tx = _tx(
        [("Groceries", D("10.00"), D("0.00")),
         ("US Bank", D("0.00"), D("10.00"))],
        "EUR")
    lines, reasons = preflight_row(tx, gl, "2026-01-05")
    assert lines is None
    assert reasons == (EUR_VS_USD_ACCOUNT,)


def test_preflight_row_does_not_apply_the_guard_to_a_foreign_conversion(tmp_path):
    gl = _ledger(tmp_path / "preflight_fx2.db", "CAD")
    assert gl.create_account("US Bank", "Asset", currency="USD")[0]
    tx = _tx(
        [("Groceries", D("10.00"), D("0.00")),
         ("US Bank", D("0.00"), D("10.00"))],
        "USD")
    lines, reasons = preflight_row(tx, gl, "2026-01-05")
    assert lines is None
    assert len(reasons) == 1
    assert "No USD->CAD rate" in reasons[0]
    assert "ledger's base currency" not in reasons[0]
