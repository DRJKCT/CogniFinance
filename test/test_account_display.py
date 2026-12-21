"""
test_account_display.py -- labels wherever an account is shown or chosen.

The stored name stays the identity (item data); the label is what a person
reads. A combo asked for an account that no longer exists refuses rather than
silently selecting a different one.
"""
import os
import pathlib
import sys
from decimal import Decimal

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

pytest.importorskip("PySide6")

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

import home_data
import ui_helpers

D = Decimal


class FakeAccount:
    def __init__(self, name, account_type, label=None, currency="CAD"):
        self.name = name
        self.account_type = account_type
        self.report_line = None
        self.currency = currency
        self.label = label

    @property
    def display_label(self):
        return self.label or self.name

    def get_balance(self):
        return D("10.00")

    def get_native_balance(self):
        return D("10.00")


class FakeLedger:
    def __init__(self):
        self.base_currency = "CAD"
        self.accounts = {
            "Checking Account": FakeAccount("Checking Account", "Asset"),
            "Credit Card": FakeAccount("Credit Card", "Liability"),
            "Groceries": FakeAccount("Groceries", "Expense", label="Food"),
        }

    def account_display_label(self, name):
        account = self.accounts.get(name)
        return account.display_label if account is not None else name


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def test_combo_shows_labels_and_keeps_the_stored_name(app):
    combo = ui_helpers.create_account_combo(FakeLedger(), "Groceries")
    assert combo.currentText() == "Food"
    assert combo.currentData(Qt.ItemDataRole.UserRole) == "Groceries"
    assert [combo.itemText(i) for i in range(combo.count())] == sorted(
        ["Checking Account", "Credit Card", "Food"])


def test_combo_refuses_a_missing_name_instead_of_selecting_index_zero(app):
    combo = ui_helpers.create_account_combo(FakeLedger(), "Deleted Account")
    assert combo.currentIndex() == -1
    assert combo.currentData(Qt.ItemDataRole.UserRole) is None


def test_home_rows_carry_the_label_and_sort_by_it():
    rows, _count = home_data.everyday_accounts(FakeLedger(), 10)
    assert [(row.name, row.label) for row in rows] == [
        ("Checking Account", "Checking Account"),
        ("Credit Card", "Credit Card"),
    ]


def test_a_category_label_uses_the_account_label():
    ledger = FakeLedger()
    line = type("Line", (), {"account_name": "Groceries", "dr": D("5"), "cr": D("0")})()
    tx = type("Tx", (), {"lines": [line]})()
    assert home_data.category_label(ledger, tx) == "Food"
