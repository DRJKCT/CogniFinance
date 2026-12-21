"""Slice 4 low-severity robustness backlog (board card ``t_p7vxo2i5``).

Dedicated tests for the items the card's review recorded as uncovered. Each
test drives the production path a user or importer actually takes; none asserts
on a private helper in isolation when a real path exists.

Item map
--------
1. ``csv_transaction_import``: a negative broker total (a cash movement the
   broker shows as negative) must still yield a non-negative unit price.
2. ``is_finite`` guards reject NaN/Infinity before any ledger write:
   ``add_edit_tab.post_quick_transaction``, ``budgets_tab`` income plan /
   assign-money / move-money, ``recurring_tab.declare_pattern``.
3. ``add_edit_tab.tx_table2`` is read-only (NoEditTriggers).
4. ``reconcile_tab`` Simple-mode amount type-ahead matches the parent row
   (Simple Mode puts the amount on the parent; there are no child rows).
5. ``NotificationBell`` updates its icon from the ``changed`` signal, outside
   ``paintEvent``.
6. ``NotificationStore.save`` writes atomically and securely (0o600 temp file,
   os.replace, no partial write).
7. ``DeepIntegrityChecker`` keeps the DEK out of the child environment (0600
   temp file) -- covered in ``test_p0_dek_cleanup.py``, which already owns the
   child-process/cleanup tests.
8. ``simple_tax_tab`` treats ``investment_tax_feed`` as optional: with the
   module unavailable, the ledger-vs-buckets reconciliation still renders.
9. ``CSVColumnMappingDialog`` warns when the file cannot be re-read at accept
   time instead of failing silently.
"""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import builtins
import json
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QDate, Qt
from PySide6.QtGui import QIcon, QKeyEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QLineEdit,
    QMessageBox,
)

import csv_transaction_import as csvi
import notification_widgets
from notification_center import (
    Notification,
    NotificationCenter,
    NotificationStore,
    Severity,
)

DEK = "ab" * 32
D = Decimal


# --------------------------------------------------------------- helpers ---

class _MessageRecord:
    def __init__(self, kind, title, text):
        self.kind = kind
        self.title = str(title)
        self.text = str(text)


class _Messages:
    """Non-blocking stand-in for QMessageBox's static helpers."""

    def __init__(self):
        self.records = []
        self.question_answer = QMessageBox.StandardButton.Yes

    def install(self, monkeypatch):
        log = self

        def make(kind):
            def fn(parent, title, text, *args, **kwargs):
                log.records.append(_MessageRecord(kind, title, text))
                if kind == "question":
                    return log.question_answer
                return QMessageBox.StandardButton.Ok

            return staticmethod(fn)

        for kind in ("warning", "information", "critical", "question"):
            monkeypatch.setattr(QMessageBox, kind, make(kind))

    def mark(self):
        return len(self.records)

    def since(self, mark):
        return self.records[mark:]

    def problems_since(self, mark):
        return [r for r in self.since(mark) if r.kind in ("warning", "critical")]


def _ledger(tmp_path, name):
    from ledger import GeneralLedger

    return GeneralLedger(str(tmp_path / name), DEK)


def _add_edit_tab(ledger):
    """Build the tab and drain the queued layout callback it schedules.

    ``AddEditTab.__init__`` posts a ``QTimer.singleShot(0, ...)`` that touches
    its splitter. If the tab is garbage-collected before the event loop runs
    that callback, a later test's event processing calls into deleted Qt
    objects and the process dies. Draining it here keeps the test isolated.
    """
    from PySide6.QtWidgets import QApplication

    from add_edit_tab import AddEditTab

    tab = AddEditTab(ledger)
    QApplication.processEvents()
    return tab


def _script_dialog_amount(monkeypatch, text):
    """Make the next modal QDialog accept with its amount field set to `text`."""

    def fake_exec(dialog):
        edits = dialog.findChildren(QLineEdit)
        assert edits, "expected the dialog to expose an amount field"
        edits[0].setText(text)
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(QDialog, "exec", fake_exec)


def _assert_warning(messages, mark, expected_title):
    problems = messages.problems_since(mark)
    assert [r.kind for r in problems] == ["warning"]
    assert problems[0].title == expected_title


# Item 1 --------------------------------------------------------------- CSV ---

