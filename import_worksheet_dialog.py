"""
import_worksheet_dialog.py ver 0.1
For CogniFinance ver 0.9.73

PySide6 dialog for the pre-write import worksheet (Local AI Slice 1), plus its
small row editor.

``ImportWorksheetDialog`` shows the one-line verdict, the coverage and census
lines, the exception-first staged-row table and the single primary action:
"Post N rows", "Review D possible duplicates" or "Done". Close/Cancel always
means "do nothing". Edit/Drop are gated per state (Decision 25); the shortfall
acknowledgement gates only "Post N rows".

``WorksheetRowEditDialog`` edits date, description and amount. Date must be
exactly ``YYYY-MM-DD``; amount is a positive magnitude parsed with
``simple_inputs.parse_amount`` and applied through
``worksheet.apply_amount_edit`` when it changed (which clears
``balance_check``). Multi-line rows allow date and description only.
"""

from __future__ import annotations

import re
from datetime import datetime
from decimal import Decimal

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from currency import format_money
from import_rules import normalize_amount, normalize_statement_date
from simple_inputs import parse_amount
from worksheet import (
    ALREADY_IMPORTED,
    CHECKABLE_STATES,
    DROPPED_LABEL,
    NEEDS_CHECK,
    POSSIBLE_MATCH,
    READY,
    REJECTED,
    UNVERIFIED,
    apply_amount_edit,
    possible_match_count,
    postable_keys,
    primary_action,
    recompute_statement_total,
    validate_after_edit,
)

DARK_STYLESHEET = """
QDialog { background-color: #1b1f27; color: #F3F4F6; }
QLabel, QCheckBox { color: #F3F4F6; }
QTableWidget { background-color: #22262E; color: #F3F4F6;
               gridline-color: #3a3f4b; alternate-background-color: #262b34; }
QHeaderView::section { background-color: #22262E; color: #F3F4F6;
                       border: 1px solid #3a3f4b; padding: 3px; }
QPushButton { background-color: #2b313c; color: #F3F4F6;
              border: 1px solid #3a3f4b; border-radius: 4px; padding: 4px 10px; }
QPushButton:disabled { color: #7b8494; }
QLineEdit { background-color: #22262E; color: #F3F4F6;
            border: 1px solid #3a3f4b; border-radius: 4px; padding: 3px; }
"""

# Exception-first table order; a dropped row is grouped last whichever state
# it keeps.
_STATE_ORDER = {
    REJECTED: 0,
    NEEDS_CHECK: 1,
    POSSIBLE_MATCH: 2,
    ALREADY_IMPORTED: 3,
    UNVERIFIED: 4,
    READY: 5,
}


# ---------------------------------------------------------------------------
# display helpers (also used by tests)
# ---------------------------------------------------------------------------

def _tx_of(row):
    """The row dict, accepting either a staged row or a plain tx dict."""
    if isinstance(row, dict):
        return row
    tx = getattr(row, "tx", None)
    return tx if isinstance(tx, dict) else {}


def _base_currency(ledger):
    """The ledger's base-currency code, or None when no ledger was supplied."""
    if ledger is None:
        return None
    if isinstance(ledger, str):
        return ledger
    return getattr(ledger, "base_currency", None)


def row_date_text(row) -> str:
    """The Date column text: the normalised date when it parses, else the raw
    text (so an unreadable date shows the user what could not be read)."""
    raw = _tx_of(row).get("date")
    if raw is None or raw == "":
        return ""
    if isinstance(raw, str):
        normalised = normalize_statement_date(raw)
        if normalised:
            return normalised
        return raw.strip()
    return str(raw)


def row_description_text(row) -> str:
    description = _tx_of(row).get("description", "")
    if description is None:
        return ""
    return description if isinstance(description, str) else str(description)


def row_account_label(tx) -> str:
    """The Account/Category column text, derived from the row's lines.

    The category side is the account name(s) of the lines other than the contra
    account, in line order, joined by ``", "`` when several; it is rendered as
    ``"{category} / {contra}"`` when both sides exist, otherwise whichever side
    exists (falling back to the contra account when there is no category side).
    When the ``contra_account`` metadata is absent, the last line's account is
    the contra side and the remaining line account(s) are the category (the
    first line for the simple two-line shape; a single-line row shows that
    account alone). ``tx`` may be a staged row or its plain tx dict.
    """
    tx = _tx_of(tx)
    lines = tx.get("lines")
    accounts = []
    if isinstance(lines, (list, tuple)):
        for line in lines:
            if (isinstance(line, (list, tuple)) and line
                    and isinstance(line[0], str) and line[0]):
                accounts.append(line[0])

    contra = tx.get("contra_account")
    if not isinstance(contra, str) or not contra:
        if accounts:
            contra = accounts[-1]
            category_names = accounts[:-1]
        else:
            contra = ""
            category_names = []
    else:
        category_names = [name for name in accounts if name != contra]

    category = ", ".join(category_names)
    if category and contra:
        return f"{category} / {contra}"
    return category or contra or ""


