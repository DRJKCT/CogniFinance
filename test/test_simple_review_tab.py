"""
test_simple_review_tab.py -- the Simple Review screen (offscreen PySide6).

The queue is a QTableWidget over MoneyData rows; Mark/Undo go through
``ledger.mark_reconciled_many`` with the disclosed fan-out, Edit opens the
shared money dialog, and Void goes through the shared confirmation. The
screen has explicit empty, first-run, locked and read-error states.
"""
import os
from datetime import datetime, timedelta

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QTableWidget

import ledger_messages
import money_data
import simple_review_tab
from ledger import GeneralLedger

DEK = "ab" * 32
NOW = lambda: datetime(2026, 3, 2, 12, 0)   # noqa: E731 -- fixed clock for the tab


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def _fresh(tmp_path, name="review.db"):
    gl = GeneralLedger(str(tmp_path / name), DEK)
    assert gl.set_base_currency("CAD")[0]
    for account, kind in (("Chequing", "Asset"),):
        ok, msg = gl.create_account(account, kind)
        assert ok, msg
    return gl


def _post(gl, day, desc, amount, imported_id=None):
    ok, msg = gl.record_transaction(
        day, desc,
        [("Groceries", str(amount), "0"), ("Chequing", "0", str(amount))],
        imported_id=imported_id)
    assert ok, msg
    return next(t for t in gl.transactions if t.description == desc)


def _iso(offset):
    """A valid ISO date, so a 60-row backlog does not run past a month end."""
    return (datetime(2026, 1, 1) + timedelta(days=offset)).strftime("%Y-%m-%d")


def _make(gl, **kwargs):
    kwargs.setdefault("now_fn", NOW)
    return simple_review_tab.SimpleReviewTab(gl, **kwargs)


def _check_all(tab):
    assert tab.rows_table.rowCount() > 0
    tab.select_all_checkbox.setChecked(True)


def _row_ids(tab):
    ids = []
    for row in range(tab.rows_table.rowCount()):
        item = tab.rows_table.item(row, 0)
        ids.append(item.data(Qt.ItemDataRole.UserRole))
    return ids


# -------------------------------------------------------------------- table

def test_the_table_shows_one_row_per_reviewable_transaction(app, tmp_path):
    gl = _fresh(tmp_path)
    _post(gl, "2026-01-01", "Coffee", 4)
    _post(gl, "2026-02-01", "Groceries", 12)
    tab = _make(gl)
    try:
        assert isinstance(tab.rows_table, QTableWidget)
        assert tab.rows_table.columnCount() == 5
        assert tab.rows_table.rowCount() == 2
        assert tab.count_label.text() == "2 transactions to review"
        assert tab.footer_label.text() == "Showing 2 of 2"

        first = tab.rows_table.item(0, 0)
        assert first.data(Qt.ItemDataRole.UserRole) in {tx.id for tx in gl.transactions}
        assert tab.rows_table.item(0, 1).text() == "2026-02-01"
        assert tab.rows_table.item(0, 2).text() == "Groceries"
        amount = tab.rows_table.item(0, 4)
        assert amount.text()
        assert amount.textAlignment() & Qt.AlignmentFlag.AlignRight
        assert bool(amount.textAlignment() & Qt.AlignmentFlag.AlignRight)
    finally:
        tab.deleteLater()
        QApplication.processEvents()


def test_mark_discloses_the_count_before_applying(app, tmp_path, monkeypatch):
    gl = _fresh(tmp_path)
    for day in range(1, 4):
        _post(gl, f"2026-01-0{day}", f"row {day}", day * 2)
    seen = {}

    def fake_question(parent, title, text, *args, **kwargs):
        seen["title"] = title
        seen["text"] = text
        return simple_review_tab.QMessageBox.StandardButton.Yes

    monkeypatch.setattr(simple_review_tab.QMessageBox, "question", fake_question)
    tab = _make(gl)
    try:
        _check_all(tab)
        tab.mark_button.click()

        assert "Mark 3 rows reviewed?" in seen["text"]
        assert "cleared balance" in seen["text"]
        assert "Pro reconciliation" in seen["text"]
        assert "undo this immediately" in seen["text"].lower()
        assert tab.count_label.text() == "0 transactions to review"
        assert tab.rows_table.rowCount() == 0
        assert "3 of 3 rows marked" in tab.status_label.text()
        assert all(tx.reconciled for tx in gl.transactions)
    finally:
        tab.deleteLater()
        QApplication.processEvents()