def test_a_negative_broker_total_yields_a_non_negative_unit_price(tmp_path):
    """Broker exports often show a buy as a negative cash movement.

    The amount column is a total, so price = abs(total) / quantity: the unit
    price must never inherit the cash movement's sign.
    """
    csv_path = tmp_path / "broker.csv"
    csv_path.write_text(
        "Date,Symbol,Type,Quantity,Amount\n"
        "2026-01-02,ABC,buy,10,-1500.00\n"
        "2026-01-03,ABC,sell,5,-750.00\n",
        encoding="utf-8",
    )
    mapping = csvi.ColumnMapping(
        date_col="Date", symbol_col="Symbol", action_col="Type",
        quantity_col="Quantity", amount_col="Amount",
    )

    result = csvi.parse_transaction_csv(str(csv_path), mapping)

    assert result.skipped == []
    prices = [row.price for row in result.rows]
    assert prices == [D("150.00"), D("150.00")]
    assert all(price > 0 for price in prices)


# Item 2 --------------------------------------------------- is_finite guards ---

def test_add_edit_tab_rejects_non_finite_amounts_before_posting(tmp_path, monkeypatch):
    ledger = _ledger(tmp_path, "add_edit.db")
    tab = _add_edit_tab(ledger)
    messages = _Messages()
    messages.install(monkeypatch)
    before = len(ledger.transactions)

    for bad in ("NaN", "Infinity", "-Infinity"):
        tab.tx_desc.setText("probe")
        tab.tx_amount.setText(bad)
        mark = messages.mark()
        tab.post_quick_transaction()
        _assert_warning(messages, mark, "Invalid amount")

    assert len(ledger.transactions) == before

    # Positive control: the same form does post a finite amount, so the guard
    # is not rejecting every input.
    tab.tx_desc.setText("Coffee")
    tab.tx_amount.setText("12.34")
    tab.tx_to.setCurrentIndex(tab.tx_to.findData("Groceries"))
    tab.post_quick_transaction()
    assert len(ledger.transactions) == before + 1


def test_budgets_income_plan_rejects_non_finite_amounts(tmp_path, monkeypatch):
    from budgets_tab import BudgetsTab

    ledger = _ledger(tmp_path, "budgets_income.db")
    tab = BudgetsTab(ledger)
    messages = _Messages()
    messages.install(monkeypatch)
    calls = []
    monkeypatch.setattr(
        ledger, "set_income_plan",
        lambda *args, **kwargs: calls.append((args, kwargs)) or (True, "ok"),
    )

    for bad in ("NaN", "Infinity", "-Infinity"):
        tab.income_expected.setText(bad)
        mark = messages.mark()
        tab._save_income_plan()
        _assert_warning(messages, mark, "Invalid amount")

    assert calls == []


def test_budgets_assign_money_rejects_non_finite_amount(tmp_path, monkeypatch):
    from budgets_tab import BudgetsTab

    ledger = _ledger(tmp_path, "budgets_assign.db")
    tab = BudgetsTab(ledger)
    messages = _Messages()
    messages.install(monkeypatch)
    monkeypatch.setattr(tab, "_selected_envelope_category", lambda: "Groceries")
    calls = []
    monkeypatch.setattr(
        ledger, "assign_to_envelope",
        lambda *args, **kwargs: calls.append((args, kwargs)) or (True, "ok"),
    )
    _script_dialog_amount(monkeypatch, "NaN")

    mark = messages.mark()
    tab._assign_money()

    _assert_warning(messages, mark, "Invalid amount")
    assert calls == []


def test_budgets_move_money_rejects_non_finite_amount(tmp_path, monkeypatch):
    from budgets_tab import BudgetsTab

    ledger = _ledger(tmp_path, "budgets_move.db")
    tab = BudgetsTab(ledger)
    messages = _Messages()
    messages.install(monkeypatch)
    monkeypatch.setattr(tab, "_selected_envelope_category", lambda: "Groceries")
    monkeypatch.setattr(
        ledger, "get_budget_envelopes",
        lambda include_inactive=False: [
            {"category_name": "Groceries"}, {"category_name": "Dining"},
        ],
    )
    calls = []
    monkeypatch.setattr(
        ledger, "move_budget_money",
        lambda *args, **kwargs: calls.append((args, kwargs)) or (True, "ok"),
    )
    _script_dialog_amount(monkeypatch, "Infinity")

    mark = messages.mark()
    tab._move_money()

    _assert_warning(messages, mark, "Invalid amount")
    assert calls == []


