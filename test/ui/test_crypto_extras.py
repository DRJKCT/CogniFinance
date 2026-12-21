"""
test_crypto_extras.py -- Phase 6 behaviour that the shared crypto tests don't pin.

What is here, and why it has its own file:
  * how a per-unit cost is shown (4 decimals, a cheap token keeps 8) -- an average
    cost is a division and used to print dozens of digits;
  * the transfer rules: a cash fee is refused rather than silently dropped, a wallet
    with no holding of the asset is refused in plain words, the form opens on two
    different wallets, an in-kind fee is booked as a loss of its cost;
  * a reward priced from price history: the price's own currency is converted (it was
    once taken as base currency), a missing exchange rate is refused in plain words, a
    typed value never asks for confirmation;
  * the add-holding and add-wallet edges;
  * how the screens behave: selection that follows its holding across wallets,
    dialogs opening on the selected holding, the Simple More card, the old modal
    crypto dialogs being gone.
All numbers are fixed and worked out by hand.
"""
from decimal import Decimal as D

import pytest
from PySide6.QtWidgets import QPushButton

import investment_forms as F
import investment_pages as P
import investment_support as IS
import price_history
import ui_support as S
from test_investment_forms import crypto_engine, make_crypto_form
from ui_drivers import FACTORIES

DAY1, DAY2, DAY3 = "2026-01-05", "2026-02-05", "2026-03-05"


# ------------------------------------------------------------ unit cost ---

@pytest.mark.parametrize("value,expected", [
    (D("23336.666666666666666666666667"), "23336.6667"),    # the case that used to print 26 digits
    (D("23336.66664"), "23336.6666"),
    (D("0.12345"), "0.1235"),                                # half up, not banker's rounding
    (D("0.12335"), "0.1234"),
    (D("20000"), "20000"), (D("20000.50"), "20000.5"), (D("1E+3"), "1000"), (D("0"), "0"),
    (D("0.00001234"), "0.00001234"),                         # a cheap token must not read as 0
    (D("0.009999999"), "0.01"), (D("0.01"), "0.01"), (D("0.0149"), "0.0149"),
])
def test_a_cost_per_unit_is_shown_to_four_decimals_and_a_cheap_token_keeps_eight(value, expected):
    assert IS.fmt_unit_cost(value) == expected


def test_the_holdings_row_rounds_the_average_but_not_the_cost_basis():
    row = IS.crypto_holdings_row(
        dict(asset="BTC", wallet="Exchange", quantity_held=D("3"), average_cost_per_unit=D("23336.666666666666666666"),
             total_cost_basis=D("70010.00"), cost_basis_method="FIFO", status="no_price", price=None, price_date=None,
             price_currency=None, price_currency_source=None, stale=False, stale_days=None, fx_rate=None,
             market_value=None, unrealized_gain=None, unrealized_pct=None), "CAD")
    assert (row["avg_cost"].text, row["cost_basis"].text) == ("23336.6667", "70010.00")


def test_the_realized_footer_adds_the_rounded_gains_so_it_agrees_with_the_rows():
    rows = [{"realized_gain": D("4995.000000")}, {"realized_gain": D("-2.000000")}]
    assert IS.crypto_realized_footer(rows) == "2 sale(s) shown \u2014 total realized: 4993.00"
    assert IS.crypto_realized_footer(rows[:1], money=lambda d: f"<{d}>") == "1 sale(s) shown \u2014 total realized: <4995.00>"
    assert IS.crypto_realized_footer([]) == "No realized sales to show."
    # three gains that each round up add to the sum of the rounded figures, not the rounded sum
    thirds = [{"realized_gain": D("0.005")}] * 3
    assert IS.crypto_realized_footer(thirds).endswith("0.03")


# -------------------------------------------------------------- transfer ---

def fill_transfer(form, qty, fee="0", in_kind=True, source="Exchange", target="Cold"):
    form.from_wallet.setCurrentText(source)
    form.to_wallet.setCurrentText(target)
    form.qty.setText(str(qty))
    form.fee.setText(str(fee))
    form.fee_in_kind.setChecked(in_kind)
    return form