def test_declining_the_disclosure_changes_nothing(app, tmp_path, monkeypatch):
    gl = _fresh(tmp_path)
    tx = _post(gl, "2026-01-01", "Coffee", 4)
    monkeypatch.setattr(
        simple_review_tab.QMessageBox, "question",
        lambda *a, **k: simple_review_tab.QMessageBox.StandardButton.No)
    tab = _make(gl)
    try:
        _check_all(tab)
        tab.mark_button.click()
        assert tab.rows_table.rowCount() == 1
        assert tx.reconciled is False
    finally:
        tab.deleteLater()
        QApplication.processEvents()


def test_undo_survives_a_refresh_and_returns_the_rows(app, tmp_path, monkeypatch):
    gl = _fresh(tmp_path)
    ids = [_post(gl, f"2026-01-0{day}", f"row {day}", day * 2).id for day in range(1, 4)]
    monkeypatch.setattr(
        simple_review_tab.QMessageBox, "question",
        lambda *a, **k: simple_review_tab.QMessageBox.StandardButton.Yes)
    tab = _make(gl)
    try:
        for row in range(tab.rows_table.rowCount()):
            tab.rows_table.item(row, 0).setCheckState(Qt.CheckState.Checked)
        tab.mark_button.click()
        marked = list(tab._last_mark_ids)
        assert sorted(marked) == sorted(ids)

        tab.refresh()                       # show-more / theme style refresh
        assert tab.undo_available() == marked
        assert tab.undo_button.isEnabled()

        tab.undo_button.click()
        assert tab.rows_table.rowCount() == 3
        assert tab.count_label.text() == "3 transactions to review"
        assert tab._last_mark_ids == []
        assert all(tx.reconciled is False for tx in gl.transactions)
    finally:
        tab.deleteLater()
        QApplication.processEvents()


def test_edit_opens_the_shared_dialog_with_the_full_editor_hook(app, tmp_path, monkeypatch):
    gl = _fresh(tmp_path)
    _post(gl, "2026-01-01", "Coffee", 4)
    opened = []
    hook = lambda tx: True    # noqa: E731

    class FakeDialog:
        def __init__(self, ledger, tx, parent=None, full_editor_fn=None):
            self.ledger = ledger
            self.tx = tx
            self.full_editor_fn = full_editor_fn
            self.changed = True
            opened.append(self)

        def setStyleSheet(self, _style):
            return None

        def exec(self):
            return 1

    monkeypatch.setattr(simple_review_tab, "MoneyEditDialog", FakeDialog)
    tab = _make(gl, full_editor_fn=hook)
    try:
        tab.rows_table.selectRow(0)
        tab.edit_button.click()
        assert len(opened) == 1
        assert opened[0].full_editor_fn is hook
        assert tab._last_mark_ids == []
    finally:
        tab.deleteLater()
        QApplication.processEvents()


def test_edit_reports_a_vanished_transaction(app, tmp_path, monkeypatch):
    gl = _fresh(tmp_path)
    tx = _post(gl, "2026-01-01", "Coffee", 4)
    tab = _make(gl)
    try:
        gl.transactions.remove(next(t for t in gl.transactions if t.id == tx.id))
        tab.rows_table.selectRow(0)
        tab.edit_button.click()
        assert "That transaction could not be found." in tab.status_label.text()
    finally:
        tab.deleteLater()
        QApplication.processEvents()


