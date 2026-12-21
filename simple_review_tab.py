"""
simple_review_tab.py ver 0.1
For CogniFinance ver 0.9.73

Simple Mode's Review screen: a capped queue of the rows that arrived from an
import and still need a decision.

This is a post-write cleanup queue, not a statement session. It lists what
``money_data.is_reviewable`` says still needs a look (unreconciled, not
voided/reversal, not a pending mobile row, not in a locked period) and offers
three actions: Mark reviewed, Edit (the shared Money dialog) and Void (the
shared ledger void). Marking uses the ledger's ``reconciled`` flag, which is
the cleared balance Pro Reconciliation uses. That overload is disclosed in the
screen before a mark and Undo is offered for the rows just marked.

One predicate, one count, one batch write entry point
(``GeneralLedger.mark_reconciled_many``). No new storage and no new row model:
the rows are ``money_data.TxRowData`` flattened out of ``MoneyData.days``.
"""
import logging
from datetime import datetime
from typing import Callable, List, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QFrame, QHBoxLayout, QHeaderView, QLabel,
    QMessageBox, QPushButton, QScrollArea, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget,
)

import ledger_messages
import money_data
from money_edit_dialog import MoneyEditDialog, confirm_void
from simple_money_tab import _default_amount_fn
from simple_theme import DARK, LIGHT, fmt_money, stylesheet

logger = logging.getLogger(__name__)

PAGE_SIZE = 50

CHECK_COL, DATE_COL, DESC_COL, ACCOUNT_COL, AMOUNT_COL = range(5)
HEADERS = ("", "Date", "Description", "Account / Category", "Amount")

#: Screen copy, kept as constants so the tests and the plan use the same words.
EMPTY_COPY = ("Nothing to review. Imported transactions appear here until you "
              "mark them reviewed.")
READ_ERROR_COPY = "The review queue could not be loaded. Try again."
NO_CHECKED_COPY = "Select at least one row."
MISSING_COPY = "That transaction could not be found."
MARK_REFUSED_COPY = "That row could not be marked; it is still in the list."