def held(eng, asset, wallet):
    return next(r["quantity_held"] for r in eng.get_holdings_summary() if r["asset"] == asset and r["wallet"] == wallet)


def test_a_cash_fee_is_refused_rather_than_silently_dropped(qapp, gl):
    eng = S.seed_crypto(gl, holding_wallets=("Exchange", "Cold"))
    assert eng.buy("BTC", "Exchange", DAY1, D(1), D(20000), S.CASH)[0]
    result = fill_transfer(make_crypto_form(F.CryptoTransferForm, gl), "0.25", fee="0.001", in_kind=False).submit()
    assert result.outcome == F.REFUSED and result.message.startswith("A fee paid in cash isn't recorded by Transfer.")
    assert held(eng, "BTC", "Exchange") == D(1) and held(eng, "BTC", "Cold") == D(0)


def test_no_fee_needs_no_in_kind_choice(qapp, gl):
    eng = S.seed_crypto(gl, holding_wallets=("Exchange", "Cold"))
    assert eng.buy("BTC", "Exchange", DAY1, D(1), D(20000), S.CASH)[0]
    assert fill_transfer(make_crypto_form(F.CryptoTransferForm, gl), "0.25", fee="", in_kind=False).submit().ok
    assert (held(eng, "BTC", "Exchange"), held(eng, "BTC", "Cold")) == (D("0.75"), D("0.25"))


def test_a_wallet_with_no_holding_of_the_asset_is_refused_in_plain_words(qapp, gl):
    eng = S.seed_crypto(gl)                                       # BTC only in Exchange
    assert eng.buy("BTC", "Exchange", DAY1, D(1), D(20000), S.CASH)[0]
    result = fill_transfer(make_crypto_form(F.CryptoTransferForm, gl), 1).submit()
    assert result == F.FormResult(F.REFUSED, "There is no BTC holding in 'Cold' yet. Add one first, then record the transfer.")
    assert held(eng, "BTC", "Exchange") == D(1)


def test_an_in_kind_fee_is_a_realized_loss_of_its_cost_and_the_lots_keep_their_dates(qapp, gl):
    eng = S.seed_crypto(gl, holding_wallets=("Exchange", "Cold"))
    assert eng.buy("BTC", "Exchange", DAY1, D(1), D(20000), S.CASH)[0]
    assert fill_transfer(make_crypto_form(F.CryptoTransferForm, gl), "0.25", fee="0.01").submit().ok
    assert (held(eng, "BTC", "Exchange"), held(eng, "BTC", "Cold")) == (D("0.74"), D("0.25"))
    loss = eng.get_realized_gains()
    assert [(r["asset"], r["realized_gain"]) for r in loss] == [("BTC", D("-200.00"))]       # 0.01 x 20000, no proceeds
    cold = eng.get_open_lots("BTC", "Cold")
    assert [(l.date_acquired, l.quantity, l.cost_basis_per_unit) for l in cold] == [(DAY1, D("0.25"), D("20000"))]


def test_the_form_opens_on_two_different_wallets(qapp, gl):
    S.seed_crypto(gl, wallets=("Exchange", "Cold", "Ledger"), holding_wallets=("Exchange", "Cold"))
    form = make_crypto_form(F.CryptoTransferForm, gl)
    assert form.from_wallet.currentText() != form.to_wallet.currentText()
    assert form.preselect("BTC", "Cold") and form.from_wallet.currentText() == "Cold"
    assert form.from_wallet.currentText() != form.to_wallet.currentText()                   # preselecting never makes them equal
    assert not form.preselect("NOPE", "Cold")


def test_with_one_wallet_the_form_still_opens(qapp, gl):
    S.seed_crypto(gl, wallets=("Only",), holding_wallets=("Only",))
    form = make_crypto_form(F.CryptoTransferForm, gl)
    assert form.from_wallet.currentText() == form.to_wallet.currentText() == "Only"
    form.qty.setText("1")
    assert form.submit() == F.FormResult(F.REFUSED, "From and To wallets must differ.")