def row_signed_amount(tx, ledger=None) -> str:
    """The signed amount text from ``tx["amount"]`` only.

    Formatted with ``currency.format_money(value, ledger.base_currency,
    signed=True)`` so the column is in the ledger's base currency (GBP renders
    ``-£20.00``; a zero-decimal currency such as JPY renders ``-¥20`` with no
    decimals). Never derives a sign from the lines: the parsed row's amount is
    the value that was validated and is what will post. An unreadable amount is
    shown raw. ``tx`` may be a staged row or its plain tx dict; ``ledger`` may
    be a ledger, a currency-code string, or None (the default dollar look).
    """
    raw = _tx_of(tx).get("amount")
    value = normalize_amount(raw)
    if value is None:
        if raw is None:
            return ""
        return raw.strip() if isinstance(raw, str) else str(raw)
    return format_money(value, _base_currency(ledger), signed=True)


def _row_index(row) -> int:
    try:
        return int(str(row.row_key).rsplit(":", 1)[1])
    except (IndexError, ValueError):
        return 0


def _abs_amount(row) -> Decimal:
    value = normalize_amount(_tx_of(row).get("amount"))
    return abs(value) if value is not None else Decimal("0")


def display_rows(data):
    """Staged rows in exception-first table order.

    Cannot post, Needs a check, Possible match, Already imported, Unverified,
    Ready, then Dropped (a dropped row keeps its state but is grouped last);
    within a group by absolute amount descending, then (file_index, row_index)
    ascending as the tie-break.
    """
    def key(row):
        group = 6 if row.dropped else _STATE_ORDER.get(row.state, 6)
        return (group, -_abs_amount(row), row.file_index, _row_index(row),
                str(row.row_key))

    return sorted(data.rows, key=key)


def shortfall_total(data) -> int:
    """Sum of the known per-file shortfalls; 0 when none is known."""
    return sum(record.shortfall or 0 for record in data.files)


def _verdict_count(rows, state) -> int:
    return sum(1 for row in rows if not row.dropped and row.state == state)


def verdict_text(data) -> str:
    """The disjoint verdict line: parts joined by " · ", zero parts omitted."""
    rows = data.rows
    total = len(rows)
    parts = ["1 row read" if total == 1 else f"{total} rows read"]

    def add(count, singular, plural):
        if count <= 0:
            return
        parts.append(f"{count} {singular}" if count == 1 else f"{count} {plural}")

    add(_verdict_count(rows, READY), "ready", "ready")
    add(_verdict_count(rows, UNVERIFIED), "unverified", "unverified")
    add(_verdict_count(rows, NEEDS_CHECK), "needs a check", "need a check")
    add(_verdict_count(rows, REJECTED), "cannot be posted", "cannot be posted")
    add(_verdict_count(rows, ALREADY_IMPORTED), "already imported", "already imported")
    add(_verdict_count(rows, POSSIBLE_MATCH), "possible duplicate",
        "possible duplicates")
    add(sum(1 for row in rows if row.dropped), "dropped", "dropped")
    return " \u00b7 ".join(parts)


def _coverage_counts(data, file_index=None):
    rows = [
        row for row in data.rows
        if not row.dropped and (file_index is None or row.file_index == file_index)
    ]
    proven = sum(1 for row in rows if row.state == READY)
    return proven, len(rows)


def _coverage_all(proven, total) -> str:
    if proven == total:
        return f"Balance check passed for all {total} rows."
    return f"Balance check passed for {proven} of {total} rows."


def _coverage_file(proven, total) -> str:
    if proven == total:
        return f"balance check passed for all {total} rows"
    return f"balance check passed for {proven} of {total} rows"


def _money_text(value) -> str:
    """A Decimal amount as two decimals with no currency symbol."""
    amount = normalize_amount(value)
    return "0.00" if amount is None else f"{amount:.2f}"


def _total_complete(data, record) -> bool:
    """True when every non-dropped row of the file has a readable amount.

    Mirrors ``worksheet._statement_total_result``'s ``complete`` rule from the
    staged rows, so an unreadable amount shows the "could not be checked"
    coverage sentence rather than a printed-vs-sum mismatch.
    """
    for row in data.rows:
        if row.file_index != record.file_index or row.dropped:
            continue
        tx = row.tx if isinstance(row.tx, dict) else {}
        if normalize_amount(tx.get("amount")) is None:
            return False
    return True


