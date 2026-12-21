"""
test_accounts_currency.py -- the Accounts table, the currency picker, and the
base-currency refresh.

Ported from the old script-style ``test/test_ui.py``, which ran its assertions
at import time, replaced ``config`` and ~40 modules in ``sys.modules`` with
mocks, created its own QApplication and wrote to ``/tmp``. That file reported
"no tests ran" to pytest and poisoned every suite it was collected with.

The coverage lives here now, on the shared ``test/ui`` fixtures: a real ledger,
a real QApplication, and monkeypatched dialogs that are restored after each
test.
"""
import types
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from PySide6.QtWidgets import QComboBox, QDialog, QLineEdit, QTableWidget, QWidget

import ui_support as S
from ui_main import BudgetApp

# The BudgetApp methods these tests drive, bound onto a stand-in widget.
BOUND = (
    "refresh_accounts_table", "refresh_account_combos", "_currency_picker",
    "_currency_from_picker", "add_new_account", "edit_selected_account",
    "_foreign_accounts_html", "_on_base_currency_changed",
)


@pytest.fixture(autouse=True)
def recorded_messages(monkeypatch):
    """Record message boxes instead of letting the suite's guard raise on them.

    add_new_account() and edit_selected_account() report success through
    QMessageBox.information; the old file replaced the class methods globally
    and never restored them.
    """
    log = S.MessageLog()
    log.install(monkeypatch)
    return log


@pytest.fixture
def shell(gl, qapp):
    """A stand-in BudgetApp carrying only what the account methods touch.

    qapp is required: a QWidget cannot be constructed before the application
    object exists (Qt aborts the process, it does not raise).
    """
    f = QWidget()
    f.gl = gl
    f.accounts_table = QTableWidget()
    f.tab_accounts = types.SimpleNamespace(ledger=gl)
    f._accounts_table_wide = False
    f.tab_rules = MagicMock()
    f.tab_transactions = MagicMock()
    f.tab_transactions2 = MagicMock()
    f.tab_budgets = MagicMock()
    f.refresh_overview = MagicMock()
    f.refresh_balance_sheet = MagicMock()
    for name in BOUND:
        setattr(f, name, getattr(BudgetApp, name).__get__(f))
    return f


@pytest.fixture
def cad(shell, gl):
    """The shell over a ledger whose base currency is CAD."""
    ok, msg = gl.set_base_currency("CAD")
    assert ok, msg
    return shell


def drive_dialog(monkeypatch, fill):
    """Make QDialog.exec fill the dialog and accept it; returns the dialogs seen.

    monkeypatch restores the real exec at teardown, so nothing leaks into the
    next test (the old file assigned QDialog.exec globally and never undid it).
    """
    seen = []

    def fake_exec(dialog):
        seen.append(dialog)
        fill(dialog)
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(QDialog, "exec", fake_exec)
    return seen


def select_row(shell, name):
    table = shell.accounts_table
    for row in range(table.rowCount()):
        if table.item(row, 0).text() == name:
            table.setCurrentCell(row, 0)
            table.selectRow(row)
            return
    raise AssertionError(f"{name!r} is not in the accounts table")


def fill_account_dialog(name, acc_type, typed_currency):
    """The scripted click for an add/edit account dialog."""

    def fill(dialog):
        dialog.findChildren(QLineEdit)[0].setText(name)
        combos = dialog.findChildren(QComboBox)
        combos[0].setCurrentText(acc_type)
        if combos[1].isEnabled():
            combos[1].lineEdit().setText(typed_currency)

    return fill


def seed_foreign_money(gl):
    """A CAD ledger holding USD: one deposit, one CAD->USD transfer at 1.30."""
    ok, msg = gl.create_account("USD Savings", "Asset", currency="USD")
    assert ok, msg
    ok, msg = gl.set_fx_rate("2026-01-01", "USD", "CAD", "1.30")
    assert ok, msg
    ok, msg = gl.record_transaction(
        "2026-01-02", "pay", [("Chequing", "5000", "0"), ("Salary Income", "0", "5000")]
    )
    assert ok, msg
    ok, msg = gl.transfer_funds(
        "2026-01-05", "to usd", "Chequing", "USD Savings", "1300", to_amount="1000"
    )
    assert ok, msg


# --------------------------------------------------------------- the table ---

def test_base_only_ledger_keeps_the_two_column_table(cad, gl):
    cad.accounts_table.setColumnCount(2)
    cad.refresh_accounts_table()

    assert cad.accounts_table.columnCount() == 2
    assert not cad._accounts_table_wide
    assert cad._foreign_accounts_html(gl) == ""