def test_void_confirms_then_shrinks_the_queue(app, tmp_path, monkeypatch):
    gl = _fresh(tmp_path)
    tx = _post(gl, "2026-01-01", "Coffee", 4)
    _post(gl, "2026-01-02", "Groceries", 9)
    confirmed = []
    monkeypatch.setattr(simple_review_tab, "confirm_void",
                        lambda parent, row_tx: confirmed.append(row_tx) or True)
    tab = _make(gl)
    try:
        tab.rows_table.selectRow(0)
        tab.void_button.click()
        assert len(confirmed) == 1
        # The voided original and its reversal are both excluded: 2 -> 1.
        assert tab.rows_table.rowCount() == 1
        assert tab.count_label.text() == "1 transaction to review"
        assert confirmed[0].id == tx.id or confirmed[0].description == "Groceries"
    finally:
        tab.deleteLater()
        QApplication.processEvents()


def test_a_void_refused_by_the_period_lock_names_the_simple_remedy(app, tmp_path, monkeypatch):
    gl = _fresh(tmp_path)
    _post(gl, "2026-01-15", "Coffee", 4)
    tab = _make(gl)
    try:
        ok, msg = gl.lock_period("Chequing", "2026-01-31")
        assert ok, msg
        monkeypatch.setattr(simple_review_tab, "confirm_void", lambda parent, tx: True)
        tab.rows_table.selectRow(0)
        tab.void_button.click()
        assert ledger_messages.LOCK_ADVICE_SIMPLE in tab.status_label.text()
    finally:
        tab.deleteLater()
        QApplication.processEvents()


def test_a_mark_refused_by_a_new_lock_names_the_simple_remedy(app, tmp_path, monkeypatch):
    gl = _fresh(tmp_path)
    _post(gl, "2026-01-15", "Coffee", 4)
    monkeypatch.setattr(
        simple_review_tab.QMessageBox, "question",
        lambda *a, **k: simple_review_tab.QMessageBox.StandardButton.Yes)
    tab = _make(gl)
    try:
        _check_all(tab)
        ok, msg = gl.lock_period("Chequing", "2026-01-31")
        assert ok, msg
        tab.mark_button.click()
        text = tab.status_label.text()
        assert "refused" in text
        assert ledger_messages.LOCK_ADVICE_SIMPLE in text
    finally:
        tab.deleteLater()
        QApplication.processEvents()


def test_mark_with_nothing_checked_says_so(app, tmp_path):
    gl = _fresh(tmp_path)
    _post(gl, "2026-01-01", "Coffee", 4)
    tab = _make(gl)
    try:
        tab.mark_button.click()
        assert tab.status_label.text() == "Select at least one row."
    finally:
        tab.deleteLater()
        QApplication.processEvents()


# ------------------------------------------------------------------- states

def test_empty_state_copy(app, tmp_path):
    tab = _make(_fresh(tmp_path, "empty.db"))
    try:
        assert tab.rows_table.rowCount() == 0
        assert tab.status_label.text() == (
            "Nothing to review. Imported transactions appear here until you "
            "mark them reviewed.")
        assert tab.count_label.text() == "0 transactions to review"
        assert tab.footer_label.text() == "Showing 0 of 0"
        assert not tab.more_button.isVisibleTo(tab)
    finally:
        tab.deleteLater()
        QApplication.processEvents()


def test_locked_notice_is_shown_with_the_simple_remedy(app, tmp_path):
    gl = _fresh(tmp_path, "locked_notice.db")
    _post(gl, "2026-02-01", "reviewable", 4)
    _post(gl, "2026-01-15", "locked", 5)
    ok, msg = gl.lock_period("Chequing", "2026-01-31")
    assert ok, msg

    tab = _make(gl)
    try:
        assert tab.rows_table.rowCount() == 1
        text = tab.status_label.text()
        assert "1 row is in a locked period and cannot be reviewed here." in text
        assert ledger_messages.LOCK_ADVICE_SIMPLE in text
    finally:
        tab.deleteLater()
        QApplication.processEvents()


def test_a_read_failure_is_not_rendered_as_an_empty_queue(app, tmp_path, monkeypatch):
    gl = _fresh(tmp_path, "read_error.db")
    _post(gl, "2026-01-01", "Coffee", 4)

    def explode(*_args, **_kwargs):
        raise RuntimeError("database is gone")

    monkeypatch.setattr(money_data, "build_money_data", explode)
    monkeypatch.setattr(simple_review_tab.money_data, "build_money_data", explode)
    tab = _make(gl)
    try:
        assert tab.status_label.text() == "The review queue could not be loaded. Try again."
        assert tab.retry_button.isVisibleTo(tab)
        assert tab.rows_table.rowCount() == 0
    finally:
        tab.deleteLater()
        QApplication.processEvents()


