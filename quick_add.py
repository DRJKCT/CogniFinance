"""
quick_add.py ver 0.2
For CogniFinance ver 0.9.73

The quick-add form used by both Simple Mode Home and Money, so there is
one implementation of "add a transaction the easy way".

It posts through GeneralLedger.post_simple_transaction, the same call
Pro Mode's Add/Edit screen uses, so every ledger rule applies equally.

One category list covers three cases, and the form says which before
the click:
    an expense account  -> an expense paid from the chosen account
    a revenue account   -> income received into the chosen account
    an account under "Transfer to" -> money moved between accounts
"""
import logging
from datetime import datetime
from typing import Callable, Optional

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit,
                             QPushButton, QDialog, QDialogButtonBox, QRadioButton,
                             QMessageBox)

import home_data
import ledger_messages
from config import actor_name
from simple_inputs import parse_amount
from simple_theme import LIGHT, DARK, fmt_money
from themed_combo import ThemedComboBox

logger = logging.getLogger(__name__)


class QuickAddBody(QWidget):
    data_modified = pyqtSignal()

    def __init__(self, ledger, parent=None, now_fn: Optional[Callable] = None):
        super().__init__(parent)
        self.ledger = ledger
        self._now_fn = now_fn or datetime.now
        self._theme = LIGHT
        self._account_chosen = False      # the user picked an account in this form
        self._account_missing = False     # the chosen account vanished on refresh

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        self.payee_edit = QLineEdit()
        self.payee_edit.setPlaceholderText("Who was it with?")
        self.category_combo = ThemedComboBox()
        self.amount_edit = QLineEdit()
        self.amount_edit.setPlaceholderText("0.00")
        self.account_combo = ThemedComboBox()
        for caption, widget in (("Payee", self.payee_edit),
                                ("Category or transfer", self.category_combo),
                                ("Amount", self.amount_edit),
                                ("Account", self.account_combo)):
            label = QLabel(caption)
            label.setObjectName("FieldLabel")
            layout.addWidget(label)
            layout.addWidget(widget)

        link_row = QHBoxLayout()
        self.new_account_link = QPushButton("New account\u2026")
        self.rename_account_link = QPushButton("Rename\u2026")
        for link in (self.new_account_link, self.rename_account_link):
            link.setFlat(True)
        self.new_account_link.clicked.connect(self._create_account)
        self.rename_account_link.clicked.connect(self._rename_account)
        link_row.addWidget(self.new_account_link)
        link_row.addWidget(self.rename_account_link)
        link_row.addStretch()
        layout.addLayout(link_row)

        self.payee_edit.setToolTip(
            "Who the transaction was with. This becomes the description you search for later.")
        self.category_combo.setToolTip(
            "An expense category (money out), a revenue category (money in), or "
            "'Transfer to' for money moved between your own accounts.")
        self.amount_edit.setToolTip("A positive amount. '$' and commas are ignored.")
        self.account_combo.setToolTip(
            "The account the money came from, or the account it went into.")

        self.disclosure_label = QLabel()
        self.disclosure_label.setToolTip(
            "What pressing Add will record, stated before you press it.")
        self.disclosure_label.setObjectName("Muted")
        self.disclosure_label.setWordWrap(True)
        layout.addWidget(self.disclosure_label)

        self.add_button = QPushButton("Add")
        self.add_button.setObjectName("PrimaryButton")
        self.add_button.clicked.connect(self._on_add)
        layout.addWidget(self.add_button)

        self.status_label = QLabel()
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)

        self.category_combo.currentIndexChanged.connect(self._update_disclosure)
        self.account_combo.currentIndexChanged.connect(self._update_disclosure)
        self.account_combo.activated.connect(self._on_account_activated)
        self.refresh_choices()

    def set_theme(self, theme: dict):
        self._theme = theme
        # The combo popups are separate windows the page stylesheet does
        # not fully reach; ThemedComboBox restyles them for this theme.
        is_dark = theme.get("page") == DARK["page"]
        for combo in (self.category_combo, self.account_combo):
            combo.set_dark_theme(is_dark)

    # ------------------------------------------------------------ choices

    def refresh_choices(self):
        keep_cat = self.category_combo.currentData()
        keep_acc = self.account_combo.currentData()
        self.category_combo.blockSignals(True)
        self.account_combo.blockSignals(True)

        self.category_combo.clear()
        self.category_combo.addItem("Select category\u2026", None)
        for name in sorted(self.ledger.accounts, key=str.lower):
            if self.ledger.accounts[name].account_type in ("Expense", "Revenue"):
                text = self.ledger.account_display_label(name)
                self.category_combo.addItem(text, name)
        everyday, _total = home_data.everyday_accounts(self.ledger, 10_000)
        if everyday:
            self.category_combo.insertSeparator(self.category_combo.count())
            self.category_combo.addItem("Transfer to\u2026", None)
            heading = self.category_combo.count() - 1
            self.category_combo.model().item(heading).setEnabled(False)
            for row in everyday:
                self.category_combo.addItem(row.label or row.name, row.name)

        self.account_combo.clear()
        for row in everyday:
            self.account_combo.addItem(row.label or row.name, row.name)

        # Category: keep the choice, or fall back to the placeholder.
        cat_idx = self.category_combo.findData(keep_cat) if keep_cat else 0
        self.category_combo.setCurrentIndex(cat_idx if cat_idx >= 0 else 0)

        # Account: only re-point when the user has chosen one. A choice that
        # disappears is cleared, never replaced with a different account.
        self._account_missing = False
        if not self._account_chosen:
            self.account_combo.setCurrentIndex(0)
        elif keep_acc:
            acc_idx = self.account_combo.findData(keep_acc)
            if acc_idx < 0:
                acc_idx = -1
                self._account_missing = True
                logger.warning(
                    "Quick-add account %r no longer exists; selection cleared.", keep_acc)
            self.account_combo.setCurrentIndex(acc_idx)
        else:
            self.account_combo.setCurrentIndex(-1)

        self.category_combo.blockSignals(False)
        self.account_combo.blockSignals(False)
        self._update_disclosure()
        if self._account_missing:
            self._set_status(
                "That account is no longer available \u2014 choose another.", True)

    def _kind(self, category: str) -> str:
        account = self.ledger.accounts.get(category)
        return account.account_type if account is not None else None

    def _on_account_activated(self, _index=None):
        """The user picked an account, so a later refresh must keep or clear it."""
        if self.account_combo.currentData():
            self._account_chosen = True
            self._account_missing = False

    def _create_account(self):
        dialog = NewAccountDialog(self.ledger, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        self.refresh_choices()
        if dialog.stored_name:
            self._account_chosen = True
            self._account_missing = False
            index = self.account_combo.findData(dialog.stored_name)
            if index >= 0:
                self.account_combo.setCurrentIndex(index)
        self._update_disclosure()
        self._set_status(f"Account '{dialog.stored_name}' created.", False)

    def _rename_account(self):
        dialog = RenameAccountDialog(self.ledger, self,
                                     self.account_combo.currentData())
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        self.refresh_choices()
        if dialog.stored_name:
            self._account_chosen = True
            index = self.account_combo.findData(dialog.stored_name)
            if index >= 0:
                self.account_combo.setCurrentIndex(index)
        self._update_disclosure()
        self._set_status("Account label updated.", False)

    def has_draft(self) -> bool:
        """Whether this form holds anything the user typed or chose."""
        return bool(self.payee_edit.text().strip() or self.amount_edit.text().strip()
                    or self._account_chosen)

    def discard_draft(self) -> bool:
        """Clear a half-typed transaction. Returns whether anything was cleared."""
        had_draft = self.has_draft()
        self.payee_edit.clear()
        self.amount_edit.clear()
        self._account_chosen = False
        self._account_missing = False
        self.refresh_choices()
        self.category_combo.setCurrentIndex(0)
        self._update_disclosure()
        self.status_label.clear()
        return had_draft

    def _update_disclosure(self, *_):
        """Say, before the click, what Add will record."""
        category = self.category_combo.currentData()
        account = self.account_combo.currentData()
        if not category or not account:
            self.disclosure_label.setText("")
            return
        kind = self._kind(category)
        if kind == "Expense":
            self.disclosure_label.setText(f"Records an expense paid from {account}.")
        elif kind == "Revenue":
            self.disclosure_label.setText(f"Records income received into {account}.")
        else:
            self.disclosure_label.setText(f"Moves money from {account} to {category}.")

    def _set_status(self, text: str, error: bool):
        color = self._theme["negative"] if error else self._theme["accent"]
        self.status_label.setStyleSheet(f"color: {color}; font-size: 12px;")
        self.status_label.setText(text)

    # ---------------------------------------------------------------- add

    def _on_add(self):
        payee = self.payee_edit.text().strip()
        category = self.category_combo.currentData()
        account = self.account_combo.currentData()
        if not payee:
            return self._set_status("Enter who the transaction was with.", True)
        if not category:
            return self._set_status("Choose a category or a transfer.", True)
        if not account:
            if self._account_missing:
                return self._set_status(
                    "That account is no longer available \u2014 choose another.", True)
            return self._set_status("Choose an account.", True)
        try:
            amount = parse_amount(self.amount_edit.text())
        except ValueError as problem:
            return self._set_status(str(problem), True)

        kind = self._kind(category)
        if kind == "Revenue":
            credit, debit = category, account        # income: category gives, account receives
        else:
            credit, debit = account, category        # expense or transfer: account gives
        when = self._now_fn().date().isoformat()
        ok, message = self.ledger.post_simple_transaction(when, payee, credit, debit, amount)
        if not ok:
            return self._set_status(ledger_messages.for_simple_mode(message), True)
        self.payee_edit.clear()
        self.amount_edit.clear()
        self._set_status(
            f"Added {payee}: {fmt_money(amount, code=self.ledger.base_currency)}",
            False)
        self.data_modified.emit()


class NewAccountDialog(QDialog):
    """Simple account creation: a name and the have/owe question."""

    def __init__(self, ledger, parent=None):
        super().__init__(parent)
        self.ledger = ledger
        self.stored_name = None
        self.setWindowTitle("New account")
        layout = QVBoxLayout(self)

        layout.addWidget(QLabel("Account name"))
        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("e.g. Savings")
        layout.addWidget(self.name_edit)

        layout.addWidget(QLabel("Is this money you have, or money you owe?"))
        self.have_radio = QRadioButton("Money I have")
        self.owe_radio = QRadioButton("Money I owe")
        self.have_radio.setChecked(True)
        layout.addWidget(self.have_radio)
        layout.addWidget(self.owe_radio)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._on_create)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _on_create(self):
        name = self.name_edit.text().strip()
        if not name:
            QMessageBox.warning(self, "New account", "Give the account a name.")
            return
        account_type = "Asset" if self.have_radio.isChecked() else "Liability"
        ok, message = self.ledger.create_account(
            name, account_type, actor=actor_name(), surface="simple")
        if not ok:
            QMessageBox.warning(self, "New account", message)
            return
        self.stored_name = name
        self.accept()


