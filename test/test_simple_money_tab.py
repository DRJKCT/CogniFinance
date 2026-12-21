"""
test_simple_money_tab.py -- the Money header's review count and Review button.

The count is ``money_data.count_reviewable(ledger)`` with singular, plural and
zero copy. The button says "Simple Review" and is visible even when no import
action was supplied.
"""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication

import simple_money_tab
from ledger import GeneralLedger

DEK = "ab" * 32


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def _fresh(tmp_path, name):
    gl = GeneralLedger(str(tmp_path / name), DEK)
    assert gl.set_base_currency("CAD")[0]
    for account, kind in (("Chequing", "Asset"),):
        ok, msg = gl.create_account(account, kind)
        assert ok, msg
    return gl


def _post(gl, day, desc, amount):
    ok, msg = gl.record_transaction(
        day, desc,
        [("Groceries", str(amount), "0"), ("Chequing", "0", str(amount))])
    assert ok, msg


def _tab(gl):
    return simple_money_tab.SimpleMoneyTab(gl, import_actions={})


def test_zero_copy_and_the_button_stays_visible(app, tmp_path):
    gl = _fresh(tmp_path, "money_zero.db")
    tab = _tab(gl)
    try:
        assert tab.review_count_label.text() == "No transactions need review."
        assert not tab.review_button.isHidden()
        assert tab.review_button.isVisibleTo(tab) is True
    finally:
        tab.deleteLater()
        QApplication.processEvents()


def test_singular_copy(app, tmp_path):
    gl = _fresh(tmp_path, "money_one.db")
    _post(gl, "2026-01-01", "Coffee", 4)
    tab = _tab(gl)
    try:
        assert tab.review_count_label.text() == "1 transaction needs review"
    finally:
        tab.deleteLater()
        QApplication.processEvents()


def test_plural_copy(app, tmp_path):
    gl = _fresh(tmp_path, "money_two.db")
    _post(gl, "2026-01-01", "Coffee", 4)
    _post(gl, "2026-01-02", "Groceries", 9)
    tab = _tab(gl)
    try:
        assert tab.review_count_label.text() == "2 transactions need review"
    finally:
        tab.deleteLater()
        QApplication.processEvents()


def test_the_review_button_emits_the_screen_name(app, tmp_path):
    gl = _fresh(tmp_path, "money_signal.db")
    tab = _tab(gl)
    try:
        payloads = []
        tab.review_requested.connect(payloads.append)
        tab.review_button.click()
        assert payloads == ["Simple Review"]
    finally:
        tab.deleteLater()
        QApplication.processEvents()
