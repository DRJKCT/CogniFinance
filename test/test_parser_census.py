"""Local AI Slice 1: the Tangerine bank census oracle.

Covers the design's "Tests and seams" list for the parser diagnostics:
``_parse_tangerine_bank_statement_full`` carries ``rows_on_document`` in both
return dicts (including the empty-text early return); the shortfall is
``max(0, rows_on_document - len(import rows))``; a dated footer, an
opening/closing-balance line, a zero-amount line and a keyword-skipped line are
not counted; a candidate lost to a parse failure yields a shortfall and appears
in ``skipped_lines``; the non-zero ``amounts[-2]`` but inferred ``amount == 0``
case yields a shortfall with ``lines_skipped == 0``; and
``parse_statement_to_transactions`` supplies ``rows_on_document``/``oracle``
for Tangerine bank and ``None``/``"none"`` for CIBC and Tangerine credit card.
"""
from __future__ import annotations

from decimal import Decimal as D

import pytest

import parser_integration
from parser_integration import (
    _parse_tangerine_bank_statement_full,
    count_tangerine_bank_rows,
    parse_statement_to_transactions,
    raw_rows_to_import_lines,
)

HEADER = (
    "Tangerine\n"
    "Statement Period: 01 Nov 2025 - 30 Nov 2025\n"
    "Transaction Date  Transaction Description              Amount($)  Balance($)\n"
)


class _LedgerDouble:
    """Only what raw_rows_to_import_lines / parse_statement_to_transactions use."""

    def apply_category_rules(self, description):
        return None


class _Page:
    def __init__(self, text):
        self._text = text

    def extract_text(self):
        return self._text


class _Pdf:
    def __init__(self, text):
        self.pages = [_Page(text)]

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return False


def _stub_pdfplumber(monkeypatch, text):
    monkeypatch.setattr(
        parser_integration.pdfplumber, "open", lambda path: _Pdf(text))


def _import_rows(text):
    """The rows the importer actually receives (zero-amount rows dropped)."""
    result = _parse_tangerine_bank_statement_full(text)
    return raw_rows_to_import_lines(result["transactions"], _LedgerDouble())


def _shortfall(text):
    result = _parse_tangerine_bank_statement_full(text)
    rows = _import_rows(text)
    return max(0, result["rows_on_document"] - len(rows)), result, rows


# ---------------------------------------------------------------------------
# _parse_tangerine_bank_statement_full: rows_on_document in both return dicts
# ---------------------------------------------------------------------------

def test_empty_text_early_return_carries_zero_rows_on_document():
    for empty in ("", None):
        result = _parse_tangerine_bank_statement_full(empty)
        assert result["rows_on_document"] == 0
        assert result["transactions"] == []
        assert result["skipped_lines"] == []


def test_clean_fixture_has_no_shortfall():
    text = (
        HEADER
        + "Opening Balance                                                    1,000.00\n"
        + "05 Nov 2025       INTERAC e-Transfer To: John Smith    200.00      800.00\n"
        + "12 Nov 2025       Payroll Deposit ACME INC             1,500.00    2,300.00\n"
        + "Closing Balance                                                    2,300.00\n"
    )
    result = _parse_tangerine_bank_statement_full(text)

    assert result["rows_on_document"] == 2
    assert len(result["transactions"]) == 2
    assert result["skipped_lines"] == []
    shortfall = max(0, result["rows_on_document"] - len(_import_rows(text)))
    assert shortfall == 0
    # The pure helper agrees and is safe on empty input.
    assert count_tangerine_bank_rows(text) == 2
    assert count_tangerine_bank_rows("") == 0
    assert count_tangerine_bank_rows(None) == 0


def test_dated_footer_balance_lines_zero_amount_and_keyword_skipped_are_not_counted():
    text = (
        HEADER
        + "01 Nov 2025       Opening Balance        1,000.00     1,000.00\n"
        + "05 Nov 2025       Clean row              100.00       900.00\n"
        + "06 Nov 2025       Fee reversal           0.00         900.00\n"
        + "07 Nov 2025       Tangerine transfer     50.00        850.00\n"
        + "30 Nov 2025       Closing Balance        850.00       850.00\n"
        + "30 Nov 2025       Thank you for banking with us\n"
    )
    result = _parse_tangerine_bank_statement_full(text)
    rows = _import_rows(text)

    # Only the clean row is a candidate: the opening/closing-balance lines are
    # consumed, the Tangerine line is keyword-skipped, the 0.00 amount line is
    # not a transaction row, and the dated footer has no amounts.
    assert result["rows_on_document"] == 1
    assert [row["description"] for row in rows] == ["Clean row"]
    assert result["opening_balance"] == D("1000.00")
    assert result["closing_balance"] == D("850.00")

    shortfall = max(0, result["rows_on_document"] - len(rows))
    assert shortfall == 0
    # The dated footer is flagged by the existing parser, not counted as a row.
    assert any("Thank you" in item["line"] for item in result["skipped_lines"])


def test_keyword_skipped_date_anchored_line_is_not_counted():
    text = (
        HEADER
        + "Opening Balance                                                    1,000.00\n"
        + "05 Nov 2025       Clean row                            100.00       900.00\n"
        + "06 Nov 2025       Tangerine transfer                   50.00        850.00\n"
    )
    result = _parse_tangerine_bank_statement_full(text)

    assert result["rows_on_document"] == 1
    assert count_tangerine_bank_rows(text) == 1
    assert len(result["transactions"]) == 1
    assert result["skipped_lines"] == []


# ---------------------------------------------------------------------------
# candidates that pass the filter and fail to parse
# ---------------------------------------------------------------------------