class RenameAccountDialog(QDialog):
    """Simple rename: pick an everyday account and set its label."""

    def __init__(self, ledger, parent=None, current=None):
        super().__init__(parent)
        self.ledger = ledger
        self.stored_name = None
        self.setWindowTitle("Rename account")
        layout = QVBoxLayout(self)

        layout.addWidget(QLabel("Account"))
        self.account_combo = ThemedComboBox()
        for name in sorted(ledger.accounts, key=str.lower):
            account = ledger.accounts[name]
            if (account.account_type in ("Asset", "Liability")
                    and getattr(account, "report_line", None) in
                    (None, "Cash and Cash Equivalents", "Credit Cards")):
                self.account_combo.addItem(account.display_label, name)
        layout.addWidget(self.account_combo)

        layout.addWidget(QLabel("Shown as"))
        self.label_edit = QLineEdit()
        self.label_edit.setPlaceholderText("Leave blank to use the account name")
        layout.addWidget(self.label_edit)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._on_save)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        if current:
            index = self.account_combo.findData(current)
            if index >= 0:
                self.account_combo.setCurrentIndex(index)
        self.account_combo.currentIndexChanged.connect(self._sync_label)
        self._sync_label()

    def _sync_label(self):
        name = self.account_combo.currentData()
        account = self.ledger.accounts.get(name) if name else None
        self.label_edit.setText((account.label or "") if account is not None else "")

    def _on_save(self):
        name = self.account_combo.currentData()
        if not name:
            QMessageBox.warning(self, "Rename account", "Choose an account.")
            return
        ok, message = self.ledger.set_account_label(
            name, self.label_edit.text(), actor=actor_name(), surface="simple")
        if not ok:
            QMessageBox.warning(self, "Rename account", message)
            return
        self.stored_name = name
        self.accept()
