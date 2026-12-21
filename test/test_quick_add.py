"""
test_quick_add.py -- the shared quick-add form's account selection and draft.

The form defaults to the first everyday account, but it must never silently
substitute a different account when the selected one disappears, and it must be
able to discard a half-typed draft when the ledger changes underneath it.
"""
import logging
import os
import pathlib
import sys
from decimal import Decimal

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

pytest.importorskip("PySide6")

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from PySide6.QtWidgets import QApplication

import quick_add

D = Decimal


class FakeAccount:
    def __init__(self, name, account_type, currency="CAD"):
        self.name = name
        self.account_type = account_type
        self.report_line = None
        self.currency = currency
        self.label = None

    @property
    def display_label(self):
        return self.label or self.name

    def get_balance(self):
        return D("0")

    def get_native_balance(self):
        return D("0")


class FakeLedger:
    def __init__(self):
        self.base_currency = "CAD"
        self.accounts = {
            "Checking": FakeAccount("Checking", "Asset"),
            "Visa": FakeAccount("Visa", "Liability"),
            "Groceries": FakeAccount("Groceries", "Expense"),
        }

    def account_display_label(self, name):
        account = self.accounts.get(name)
        return account.display_label if account is not None else name

    def post_simple_transaction(self, *args, **kwargs):
        return True, "ok"


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def body(app):
    return quick_add.QuickAddBody(FakeLedger())


def test_first_load_selects_the_first_everyday_account(body):
    assert body.account_combo.currentIndex() == 0
    assert body.account_combo.currentData() == "Checking"
    assert body.has_draft() is False


def test_a_gone_selection_is_not_replaced(body, caplog):
    body.account_combo.setCurrentIndex(body.account_combo.findData("Visa"))
    body._on_account_activated()
    assert body.account_combo.currentData() == "Visa"

    del body.ledger.accounts["Visa"]
    with caplog.at_level(logging.WARNING, logger="quick_add"):
        body.refresh_choices()

    assert body.account_combo.currentIndex() == -1
    assert body.account_combo.currentData() is None

    body.payee_edit.setText("Cafe")
    body.category_combo.setCurrentIndex(body.category_combo.findData("Groceries"))
    body.amount_edit.setText("4.50")
    body.add_button.click()
    assert body.status_label.text() == (
        "That account is no longer available \u2014 choose another.")
    assert any("Visa" in record.message for record in caplog.records)


def test_kind_of_a_non_account_returns_none(body):
    assert body._kind("Groceries") == "Expense"
    assert body._kind("Not an account") is None


def test_discard_draft_clears_and_reports(body):
    body.payee_edit.setText("Cafe")
    body.amount_edit.setText("4.50")
    body.account_combo.setCurrentIndex(body.account_combo.findData("Checking"))
    body._on_account_activated()

    assert body.has_draft() is True
    assert body.discard_draft() is True
    assert body.has_draft() is False
    assert body.payee_edit.text() == ""
    assert body.amount_edit.text() == ""
    assert body.account_combo.currentIndex() == 0
    assert body.discard_draft() is False