def test_the_form_follows_new_holdings_and_wallets(qapp, gl):
    eng = S.seed_crypto(gl, holding_wallets=("Exchange", "Cold"))
    form = make_crypto_form(F.CryptoTransferForm, gl)
    assert [form.asset.itemText(i) for i in range(form.asset.count())] == ["BTC"]
    assert eng.add_holding("ETH", "Cold", "Crypto: ETH (Cold)", "Crypto \u2014 Held")[0]
    form.set_positions([("BTC", "Exchange"), ("BTC", "Cold"), ("ETH", "Cold")], True)
    assert [form.asset.itemText(i) for i in range(form.asset.count())] == ["BTC", "ETH"]


# ---------------------------------------------------------------- reward ---

def reward_form(gl, qty="0.5", fmv="", date=DAY2, kind="staking"):
    form = make_crypto_form(F.CryptoRewardForm, gl)
    form.date.setDate(__import__("ui_drivers")._qdate(date))
    form.kind.setCurrentText(kind)
    form.qty.setText(qty)
    form.fmv.setText(fmv)
    return form


def basis(eng):
    return eng.get_holdings_summary()[0]["total_cost_basis"]


def test_a_typed_value_never_asks_for_confirmation(qapp, gl):
    eng = S.seed_crypto(gl)
    price_history.record_price(gl, "BTC", DAY1, D(99999), "manual")          # on file, but the typed value wins
    assert reward_form(gl, fmv="20000").submit().ok
    assert basis(eng) == D("10000.00")


def test_a_price_from_history_in_another_currency_is_converted(qapp, gl):
    eng = S.seed_crypto(gl)
    price_history.record_price(gl, "BTC", DAY1, D(20000), "coingecko", "USD")
    assert gl.set_fx_rate(DAY1, "USD", gl.base_currency, "1.37")[0]
    form = reward_form(gl)
    ask = form.submit()
    assert ask.outcome == F.CONFIRM and ask.title == "Confirm price" and "20000 USD" in ask.message
    assert "source: coingecko" in ask.message and DAY1 in ask.message
    assert form.submit(confirmed=True).ok
    assert basis(eng) == D("13700.00")                                       # 0.5 x 20000 USD x 1.37, not 10000


def test_a_foreign_price_with_no_exchange_rate_is_refused_in_plain_words(qapp, gl):
    eng = S.seed_crypto(gl)
    price_history.record_price(gl, "BTC", DAY1, D(20000), "coingecko", "USD")
    result = reward_form(gl).submit(confirmed=True)
    assert result.outcome == F.REFUSED and result.title == "No exchange rate"
    assert result.message == (f"The latest BTC price on file is in USD, and there's no USD to {gl.base_currency} "
                              f"exchange rate on file for {DAY2}. Enter the fair market value per unit in "
                              f"{gl.base_currency} instead.")
    assert basis(eng) == D(0)


def test_a_price_with_no_currency_is_taken_as_base_and_says_so(qapp, gl):
    S.seed_crypto(gl)
    price_history.record_price(gl, "BTC", DAY1, D(20000), "manual")
    ask = reward_form(gl).submit()
    assert ask.outcome == F.CONFIRM and f"taken to be in {gl.base_currency}" in ask.message


def test_only_prices_on_or_before_the_date_count(qapp, gl):
    S.seed_crypto(gl)
    price_history.record_price(gl, "BTC", DAY3, D(30000), "manual")          # after the reward date
    result = reward_form(gl, date=DAY2).submit()
    assert result.outcome == F.REFUSED and result.title == "No price on file"
    price_history.record_price(gl, "BTC", DAY1, D(20000), "manual")
    price_history.record_price(gl, "BTC", DAY2, D(25000), "manual")
    assert "25000" in reward_form(gl, date=DAY2).submit().message             # the latest on or before, not the oldest


def test_the_reward_kind_is_recorded_as_chosen(qapp, gl):
    eng = S.seed_crypto(gl)
    assert reward_form(gl, fmv="100", kind="airdrop").submit().ok
    assert any("airdrop" in tx.description.lower() for tx in gl.transactions)
    assert basis(eng) == D("50.00")