def _statement_total_clause(data, record) -> str:
    """The per-file coverage clause for one ``statement_total`` file.

    ``{n}`` is the non-dropped row count (the sentence is about the rows the
    sum covers, not about postable rows); the mismatch clause uses the
    record's ``declared_total`` and ``rows_total``.
    """
    _proven, total = _coverage_counts(data, record.file_index)
    if record.statement_total_ok:
        return (
            f"{record.file_name}: statement total matched all {total} rows "
            "(sum only; rows are unverified)")
    if _total_complete(data, record):
        return (
            f"{record.file_name}: statement total did not match the rows read "
            f"(printed {_money_text(record.declared_total)}, rows sum to "
            f"{_money_text(record.rows_total)})")
    return (
        f"{record.file_name}: statement total could not be checked "
        "(a row could not be read)")


def coverage_text(data) -> str:
    """The coverage line (or multi-line label): aggregate + per-file clauses.

    Branches (Local AI Slice 2b-1, Component 10): all ``balance_chain`` ->
    the balance-check aggregate; all ``none`` -> the no-independent-check
    sentence; all ``statement_total`` -> the matched / did-not-match /
    could-not-be-checked aggregate; mixed oracles -> no aggregate line, every
    file carries its own clause (only when there is more than one file).
    """
    files = data.files
    if not files or not data.rows:
        return ""
    lines = []
    oracles = [record.oracle for record in files]
    if all(oracle == "balance_chain" for oracle in oracles):
        proven, total = _coverage_counts(data)
        lines.append(_coverage_all(proven, total))
    elif all(oracle == "none" for oracle in oracles):
        lines.append(
            "No independent balance check; rows are postable but unverified.")
    elif all(oracle == "statement_total" for oracle in oracles):
        _proven, total = _coverage_counts(data)
        unmatched = [
            record for record in files if not record.statement_total_ok]
        if not unmatched:
            lines.append(
                f"Statement total matched all {total} rows. The total checks "
                "the sum only; rows are unverified.")
        elif all(_total_complete(data, record) for record in unmatched):
            lines.append(
                "Statement total did not match the rows read; nothing from "
                "the affected file can be posted.")
        else:
            lines.append(
                "Statement total could not be checked because a row could not "
                "be read; nothing from the affected file can be posted.")
    # Mixed oracles: the aggregate line is omitted; the per-file clauses carry
    # the coverage (a no-oracle or total-checked file cannot share a
    # denominator with a balance-chain file).
    if len(files) > 1:
        for record in files:
            if record.oracle == "balance_chain":
                proven, total = _coverage_counts(data, record.file_index)
                lines.append(
                    f"{record.file_name}: {_coverage_file(proven, total)}")
            elif record.oracle == "statement_total":
                lines.append(_statement_total_clause(data, record))
            else:
                lines.append(f"{record.file_name}: no independent balance check")
    return "\n".join(lines)


def _census_line(parsed: int, on_document: int, shortfall: int) -> str:
    if shortfall > 0:
        missing = "1 row could not be read." if shortfall == 1 else (
            f"{shortfall} rows could not be read.")
        return (
            f"{parsed} of {on_document} rows on the document were read; "
            f"{missing}")
    if parsed > on_document:
        return f"{parsed} rows were read; the document count is {on_document}."
    return f"{parsed} of {on_document} rows on the document were read."


def census_text(data) -> str:
    """The census line (or multi-line label): aggregate + per-file clauses."""
    files = data.files
    if not files or not data.rows:
        return ""
    lines = []
    total_skipped = sum(record.lines_skipped or 0 for record in files)
    skipped_suffix = f" {total_skipped} line(s) were skipped as non-transactions."
    all_known = all(record.rows_on_document is not None for record in files)

    if all_known:
        parsed = sum(record.rows_parsed for record in files)
        on_document = sum(record.rows_on_document for record in files)
        shortfall = sum(record.shortfall or 0 for record in files)
        line = _census_line(parsed, on_document, shortfall)
        if total_skipped > 0:
            line += skipped_suffix
        lines.append(line)
    elif len(files) == 1:
        line = "Completeness cannot be checked for this format."
        if total_skipped > 0:
            line += skipped_suffix
        lines.append(line)

    if len(files) > 1:
        for record in files:
            if record.rows_on_document is None:
                clause = f"{record.file_name}: completeness cannot be checked"
            else:
                row_word = (
                    "row" if record.rows_parsed == 1
                    and record.rows_on_document == 1 else "rows")
                clause = (
                    f"{record.file_name}: {record.rows_parsed} of "
                    f"{record.rows_on_document} {row_word} read")
            if record.error:
                clause += f" \u2014 {record.error}"
            lines.append(clause)
        if not all_known and total_skipped > 0:
            # The aggregate census line is omitted when a file has no count;
            # keep the summed skipped count visible on its own line.
            lines.append(
                f"{total_skipped} line(s) were skipped as non-transactions.")

    return "\n".join(lines)


