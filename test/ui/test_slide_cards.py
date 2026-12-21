"""
test_slide_cards.py -- the slide-in card layer (slide_card.py) and how the
Simple Investments screen uses it.

The first half is the layer on its own: a stack of cards over a base widget,
with a switch that turns the animation off. The second half is Simple: each
action opens on a card, the "More" card leads to the rest, and a result is shown
the way the dialogs used to show it. Animation is off everywhere except the
tests that are about it (conftest turns it off for every test).
"""
import time
from decimal import Decimal as D

import pytest
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QMessageBox, QWidget

import investment_forms as F
import ui_support as S
from slide_card import CardHost, MAX_PANEL_WIDTH, MIN_PANEL_WIDTH
from ui_drivers import FACTORIES, _select_pos

J, FEB, M = "2026-01-05", "2026-02-05", "2026-03-05"


# ------------------------------------------------------------ the layer ---

@pytest.fixture
def base(qapp):
    widget = QWidget()
    widget.resize(1000, 600)
    widget.show()
    yield widget
    widget.close()


@pytest.fixture
def host(base):
    return CardHost(base)


def click(host_widget, x, y):
    event = QMouseEvent(QMouseEvent.Type.MouseButtonPress, QPointF(x, y), Qt.MouseButton.LeftButton,
                        Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    host_widget.mousePressEvent(event)


def wait_until(condition, seconds=3.0):
    end = time.time() + seconds
    while not condition() and time.time() < end:
        QTest.qWait(15)
    return condition()


def test_it_starts_hidden_with_nothing_on_it(host):
    assert host.isHidden() and host.depth() == 0 and host.current() is None and host.titles() == []


def test_a_card_slides_to_the_right_edge_at_a_proportional_width(host):
    host.push(QLabel("hello"), "First")
    assert host.isVisible() and host.depth() == 1 and host.current().text() == "hello"
    assert host.panel.geometry().getRect() == (550, 0, 450, 600)            # 45% of 1000, flush right, full height
    assert host.title_label.text() == "First" and host.back_button.text() == "\u2715 Close"


@pytest.mark.parametrize("parent_width,expected", [(600, MIN_PANEL_WIDTH), (1000, 450), (2000, MAX_PANEL_WIDTH)])
def test_the_panel_width_is_clamped(base, parent_width, expected):
    base.resize(parent_width, 500)
    host = CardHost(base)
    host.push(QLabel("x"), "T")
    assert host.panel.width() == expected and host.panel.x() == parent_width - expected


def test_cards_stack_and_back_returns_to_the_one_beneath(host):
    first, second = QLabel("one"), QLabel("two")
    host.push(first, "First")
    host.push(second, "Second", disposable=True)
    assert host.titles() == ["First", "Second"] and host.back_button.text() == "\u2039 Back"
    assert first.isHidden() and not second.isHidden() and host.title_label.text() == "Second"
    host.pop()
    assert host.titles() == ["First"] and host.title_label.text() == "First" and not first.isHidden()
    assert host.back_button.text() == "\u2715 Close"


def test_a_disposable_card_is_deleted_and_a_kept_page_is_only_detached(host, qapp):
    kept, throwaway = QLabel("kept"), QLabel("gone")
    host.push(kept, "Kept")
    host.pop()
    assert kept.parent() is None and kept.text() == "kept"                  # alive, ready to be shown again
    host.push(kept, "Kept again")                                           # a kept page can come back
    assert host.current() is kept and not kept.isHidden()
    host.push(throwaway, "Gone", disposable=True)
    host.pop()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
    from shiboken6 import Shiboken
    assert not Shiboken.isValid(throwaway)
    host.pop()


def test_closing_the_last_card_hides_the_layer_and_says_so_once(host):
    closed, depths = [], []
    host.closed.connect(lambda: closed.append(True))
    host.depth_changed.connect(depths.append)
    host.push(QLabel("a"), "A")
    host.push(QLabel("b"), "B")
    host.pop()
    host.pop()
    host.pop()                                                              # nothing left: a no-op
    assert host.isHidden() and closed == [True] and depths == [1, 2, 1, 0]


def test_clear_closes_everything_at_once(host):
    for name in "abc":
        host.push(QLabel(name), name.upper(), disposable=True)
    host.clear()
    assert host.depth() == 0 and host.isHidden()


def test_clicking_the_dimmed_area_closes_but_clicking_the_panel_does_not(host):
    host.push(QLabel("x"), "X")
    click(host, 800, 300)                                                   # inside the panel (x >= 550)
    assert host.depth() == 1
    click(host, 100, 300)                                                   # on the scrim
    assert host.depth() == 0 and host.isHidden()


def test_escape_goes_back_one_card(host):
    host.push(QLabel("a"), "A")
    host.push(QLabel("b"), "B")
    host.escape_shortcut.activated.emit()
    assert host.titles() == ["A"]
    host.escape_shortcut.activated.emit()
    assert host.depth() == 0


def test_the_layer_follows_its_parents_size(base, host):
    host.push(QLabel("x"), "X")
    base.resize(1400, 800)
    QApplication.processEvents()
    assert host.geometry().getRect() == (0, 0, 1400, 800)
    assert host.panel_width() == 560                                        # 45% of 1400 is 630: clamped
    assert host.panel.geometry().getRect() == (1400 - 560, 0, 560, 800)


def test_a_pushed_widget_that_can_take_focus_is_asked_to(host):
    class Focusable(QLabel):
        asked = False

        def focus_first(self):
            Focusable.asked = True
    host.push(Focusable("f"), "F")
    assert Focusable.asked


# ------------------------------------------------------------- animation ---

@pytest.fixture
def animated(monkeypatch):
    monkeypatch.setattr(CardHost, "animations_enabled", True)


def test_opening_slides_the_panel_in_from_the_right(base, host, animated):
    host.push(QLabel("x"), "X")
    assert host.is_animating() and host.panel.x() == 1000                   # starts off screen
    assert wait_until(lambda: not host.is_animating())
    assert host.panel.x() == 550 and host._scrim == 1.0


def test_closing_slides_it_away_and_keeps_the_content_until_it_has_gone(base, host, animated):
    content = QLabel("stay")
    host.push(content, "X", disposable=True)
    assert wait_until(lambda: not host.is_animating())
    closed = []
    host.closed.connect(lambda: closed.append(True))
    host.pop()
    assert host.is_animating() and not host.isHidden() and host.depth() == 0
    assert host.body.indexOf(content) >= 0                                  # still on the panel while it slides
    assert wait_until(lambda: not host.is_animating())
    assert host.isHidden() and closed == [True] and host.body.count() == 0         # the content went with the panel


def test_a_new_card_during_the_closing_slide_finishes_it_first(base, host, animated):
    host.push(QLabel("a"), "A", disposable=True)
    assert wait_until(lambda: not host.is_animating())
    host.pop()
    assert host.is_animating()
    host.push(QLabel("b"), "B", disposable=True)                            # a quick second click
    assert host.depth() == 1 and host.titles() == ["B"]
    assert host.body.count() == 1                                           # the old card was detached at once...
    assert host.panel.x() == 1000                                           # ...and the new one opens from off screen
    assert wait_until(lambda: not host.is_animating())
    assert host.panel.x() == 550 and host.isVisible()
    host.clear()
    assert wait_until(lambda: not host.is_animating())
    assert host.isHidden()


def test_popping_during_the_opening_slide_does_not_leave_it_half_open(base, host, animated):
    host.push(QLabel("a"), "A", disposable=True)
    host.pop()                                                              # before it has finished opening
    assert wait_until(lambda: not host.is_animating())
    assert host.isHidden() and host.depth() == 0


def test_with_animations_off_every_transition_is_instant(host):
    host.push(QLabel("a"), "A", disposable=True)
    assert not host.is_animating() and host.panel.x() == 550
    host.pop()
    assert not host.is_animating() and host.isHidden()


# --------------------------------------------------------------- Simple ---

def scenario(gl):
    S.seed_investment_accounts(gl, "TFSA")
    e = S.seed_holding(gl, "AAPL", "Default", "FIFO")
    S.seed_holding(gl, "AAPL", "TFSA", "ACB")
    S.seed_holding(gl, "XYZ", "Default", "FIFO")
    for step in (e.buy("AAPL", J, D(10), D(10), S.CASH, fees=D(1), investment_account="Default"),
                 e.buy("AAPL", FEB, D(10), D(20), S.CASH, investment_account="Default"),
                 e.buy("AAPL", J, D(5), D(12), S.CASH, investment_account="TFSA")):
        assert step[0]
    return e


@pytest.fixture
def simple(gl, ui_env):
    scenario(gl)
    driver = FACTORIES["simple"](gl, ui_env)
    driver.tab.resize(1100, 700)
    driver.tab.show()
    yield driver
    driver.tab.cards.clear()
    driver.tab.close()


def select_row(tab, symbol, account):
    table = tab.holdings_page.table
    for r in range(table.rowCount()):
        if table.item(r, 0).text() == symbol and table.item(r, 1).text() == account:
            table.selectRow(r)
            return
    raise AssertionError("row not found")


ACTIONS = [("_on_buy", F.BuyForm), ("_on_sell", F.SellForm), ("_on_dividend", F.IncomeForm),
           ("_on_drip", F.DripForm), ("_on_split", F.SplitForm), ("_on_undo", F.UndoForm)]


@pytest.mark.parametrize("handler,form_class", ACTIONS)
def test_each_action_opens_on_a_card_and_cancel_goes_back(simple, ui_env, handler, form_class):
    tab = simple.tab
    mark = ui_env.messages.mark()
    getattr(tab, handler)()
    assert tab.cards.depth() == 1 and tab.cards.isVisible() and tab.cards.titles() == [form_class.title]
    assert type(tab.cards.current().form) is form_class
    tab.cards.current()._on_cancel()
    assert tab.cards.depth() == 0 and tab.cards.isHidden()
    assert simple.data_modified_count == 0 and ui_env.messages.since(mark) == []


def test_the_actions_card_buttons_open_the_cards(simple):
    from PySide6.QtWidgets import QPushButton
    tab = simple.tab
    buttons = {b.text(): b for b in tab.findChildren(QPushButton)}
    for caption, form_class in (("Buy", F.BuyForm), ("Sell", F.SellForm), ("Income", F.IncomeForm),
                                ("DRIP", F.DripForm), ("Split", F.SplitForm), ("Undo", F.UndoForm)):
        buttons[caption].click()
        assert type(tab.cards.current().form) is form_class, caption
        tab.cards.clear()
    buttons["More..."].click()
    assert tab.cards.titles() == ["More"]


def test_a_success_closes_the_card_refreshes_and_says_what_was_recorded(simple, ui_env):
    tab = simple.tab
    out = simple.buy("XYZ", J, 5, 10, fees=2)
    assert out.ok and out.infos == ["Recorded: " + out.infos[0].split(": ", 1)[1]]
    assert tab.cards.depth() == 0 and simple.data_modified_count == 1
    assert [r["qty_held"] for r in simple.holdings_rows() if r["symbol"] == "XYZ"] == ["5.00"]


def test_a_refusal_keeps_the_card_open_with_what_was_typed(simple, ui_env):
    tab = simple.tab
    tab._on_sell()
    card = tab.cards.current()
    _select_pos(card.form.symbol, "XYZ", "Default")
    card.form.qty.setText("5")
    card.form.price.setText("10")
    mark = ui_env.messages.mark()
    card._on_ok()                                                           # nothing held: refused
    assert [r.kind for r in ui_env.messages.since(mark)] == ["warning"]
    assert tab.cards.depth() == 1 and (card.form.qty.text(), card.form.price.text()) == ("5", "10")
    assert simple.data_modified_count == 0


def test_a_card_starts_on_the_holding_picked_in_the_table(simple):
    tab = simple.tab
    select_row(tab, "AAPL", "TFSA")
    tab._on_buy()
    assert tab.cards.current().form.symbol.currentData() == ("AAPL", "TFSA")
    tab.cards.clear()
    select_row(tab, "XYZ", "Default")
    tab._on_undo()
    assert tab.cards.current().form.symbol.currentData() == ("XYZ", "Default")


def test_the_card_has_a_cancel_and_one_primary_button_captioned_for_the_action(simple):
    tab = simple.tab
    tab._on_buy()
    card = tab.cards.current()
    assert [b.text() for b in card.action_buttons] == ["Record Buy"] and card.cancel_button.text() == "Cancel"
    assert card.action_buttons[0].objectName() == "PrimaryButton"


def test_the_lot_picker_still_works_from_a_card(simple, ui_env, gl):
    S.seed_holding(gl, "SPEC", method="SPECIFIC")
    simple.refresh()
    assert simple.buy("SPEC", J, 10, 10).ok and simple.buy("SPEC", FEB, 10, 20).ok
    out = simple.sell("SPEC", M, 5, 30, lots={FEB: 5})
    assert out.ok, out.problems
    assert [r["realized_gain"] for r in simple.realized_rows() if r["symbol"] == "SPEC"] == ["50.00"]


# ---------------------------------------------------------------- More ---

MORE_ENTRIES = ["Add holding", "Holding settings", "Open lots", "Income history", "Tax review"]


def open_more(tab):
    tab._on_more()
    return tab.cards.current()


def test_more_lists_what_is_not_on_the_main_surface(simple):
    menu = open_more(simple.tab)
    assert list(menu.entry_buttons) == MORE_ENTRIES and simple.tab.cards.titles() == ["More"]


def test_each_more_entry_opens_its_card_and_back_returns_to_more(simple):
    tab = simple.tab
    expectations = {
        "Add holding": lambda c: type(c.form) is F.AddHoldingForm,
        "Holding settings": lambda c: type(c.form) is F.HoldingSettingsForm and
        [b.text() for b in c.action_buttons] == ["Change method...", "Set price currency"],
        "Open lots": lambda c: c is tab.lots_page,
        "Income history": lambda c: c is tab.dist_page,
        "Tax review": lambda c: c is tab.tax_page,
    }
    for caption, check in expectations.items():
        menu = open_more(tab)
        menu.entry_buttons[caption].click()
        assert tab.cards.depth() == 2 and tab.cards.titles() == ["More", tab.cards.titles()[1]]
        assert check(tab.cards.current()), caption
        tab.cards.back_button.click()
        assert tab.cards.titles() == ["More"] and tab.cards.current() is menu
        tab.cards.clear()


def test_pages_survive_being_shown_on_a_card_and_can_be_shown_again(simple, gl):
    tab = simple.tab
    for entry, page in (("Income history", tab.dist_page), ("Tax review", tab.tax_page)):
        for _ in range(2):
            open_more(tab).entry_buttons[entry].click()
            assert tab.cards.current() is page and page.isVisible()
            tab.cards.clear()
            assert page.parent() is None
    assert tab.dist_page.table.columnCount() == 9


def test_income_history_shows_the_distributions(simple, gl):
    e = S.seed_holding(gl, "DIV")
    assert e.buy("DIV", J, D(10), D(10), S.CASH)[0]
    assert e.record_distribution("DIV", M, D("5.50"), S.CASH, dist_type="dividend")[0]
    tab = simple.tab
    simple.refresh()
    open_more(tab).entry_buttons["Income history"].click()
    assert [tab.dist_page.table.item(0, c).text() for c in (0, 1, 3, 4)] == [M, "DIV", "Dividend", "5.50"]
    tab.cards.clear()


def test_the_open_lots_card_shows_the_selected_holdings_lots(simple):
    tab = simple.tab
    select_row(tab, "AAPL", "Default")
    open_more(tab).entry_buttons["Open lots"].click()
    lots = tab.lots_page
    assert lots.title_label.text() == "Open lots \u2014 AAPL [Default]"
    assert [[lots.table.item(r, c).text() for c in range(4)] for r in range(lots.table.rowCount())] == [
        ["2026-01-05", "10", "10.1000", "101.00"], ["2026-02-05", "10", "20.0000", "200.00"]]
    tab.cards.clear()
    select_row(tab, "AAPL", "TFSA")
    open_more(tab).entry_buttons["Open lots"].click()
    assert lots.title_label.text() == "Open lots \u2014 AAPL [TFSA]"
    assert lots.table.item(0, 0).text() == "Pooled (ACB)"
    tab.cards.clear()


def test_add_holding_from_more_creates_it_and_refusals_keep_the_card_open(simple, ui_env, gl):
    out = simple.add_holding("MSFT", method="ACB", price_currency="USD")
    assert out.ok and simple.tab.cards.depth() == 0
    from investment_engine import InvestmentEngine
    holding = InvestmentEngine(gl).get_holding("MSFT")
    assert (holding.cost_basis_method, holding.price_currency) == ("ACB", "USD")
    assert "MSFT" in [r["symbol"] for r in simple.holdings_rows()]
    refused = simple.add_holding("MSFT")                                    # already exists
    assert not refused.ok and refused.problems == ["Failed: Holding 'MSFT' already exists in 'Default'."]
    assert simple.tab.cards.depth() == 1
    simple.tab.cards.clear()


def test_changing_a_method_asks_first_and_a_no_leaves_everything_alone(simple, ui_env, gl):
    from investment_engine import InvestmentEngine
    eng = InvestmentEngine(gl)
    ui_env.messages.question_answer = QMessageBox.StandardButton.No
    out = simple.change_method("AAPL", "ACB")
    assert out.ok and simple.tab.cards.depth() == 1                         # declined: nothing happened, card still open
    assert eng.get_holding("AAPL", "Default").cost_basis_method == "FIFO"
    assert len(eng.get_open_lots("AAPL", "Default")) == 2
    questions = [r for r in ui_env.messages.records if r.kind == "question"]
    assert [q.title for q in questions] == ["Change cost basis method?"]
    simple.tab.cards.clear()
    ui_env.messages.question_answer = QMessageBox.StandardButton.Yes
    out = simple.change_method("AAPL", "ACB")
    assert out.ok and simple.tab.cards.depth() == 0 and out.infos[-1].startswith("Saved: ")
    assert eng.get_holding("AAPL", "Default").cost_basis_method == "ACB"
    assert len(eng.get_open_lots("AAPL", "Default")) == 1
    assert simple.data_modified_count == 1


def test_the_same_method_is_no_change_and_the_card_stays(simple, ui_env):
    out = simple.change_method("XYZ", "FIFO")
    assert out.infos == ["No change: 'XYZ' already uses FIFO."] and simple.tab.cards.depth() == 1
    simple.tab.cards.clear()


def test_the_price_currency_is_set_and_cleared_from_more(simple, gl):
    from investment_engine import InvestmentEngine
    assert simple.set_price_currency("XYZ", "usd").ok
    assert InvestmentEngine(gl).get_holding("XYZ").price_currency == "USD"
    assert simple.set_price_currency("XYZ", "").ok
    assert InvestmentEngine(gl).get_holding("XYZ").price_currency is None


def test_import_csv_from_a_card_starts_the_import_only_when_confirmed(simple, ui_env):
    tab = simple.tab
    started = []
    tab.import_manager.start_csv_import = lambda poster, dialog_caption="": started.append(dialog_caption)
    tab._on_import_csv()
    assert tab.cards.titles() == [F.ImportSettingsForm.title]
    tab.cards.current()._on_cancel()
    assert started == [] and tab.cards.depth() == 0
    poster = simple.csv_poster()                                            # confirm: the import starts with a poster
    assert callable(poster) and tab.cards.depth() == 0


# --------------------------------------------------------------- look ---

def test_dark_mode_styles_the_panel_and_the_combos_on_the_card(simple):
    from simple_theme import DARK, LIGHT
    tab = simple.tab
    tab.set_dark_mode(True)
    assert f"QFrame#CardPanel {{ background: {DARK['page']}" in tab.styleSheet()
    tab._on_buy()
    assert all(c._is_dark_theme for c in tab.cards.current().form._combos)
    tab.cards.clear()
    tab.set_dark_mode(False)
    assert f"QFrame#CardPanel {{ background: {LIGHT['page']}" in tab.styleSheet()
    tab._on_buy()
    assert not any(c._is_dark_theme for c in tab.cards.current().form._combos)


def test_a_card_follows_the_screens_size(simple):
    tab = simple.tab
    tab._on_buy()
    tab.resize(1500, 800)
    QApplication.processEvents()
    assert tab.cards.geometry().getRect() == (0, 0, 1500, 800)
    assert tab.cards.panel.x() == 1500 - tab.cards.panel_width()


def test_refreshing_the_screen_leaves_an_open_card_alone(simple, gl):
    tab = simple.tab
    tab._on_buy()
    typed = tab.cards.current().form
    typed.qty.setText("7")
    tab.refresh()
    assert tab.cards.depth() == 1 and typed.qty.text() == "7"
    tab.cards.clear()


def test_the_layer_covers_the_whole_screen_while_a_card_is_open(simple):
    tab = simple.tab
    tab._on_buy()
    assert tab.cards.isVisible() and tab.cards.geometry() == tab.rect()
    tab.cards.clear()