def test_the_value_field_names_the_base_currency(qapp, gl):
    S.seed_crypto(gl)
    assert make_crypto_form(F.CryptoRewardForm, gl).fmv  # exists
    form = make_crypto_form(F.CryptoRewardForm, gl)
    labels = [form._form.labelForField(form.fmv).text()]
    assert labels == [f"FMV per unit ({gl.base_currency}):"]


# ------------------------------------------------------- wallets, holdings ---

def test_add_holding_needs_a_wallet_and_uppercases_the_asset(qapp, gl):
    form = make_crypto_form(F.CryptoAddHoldingForm, gl)
    form.asset.setText("eth")
    assert form.submit() == F.FormResult(F.REFUSED, "Add a wallet or exchange account first.", title="No wallet")
    eng = crypto_engine(gl)
    assert eng.add_wallet("Ledger")[0]
    form = make_crypto_form(F.CryptoAddHoldingForm, gl)
    form.asset.setText(" eth ")
    assert form.submit().ok
    assert [(h.asset, h.account_name) for h in eng.list_holdings()] == [("ETH", "Crypto: ETH (Ledger)")]


def test_add_holding_keeps_a_name_the_person_typed(qapp, gl):
    eng = crypto_engine(gl)
    assert eng.add_wallet("Ledger")[0]
    form = make_crypto_form(F.CryptoAddHoldingForm, gl)
    form.asset.setText("ETH")
    form.account_name.setText("My Ether")
    assert form.submit().ok
    assert [h.account_name for h in eng.list_holdings()] == ["My Ether"]


def test_add_holding_starts_on_the_wallet_of_the_selected_holding(qapp, gl):
    S.seed_crypto(gl, holding_wallets=("Exchange", "Cold"))
    form = make_crypto_form(F.CryptoAddHoldingForm, gl)
    assert form.preselect("BTC", "Cold") and form.wallet.currentText() == "Cold"
    assert not form.preselect("BTC", "Nowhere")


def test_a_wallet_added_twice_is_refused_and_the_kind_is_kept(qapp, gl):
    eng = crypto_engine(gl)
    form = make_crypto_form(F.CryptoAddWalletForm, gl)
    form.name.setText("Kraken")
    form.kind.setCurrentText("exchange_account")
    assert form.submit().ok and [(w.name, w.kind) for w in eng.list_wallets()] == [("Kraken", "exchange_account")]
    again = make_crypto_form(F.CryptoAddWalletForm, gl)
    again.name.setText("Kraken")
    assert again.submit().outcome == F.REFUSED and len(eng.list_wallets()) == 1


def test_importing_needs_a_cash_account(qapp, gl):
    S.seed_crypto(gl)
    form = F.CryptoImportSettingsForm(crypto_engine(gl), positions=[], show_account=True, cash_names=[], themed=False)
    assert form.submit() == F.FormResult(F.REFUSED, "Add a cash/asset account first.", title="No cash account")


# ----------------------------------------------------------- realized page ---

def test_the_realized_page_filters_by_sold_date_and_ignores_a_bad_date(qapp, gl):
    eng = S.seed_crypto(gl)
    assert eng.buy("BTC", "Exchange", DAY1, D(2), D(20000), S.CASH)[0]
    assert eng.sell("BTC", "Exchange", DAY2, D(1), D(30000), S.CASH)[0]
    assert eng.sell("BTC", "Exchange", DAY3, D(1), D(10000), S.CASH)[0]
    page = P.CryptoRealizedPage(gl, eng, P.CRYPTO_REALIZED_FULL, money=lambda d: f"${d}")
    page.refresh()
    assert page.table.rowCount() == 2 and page.total_label.text().endswith("total realized: $0.00")
    page.date_from.setText(DAY3)
    page.refresh()
    assert page.table.rowCount() == 1 and page.total_label.text().endswith("total realized: $-10000.00")
    page.date_from.setText("not a date")
    page.refresh()
    assert page.table.rowCount() == 2 and "b00020" in page.date_from.styleSheet()
    page.date_from.setText("")
    page.date_to.setText(DAY2)
    page.refresh()
    assert page.table.rowCount() == 1 and page.total_label.text().endswith("total realized: $10000.00")


