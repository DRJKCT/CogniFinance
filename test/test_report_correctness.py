"""Report correctness: balance-sheet check identity and tax-detail netting.

Both defects here are arithmetic mismatches between two places that are
supposed to agree:

1. ``build_balance_sheet``'s balance check compared assets against
   liabilities + equity only.  With no closing entries the P&L has not been
   rolled into equity, so a perfectly balanced ledger with any income or
   expense activity reported a false "out of balance" -- the difference was
   exactly net income.  The ledger's real identity as of a date is
   ``assets == liabilities + equity + revenue - expenses``.

2. The ``Business_Transactions`` and ``Medical_Expenses`` detail sheets in
   ``export_tax_report_xlsx`` listed gross debits (and voided originals),
   while ``Summary`` / ``medical_expenses_total`` use signed net activity.
   A refund or a void therefore made the detail sum disagree with the
   summary it is supposed to itemise.
"""
import os
from decimal import Decimal

from openpyxl import load_workbook

import html_renderers
import report_builders
from ledger import GeneralLedger

DEK = "ab" * 32
AS_OF = "2026-01-31"
START, END = "2026-01-01", "2026-01-31"

CATEGORY_MAP = {
    "Professional Dues": ["RCDSO Dues"],
    "Continuing Education": ["CE Courses"],
}
MEDICAL_ACCOUNTS = ["Medical Expenses"]


def _ledger(tmp_path):
    return GeneralLedger(str(tmp_path / "report_correctness.db"), DEK)


def _sheet_rows(ws):
    header = [cell.value for cell in ws[1]]
    for row in ws.iter_rows(min_row=2, values_only=True):
        if all(v is None for v in row):
            continue
        yield dict(zip(header, row))


def _amount(value):
    return Decimal(str(value))


# ---------------------------------------------------------------------------
# Balance-sheet check
# ---------------------------------------------------------------------------

def test_balanced_ledger_with_income_passes_the_balance_check(tmp_path):
    """Income/expense activity, no closing entries: A = L + E + R - X holds."""
    gl = _ledger(tmp_path)
    ok, msg = gl.record_transaction(
        "2026-01-05", "salary",
        [("Checking Account", "5000.00", "0"), ("Salary Income", "0", "5000.00")],
    )
    assert ok, msg
    ok, msg = gl.record_transaction(
        "2026-01-06", "groceries",
        [("Groceries", "50.25", "0"), ("Checking Account", "0", "50.25")],
    )
    assert ok, msg

    built = report_builders.build_balance_sheet(gl, AS_OF)

    check = built["balance_check"]
    assert check["balanced"] is True, (
        f"a balanced ledger with income reported out of balance by "
        f"{check['difference']}"
    )
    assert check["difference"] == Decimal("0.00")


def test_genuinely_unbalanced_ledger_still_fails_the_balance_check(tmp_path):
    """Corrupt one account's entries so the identity no longer holds.

    The check must not simply be disabled: an asset posted without a
    counter-entry has to be reported as out of balance.
    """
    gl = _ledger(tmp_path)
    ok, msg = gl.record_transaction(
        "2026-01-05", "salary",
        [("Checking Account", "1000.00", "0"), ("Salary Income", "0", "1000.00")],
    )
    assert ok, msg
    # Deliberate corruption: an asset debit with no credit side at all.
    gl.accounts["Checking Account"].add_entry(
        "2026-01-15", "corrupt opening balance", Decimal("10.00"), Decimal("0.00")
    )

    built = report_builders.build_balance_sheet(gl, AS_OF)

    check = built["balance_check"]
    assert check["balanced"] is False, "the unbalanced ledger passed the check"
    assert check["difference"] == Decimal("10.00")


# ---------------------------------------------------------------------------
# Tax report detail vs summary
# ---------------------------------------------------------------------------

def _tax_ledger(tmp_path):
    gl = _ledger(tmp_path)
    gl.create_account("RCDSO Dues", "Expense")
    gl.create_account("CE Courses", "Expense")
    gl.create_account("Medical Expenses", "Expense")
    return gl


def _void(gl, description):
    tx = next(t for t in gl.transactions if t.description == description)
    ok, msg = gl.void_transaction(tx.id)
    assert ok, msg