def status_text(data) -> str:
    """The footer notices: the Possible-match note when D > 0, then always the
    Review note."""
    notices = []
    matches = possible_match_count(data)
    if matches == 1:
        notices.append(
            "1 possible duplicate is decided after posting; declining it posts "
            "that row.")
    elif matches > 1:
        notices.append(
            f"{matches} possible duplicates are decided after posting; "
            "declining one posts that row.")
    notices.append(
        "Posting does not mark rows as reviewed; posted rows still appear in Review.")
    return "\n".join(notices)


def _is_simple_two_line(tx) -> bool:
    lines = tx.get("lines") if isinstance(tx, dict) else None
    return (
        isinstance(lines, (list, tuple))
        and len(lines) == 2
        and all(isinstance(line, (list, tuple)) and len(line) >= 3
                for line in lines)
    )


def _amount_prefill(tx) -> str:
    value = normalize_amount(tx.get("amount")) if isinstance(tx, dict) else None
    if value is None:
        return ""
    return f"{abs(value):.2f}"


_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


# ---------------------------------------------------------------------------
# row editor
# ---------------------------------------------------------------------------

class WorksheetRowEditDialog(QDialog):
    """Edit one staged row's date, description and amount.

    On Apply the dialog validates the fields and leaves the edited ``tx`` (or
    None) in ``edited_tx``. Date must match ``^\\d{4}-\\d{2}-\\d{2}$`` and
    parse with ``strptime``; the amount is a positive magnitude parsed with
    ``simple_inputs.parse_amount`` and applied through
    ``worksheet.apply_amount_edit`` only when it changed. Multi-line rows allow
    date and description only (the amount field is read-only).
    """

    def __init__(self, parent, row, ledger, file=None, is_dark=False):
        super().__init__(parent)
        self.row = row
        self.ledger = ledger
        self.file = file
        self.edited_tx = None
        self.is_dark_mode = bool(is_dark)
        self.is_dark = self.is_dark_mode
        tx = row.tx if isinstance(row.tx, dict) else {}
        self._simple_two_line = _is_simple_two_line(tx)

        self.setWindowTitle("Edit row")
        self.setModal(True)
        layout = QVBoxLayout(self)

        self.date_label = QLabel("Date (YYYY-MM-DD)")
        self.date_edit = QLineEdit(row_date_text(row))
        layout.addWidget(self.date_label)
        layout.addWidget(self.date_edit)

        self.description_label = QLabel("Description")
        self.description_edit = QLineEdit(row_description_text(row))
        layout.addWidget(self.description_label)
        layout.addWidget(self.description_edit)

        self.amount_label = QLabel("Amount")
        self.amount_edit = QLineEdit(_amount_prefill(tx))
        if not self._simple_two_line:
            self.amount_edit.setReadOnly(True)
        layout.addWidget(self.amount_label)
        layout.addWidget(self.amount_edit)

        self.error_label = QLabel("")
        self.error_label.setWordWrap(True)
        layout.addWidget(self.error_label)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self.apply_button = QPushButton("Apply")
        self.cancel_button = QPushButton("Cancel")
        self.apply_button.setDefault(True)
        self.cancel_button.setAutoDefault(False)
        buttons.addWidget(self.apply_button)
        buttons.addWidget(self.cancel_button)
        layout.addLayout(buttons)

        self.apply_button.clicked.connect(self._on_apply)
        self.cancel_button.clicked.connect(self.reject)
        self.set_dark_mode(is_dark)

    def set_dark_mode(self, is_dark):
        self.is_dark_mode = bool(is_dark)
        self.is_dark = self.is_dark_mode
        self.setStyleSheet(DARK_STYLESHEET if self.is_dark_mode else "")

    def _error(self, message):
        self.error_label.setText(message)

    def _on_apply(self):
        date_text = self.date_edit.text()
        if not _DATE_RE.match(date_text):
            self._error("Enter a date as YYYY-MM-DD.")
            return
        try:
            datetime.strptime(date_text, "%Y-%m-%d").date()
        except ValueError:
            self._error("Enter a date as YYYY-MM-DD.")
            return

        description = self.description_edit.text().strip()
        if not description:
            self._error("Description cannot be empty.")
            return

        tx = self.row.tx if isinstance(self.row.tx, dict) else {}
        edited = dict(tx)
        edited["date"] = date_text
        edited["description"] = description

        if self._simple_two_line:
            try:
                magnitude = parse_amount(self.amount_edit.text())
            except ValueError:
                self._error("Enter an amount like 20.00.")
                return
            current = normalize_amount(tx.get("amount"))
            amount_changed = current is None or abs(current) != magnitude
            if amount_changed:
                # Rebuild the two-line row with the same accounts/direction,
                # set the signed amount and clear balance_check.
                edited = apply_amount_edit(edited, magnitude)

        self.error_label.setText("")
        self.edited_tx = edited
        self.accept()