# --------------------------------------------------------------- screens ---

@pytest.fixture
def pro(gl, ui_env):
    S.seed_crypto(gl, holding_wallets=("Exchange", "Cold"))
    sh = FACTORIES["pro"](gl, ui_env)
    assert sh.c_buy("BTC", "Exchange", DAY1, 1, 20000).ok
    assert sh.c_buy("BTC", "Cold", DAY2, 2, 25000).ok
    return sh


@pytest.fixture
def simple(gl, ui_env):
    S.seed_crypto(gl, holding_wallets=("Exchange", "Cold"))
    sh = FACTORIES["simple"](gl, ui_env)
    assert sh.c_buy("BTC", "Exchange", DAY1, 1, 20000).ok
    assert sh.c_buy("BTC", "Cold", DAY2, 2, 25000).ok
    return sh


def pick_row(page, wallet):
    for r in range(page.table.rowCount()):
        if page.table.item(r, 1).text() == wallet:
            page.table.selectRow(r)
            return
    raise AssertionError(f"no row for {wallet}")


def test_pro_selection_follows_its_holding_across_wallets_and_refreshes(pro):
    cr = pro.cr
    pick_row(cr.holdings_page, "Cold")
    assert cr.holdings_page.selected_position() == ("BTC", "Cold")
    assert cr.lots_page.title_label.text() == "Open lots \u2014 BTC [Cold]"
    cr.refresh_all()
    assert cr.holdings_page.selected_position() == ("BTC", "Cold")                  # not the other BTC row
    assert cr.lots_page.title_label.text() == "Open lots \u2014 BTC [Cold]"
    assert pro.c_buy("BTC", "Cold", DAY3, 1, 26000).ok
    assert cr.holdings_page.selected_position() == ("BTC", "Cold")
    assert cr.lots_page.total_label.text() == "2 open lot(s) \u2014 3 units, cost 76000.00"


def test_pro_a_dialog_starts_on_the_selected_holding_and_add_holding_on_its_wallet(pro, ui_env):
    seen = {}
    ui_env.dialogs.register("CryptoBuyDialog", lambda d: (seen.update(buy=d.form.asset.currentData()), d.reject()))
    ui_env.dialogs.register("CryptoAddHoldingDialog", lambda d: (seen.update(add=d.form.wallet.currentText()), d.reject()))
    ui_env.dialogs.register("CryptoTransferDialog", lambda d: (seen.update(move=(d.form.asset.currentText(),
                                                                                 d.form.from_wallet.currentText(),
                                                                                 d.form.to_wallet.currentText())), d.reject()))
    pick_row(pro.cr.holdings_page, "Cold")
    pro.cr.toolbar_buttons["Buy"].click()
    pro.cr.toolbar_buttons["Add Holding"].click()
    pro.cr.toolbar_buttons["Transfer"].click()
    assert seen == {"buy": ("BTC", "Cold"), "add": "Cold", "move": ("BTC", "Cold", "Exchange")}


def test_pro_undo_says_what_it_undid_and_nothing_else_happens_on_cancel(pro, ui_env):
    mark = ui_env.messages.mark()
    assert pro.c_undo("BTC", "Cold").ok
    assert [r.title for r in ui_env.messages.since(mark) if r.kind == "information"] == ["Undone"]
    ui_env.dialogs.register("CryptoUndoDialog", lambda d: d.reject())
    before, mark = pro.data_modified_count, ui_env.messages.mark()
    pro.cr.toolbar_buttons["Undo"].click()
    assert pro.data_modified_count == before and ui_env.messages.since(mark) == []