def test_recurring_declare_rejects_non_finite_amounts(tmp_path, monkeypatch):
    from recurring_tab import RecurringTab

    ledger = _ledger(tmp_path, "recurring.db")
    tab = RecurringTab(ledger)
    messages = _Messages()
    messages.install(monkeypatch)
    tab.declare_merchant.setText("Netflix")
    assert tab.declare_category.count() > 0
    tab.declare_category.setCurrentIndex(0)
    assert tab.declare_interval.count() > 0
    tab.declare_interval.setCurrentIndex(0)
    calls = []
    monkeypatch.setattr(
        ledger, "declare_recurring_pattern",
        lambda *args, **kwargs: calls.append((args, kwargs)) or (True, "ok"),
    )

    for bad in ("NaN", "Infinity", "-Infinity"):
        tab.declare_amount.setText(bad)
        mark = messages.mark()
        tab.declare_pattern()
        _assert_warning(messages, mark, "Invalid amount")

    assert calls == []


# Item 3 ------------------------------------------------------- edit triggers ---

def test_add_edit_transaction_table_is_read_only(tmp_path):
    tab = _add_edit_tab(_ledger(tmp_path, "add_edit_ro.db"))

    assert tab.tx_table2.editTriggers() == QAbstractItemView.EditTrigger.NoEditTriggers


# Item 4 ------------------------------------------- Simple reconcile type-ahead ---

def _type_typeahead(tab, text):
    for char in text:
        event = QKeyEvent(
            QKeyEvent.Type.KeyPress, 0, Qt.KeyboardModifier.NoModifier, char)
        assert tab.eventFilter(tab.reconcile_tree, event) is True


def _reconcile_with_two_transactions(tmp_path, name):
    from reconcile_tab import ReconcileTab

    ledger = _ledger(tmp_path, name)
    ok, msg = ledger.post_simple_transaction(
        "2026-06-01", "Groceries run", "Checking Account", "Groceries",
        D("55.55"))
    assert ok, msg
    ok, msg = ledger.post_simple_transaction(
        "2026-06-02", "Coffee Shop", "Checking Account", "Groceries",
        D("12.34"))
    assert ok, msg

    tab = ReconcileTab(ledger)
    tab.start_date_edit.setDate(QDate(2026, 1, 1))
    tab.end_date_edit.setDate(QDate(2026, 12, 31))
    index = tab.account_combo.findData("Checking Account")
    assert index >= 0
    tab.account_combo.setCurrentIndex(index)
    return tab


def test_simple_mode_amount_typeahead_matches_the_parent_row(tmp_path):
    tab = _reconcile_with_two_transactions(tmp_path, "recon_simple.db")
    tab.set_simple_mode(True)

    assert tab.reconcile_tree.topLevelItemCount() == 2
    first = tab.reconcile_tree.topLevelItem(0)
    # Simple Mode has one row per transaction: the amount is on the parent and
    # there are no child rows to search.
    assert first.childCount() == 0
    assert "55.55" in first.text(3)
    tab.reconcile_tree.setCurrentItem(first)

    _type_typeahead(tab, "12.3")

    current = tab.reconcile_tree.currentItem()
    assert current is not None
    assert current.text(1) == "Coffee Shop"
    assert current.childCount() == 0


def test_pro_mode_amount_typeahead_still_matches_a_child_line(tmp_path):
    """Pro Mode keeps the amount on the Dr/Cr child rows; the same search must
    keep working there after the Simple-mode parent check was added."""
    tab = _reconcile_with_two_transactions(tmp_path, "recon_pro.db")
    assert tab.is_simple_mode is False
    assert tab.reconcile_tree.topLevelItem(0).childCount() > 0
    tab.reconcile_tree.setCurrentItem(tab.reconcile_tree.topLevelItem(0))

    _type_typeahead(tab, "12.3")

    current = tab.reconcile_tree.currentItem()
    assert current is not None
    # Pro Mode keeps the date in column 1 and the description in column 2.
    assert current.text(2) == "Coffee Shop"


# Item 5 ----------------------------------------------------- NotificationBell ---

def test_notification_bell_updates_its_icon_on_change_not_in_paint(tmp_path, monkeypatch):
    icons = []

    class RecordingIcon(QIcon):
        def __init__(self, path):
            super().__init__(path)
            icons.append(Path(str(path)).name)

    monkeypatch.setattr(notification_widgets, "QIcon", RecordingIcon)
    center = NotificationCenter(NotificationStore(tmp_path / "notifications.json"))
    bell = notification_widgets.NotificationBell(center)

    # Never shown or painted: the icon must already be current.
    assert not bell.isVisible()
    assert icons[-1] == "notifications.svg"

    center.add(Severity.WARNING, "Weekly check", "needs a look", "weekly_integrity_check")
    assert icons[-1] == "notifications_unread.svg"

    center.add(Severity.CRITICAL, "Chain broken", "tamper detected", "audit_chain")
    assert icons[-1] == "notifications_red.svg"

    center.resolve("weekly_integrity_check")
    center.resolve("audit_chain")
    assert icons[-1] == "notifications.svg"