def test_table_shows_currency_and_the_converted_balance(cad, gl):
    seed_foreign_money(gl)
    cad.refresh_accounts_table()

    table = cad.accounts_table
    assert table.columnCount() == 4
    assert cad._accounts_table_wide

    rows = {
        table.item(r, 0).text(): [table.item(r, c).text() for c in range(4)]
        for r in range(table.rowCount())
    }
    assert rows["USD Savings"][2:] == ["USD", "1,000.00 USD"]
    assert rows["Chequing"][2:] == ["CAD", "3,700.00 CAD"]

    usd_row = next(r for r in range(table.rowCount()) if table.item(r, 0).text() == "USD Savings")
    assert "1,300.00 CAD" in table.item(usd_row, 3).toolTip()


def test_balance_sheet_block_lists_the_foreign_accounts(cad, gl):
    seed_foreign_money(gl)

    html = cad._foreign_accounts_html(gl)

    assert "USD Savings" in html
    assert "1,000.00 USD" in html
    assert "1,300.00 CAD" in html
    assert "not revalued" in html


# ---------------------------------------------------------- the add dialog ---

@pytest.mark.parametrize(
    "name,acc_type,typed,expected",
    [
        ("USD Savings", "Asset", "usd", "USD"),
        ("Visa EUR", "Liability", "EUR", "EUR"),
        # The picker is disabled for a type that cannot hold a currency, so
        # whatever was typed is ignored and the base currency wins.
        ("Dining", "Expense", "USD", "CAD"),
        ("Plain Asset", "Asset", "CAD", "CAD"),
    ],
)
def test_add_account_records_the_currency(cad, gl, monkeypatch, name, acc_type, typed, expected):
    drive_dialog(monkeypatch, fill_account_dialog(name, acc_type, typed))

    cad.add_new_account()

    assert name in gl.accounts
    assert gl.accounts[name].currency == expected


def test_add_account_rejects_an_unknown_currency(cad, gl, monkeypatch, recorded_messages):
    drive_dialog(monkeypatch, fill_account_dialog("Bad", "Asset", "US"))

    cad.add_new_account()

    assert "Bad" not in gl.accounts
    assert recorded_messages.records[-1].kind == "warning"


# --------------------------------------------------------- the edit dialog ---

def test_edit_dialog_locks_the_currency_once_the_account_has_entries(cad, gl, monkeypatch):
    seed_foreign_money(gl)
    cad.refresh_accounts_table()

    state = {}

    def fill(dialog):
        combos = dialog.findChildren(QComboBox)
        state["enabled"] = combos[1].isEnabled()
        if combos[1].isEnabled():
            combos[1].lineEdit().setText("EUR")

    select_row(cad, "USD Savings")
    drive_dialog(monkeypatch, fill)
    cad.edit_selected_account()

    assert state["enabled"] is False
    assert gl.accounts["USD Savings"].currency == "USD"


def test_edit_dialog_allows_a_currency_change_before_entries(cad, gl, monkeypatch):
    ok, msg = gl.create_account("Visa EUR", "Liability", currency="EUR")
    assert ok, msg
    cad.refresh_accounts_table()

    state = {}

    def fill(dialog):
        combos = dialog.findChildren(QComboBox)
        state["enabled"] = combos[1].isEnabled()
        if combos[1].isEnabled():
            combos[1].lineEdit().setText("GBP")

    select_row(cad, "Visa EUR")
    drive_dialog(monkeypatch, fill)
    cad.edit_selected_account()

    assert state["enabled"] is True
    assert gl.accounts["Visa EUR"].currency == "GBP"


def test_edit_dialog_resets_a_non_capable_type_to_the_base_currency(cad, gl, monkeypatch):
    ok, msg = gl.create_account("Visa EUR", "Liability", currency="EUR")
    assert ok, msg
    cad.refresh_accounts_table()

    def fill(dialog):
        dialog.findChildren(QComboBox)[0].setCurrentText("Expense")

    select_row(cad, "Visa EUR")
    drive_dialog(monkeypatch, fill)
    cad.edit_selected_account()

    assert gl.accounts["Visa EUR"].currency == "CAD"


# --------------------------------------------------------------- the wiring ---

def test_refresh_account_combos_calls_every_tab(cad):
    cad.refresh_account_combos()

    assert cad.tab_budgets.refresh_account_dropdown.called
    assert cad.tab_transactions2.refresh_account_dropdown.called


def test_base_currency_change_refreshes_the_app(cad):
    cad._on_base_currency_changed("EUR")

    assert cad.refresh_overview.called
    assert cad.refresh_balance_sheet.called


def test_settings_tab_is_wired_to_the_base_currency_handler():
    source = (Path(__file__).resolve().parents[2] / "ui_main.py").read_text(encoding="utf-8")

    assert "base_currency_changed.connect(self._on_base_currency_changed)" in source