def test_simple_uses_the_shared_crypto_pages_and_the_old_modal_dialogs_are_gone(simple):
    import simple_investments_tab as module
    tab = simple.tab
    assert type(tab.crypto_holdings_page) is P.CryptoHoldingsPage and type(tab.crypto_realized_page) is P.CryptoRealizedPage
    assert type(tab.crypto_lots_page) is P.CryptoLotsPage
    for gone in ("_FormDialog", "CryptoBuyDialog", "CryptoSellDialog", "CryptoTransferDialog", "CryptoAddHoldingDialog",
                 "CryptoAddWalletDialog"):
        assert not hasattr(module, gone), gone
    for gone in ("_on_crypto_holding_selected", "_run_dialog"):
        assert not hasattr(tab, gone), gone


def test_simple_more_card_lists_the_setup_actions_and_each_opens_its_card(simple):
    tab = simple.tab
    tab._c_more()
    menu = tab.cards.current()
    assert tab.cards.titles() == ["More"] and list(menu.entry_buttons) == ["Add wallet", "Add holding", "Open lots"]
    menu.entry_buttons["Add wallet"].click()
    assert tab.cards.titles() == ["More", "Add Wallet / Exchange Account"]
    tab.cards.pop()
    menu.entry_buttons["Add holding"].click()
    assert tab.cards.titles() == ["More", "Add Crypto Holding"]
    tab.cards.clear()


def test_simple_open_lots_shows_the_selected_holdings_lots(simple):
    tab = simple.tab
    pick_row(tab.crypto_holdings_page, "Cold")
    tab._c_open_lots()
    assert tab.cards.titles() == ["Open lots"]
    assert tab.crypto_lots_page.title_label.text() == "Open lots \u2014 BTC [Cold]"
    assert tab.crypto_lots_page.total_label.text() == "1 open lot(s) \u2014 2 units, cost 50000.00"
    tab.cards.clear()


def test_simple_cards_start_on_the_selected_holding(simple, ui_env):
    tab = simple.tab
    pick_row(tab.crypto_holdings_page, "Cold")
    tab._c_sell()
    assert tab.cards.current().form.asset.currentData() == ("BTC", "Cold")
    tab.cards.clear()
    tab._c_reward()
    assert tab.cards.current().form.asset.currentData() == ("BTC", "Cold")
    tab.cards.clear()


def test_simple_says_recorded_after_a_crypto_action_and_closes_the_card(simple, ui_env):
    mark = ui_env.messages.mark()
    assert simple.c_buy("BTC", "Exchange", DAY3, 1, 26000).ok
    assert simple.tab.cards.depth() == 0
    assert [r.title for r in ui_env.messages.since(mark) if r.kind == "information"] == ["Recorded"]


def test_simple_a_refusal_keeps_the_card_open_with_what_was_typed(simple, ui_env):
    outcome = simple.c_sell("BTC", "Exchange", DAY3, 99, 30000)                      # more than is held
    assert not outcome.ok
    card = simple.tab.cards.current()
    assert card.form.qty.text() == "99" and simple.tab.cards.depth() == 1
    card._on_cancel()


def test_simple_follows_a_new_ledger_for_crypto_too(simple, tmp_path):
    (tmp_path / "other").mkdir()
    other = S.make_ledger(tmp_path / "other")
    S.seed_crypto(other, wallets=("Solo",), asset="DOGE", holding_wallets=("Solo",))
    simple.tab.gl = other
    simple.tab.refresh()
    assert simple.tab.crypto_engine.gl is other
    assert simple.tab.crypto_holdings_page.engine is simple.tab.crypto_engine
    assert simple.tab.held_assets() == ["DOGE"]


def test_pro_selection_follows_its_holding_when_the_rows_reorder(pro, monkeypatch):
    """Qt keeps a selected row by index, so use rows that move: the engine hands the
    holdings back in the opposite order on the next refresh."""
    cr = pro.cr
    pick_row(cr.holdings_page, "Cold")
    assert cr.holdings_page.table.selectionModel().selectedRows()[0].row() == 1
    real = cr.engine.get_holdings_summary
    monkeypatch.setattr(cr.engine, "get_holdings_summary", lambda: list(reversed(real())))
    cr.refresh_all()
    assert cr.holdings_page.table.selectionModel().selectedRows()[0].row() == 0          # it moved...
    assert cr.holdings_page.selected_position() == ("BTC", "Cold")                       # ...and the selection went with it
    assert cr.lots_page.title_label.text() == "Open lots \u2014 BTC [Cold]"


