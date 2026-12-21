"""
test_simple_home_tab.py

Home's own behaviour: its links, its scope text, and that a quick-add
refreshes it. (The quick-add form itself is tested in test_quick_add.py.)
"""
import os
import sys
from datetime import datetime
from decimal import Decimal

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

pytest.importorskip("PySide6")

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import QApplication, QLabel

import home_data
import shell_config
import simple_home_tab
from test_home_data import Line, Tx, make

D = Decimal


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def tab(app):
    gl = make()
    gl.post_simple_transaction = lambda *a, **k: (True, "ok")
    return simple_home_tab.SimpleHomeTab(
        gl, display_name_fn=lambda: None,
        now_fn=lambda: datetime(2026, 10, 24, 9, 30),
        amount_fn=simple_home_tab._fallback_amount)


def test_see_all_links_follow_the_sidebar(tab):
    tab.set_navigable_targets({"Simple Money"})
    visible = {t for b, t in tab._links if not b.isHidden()}
    assert visible == {"Simple Money"}
    tab.set_navigable_targets(None)
    assert all(not b.isHidden() for b, _t in tab._links)


def test_link_click_requests_navigation(tab):
    got = []
    tab.navigate_requested.connect(got.append)
    button = next(b for b, t in tab._links if t == "Plans")
    button.click()
    assert got == ["Plans"]


def test_quick_add_refreshes_home_and_reports_the_change(tab):
    seen = []
    tab.data_modified.connect(lambda: seen.append(True))
    tab.quick_add.payee_edit.setText("Cafe")
    tab.quick_add.category_combo.setCurrentIndex(tab.quick_add.category_combo.findData("Groceries Expense"))
    tab.quick_add.amount_edit.setText("5")
    tab.quick_add.add_button.click()
    assert seen == [True]


def test_every_link_target_is_reachable_in_default_simple_mode(tab):
    """Every "See all" link must open a screen the default Simple sidebar has."""
    for _button, target in tab._links:
        assert shell_config.is_reachable(True, False, target), (
            f"Home links to {target!r}, which default Simple Mode hides")


def test_spending_and_accounts_cards_open_their_simple_screens(tab):
    # _links is built in card order: spending, accounts, recent, budget.
    targets = [target for _button, target in tab._links]
    assert targets[:2] == ["Simple Reports", "Simple Money"]


def _ytd_ledger():
    gl = make()
    gl.add_tx(Tx(40, "2025-02-10", "Last year shop",
                 [Line("Groceries Expense", dr=D("40.00")), Line("Checking", cr=D("40.00"))]))
    gl.add_tx(Tx(41, "2026-03-04", "Spring shop",
                 [Line("Dining Expense", dr=D("60.00")), Line("Visa", cr=D("60.00"))]))
    return gl


def test_spending_card_shows_year_to_date_and_last_year(app):
    gl = _ytd_ledger()
    now = datetime(2026, 10, 24, 9, 30)
    tab = simple_home_tab.SimpleHomeTab(
        gl, display_name_fn=lambda: None, now_fn=lambda: now,
        amount_fn=simple_home_tab._fallback_amount)
    data = home_data.build_home_data(gl, now, simple_home_tab._fallback_amount)
    assert data.spending.ytd_total == D("390.00")          # Oct 330 + Mar 60
    assert data.spending.prior_ytd_total == D("40.00")     # Feb last year

    texts = [label.text() for label in tab.spending_card.findChildren(QLabel)]
    line = next(t for t in texts if t.startswith("Year to date:"))
    assert "same period last year" in line
    assert simple_home_tab.fmt_money(D("390.00"), code="CAD") in line
    assert simple_home_tab.fmt_money(D("40.00"), code="CAD") in line


def _quick_add(tab):
    tab.quick_add.payee_edit.setText("Cafe")
    tab.quick_add.category_combo.setCurrentIndex(
        tab.quick_add.category_combo.findData("Groceries Expense"))
    tab.quick_add.amount_edit.setText("5")
    tab.quick_add.add_button.click()


def _count_refreshes(monkeypatch):
    """Count Home refreshes by counting the data build each one performs."""
    calls = []
    real_build = home_data.build_home_data

    def counting_build(*args, **kwargs):
        calls.append(1)
        return real_build(*args, **kwargs)

    monkeypatch.setattr(home_data, "build_home_data", counting_build)
    return calls


def test_quick_add_refreshes_home_exactly_once(tab, monkeypatch):
    calls = _count_refreshes(monkeypatch)
    # The shell answers data_modified by calling Home.refresh() again.
    tab.data_modified.connect(lambda: tab.refresh())
    _quick_add(tab)
    assert calls == [1]


def test_external_data_modified_still_refreshes_home(tab, monkeypatch):
    calls = _count_refreshes(monkeypatch)
    tab.data_modified.connect(lambda: tab.refresh())
    tab.data_modified.emit()
    assert calls == [1]


def test_quick_add_refreshes_with_no_signal_connected(tab, monkeypatch):
    calls = _count_refreshes(monkeypatch)
    _quick_add(tab)
    assert calls == [1]


def test_scope_text_is_shown(tab):
    texts = [label.text() for label in tab.findChildren(QLabel)]
    assert any(t.startswith("Latest ") and t.endswith("transactions") for t in texts)
    assert any("of 2 envelopes" in t for t in texts)


def test_fmt_money():
    assert simple_home_tab.fmt_money(D("1234.5")) == "$1,234.50"
    assert simple_home_tab.fmt_money(D("-3")) == "-$3.00"
    assert simple_home_tab.fmt_money(D("3"), signed=True) == "+$3.00"