# ---------------------------------------------------------------------------
# the worksheet dialog
# ---------------------------------------------------------------------------

class ImportWorksheetDialog(QDialog):
    """Modal pre-write worksheet: verdict/copy, row table, Edit/Drop, primary
    action and Close.

    ``accepted_keys()`` are the checked postable rows in data order (identical
    to the keys returned by ``action()`` for a "post" action); ``action()``
    returns ``("post", keys)``, ``("review", [])``, ``("done", [])`` or
    ``(None, [])`` after Close. Closing always rejects: nothing is posted.
    """

    def __init__(self, data, ledger, parent=None, is_dark=False):
        super().__init__(parent)
        self._data = data
        self.data = data
        self.ledger = ledger
        self._row_by_key = {row.row_key: row for row in data.rows}
        self._checked = {
            row.row_key: (
                not row.dropped and row.state in (READY, UNVERIFIED))
            for row in data.rows
        }
        self._action = None
        self._accepting = False
        self._closed = False
        self._updating = False
        self._rebuild_pending = False
        self._display_rows = []
        self._table_row_by_key = {}
        self._row_key_by_table_row = {}
        self.is_dark_mode = bool(is_dark)
        self.is_dark = self.is_dark_mode

        self.setWindowTitle("PDF Import Worksheet")
        self.setModal(True)
        self.resize(900, 600)
        self._build_ui()
        self._populate_table()
        self._refresh_all()
        self.set_dark_mode(is_dark)

    # -- construction ------------------------------------------------------

    def _build_ui(self):
        layout = QVBoxLayout(self)

        self.count_label = QLabel("")
        self.count_label.setWordWrap(True)
        self.coverage_label = QLabel("")
        self.coverage_label.setWordWrap(True)
        self.census_label = QLabel("")
        self.census_label.setWordWrap(True)
        layout.addWidget(self.count_label)
        layout.addWidget(self.coverage_label)
        layout.addWidget(self.census_label)

        self.shortfall_checkbox = QCheckBox(
            "I understand some rows are missing and want to post the rows that were read.")
        self.shortfall_checkbox.toggled.connect(self._on_shortfall_toggled)
        layout.addWidget(self.shortfall_checkbox)

        self.rows_table = QTableWidget(0, 6)
        self.rows_table.setHorizontalHeaderLabels(
            ["", "State", "Date", "Description", "Account/Category", "Amount"])
        self.rows_table.setSelectionBehavior(
            QTableWidget.SelectionBehavior.SelectRows)
        self.rows_table.setSelectionMode(
            QTableWidget.SelectionMode.SingleSelection)
        self.rows_table.setEditTriggers(
            QTableWidget.EditTrigger.NoEditTriggers)
        self.rows_table.setAlternatingRowColors(True)
        self.rows_table.verticalHeader().setVisible(False)
        header = self.rows_table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.rows_table.setColumnWidth(0, 30)
        self.rows_table.setColumnWidth(1, 170)
        self.rows_table.setColumnWidth(2, 100)
        self.rows_table.setColumnWidth(3, 220)
        self.rows_table.setColumnWidth(4, 190)
        self.rows_table.setColumnWidth(5, 100)
        header.setStretchLastSection(False)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.rows_table.itemChanged.connect(self._on_item_changed)
        self.rows_table.itemSelectionChanged.connect(self._update_row_actions)
        layout.addWidget(self.rows_table, 1)

        footer = QHBoxLayout()
        self.select_all_checkbox = QCheckBox("Select all Ready and Unverified rows")
        self.select_all_checkbox.toggled.connect(self._on_select_all_toggled)
        footer.addWidget(self.select_all_checkbox)
        footer.addStretch(1)
        self.edit_button = QPushButton("Edit")
        self.drop_button = QPushButton("Drop")
        self.primary_button = QPushButton("Done")
        self.primary_button.setDefault(True)
        self.cancel_button = QPushButton("Close")
        self.cancel_button.setAutoDefault(False)
        self.edit_button.clicked.connect(self._on_edit)
        self.drop_button.clicked.connect(self._on_drop)
        self.primary_button.clicked.connect(self._on_primary)
        self.cancel_button.clicked.connect(self.reject)
        footer.addWidget(self.edit_button)
        footer.addWidget(self.drop_button)
        footer.addWidget(self.primary_button)
        footer.addWidget(self.cancel_button)
        layout.addLayout(footer)

        self.status_label = QLabel("")
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)

        # Tab order: table, shortfall checkbox, select-all, Edit, Drop,
        # primary, Close.
        QWidget.setTabOrder(self.rows_table, self.shortfall_checkbox)
        QWidget.setTabOrder(self.shortfall_checkbox, self.select_all_checkbox)
        QWidget.setTabOrder(self.select_all_checkbox, self.edit_button)
        QWidget.setTabOrder(self.edit_button, self.drop_button)
        QWidget.setTabOrder(self.drop_button, self.primary_button)
        QWidget.setTabOrder(self.primary_button, self.cancel_button)

    # -- state helpers -----------------------------------------------------

    def _state_text(self, row) -> str:
        if row.dropped:
            return DROPPED_LABEL
        if row.state == REJECTED and row.reasons:
            return f"{REJECTED}\n{'; '.join(row.reasons)}"
        return row.state

    def _shortfall_blocks(self) -> bool:
        return (
            shortfall_total(self._data) > 0
            and not self.shortfall_checkbox.isChecked()
        )

    def _row_editable(self, row) -> bool:
        return row.state in (READY, UNVERIFIED, NEEDS_CHECK, REJECTED)

    def _row_droppable(self, row) -> bool:
        return row.state not in (ALREADY_IMPORTED, POSSIBLE_MATCH)

    def _selected_row(self):
        if not self._display_rows:
            return None
        selection = self.rows_table.selectionModel()
        indexes = selection.selectedRows() if selection is not None else []
        if not indexes:
            # No row selected. A row's current index alone is not a selection:
            # Edit/Drop stay disabled until the user selects a row.
            return None
        row_key = self._row_key_by_table_row.get(indexes[0].row())
        return self._row_by_key.get(row_key)

    def _file_for(self, row):
        if 0 <= row.file_index < len(self._data.files):
            return self._data.files[row.file_index]
        return None

    # -- rendering ---------------------------------------------------------

    def _populate_table(self):
        table = self.rows_table
        table.blockSignals(True)
        self._updating = True
        try:
            table.clearContents()
            self._display_rows = display_rows(self._data)
            table.setRowCount(len(self._display_rows))
            self._table_row_by_key = {}
            self._row_key_by_table_row = {}
            for table_row, row in enumerate(self._display_rows):
                self._table_row_by_key[row.row_key] = table_row
                self._row_key_by_table_row[table_row] = row.row_key
                check_item = QTableWidgetItem("")
                if row.state in CHECKABLE_STATES:
                    check_item.setFlags(
                        Qt.ItemFlag.ItemIsEnabled
                        | Qt.ItemFlag.ItemIsSelectable
                        | Qt.ItemFlag.ItemIsUserCheckable)
                else:
                    check_item.setFlags(
                        Qt.ItemFlag.ItemIsEnabled
                        | Qt.ItemFlag.ItemIsSelectable)
                checked = (
                    self._checked.get(row.row_key, False)
                    and row.state in CHECKABLE_STATES
                    and not row.dropped
                )
                check_item.setCheckState(
                    Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked)
                table.setItem(table_row, 0, check_item)

                state_item = QTableWidgetItem(self._state_text(row))
                if row.reasons:
                    state_item.setToolTip("; ".join(row.reasons))
                table.setItem(table_row, 1, state_item)
                table.setItem(table_row, 2, QTableWidgetItem(row_date_text(row)))
                table.setItem(
                    table_row, 3, QTableWidgetItem(row_description_text(row)))
                table.setItem(
                    table_row, 4, QTableWidgetItem(row_account_label(row.tx)))
                table.setItem(
                    table_row, 5,
                    QTableWidgetItem(row_signed_amount(row.tx, self.ledger)))
            if any("\n" in self._state_text(row) for row in self._display_rows):
                table.resizeRowsToContents()
        finally:
            self._updating = False
            table.blockSignals(False)

    def _refresh_labels(self):
        data = self._data
        if not data.rows:
            errors = [record for record in data.files if record.error]
            if errors:
                self.count_label.setText(
                    "\n".join(f"{record.file_name}: {record.error}"
                              for record in errors))
            else:
                self.count_label.setText(
                    "No readable transactions were found. The PDF may be a scan "
                    "without a text layer.")
            coverage = ""
            census = ""
        else:
            self.count_label.setText(verdict_text(data))
            coverage = coverage_text(data)
            census = census_text(data)
        self.coverage_label.setText(coverage)
        self.census_label.setText(census)
        self.coverage_label.setVisible(bool(coverage))
        self.census_label.setVisible(bool(census))
        self.status_label.setText(status_text(data))
        self.shortfall_checkbox.setVisible(shortfall_total(data) > 0)

    def _refresh_primary(self):
        kind, keys = primary_action(self._data, self.accepted_keys())
        if kind == "post":
            count = len(keys)
            self.primary_button.setText(
                "Post 1 row" if count == 1 else f"Post {count} rows")
            self.primary_button.setEnabled(not self._shortfall_blocks())
        elif kind == "review":
            matches = possible_match_count(self._data)
            self.primary_button.setText(
                "Review 1 possible duplicate" if matches == 1
                else f"Review {matches} possible duplicates")
            self.primary_button.setEnabled(True)
        elif kind == "done":
            self.primary_button.setText("Done")
            self.primary_button.setEnabled(True)
        else:
            # Zero rows: only Close is enabled.
            self.primary_button.setText("Done")
            self.primary_button.setEnabled(False)

    def _refresh_select_all(self):
        ready_or_unverified = [
            row for row in self._data.rows
            if row.state in (READY, UNVERIFIED)
        ]
        if ready_or_unverified:
            state = all(
                self._checked.get(row.row_key, False) and not row.dropped
                for row in ready_or_unverified
            )
        else:
            state = False
        self._updating = True
        try:
            self.select_all_checkbox.setChecked(state)
        finally:
            self._updating = False

    def _refresh_all(self):
        self._refresh_labels()
        self._refresh_primary()
        self._refresh_select_all()
        self._update_row_actions()

    def _update_row_actions(self):
        row = self._selected_row()
        self.edit_button.setEnabled(row is not None and self._row_editable(row))
        self.drop_button.setEnabled(row is not None and self._row_droppable(row))

    def _select_row(self, row_key):
        table_row = self._table_row_by_key.get(row_key)
        if table_row is None:
            return
        self.rows_table.selectRow(table_row)
        self.rows_table.setCurrentCell(table_row, 0)

    # -- checked state -----------------------------------------------------

    def accepted_keys(self):
        """Checked postable rows in data rows order (dropped/non-postable
        excluded)."""
        postable = postable_keys(self._data)
        return [key for key in postable if self._checked.get(key, False)]

    def _set_checked_ui(self, row_key, checked):
        self._checked[row_key] = bool(checked)
        table_row = self._table_row_by_key.get(row_key)
        if table_row is None:
            return
        item = self.rows_table.item(table_row, 0)
        if item is None:
            return
        self._updating = True
        try:
            item.setCheckState(
                Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked)
        finally:
            self._updating = False

    def _apply_total_recompute(self):
        """Recompute every ``statement_total`` file; sync checked flags.

        Each statement-total file's whole-file check is recomputed from the
        current rows (Local AI Slice 2b-1, Component 10).  For every row whose
        state changed, ``_checked[key]`` is assigned
        ``(row.state in (READY, UNVERIFIED) and not row.dropped)`` -- so a row
        that became ``Cannot post`` is unchecked, and a row restored to
        ``Unverified`` (or ``Ready``) is checked.  Callers refresh the table
        and labels afterwards.
        """
        for record in self._data.files:
            if getattr(record, "oracle", "none") != "statement_total":
                continue
            file_rows = [
                row for row in self._data.rows
                if row.file_index == record.file_index
            ]
            before = {row.row_key: row.state for row in file_rows}
            recompute_statement_total(self._data, record.file_index)
            for row in file_rows:
                if row.state != before[row.row_key]:
                    self._checked[row.row_key] = (
                        row.state in (READY, UNVERIFIED) and not row.dropped)

    def _on_item_changed(self, item):
        if self._updating or item is None or item.column() != 0:
            return
        row_key = self._row_key_by_table_row.get(item.row())
        row = self._row_by_key.get(row_key)
        if row is None:
            return
        checked = item.checkState() == Qt.CheckState.Checked
        restored = False
        if checked and row.state in CHECKABLE_STATES:
            self._checked[row_key] = True
            if row.dropped:
                # Checking a dropped postable row restores it.
                row.dropped = False
                restored = True
        elif checked:
            # Cannot post / Already imported / Possible match are not
            # checkable; a programmatic check is refused.
            self._checked[row_key] = False
            self._updating = True
            try:
                item.setCheckState(Qt.CheckState.Unchecked)
            finally:
                self._updating = False
            return
        else:
            self._checked[row_key] = False

        if restored:
            row = self._row_by_key[row_key]
            # Ticking a dropped row back on can break a statement total.  The
            # recompute runs BEFORE the State-cell write and the checked sync,
            # so a row that becomes Cannot post shows the total reason and is
            # unchecked immediately (the other rows refresh in the deferred
            # rebuild).
            self._apply_total_recompute()
            self._updating = True
            try:
                if not self._checked.get(row_key, False):
                    item.setCheckState(Qt.CheckState.Unchecked)
                state_item = self.rows_table.item(item.row(), 1)
                if state_item is not None:
                    state_item.setText(self._state_text(row))
            finally:
                self._updating = False
            self._rebuild_pending = True
            QTimer.singleShot(0, self._deferred_rebuild)

        self._refresh_labels()
        self._refresh_primary()
        self._refresh_select_all()

    def _deferred_rebuild(self):
        if not self._rebuild_pending:
            return
        self._rebuild_pending = False
        selected = self._selected_row()
        selected_key = selected.row_key if selected is not None else None
        self._populate_table()
        if selected_key is not None:
            self._select_row(selected_key)
        self._refresh_all()

    def _on_shortfall_toggled(self, _checked):
        self._refresh_primary()

    def _on_select_all_toggled(self, checked):
        if self._updating:
            return
        self._updating = True
        try:
            for row in self._data.rows:
                if row.state not in (READY, UNVERIFIED):
                    continue
                if checked:
                    row.dropped = False
                    self._checked[row.row_key] = True
                else:
                    self._checked[row.row_key] = False
        finally:
            self._updating = False
        # Select all un-drops Ready/Unverified rows; recompute every
        # statement-total file, so un-dropping a row that breaks the sum puts
        # the postable rows back in Cannot post (and unchecks them).
        self._apply_total_recompute()
        self._populate_table()
        self._refresh_all()

    # -- row actions -------------------------------------------------------

    def _on_drop(self):
        row = self._selected_row()
        if row is None or not self._row_droppable(row):
            return
        if row.dropped:
            row.dropped = False
            if row.state in (READY, UNVERIFIED):
                self._checked[row.row_key] = True
            else:
                self._checked[row.row_key] = False
        else:
            row.dropped = True
            self._checked[row.row_key] = False
        # Drop/un-drop changes the sum: recompute every statement-total file
        # before the table and labels refresh.
        self._apply_total_recompute()
        self._populate_table()
        self._select_row(row.row_key)
        self._refresh_all()

    def _on_edit(self):
        row = self._selected_row()
        if row is None or not self._row_editable(row):
            return
        file_record = self._file_for(row)
        edit = WorksheetRowEditDialog(
            self, row, self.ledger, file=file_record,
            is_dark=self.is_dark_mode)
        result = edit.exec()
        edited_tx = getattr(edit, "edited_tx", None)
        if result != QDialog.DialogCode.Accepted or not isinstance(edited_tx, dict):
            return
        state, reasons = validate_after_edit(edited_tx, self.ledger, file_record)
        # The id, row_key and parsed_tx are never touched by an edit.
        row.tx = edited_tx
        row.state = state
        row.reasons = tuple(reasons)
        row.edited = True
        # The edit re-evaluates the row's own rules.  A previous total
        # rejection is re-applied by the recompute below when the sum still
        # does not match; an own-rule failure keeps its own reason and is not
        # a total rejection.
        row.total_rejected = False
        # An amount/date/description edit changes the total: recompute every
        # statement-total file; rows whose state changed (including the edited
        # one, when the sum broke) get their checked flag from the recompute.
        self._apply_total_recompute()
        # Check the row only when its final state is Ready/Unverified and it
        # is not dropped; a Needs a check row stays unchecked.
        if not row.dropped and row.state in (READY, UNVERIFIED):
            self._checked[row.row_key] = True
        else:
            self._checked[row.row_key] = False
        self._populate_table()
        self._select_row(row.row_key)
        self._refresh_all()

    # -- primary action / Close -------------------------------------------

    def _on_primary(self):
        kind, keys = primary_action(self._data, self.accepted_keys())
        if kind is None:
            return
        if kind == "post" and self._shortfall_blocks():
            return
        self._action = (kind, keys)
        self._accepting = True
        try:
            self.accept()
        finally:
            self._accepting = False

    def accept(self):
        if self._accepting:
            super().accept()
            return
        # Enter/Return or any other accept path goes through the same primary
        # action and the same gates (shortfall, zero rows).
        self._on_primary()

    def reject(self):
        self._closed = True
        self._action = None
        super().reject()

    def action(self):
        """``("post", keys)``, ``("review", [])``, ``("done", [])`` or
        ``(None, [])`` (Close, or zero rows)."""
        if self._action is not None:
            return self._action
        if self._closed:
            return (None, [])
        return primary_action(self._data, self.accepted_keys())

    # -- theme -------------------------------------------------------------

    def set_dark_mode(self, is_dark):
        self.is_dark_mode = bool(is_dark)
        self.is_dark = self.is_dark_mode
        self.setStyleSheet(DARK_STYLESHEET if self.is_dark_mode else "")