def test_simple_selection_follows_its_holding_and_its_wallet_when_the_rows_reorder(simple, monkeypatch):
    tab = simple.tab
    pick_row(tab.crypto_holdings_page, "Cold")
    real = tab.crypto_engine.get_holdings_summary
    monkeypatch.setattr(tab.crypto_engine, "get_holdings_summary", lambda: list(reversed(real())))
    tab.refresh()
    assert tab.crypto_holdings_page.table.selectionModel().selectedRows()[0].row() == 0
    assert tab.crypto_holdings_page.selected_position() == ("BTC", "Cold")                # the second BTC, not the first
    assert tab.crypto_lots_page.title_label.text() == "Open lots \u2014 BTC [Cold]"


def test_pro_every_crypto_success_signals_the_app_once_and_a_refusal_never(pro):
    count = lambda: pro.data_modified_count
    start = count()
    steps = [pro.c_buy("BTC", "Exchange", DAY3, 1, 26000),
             pro.c_undo("BTC", "Exchange"),                                           # before the transfer: those can't be undone
             pro.c_reward("BTC", "Exchange", DAY3, "0.1", fmv="26000"),
             pro.c_transfer("BTC", "Exchange", "Cold", DAY3, "0.1"),
             pro.c_add_wallet("Ledger")]
    assert all(step.ok for step in steps)
    assert count() == start + 5
    assert not pro.c_sell("BTC", "Exchange", DAY3, 99, 30000).ok                     # more than is held
    assert not pro.c_transfer("BTC", "Exchange", "Exchange", DAY3, 1).ok            # same wallet
    assert count() == start + 5


def test_pro_the_price_panel_is_asked_for_each_asset_once_however_many_wallets_hold_it(pro):
    assert pro.cr.held_assets() == ["BTC"] and pro.tab.crypto_subtab.held_assets() == ["BTC"]


def test_simple_the_price_panel_is_asked_for_each_asset_once_however_many_wallets_hold_it(simple):
    assert simple.tab.held_assets() == ["BTC"]


def test_simple_translates_a_locked_period_message_on_a_crypto_card_too(simple, ui_env):
    import ledger_messages
    simple.tab._c_buy()
    card = simple.tab.cards.current()
    card.form.submit = lambda confirmed=False: F.FormResult(F.REFUSED, "Locked. " + ledger_messages.LOCK_ADVICE_PRO)
    mark = ui_env.messages.mark()
    card._on_ok()
    shown = ui_env.messages.since(mark)[0].text
    assert ledger_messages.LOCK_ADVICE_SIMPLE in shown and ledger_messages.LOCK_ADVICE_PRO not in shown
    assert simple.tab.cards.depth() == 1
    simple.tab.cards.clear()


def test_simple_a_refresh_keeps_the_selected_wallet_not_just_the_asset(simple):
    tab = simple.tab
    pick_row(tab.crypto_holdings_page, "Cold")
    tab.refresh()
    assert tab.crypto_holdings_page.selected_position() == ("BTC", "Cold")             # the second BTC row, not the first
    assert tab.crypto_lots_page.title_label.text() == "Open lots \u2014 BTC [Cold]"


def test_simple_the_price_chart_follows_the_selected_holding(simple):
    tab = simple.tab
    assert simple.c_add_holding("ETH", "Exchange").ok
    price_history.record_price(tab.gl, "ETH", "2026-11-20", D(3200), "manual", "CAD")
    pages = tab.crypto_holdings_page
    pick = lambda asset: [pages.table.selectRow(r) for r in range(pages.table.rowCount())
                          if pages.table.item(r, 0).text() == asset][:1]
    pick("ETH")
    assert tab._crypto_chart_symbol == "ETH" and tab.crypto_chart_footer.text().startswith("1 price point(s) on file for ETH")
    pick("BTC")
    assert tab._crypto_chart_symbol == "BTC" and tab.crypto_chart_footer.text().startswith("No price history for BTC yet")