def test_candidate_lost_to_a_parse_failure_raises_a_shortfall():
    text = (
        HEADER
        + "Opening Balance                                                    1,000.00\n"
        + "05 Nov 2025       Clean row one                        100.00       900.00\n"
        + "06 Nov 2025       Balance                              50.00        850.00\n"
        + "07 Nov 2025       Clean row two                        25.00        825.00\n"
    )
    shortfall, result, rows = _shortfall(text)

    # The 'Balance' description candidate is counted (date + two amounts with a
    # non-zero transaction amount), appears in skipped_lines, and is missing
    # from the parsed rows, so the census shows a shortfall.
    assert result["rows_on_document"] == 3
    assert len(rows) == 2
    assert shortfall == 1
    assert len(result["skipped_lines"]) == 1
    assert "Balance" in result["skipped_lines"][0]["line"]
    assert "description was empty or looked like a header" in (
        result["skipped_lines"][0]["reason"])


def test_inferred_zero_amount_raises_a_shortfall_with_no_skipped_lines():
    # 0.01 fee with no balance movement: |delta| == 0 and the parsed magnitude
    # is 0.01, within the one-cent tolerance, so sign inference sets amount to
    # 0.00; the import path drops the zero-amount row. The candidate still
    # counts, so the census raises a shortfall while skipped_lines stays empty.
    text = (
        HEADER
        + "Opening Balance                                                      100.00\n"
        + "05 Nov 2025       Micro fee                            0.01         100.00\n"
    )
    result = _parse_tangerine_bank_statement_full(text)
    rows = _import_rows(text)

    assert result["rows_on_document"] == 1
    assert result["transactions"][0]["amount"] == 0.0
    assert result["skipped_lines"] == []
    assert rows == []
    shortfall = max(0, result["rows_on_document"] - len(rows))
    assert shortfall == 1


# ---------------------------------------------------------------------------
# parse_statement_to_transactions: diagnostics rows_on_document and oracle
# ---------------------------------------------------------------------------

def test_tangerine_bank_diagnostics_with_opening_balance_and_no_closing(monkeypatch):
    text = (
        HEADER
        + "Opening Balance                                                    1,000.00\n"
        + "05 Nov 2025       Coffee shop                          100.00       900.00\n"
        + "06 Nov 2025       Grocery store                         50.00       850.00\n"
    )
    _stub_pdfplumber(monkeypatch, text)

    lines, diagnostics = parse_statement_to_transactions(
        "statement.pdf", _LedgerDouble(), bank="tangerine", statement_type="bank")

    assert len(lines) == 2
    assert diagnostics["rows_on_document"] == 2
    # The chain's actual precondition is the opening balance; the closing
    # balance is not required and not compared.
    assert diagnostics["opening_balance"] == D("1000.00")
    assert diagnostics["closing_balance"] is None
    assert diagnostics["oracle"] == "balance_chain"


def test_tangerine_bank_without_opening_balance_has_a_count_but_no_oracle(monkeypatch):
    text = (
        HEADER
        + "05 Nov 2025       Coffee shop                          100.00       900.00\n"
        + "06 Nov 2025       Grocery store                         50.00       850.00\n"
    )
    _stub_pdfplumber(monkeypatch, text)

    lines, diagnostics = parse_statement_to_transactions(
        "statement.pdf", _LedgerDouble(), bank="tangerine", statement_type="bank")

    assert len(lines) == 2
    assert diagnostics["rows_on_document"] == 2
    assert diagnostics["opening_balance"] is None
    assert diagnostics["oracle"] == "none"


def test_cibc_credit_card_diagnostics_have_no_count_and_no_oracle(monkeypatch):
    text = (
        "Trans date Post date Description Amount\n"
        "Jan 05 Jan 06 AMAZON.CA PURCHASE RETAIL AND GROCERY 45.67\n"
    )
    _stub_pdfplumber(monkeypatch, text)

    lines, diagnostics = parse_statement_to_transactions(
        "card.pdf", _LedgerDouble(), bank="cibc", statement_type="credit_card")

    assert len(lines) == 1
    assert diagnostics["bank"] == "cibc"
    assert diagnostics["statement_type"] == "credit_card"
    assert diagnostics["rows_on_document"] is None
    assert diagnostics["oracle"] == "none"


def test_tangerine_credit_card_diagnostics_have_no_count_and_no_oracle(monkeypatch):
    text = (
        "Transaction Date Posted Date Description Category Amount\n"
        "05-Jan-2026 06-Jan-2026 AMAZON.CA PURCHASE 45.67\n"
    )
    _stub_pdfplumber(monkeypatch, text)

    lines, diagnostics = parse_statement_to_transactions(
        "card.pdf", _LedgerDouble(), bank="tangerine",
        statement_type="credit_card")

    assert len(lines) == 1
    assert diagnostics["bank"] == "tangerine"
    assert diagnostics["statement_type"] == "credit_card"
    assert diagnostics["rows_on_document"] is None
    assert diagnostics["oracle"] == "none"


def test_tangerine_bank_shortfall_from_the_importer_rows(monkeypatch):
    """The count and the importer rows agree on a lost candidate end to end."""
    text = (
        HEADER
        + "Opening Balance                                                    1,000.00\n"
        + "05 Nov 2025       Clean row                            100.00       900.00\n"
        + "06 Nov 2025       Balance                              50.00        850.00\n"
    )
    _stub_pdfplumber(monkeypatch, text)

    lines, diagnostics = parse_statement_to_transactions(
        "statement.pdf", _LedgerDouble(), bank="tangerine", statement_type="bank")

    assert diagnostics["rows_on_document"] == 2
    assert len(lines) == 1
    assert max(0, diagnostics["rows_on_document"] - len(lines)) == 1
    assert len(diagnostics["skipped_lines"]) == 1
