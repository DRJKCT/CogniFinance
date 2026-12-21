"""P4-1 (t_8no9f342): Pro display cells follow the ledger/base currency.

The unified formatter (currency.format_money) already knew JPY has no minor
unit and GBP is a pound sign; these Pro display surfaces were the call sites
that still hard-coded a bare 2-decimal number or a leading '$'. Every test here
asserts the rendered text, not the helper, so a call site that skips the
formatter fails.
"""
import os
import re
from datetime import date
from decimal import Decimal as D
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("MPLBACKEND", "Agg")

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pytest
from PySide6.QtWidgets import QApplication, QDialog

import graphs
from ledger import GeneralLedger

DEK = "00" * 32
ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def _ledger(tmp_path, name, base):
    gl = GeneralLedger(str(tmp_path / name), DEK)
    assert gl.set_base_currency(base)[0]
    return gl


def _post(gl, amount="1234.56", when=None, description="row"):
    ok, msg = gl.record_transaction(
        when or date.today().isoformat(), description,
        [("Groceries", amount, "0"), ("Checking Account", "0", amount)])
    assert ok, msg
    return gl.last_posted_id


def _drain_qt():
    """AddEditTab schedules a layout callback; run it so the tab is settled."""
    QApplication.processEvents()


# ------------------------------------------------------------ Add/Edit tab ---

def test_add_edit_table_shows_the_ledger_currency(tmp_path):
    from add_edit_tab import AddEditTab

    gl = _ledger(tmp_path, "gbp_add_edit.db", "GBP")
    _post(gl)
    tab = AddEditTab(gl)
    try:
        _drain_qt()
        assert tab.tx_table2.rowCount() == 1
        cell = tab.tx_table2.item(0, 4).text()
        assert cell == "\u00a31,234.56", cell
        assert "$" not in cell, cell
    finally:
        tab.deleteLater()
        _drain_qt()


def test_add_edit_table_drops_the_decimals_of_a_zero_decimal_currency(tmp_path):
    from add_edit_tab import AddEditTab

    gl = _ledger(tmp_path, "jpy_add_edit.db", "JPY")
    _post(gl, "1000")
    tab = AddEditTab(gl)
    try:
        _drain_qt()
        cell = tab.tx_table2.item(0, 4).text()
        assert cell == "\u00a51,000", cell
    finally:
        tab.deleteLater()
        _drain_qt()


# --------------------------------------------------------- Transactions tab ---

def test_transactions_tab_shows_the_ledger_currency(tmp_path):
    from ui_transactions_tab import TransactionsTab

    gl = _ledger(tmp_path, "gbp_tx_tab.db", "GBP")
    _post(gl)
    tab = TransactionsTab(gl)
    try:
        cell = tab.tx_table.item(0, 3).text()
        assert cell == "\u00a31,234.56", cell
        assert "$" not in cell, cell
    finally:
        tab.deleteLater()


def test_transactions_tab_drops_the_decimals_of_a_zero_decimal_currency(tmp_path):
    from ui_transactions_tab import TransactionsTab

    gl = _ledger(tmp_path, "jpy_tx_tab.db", "JPY")
    _post(gl, "1000")
    tab = TransactionsTab(gl)
    try:
        cell = tab.tx_table.item(0, 3).text()
        assert cell == "\u00a51,000", cell
    finally:
        tab.deleteLater()


# ------------------------------------------------------------- audit history ---

def _audit_summaries(tmp_path, name, base, amount):
    from audit_tab import AuditTab

    gl = _ledger(tmp_path, name, base)
    _post(gl, amount)
    tab = AuditTab(gl.db_path, gl.dek_hex, ledger=gl)
    try:
        return [tab.table.item(row, 5).text() for row in range(tab.table.rowCount())]
    finally:
        tab.deleteLater()


def test_audit_history_cell_shows_the_ledger_currency(tmp_path):
    summaries = _audit_summaries(tmp_path, "gbp_audit.db", "GBP", "1234.56")
    assert any("\u00a31,234.56" in text for text in summaries), summaries
    assert not any("$" in text for text in summaries), summaries


def test_audit_history_cell_drops_the_decimals_of_a_zero_decimal_currency(tmp_path):
    summaries = _audit_summaries(tmp_path, "jpy_audit.db", "JPY", "1000")
    assert any("\u00a51,000" in text for text in summaries), summaries


# -------------------------------------------------------------- chart labels ---

def test_chart_labels_use_the_base_currency_symbol(tmp_path):
    from datetime import datetime

    gl = _ledger(tmp_path, "gbp_charts.db", "GBP")
    _post(gl, "100.00", when="2026-01-05")
    start, end = datetime(2026, 1, 1), datetime(2026, 1, 31)

    figures = []
    try:
        fig, ax = plt.subplots()
        figures.append(fig)
        graphs.ChartFactory.income_vs_expenses_over_time(gl, ax, start, end)
        assert "\u00a3" in ax.get_ylabel(), ax.get_ylabel()
        assert "$" not in ax.get_ylabel(), ax.get_ylabel()

        fig, ax = plt.subplots()
        figures.append(fig)
        graphs.ChartFactory.net_worth_trend(gl, ax, start, end)
        assert "\u00a3" in ax.get_ylabel(), ax.get_ylabel()
        assert "$" not in ax.get_ylabel(), ax.get_ylabel()

        fig, ax = plt.subplots()
        figures.append(fig)
        graphs.ChartFactory.top_spending_categories(gl, ax, start, end)
        assert "\u00a3" in ax.get_xlabel(), ax.get_xlabel()
        assert "$" not in ax.get_xlabel(), ax.get_xlabel()
        bar_texts = [text.get_text() for text in ax.texts]
        assert any("\u00a3100.00" in text for text in bar_texts), bar_texts
        assert not any("$" in text for text in bar_texts), bar_texts

        fig, ax = plt.subplots()
        figures.append(fig)
        graphs.ChartFactory.year_over_year_comparison(gl, ax)
        assert "\u00a3" in ax.get_ylabel(), ax.get_ylabel()
        assert "$" not in ax.get_ylabel(), ax.get_ylabel()
    finally:
        for fig in figures:
            plt.close(fig)