def test_tax_detail_sums_to_summary_with_refund_and_void(tmp_path):
    gl = _tax_ledger(tmp_path)
    # Business: a charge, a partial refund, and a charge later voided.
    ok, msg = gl.record_transaction(
        "2026-01-06", "dues",
        [("RCDSO Dues", "800.00", "0"), ("Checking Account", "0", "800.00")],
    )
    assert ok, msg
    ok, msg = gl.record_transaction(
        "2026-01-07", "dues refund",
        [("Checking Account", "200.00", "0"), ("RCDSO Dues", "0", "200.00")],
    )
    assert ok, msg
    ok, msg = gl.record_transaction(
        "2026-01-08", "CE course",
        [("CE Courses", "300.00", "0"), ("Checking Account", "0", "300.00")],
    )
    assert ok, msg
    _void(gl, "CE course")

    # Medical: same shape.
    ok, msg = gl.record_transaction(
        "2026-01-09", "dentist",
        [("Medical Expenses", "250.00", "0"), ("Checking Account", "0", "250.00")],
    )
    assert ok, msg
    ok, msg = gl.record_transaction(
        "2026-01-10", "dentist refund",
        [("Checking Account", "50.00", "0"), ("Medical Expenses", "0", "50.00")],
    )
    assert ok, msg
    ok, msg = gl.record_transaction(
        "2026-01-11", "medical scan",
        [("Medical Expenses", "120.00", "0"), ("Checking Account", "0", "120.00")],
    )
    assert ok, msg
    _void(gl, "medical scan")

    export_path = tmp_path / "tax_report.xlsx"
    gl.export_tax_report_xlsx(
        START, END, str(export_path),
        category_map=CATEGORY_MAP,
        include_medical=True,
        medical_accounts=MEDICAL_ACCOUNTS,
    )
    wb = load_workbook(export_path, data_only=True)

    summary = {row["Metric"]: row["Value"] for row in _sheet_rows(wb["Summary"])}
    summary_expenses = _amount(summary["Total Expenses"])

    biz_total = sum(
        (_amount(row["Amount"]) for row in _sheet_rows(wb["Business_Transactions"])),
        Decimal("0.00"),
    )
    assert biz_total == summary_expenses == Decimal("600.00"), (
        f"Business_Transactions detail sums to {biz_total}, "
        f"summary says {summary_expenses}"
    )

    med_total = sum(
        (_amount(row["Amount"]) for row in _sheet_rows(wb["Medical_Expenses"])),
        Decimal("0.00"),
    )
    expected_medical = gl.medical_expenses_total(START, END, medical_accounts=MEDICAL_ACCOUNTS)
    assert med_total == expected_medical == Decimal("200.00"), (
        f"Medical_Expenses detail sums to {med_total}, "
        f"medical_expenses_total says {expected_medical}"
    )


def test_tax_detail_applies_the_signed_category_map(tmp_path):
    """A {account, sign: -1} entry must flip the detail rows too.

    Summary Total Expenses already carries the sign through
    aggregate_by_category; the Business_Transactions itemisation has to use
    the same account -> sign map or the two disagree by twice the amount.
    """
    gl = _tax_ledger(tmp_path)
    ok, msg = gl.record_transaction(
        "2026-01-06", "dues",
        [("RCDSO Dues", "800.00", "0"), ("Checking Account", "0", "800.00")],
    )
    assert ok, msg
    ok, msg = gl.record_transaction(
        "2026-01-07", "dues refund",
        [("Checking Account", "200.00", "0"), ("RCDSO Dues", "0", "200.00")],
    )
    assert ok, msg

    signed_map = {"Professional Dues": [{"account": "RCDSO Dues", "sign": -1}]}
    export_path = tmp_path / "signed_tax_report.xlsx"
    gl.export_tax_report_xlsx(
        START, END, str(export_path),
        category_map=signed_map,
        include_medical=False,
    )
    wb = load_workbook(export_path, data_only=True)

    summary = {row["Metric"]: row["Value"] for row in _sheet_rows(wb["Summary"])}
    summary_expenses = _amount(summary["Total Expenses"])
    assert summary_expenses == Decimal("-600.00")

    rows = {row["Description"]: _amount(row["Amount"])
            for row in _sheet_rows(wb["Business_Transactions"])}
    assert rows["dues"] == Decimal("-800.00")
    assert rows["dues refund"] == Decimal("200.00")

    detail_total = sum(rows.values(), Decimal("0.00"))
    assert detail_total == summary_expenses, (
        f"Business_Transactions detail sums to {detail_total}, "
        f"summary says {summary_expenses}"
    )


# ---------------------------------------------------------------------------
# Balance-check wording
# ---------------------------------------------------------------------------

def test_passing_balance_check_wording_names_current_earnings(tmp_path):
    """The rendered passing label must name the identity the check uses.

    ``build_balance_sheet`` includes the unclosed P&L (revenue - expenses);
    a caption that stops at "Liabilities + Equity" shows a visibly false
    equation on any income-bearing ledger.
    """
    gl = _ledger(tmp_path)
    ok, msg = gl.record_transaction(
        "2026-01-05", "salary",
        [("Checking Account", "1000.00", "0"), ("Salary Income", "0", "1000.00")],
    )
    assert ok, msg

    built = report_builders.build_balance_sheet(gl, AS_OF)
    assert built["balance_check"]["balanced"] is True

    html = html_renderers.render_balance_sheet_statement_html(built, "As of 2026-01-31")
    assert "Balance check: Assets = Liabilities + Equity + Current earnings" in html, (
        "the passing balance-check label does not name current earnings"
    )