class SimpleReviewTab(QWidget):
    data_modified = Signal()

    def __init__(self, ledger, parent=None, amount_fn: Optional[Callable] = None,
                 now_fn: Optional[Callable] = None,
                 full_editor_fn: Optional[Callable] = None):
        super().__init__(parent)
        self.ledger = ledger
        self._amount_fn = amount_fn or _default_amount_fn()
        self._now_fn = now_fn or datetime.now
        #: None means complex rows are read-only from this screen: the shared
        #: dialog shows its own "use the full editor" copy and no button.
        self._full_editor_fn = full_editor_fn
        self.is_dark_mode = False
        self._theme = LIGHT
        self._limit = PAGE_SIZE
        #: The ids of the last successful mark. refresh() preserves them;
        #: Undo, a new mark, set_simple_mode and a row-changing action reset.
        self._last_mark_ids: List[int] = []
        self._build()
        self.refresh()

    # ----------------------------------------------------------------- build

    def _build(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        outer.addWidget(scroll)
        page = QWidget()
        page.setObjectName("ReviewPage")
        scroll.setWidget(page)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 20, 24, 24)
        layout.setSpacing(10)

        title = QLabel("Review")
        title.setObjectName("Greeting")
        layout.addWidget(title)

        self.count_label = QLabel()
        self.count_label.setObjectName("Muted")
        layout.addWidget(self.count_label)

        toolbar = QHBoxLayout()
        toolbar.setSpacing(8)
        self.select_all_checkbox = QCheckBox("Select all")
        self.select_all_checkbox.toggled.connect(self._toggle_all)
        toolbar.addWidget(self.select_all_checkbox)

        self.mark_button = QPushButton("Mark reviewed")
        self.mark_button.setObjectName("PrimaryButton")
        self.mark_button.clicked.connect(self._mark_checked)
        toolbar.addWidget(self.mark_button)

        self.undo_button = QPushButton("Undo")
        self.undo_button.setObjectName("SecondaryButton")
        self.undo_button.clicked.connect(self._undo_mark)
        toolbar.addWidget(self.undo_button)

        self.edit_button = QPushButton("Edit")
        self.edit_button.setObjectName("SecondaryButton")
        self.edit_button.clicked.connect(self._edit_current)
        toolbar.addWidget(self.edit_button)

        self.void_button = QPushButton("Void")
        self.void_button.setObjectName("SecondaryButton")
        self.void_button.clicked.connect(self._void_current)
        toolbar.addWidget(self.void_button)

        toolbar.addStretch()

        self.more_button = QPushButton(f"Show {PAGE_SIZE} more")
        self.more_button.setObjectName("SecondaryButton")
        self.more_button.clicked.connect(self._show_more)
        toolbar.addWidget(self.more_button)
        layout.addLayout(toolbar)

        self.rows_table = QTableWidget(0, len(HEADERS))
        self.rows_table.setHorizontalHeaderLabels(HEADERS)
        self.rows_table.verticalHeader().setVisible(False)
        self.rows_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows)
        self.rows_table.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection)
        self.rows_table.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers)
        self.rows_table.setShowGrid(False)
        self.rows_table.setWordWrap(False)
        self.rows_table.setTextElideMode(Qt.TextElideMode.ElideRight)
        header = self.rows_table.horizontalHeader()
        for column, mode in (
                (CHECK_COL, QHeaderView.ResizeMode.ResizeToContents),
                (DATE_COL, QHeaderView.ResizeMode.ResizeToContents),
                (DESC_COL, QHeaderView.ResizeMode.Stretch),
                (ACCOUNT_COL, QHeaderView.ResizeMode.ResizeToContents),
                (AMOUNT_COL, QHeaderView.ResizeMode.ResizeToContents)):
            header.setSectionResizeMode(column, mode)
        self.rows_table.itemChanged.connect(self._on_item_changed)
        self.rows_table.itemSelectionChanged.connect(self._update_actions)
        self.rows_table.doubleClicked.connect(lambda _index: self._edit_current())
        layout.addWidget(self.rows_table, 1)

        self.status_label = QLabel()
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)

        footer = QHBoxLayout()
        self.footer_label = QLabel()
        self.footer_label.setObjectName("Muted")
        footer.addWidget(self.footer_label)
        footer.addStretch()
        self.retry_button = QPushButton("Try again")
        self.retry_button.setObjectName("SecondaryButton")
        self.retry_button.clicked.connect(self.refresh)
        footer.addWidget(self.retry_button)
        layout.addLayout(footer)

        self.retry_button.setVisible(False)

    # ----------------------------------------------------------------- theme

    def set_dark_mode(self, is_dark: bool):
        self.is_dark_mode = bool(is_dark)
        self._theme = DARK if is_dark else LIGHT
        self.refresh()

    def set_simple_mode(self, simple: bool):
        """No-op beyond clearing Undo: this screen only exists in Simple Mode."""
        self._last_mark_ids = []
        self._update_actions()

    def _apply_theme(self):
        t = self._theme
        extra = f"""
            QTableWidget {{ background: {t['card']}; color: {t['text']};
                            border: 1px solid {t['border']}; border-radius: 8px; }}
            QHeaderView::section {{ background: {t['page']}; color: {t['muted']};
                                    border: none; padding: 4px; }}
            QCheckBox {{ color: {t['text']}; }}
        """
        self.setStyleSheet(stylesheet(t, "ReviewPage") + extra)

    # ------------------------------------------------------------------ data

    def refresh(self):
        """Re-read the queue. Last-mark ids survive so Undo stays available."""
        self._apply_theme()
        try:
            count = money_data.count_reviewable(self.ledger)
            locked = money_data.count_locked(self.ledger)
            data = money_data.build_money_data(
                self.ledger, self._now_fn().date(), self._amount_fn,
                period="all", reviewable_only=True, limit=self._limit)
        except Exception:
            logger.exception("Simple Review: could not load the review queue")
            self._show_read_error()
            return

        self.count_label.setText(self._count_text(count))
        self.status_label.setText(self._state_copy(data, locked))
        self.retry_button.setVisible(False)
        self._fill_rows(data)
        self.footer_label.setText(f"Showing {data.shown} of {data.total}")
        self.more_button.setVisible(data.total > data.shown)
        self.select_all_checkbox.blockSignals(True)
        self.select_all_checkbox.setChecked(False)
        self.select_all_checkbox.blockSignals(False)
        self._update_actions()

    @staticmethod
    def _count_text(count: int) -> str:
        if count == 1:
            return "1 transaction to review"
        return f"{count} transactions to review"

    @staticmethod
    def _state_copy(data, locked: int) -> str:
        messages = []
        if not data.days:
            messages.append(EMPTY_COPY)
        if locked:
            notice = ("1 row is in a locked period and cannot be reviewed here."
                      if locked == 1 else
                      f"{locked} rows are in a locked period and cannot be "
                      "reviewed here.")
            messages.append(f"{notice} {ledger_messages.LOCK_ADVICE_SIMPLE}")
        return "\n\n".join(messages)

    def _fill_rows(self, data):
        rows = [row for day in data.days for row in day.rows
                if row.tx_id is not None]
        self.rows_table.blockSignals(True)
        try:
            self.rows_table.setRowCount(len(rows))
            for index, row in enumerate(rows):
                check = QTableWidgetItem()
                check.setFlags(Qt.ItemFlag.ItemIsEnabled
                               | Qt.ItemFlag.ItemIsUserCheckable)
                check.setCheckState(Qt.CheckState.Unchecked)
                check.setData(Qt.ItemDataRole.UserRole, row.tx_id)
                self.rows_table.setItem(index, CHECK_COL, check)

                for column, text in (
                        (DATE_COL, row.date),
                        (DESC_COL, row.description),
                        (ACCOUNT_COL, self._account_text(row))):
                    item = QTableWidgetItem(text)
                    item.setFlags(Qt.ItemFlag.ItemIsEnabled
                                  | Qt.ItemFlag.ItemIsSelectable)
                    self.rows_table.setItem(index, column, item)

                amount = QTableWidgetItem(
                    fmt_money(row.amount, signed=True,
                              code=self.ledger.base_currency))
                amount.setFlags(Qt.ItemFlag.ItemIsEnabled
                                | Qt.ItemFlag.ItemIsSelectable)
                amount.setTextAlignment(Qt.AlignmentFlag.AlignRight
                                        | Qt.AlignmentFlag.AlignVCenter)
                self.rows_table.setItem(index, AMOUNT_COL, amount)
        finally:
            self.rows_table.blockSignals(False)

    @staticmethod
    def _account_text(row) -> str:
        if row.category and row.account:
            return f"{row.category}  \u00b7  {row.account}"
        return row.category or row.account

    def _show_read_error(self):
        self.rows_table.blockSignals(True)
        try:
            self.rows_table.setRowCount(0)
        finally:
            self.rows_table.blockSignals(False)
        self.count_label.setText("")
        self.footer_label.setText("")
        self.status_label.setText(READ_ERROR_COPY)
        self.retry_button.setVisible(True)
        self.more_button.setVisible(False)
        self._update_actions()

    # -------------------------------------------------------------- selection

    def selected_tx_ids(self) -> List[int]:
        """The checked rows: the multi-select control Mark acts on."""
        ids = []
        for row in range(self.rows_table.rowCount()):
            item = self.rows_table.item(row, CHECK_COL)
            if item is not None and item.checkState() == Qt.CheckState.Checked:
                tx_id = item.data(Qt.ItemDataRole.UserRole)
                if tx_id is not None:
                    ids.append(tx_id)
        return ids

    def _current_tx_id(self):
        row = self.rows_table.currentRow()
        if row < 0:
            return None
        item = self.rows_table.item(row, CHECK_COL)
        return item.data(Qt.ItemDataRole.UserRole) if item is not None else None

    def _toggle_all(self, checked: bool):
        state = Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked
        self.rows_table.blockSignals(True)
        try:
            for row in range(self.rows_table.rowCount()):
                item = self.rows_table.item(row, CHECK_COL)
                if item is not None:
                    item.setCheckState(state)
        finally:
            self.rows_table.blockSignals(False)
        self._update_actions()

    def _on_item_changed(self, _item):
        self._update_actions()

    def _update_actions(self):
        has_rows = self.rows_table.rowCount() > 0
        self.mark_button.setEnabled(has_rows)
        self.select_all_checkbox.setEnabled(has_rows)
        self.undo_button.setEnabled(bool(self.undo_available()))
        has_current = self._current_tx_id() is not None
        self.edit_button.setEnabled(has_current)
        self.void_button.setEnabled(has_current)

    def undo_available(self) -> List[int]:
        """The last mark's ids that are still safely unmarkable."""
        by_id = {tx.id: tx for tx in self.ledger.get_transactions()}
        available = []
        for tx_id in self._last_mark_ids:
            tx = by_id.get(tx_id)
            if tx is None:
                continue
            if not getattr(tx, "reconciled", False):
                continue
            if getattr(tx, "is_voided", False) or getattr(tx, "reverses_tx_id", None):
                continue
            if self.ledger.is_tx_locked(tx):
                continue
            available.append(tx_id)
        return available

    # ---------------------------------------------------------------- actions

    def _show_more(self):
        self._limit += PAGE_SIZE
        self.refresh()

    def _mark_checked(self):
        ids = self.selected_tx_ids()
        if not ids:
            self.status_label.setText(NO_CHECKED_COPY)
            return
        noun = "row" if len(ids) == 1 else "rows"
        disclosure = (
            f"Mark {len(ids)} {noun} reviewed?\n\n"
            "This also updates the cleared balance used by Pro reconciliation "
            "and removes the rows from its unreconciled list. You can undo "
            "this immediately.")
        answer = QMessageBox.question(
            self, "Mark reviewed", disclosure,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        if answer != QMessageBox.StandardButton.Yes:
            return

        outcomes = self.ledger.mark_reconciled_many(ids, True)
        marked = [tx_id for tx_id, ok, _message in outcomes if ok]
        refused = [(tx_id, message) for tx_id, ok, message in outcomes if not ok]
        if marked:
            self._last_mark_ids = marked
            self._limit = PAGE_SIZE
        self.refresh()
        if refused:
            text = (f"{len(marked)} of {len(outcomes)} rows marked; "
                    f"{len(refused)} were refused and left in the list.")
            if len(refused) == 1:
                message = refused[0][1] or MARK_REFUSED_COPY
                text = f"{text} {ledger_messages.for_simple_mode(message)}"
            self.status_label.setText(text)
        else:
            self.status_label.setText(
                f"{len(marked)} of {len(outcomes)} rows marked reviewed.")
        self._update_actions()
        self.data_modified.emit()

    def _undo_mark(self):
        ids = self.undo_available()
        if not ids:
            self._update_actions()
            return
        outcomes = self.ledger.mark_reconciled_many(ids, False)
        unmarked = [tx_id for tx_id, ok, _message in outcomes if ok]
        refused = [(tx_id, message) for tx_id, ok, message in outcomes if not ok]
        if unmarked:
            self._last_mark_ids = []
            self._limit = PAGE_SIZE
        self.refresh()
        text = (f"{len(unmarked)} of {len(outcomes)} rows returned to the queue.")
        if refused:
            text = (f"{len(unmarked)} of {len(outcomes)} rows returned to the "
                    f"queue; {len(refused)} could not be changed.")
            if len(refused) == 1:
                message = refused[0][1] or "That row could not be changed."
                text = f"{text} {ledger_messages.for_simple_mode(message)}"
        self.status_label.setText(text)
        self._update_actions()
        self.data_modified.emit()

    def _find_tx(self, tx_id):
        return next((tx for tx in self.ledger.get_transactions()
                     if tx.id == tx_id), None)

    def _missing_row(self):
        self._last_mark_ids = []
        self._limit = PAGE_SIZE
        self.refresh()
        self.status_label.setText(MISSING_COPY)

    def _edit_current(self):
        tx_id = self._current_tx_id()
        if tx_id is None:
            self.status_label.setText("Select a row to edit.")
            return
        tx = self._find_tx(tx_id)
        if tx is None:
            self._missing_row()
            return
        dialog = MoneyEditDialog(self.ledger, tx, self,
                                 full_editor_fn=self._full_editor_fn)
        dialog.setStyleSheet(stylesheet(self._theme, "MoneyDialog"))
        dialog.exec()
        if dialog.changed:
            self._last_mark_ids = []
            self._limit = PAGE_SIZE
            self.refresh()
            self.data_modified.emit()

    def _void_current(self):
        tx_id = self._current_tx_id()
        if tx_id is None:
            self.status_label.setText("Select a row to void.")
            return
        tx = self._find_tx(tx_id)
        if tx is None:
            self._missing_row()
            return
        if not confirm_void(self, tx):
            return
        ok, message = self.ledger.void_transaction(tx_id)
        if not ok:
            if self.ledger.is_tx_locked(tx):
                message = f"{message} {ledger_messages.LOCK_ADVICE_SIMPLE}".strip()
            self.status_label.setText(ledger_messages.for_simple_mode(message))
            return
        self._last_mark_ids = []
        self._limit = PAGE_SIZE
        self.refresh()
        self.status_label.setText("Transaction voided and reversed.")
        self.data_modified.emit()
