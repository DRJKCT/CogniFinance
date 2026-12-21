"""Ported from the quarantined test_home_tab.py, which hardcoded POSIX /tmp.

Renders Simple Home against a tmp_path ledger. This is the changed surface for
finding #6 (Simple Mode amount sign); the signed helper is injected here, so it
does not by itself prove the production default is signed.
"""
import types
from decimal import Decimal as D

from PySide6.QtWidgets import QLabel, QVBoxLayout

import budget_summary as bs
import home_data
import ledger
from simple_home_tab import SimpleHomeTab, _fmt_native


def _ok(result, label):
    assert result[0], f"{label}: {result[1]}"


def _texts(layout):
    out = []

    def walk(item):
        widget = item.widget()
        if widget is not None and isinstance(widget, QLabel):
            out.append(widget.text())
        child = item.layout()
        if child is not None:
            for index in range(child.count()):
                walk(child.itemAt(index))

    for index in range(layout.count()):
        walk(layout.itemAt(index))
    return out


def _fake_tab():
    class Fake:
        pass

    fake = Fake()
    fake._theme = {"negative": "#a00", "accent": "#0a0", "muted": "#888"}
    fake.accounts_layout = QVBoxLayout()
    fake.accounts_layout.addWidget(QLabel("header"))
    fake.recent_layout = QVBoxLayout()
    fake.recent_layout.addWidget(QLabel("header"))
    return fake


def test_simple_home_renders_native_and_base_amounts(tmp_path):
    bs.STATE_OVERSPENT = "overspent"
    gl = ledger.GeneralLedger(str(tmp_path / "sh.db"), "00" * 32)
    _ok(gl.set_base_currency("CAD"), "base")
    _ok(gl.record_transaction(
        "2026-01-02", "pay",
        [("Checking Account", "5000", "0"), ("Salary Income", "0", "5000")]), "pay")
    _ok(gl.create_account("USD Savings", "Asset", currency="USD"), "usd")
    _ok(gl.create_account("JPY Cash", "Asset", currency="JPY"), "jpy")
    _ok(gl.set_fx_rate("2026-01-01", "USD", "CAD", "1.30"), "r")
    _ok(gl.set_fx_rate("2026-01-01", "JPY", "CAD", "0.0091"), "r2")
    _ok(gl.transfer_funds("2026-01-05", "to usd", "Checking Account",
                          "USD Savings", "1300", to_amount="1000"), "t")
    _ok(gl.transfer_funds("2026-01-06", "to jpy", "Checking Account",
                          "JPY Cash", "91", to_amount="10000"), "t2")
    _ok(gl.post_simple_transaction(
        "2026-01-07", "usd coffee", "USD Savings", "Groceries", "10"), "c")

    assert _fmt_native(D("1000"), "JPY") == "1,000 JPY"
    assert _fmt_native(D("-10"), "USD", signed=True) == "-10.00 USD"
    assert _fmt_native(D("1.5"), "KWD", True) == "+1.500 KWD"

    signed = lambda g, tx: next(
        line.dr for line in tx.lines if line.dr > 0) * (
            -1 if any(g.accounts[line.account_name].account_type == "Expense"
                      for line in tx.lines) else 1)
    rows, total = home_data.everyday_accounts(gl, 10)
    fake_data = types.SimpleNamespace(
        accounts=rows, accounts_total=total,
        recent=home_data._recent(gl, signed, 10))

    fake = _fake_tab()
    SimpleHomeTab._fill_accounts(fake, fake_data)
    accounts = _texts(fake.accounts_layout)
    assert "USD Savings" in accounts and "990.00 USD" in accounts
    assert "$1,287.00" in accounts
    assert "10,000 JPY" in accounts and "$91.00" in accounts
    assert "$3,609.00" in accounts

    SimpleHomeTab._fill_recent(fake, fake_data)
    recent = _texts(fake.recent_layout)
    assert "-10.00 USD" in recent and "usd coffee" in recent
    assert "+$5,000.00" in recent
