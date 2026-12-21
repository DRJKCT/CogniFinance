"""Slice 0 red test: the production default amount path must be signed.

The existing tests inject simple_home_tab._fallback_amount, so they stay green
even though the default (ui_helpers.get_transaction_display_amount) is unsigned.
These tests construct the tabs with no amount_fn.
"""
from decimal import Decimal

from PySide6.QtWidgets import QApplication

import home_data
import ledger
from simple_home_tab import SimpleHomeTab
from simple_money_tab import _default_amount_fn


def _fresh(path):
    gl = ledger.GeneralLedger(str(path), "00" * 32)
    assert gl.set_base_currency("CAD")[0]
    return gl


def _expense(gl):
    ok, msg = gl.post_simple_transaction(
        "2026-01-02", "Cafe", "Checking Account", "Groceries", "20")
    assert ok, msg
    return next(tx for tx in gl.transactions if tx.description == "Cafe")


def test_simple_home_default_renders_expense_negative(tmp_path):
    QApplication.instance() or QApplication([])
    gl = _fresh(tmp_path / "home.db")
    tx = _expense(gl)
    tab = SimpleHomeTab(gl, display_name_fn=lambda: None)
    assert tab._amount_fn(gl, tx) < 0, tab._amount_fn(gl, tx)
    recent = home_data._recent(gl, tab._amount_fn, 10)
    assert any(row.amount < 0 for row in recent), recent


def test_simple_money_default_amount_is_signed(tmp_path):
    gl = _fresh(tmp_path / "money.db")
    tx = _expense(gl)
    amount = _default_amount_fn()(gl, tx)
    assert amount < 0, amount