def test_chart_value_labels_use_the_currency_decimals(tmp_path):
    from datetime import datetime

    gl = _ledger(tmp_path, "jpy_charts.db", "JPY")
    _post(gl, "1000", when="2026-01-05")

    fig, ax = plt.subplots()
    try:
        graphs.ChartFactory.top_spending_categories(
            gl, ax, datetime(2026, 1, 1), datetime(2026, 1, 31))
        bar_texts = [text.get_text().strip() for text in ax.texts]
        assert "\u00a51,000" in bar_texts, bar_texts
    finally:
        plt.close(fig)


# ------------------------------------------------------------ import preview ---

def _import_preview_amounts(tmp_path, name, base, amount):
    from import_manager import SuggestedMatchesDialog

    gl = _ledger(tmp_path, name, base)
    tx_id = _post(gl, amount)
    matches = [{
        "parsed_tx": {
            "date": date.today().isoformat(),
            "description": "COFFEE SHOP",
            "amount": float(amount),
            "contra_account": "Groceries",
        },
        "pending_id": tx_id,
    }]
    dialog = SuggestedMatchesDialog(matches, gl)
    try:
        parent = dialog.tree.topLevelItem(0)
        child = parent.child(0)
        return parent.text(3), child.text(3)
    finally:
        dialog.deleteLater()


def test_import_preview_amounts_show_the_ledger_currency(tmp_path):
    parent, child = _import_preview_amounts(tmp_path, "gbp_import.db", "GBP", "1234.56")
    assert parent == "\u00a31,234.56", parent
    assert child == "\u00a31,234.56", child


def test_import_preview_amounts_use_the_currency_decimals(tmp_path):
    parent, child = _import_preview_amounts(tmp_path, "jpy_import.db", "JPY", "1000")
    assert parent == "\u00a51,000", parent
    assert child == "\u00a51,000", child


# ----------------------------------------------------------- investment form ---

def _specific_sell_form(gl, symbol="SPEC"):
    from investment_engine import InvestmentEngine
    import investment_forms as F

    eng = InvestmentEngine(gl)
    ok, msg = eng.add_holding(
        symbol, eng.default_ledger_account_name(symbol),
        "Investment \u2014 Equities", cost_basis_method="SPECIFIC")
    assert ok, msg
    ok, msg = eng.buy(symbol, "2026-01-05", D("10"), D("10"), "Checking Account")
    assert ok, msg
    return F.SellForm(eng, positions=[(symbol, None)], show_account=False,
                      cash_names=["Checking Account"])


def test_lot_picker_form_text_shows_the_ledger_currency(tmp_path, monkeypatch):
    gl = _ledger(tmp_path, "gbp_lot_picker.db", "GBP")
    form = _specific_sell_form(gl)

    seen = {}

    def fake_exec(dialog):
        seen["dialog"] = dialog
        dialog._edits[0].setText("10")
        return QDialog.DialogCode.Rejected

    monkeypatch.setattr(QDialog, "exec", fake_exec)

    selections, problem = form._pick_lots("SPEC", None, D("10"))
    assert problem is None
    assert selections is None
    text = seen["dialog"].status.text()
    assert "\u00a3100.00" in text, text
    assert "$" not in text, text


# ------------------------------------------- documented fallbacks stay alone ---

_MONEY_DISPLAY_FILES = (
    "add_edit_tab.py",
    "ui_transactions_tab.py",
    "graphs.py",
    "audit_tab.py",
    "import_manager.py",
    "investment_forms.py",
    # P2-1 already routed this tab's refresh through format_money; only the
    # pre-refresh banner literal was left, and it is a known amount with the
    # ledger reachable, so it belongs on this list too.
    "budgets_tab.py",
)

_HARD_CODED = re.compile(r"\$\s*\{|f[\"'][^\"']*\$|,\s*\.2f|:\.2f")


def test_no_undocumented_hard_coded_money_formatting_on_the_display_paths():
    """c2: the only '$'/2-decimal rendering left is the documented no-currency
    fallback inside currency.format_money itself (callers pass code=None).

    If a future change genuinely needs a literal, add the file and reason here
    so the exception is reviewable; an unexplained match is the bug this test
    exists to catch.
    """
    offenders = []
    for name in _MONEY_DISPLAY_FILES:
        for number, line in enumerate((ROOT / name).read_text(encoding="utf-8").splitlines(), 1):
            if _HARD_CODED.search(line):
                offenders.append(f"{name}:{number}: {line.strip()}")
    assert offenders == [], offenders