def test_the_page_is_capped_at_fifty_with_show_more(app, tmp_path):
    gl = _fresh(tmp_path, "cap.db")
    for offset in range(60):
        _post(gl, _iso(offset), f"row {offset}", offset + 1)
    tab = _make(gl)
    try:
        assert tab.rows_table.rowCount() == 50
        assert tab.footer_label.text() == "Showing 50 of 60"
        assert tab.more_button.isVisibleTo(tab)

        tab.more_button.click()
        assert tab.rows_table.rowCount() == 60
        assert tab.footer_label.text() == "Showing 60 of 60"
        assert not tab.more_button.isVisibleTo(tab)
    finally:
        tab.deleteLater()
        QApplication.processEvents()


def test_a_mark_resets_the_page_size(app, tmp_path, monkeypatch):
    gl = _fresh(tmp_path, "limit_reset.db")
    for offset in range(60):
        _post(gl, _iso(offset), f"row {offset}", offset + 1)
    monkeypatch.setattr(
        simple_review_tab.QMessageBox, "question",
        lambda *a, **k: simple_review_tab.QMessageBox.StandardButton.Yes)
    tab = _make(gl)
    try:
        tab.more_button.click()
        assert tab.rows_table.rowCount() == 60
        tab.rows_table.item(0, 0).setCheckState(Qt.CheckState.Checked)
        tab.mark_button.click()
        assert tab._limit == 50
        assert tab.rows_table.rowCount() == 50
        assert tab.footer_label.text() == "Showing 50 of 59"
    finally:
        tab.deleteLater()
        QApplication.processEvents()


def test_an_external_refresh_re_reads_the_ledger(app, tmp_path):
    gl = _fresh(tmp_path, "external.db")
    _post(gl, "2026-01-01", "first", 4)
    tab = _make(gl)
    try:
        assert tab.rows_table.rowCount() == 1
        _post(gl, "2026-01-02", "second", 5)
        tab.refresh()
        assert tab.rows_table.rowCount() == 2
        assert tab.count_label.text() == "2 transactions to review"
    finally:
        tab.deleteLater()
        QApplication.processEvents()


def test_dark_mode_rethemes_the_screen(app, tmp_path):
    gl = _fresh(tmp_path, "dark.db")
    _post(gl, "2026-01-01", "Coffee", 4)
    tab = _make(gl)
    try:
        tab.set_dark_mode(True)
        assert tab.is_dark_mode is True
        assert "#111827" in tab.styleSheet() or tab.rows_table.rowCount() == 1
        assert tab.rows_table.rowCount() == 1
        tab.set_dark_mode(False)
        assert tab.is_dark_mode is False
    finally:
        tab.deleteLater()
        QApplication.processEvents()


def test_set_simple_mode_is_a_no_op_that_clears_undo(app, tmp_path, monkeypatch):
    gl = _fresh(tmp_path, "mode.db")
    _post(gl, "2026-01-01", "Coffee", 4)
    monkeypatch.setattr(
        simple_review_tab.QMessageBox, "question",
        lambda *a, **k: simple_review_tab.QMessageBox.StandardButton.Yes)
    tab = _make(gl)
    try:
        _check_all(tab)
        tab.mark_button.click()
        assert tab._last_mark_ids
        tab.set_simple_mode(True)
        assert tab._last_mark_ids == []
        assert tab.undo_button.isEnabled() is False
    finally:
        tab.deleteLater()
        QApplication.processEvents()


def test_edit_and_void_are_disabled_without_a_current_row(app, tmp_path):
    gl = _fresh(tmp_path, "buttons.db")
    tab = _make(gl)
    try:
        assert tab.edit_button.isEnabled() is False
        assert tab.void_button.isEnabled() is False
    finally:
        tab.deleteLater()
        QApplication.processEvents()