# Item 6 ------------------------------------------------- NotificationStore.save ---

def _notification_dict(note_id="n1"):
    return Notification(
        id=note_id,
        severity=Severity.WARNING,
        title="t",
        message="m",
        source="s",
        timestamp="2026-01-01T00:00:00+00:00",
    ).to_dict()


def test_notification_store_save_uses_the_atomic_secure_writer(tmp_path, monkeypatch):
    import notification_center as nc

    store_path = tmp_path / "state" / "notifications.json"
    store = nc.NotificationStore(store_path)
    items = [_notification_dict()]

    written = []
    real_writer = nc.atomic_secure_write_json

    def spy_writer(path, obj):
        written.append(Path(path))
        return real_writer(path, obj)

    monkeypatch.setattr(nc, "atomic_secure_write_json", spy_writer)
    modes = []
    real_open = os.open

    def spy_open(path, flags, mode=0o777):
        modes.append(mode)
        return real_open(path, flags, mode)

    monkeypatch.setattr(os, "open", spy_open)

    store.save(items)

    # Routed through the secure writer, wrote the content, and no temp sibling
    # survived the os.replace.
    assert written == [store_path]
    assert json.loads(store_path.read_text(encoding="utf-8")) == items
    assert not (store_path.parent / (store_path.name + ".tmp")).exists()
    # The data file is created through a 0o600 open (an ACL on Windows), never
    # a world-readable one.
    assert 0o600 in modes


def test_notification_store_save_never_leaves_a_partial_file(tmp_path):
    store = NotificationStore(tmp_path / "notifications.json")
    store.save([_notification_dict("old")])
    before = (tmp_path / "notifications.json").read_text(encoding="utf-8")

    with pytest.raises(TypeError):
        store.save([{"id": object()}])  # json.dumps fails before any file write

    assert (tmp_path / "notifications.json").read_text(encoding="utf-8") == before
    assert list(tmp_path.glob("*.tmp")) == []


# Item 8 ------------------------------------------ guarded investment_tax_feed ---

def test_simple_tax_reconciliation_renders_without_investment_tax_feed(
        tmp_path, monkeypatch):
    from simple_tax_tab import SimpleTaxTab

    ledger = _ledger(tmp_path, "simple_tax.db")
    tab = SimpleTaxTab(ledger)

    # Once a template set is loaded, refresh() recomputes and then runs the
    # ledger-vs-buckets reconciliation. No ledger income was posted, so a
    # working reconciliation reports a match; the optional feed must not turn
    # the check into a silent blank.
    tab.current_set = SimpleNamespace(
        currency="CAD",
        tax_period=SimpleNamespace(start="2026-01-01", end="2026-12-31"),
    )
    tab.recon_label.setText("")

    real_import = builtins.__import__

    def blocked_import(name, *args, **kwargs):
        if name == "investment_tax_feed":
            raise ImportError("investment_tax_feed not installed (test)")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", blocked_import)

    tab.refresh()

    text = tab.recon_label.text()
    assert text.strip(), "reconciliation went silent when the feed was missing"
    assert "matches the buckets" in text


# Item 9 ------------------------------------------------ CSV re-read warning ---

def test_csv_dialog_warns_when_the_file_cannot_be_reread(tmp_path, monkeypatch):
    csv_path = tmp_path / "transactions.csv"
    csv_path.write_text(
        "Date,Symbol,Type,Quantity,Price\n2026-01-02,ABC,buy,10,150\n",
        encoding="utf-8",
    )
    dialog = csvi.CSVColumnMappingDialog(str(csv_path))
    assert dialog.get_mapping() is None

    # Disappears between the header read in __init__ and the accept-time
    # re-read that validates the mapping.
    csv_path.unlink()
    messages = _Messages()
    messages.install(monkeypatch)

    dialog._on_accept()

    problems = messages.records
    assert [r.kind for r in problems] == ["warning"]
    assert "re-read" in problems[0].title.lower()
    assert dialog.get_mapping() is None
    assert dialog.result() == QDialog.DialogCode.Rejected
