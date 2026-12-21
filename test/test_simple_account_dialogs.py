"""
test_simple_account_dialogs.py -- the Simple create and rename dialogs.

The create dialog asks only for a name and have/owe; the rename dialog picks an
everyday account and sets its label. Both report refusals instead of accepting.
"""
import os
import pathlib
import sys
from decimal import Decimal

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

pytest.importorskip("PySide6")

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from PySide6.QtWidgets import QApplication, QMessageBox

import quick_add

D = Decimal


class FakeAccount:
    def __init__(self, name, account_type, label=None):
        self.name = name
        self.account_type = account_type
        self.report_line = None
        self.currency = "CAD"
        self.label = label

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
            "Salary": FakeAccount("Salary", "Revenue"),
        }
        self.created = []
        self.labels = []

    def create_account(self, name, account_type, actor=None, surface=None):
        self.created.append((name, account_type, surface))
        self.accounts[name] = FakeAccount(name, account_type)
        return True, f"Account '{name}' created."

    def set_account_label(self, name, label, actor=None, surface=None):
        self.labels.append((name, label, surface))
        self.accounts[name].label = label or None
        return True, "Account label updated."

    def account_display_label(self, name):
        account = self.accounts.get(name)
        return account.display_label if account is not None else name

    def post_simple_transaction(self, *args, **kwargs):
        return True, "ok"


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def test_new_account_have(app):
    ledger = FakeLedger()
    dialog = quick_add.NewAccountDialog(ledger)
    dialog.name_edit.setText("Savings")
    dialog.have_radio.setChecked(True)

    dialog._on_create()

    assert dialog.stored_name == "Savings"
    assert ledger.created == [("Savings", "Asset", "simple")]


def test_new_account_owe(app):
    ledger = FakeLedger()
    dialog = quick_add.NewAccountDialog(ledger)
    dialog.name_edit.setText("Student loan")
    dialog.owe_radio.setChecked(True)

    dialog._on_create()

    assert dialog.stored_name == "Student loan"
    assert ledger.created == [("Student loan", "Liability", "simple")]


def test_new_account_requires_a_name(app, monkeypatch):
    warnings = []
    monkeypatch.setattr(QMessageBox, "warning",
                        lambda *args, **kwargs: warnings.append(args[2]))
    ledger = FakeLedger()
    dialog = quick_add.NewAccountDialog(ledger)

    dialog._on_create()

    assert dialog.stored_name is None
    assert ledger.created == []
    assert warnings


def test_rename_dialog_sets_the_label(app):
    ledger = FakeLedger()
    dialog = quick_add.RenameAccountDialog(ledger, current="Visa")
    assert dialog.account_combo.currentData() == "Visa"

    dialog.label_edit.setText("Credit card")
    dialog._on_save()

    assert dialog.stored_name == "Visa"
    assert ledger.labels == [("Visa", "Credit card", "simple")]


def test_quick_add_offers_both_links(app):
    body = quick_add.QuickAddBody(FakeLedger())
    assert body.new_account_link.text().startswith("New account")
    assert body.rename_account_link.text().startswith("Rename")
