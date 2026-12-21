"""
test_investment_forms.py -- the shared action forms (investment_forms.py),
tested directly, plus checks that both screens really host them.

Behaviours pinned here are the ones the two screens used to disagree on and
now share: the wording when no holding is chosen, how a lot choice is kept and
dropped, and what a form keeps after a success.
"""
from decimal import Decimal as D

import pytest
from PySide6.QtWidgets import QComboBox, QWidget

import investment_forms as F
import ui_support as S
from themed_combo import ThemedComboBox

DAY1, DAY2, DAY3 = "2026-01-05", "2026-02-05", "2026-03-05"
FORMS = [F.BuyForm, F.SellForm, F.IncomeForm, F.DripForm, F.SplitForm, F.UndoForm]
CRYPTO_FORMS = [F.CryptoBuyForm, F.CryptoSellForm, F.CryptoTransferForm, F.CryptoRewardForm, F.CryptoUndoForm]


def engine(gl):
    from investment_engine import InvestmentEngine
    return InvestmentEngine(gl)


def crypto_engine(gl):
    from crypto_engine import CryptoEngine
    return CryptoEngine(gl)


def make_form(cls, gl, themed=False):
    eng = engine(gl)
    positions = [(h.symbol, h.investment_account) for h in eng.list_holdings()]
    show = len(eng.list_investment_accounts()) > 1
    cash = sorted(n for n, a in gl.accounts.items() if a.account_type == "Asset")
    return cls(eng, positions=positions, show_account=show, cash_names=cash, themed=themed)


def make_crypto_form(cls, gl, themed=False):
    eng = crypto_engine(gl)
    wallets = eng.list_wallets()
    by_id = {w.id: w.name for w in wallets}
    positions = [(h.asset, by_id.get(h.wallet_id, "?")) for h in eng.list_holdings()]
    show = len(wallets) > 1
    cash = sorted(n for n, a in gl.accounts.items() if a.account_type == "Asset")
    return cls(eng, positions=positions, show_account=show, cash_names=cash, themed=themed)


def buy_lots(gl, symbol="SPEC", method="SPECIFIC"):
    eng = S.seed_holding(gl, symbol, method=method)
    assert eng.buy(symbol, DAY1, D(10), D(10), S.CASH)[0]
    assert eng.buy(symbol, DAY2, D(10), D(20), S.CASH)[0]
    return eng


def answer_picker(ui_env, lots):
    from ui_drivers import answer_lot_picker
    ui_env.dialogs.register("LotPickerDialog", lambda dlg: answer_lot_picker(dlg, lots))


# ------------------------------------------------------------ outcomes ---

@pytest.mark.parametrize("cls", FORMS)
def test_every_form_asks_for_a_holding_in_the_same_words(qapp, gl, cls):
    result = make_form(cls, gl).submit()
    assert (result.outcome, result.message) == (F.REFUSED, "Choose a holding first.")


@pytest.mark.parametrize("cls", CRYPTO_FORMS)
def test_every_crypto_form_asks_for_a_holding_in_the_same_words(qapp, gl, cls):
    result = make_crypto_form(cls, gl).submit()
    assert (result.outcome, result.message) == (F.REFUSED, "Choose a holding first.")


def test_unusable_numbers_name_the_field(qapp, gl):
    S.seed_holding(gl, "AAPL")
    form = make_form(F.BuyForm, gl)
    form.qty.setText("abc")
    assert form.submit() == F.FormResult(F.INVALID, "Quantity must be a number.")
    form.qty.setText("")
    assert form.submit() == F.FormResult(F.INVALID, "Quantity is required.")
    form.qty.setText("5")
    assert form.submit() == F.FormResult(F.INVALID, "Price is required.")

    split = make_form(F.SplitForm, gl)
    split.new_shares.setText("2")
    split.old_shares.setText("x")
    assert split.submit() == F.FormResult(F.INVALID, "Old shares must be a number.")

    drip = make_form(F.DripForm, gl)
    drip.amount.setText("3")
    assert drip.submit() == F.FormResult(F.INVALID, "Shares received is required.")


def test_an_engine_refusal_comes_back_as_refused_with_its_message(qapp, gl):
    S.seed_holding(gl, "AAPL")
    form = make_form(F.SellForm, gl)
    form.qty.setText("5")
    form.price.setText("10")
    result = form.submit()
    assert result.outcome == F.REFUSED and result.message


def test_a_successful_submit_reports_ok_and_the_engine_message(qapp, gl):
    S.seed_holding(gl, "AAPL")
    form = make_form(F.BuyForm, gl)
    form.qty.setText("10")
    form.price.setText("10")
    result = form.submit()
    assert result.ok and result.outcome == F.OK and result.message
    assert engine(gl).get_quantity_held("AAPL") == D(10)


# ----------------------------------------------------------- reset / keep ---

def test_reset_clears_what_was_typed_but_keeps_holding_date_and_cash(qapp, gl):
    S.seed_investment_accounts(gl, "TFSA")
    S.seed_holding(gl, "AAPL")
    S.seed_holding(gl, "AAPL", account="TFSA")
    form = make_form(F.BuyForm, gl)
    from ui_drivers import _qdate, _select_pos
    gl.create_account("Savings", "Asset", "Cash and Cash Equivalents")
    form.set_cash_names(sorted(n for n, a in gl.accounts.items() if a.account_type == "Asset"))
    form.cash.setCurrentText("Savings")
    _select_pos(form.symbol, "AAPL", "TFSA")
    form.date.setDate(_qdate(DAY2))
    form.qty.setText("10")
    form.price.setText("10")
    form.fees.setText("2")
    assert form.submit().ok
    form.reset()
    assert (form.qty.text(), form.price.text(), form.fees.text()) == ("", "", "0")
    assert form.symbol.currentData() == ("AAPL", "TFSA")
    assert form.date.date().toString("yyyy-MM-dd") == DAY2
    assert form.cash.currentText() == "Savings"


def test_a_refusal_keeps_everything_typed(qapp, gl):
    S.seed_holding(gl, "AAPL")
    form = make_form(F.SellForm, gl)
    form.qty.setText("5")
    form.price.setText("10")
    assert not form.submit().ok
    assert (form.qty.text(), form.price.text()) == ("5", "10")        # nothing resets until a success


def test_withholding_is_off_for_return_of_capital_and_comes_back(qapp, gl):
    S.seed_holding(gl, "AAPL")
    form = make_form(F.IncomeForm, gl)
    from ui_drivers import _select_data
    form.withholding.setText("1.5")
    _select_data(form.dist_type, "return_of_capital")
    assert not form.withholding.isEnabled() and form.withholding.text() == ""
    _select_data(form.dist_type, "dividend")
    assert form.withholding.isEnabled()


# ------------------------------------------------------------- selling ---

def test_lots_chosen_with_the_button_are_not_asked_for_again(qapp, gl, ui_env):
    buy_lots(gl)
    form = make_form(F.SellForm, gl)
    form.qty.setText("5")
    form.price.setText("30")
    answer_picker(ui_env, {DAY2: 5})
    form._on_select_lots()
    assert ui_env.dialogs.opened == ["LotPickerDialog"]
    assert form.lots_label.text() == "1 lot(s) chosen, 5 units."
    result = form.submit()
    assert result.ok, result.message
    assert ui_env.dialogs.opened == ["LotPickerDialog"]                   # no second picker
    assert [r["realized_gain"] for r in engine(gl).get_realized_gains()] == [D("50.00")]


def test_recording_a_specific_sale_opens_the_picker_by_itself(qapp, gl, ui_env):
    buy_lots(gl)
    form = make_form(F.SellForm, gl)
    form.qty.setText("5")
    form.price.setText("30")
    answer_picker(ui_env, {DAY1: 5})
    assert form.submit().ok
    assert ui_env.dialogs.opened == ["LotPickerDialog"]
    assert [r["realized_gain"] for r in engine(gl).get_realized_gains()] == [D("100.00")]


def test_changing_the_quantity_drops_the_lot_choice(qapp, gl, ui_env):
    buy_lots(gl)
    form = make_form(F.SellForm, gl)
    form.qty.setText("5")
    form.price.setText("30")
    answer_picker(ui_env, {DAY2: 5})
    form._on_select_lots()
    form.qty.setText("6")                                   # a choice for 5 units must not be used for 6
    assert form.lots_label.text() == "Lots are chosen when you record the sale (or click Select lots)."
    answer_picker(ui_env, {DAY2: 6})
    assert form.submit().ok
    assert ui_env.dialogs.opened == ["LotPickerDialog", "LotPickerDialog"]      # it asked again
    assert [r["quantity"] for r in engine(gl).get_realized_gains(include_lots=True)[0]["lots"]] == [D(6)]


def test_changing_the_holding_drops_the_lot_choice(qapp, gl, ui_env):
    buy_lots(gl, "AAA")
    buy_lots(gl, "BBB")
    form = make_form(F.SellForm, gl)
    from ui_drivers import _select_pos
    form.qty.setText("5")
    _select_pos(form.symbol, "AAA")
    answer_picker(ui_env, {DAY1: 5})
    form._on_select_lots()
    assert form.lots_label.text() == "1 lot(s) chosen, 5 units."
    _select_pos(form.symbol, "BBB")
    assert form.lots_label.text() == "Lots are chosen when you record the sale (or click Select lots)."


def test_a_successful_sale_clears_the_lot_choice(qapp, gl, ui_env):
    buy_lots(gl)
    form = make_form(F.SellForm, gl)
    form.qty.setText("5")
    form.price.setText("30")
    answer_picker(ui_env, {DAY1: 5})
    assert form.submit().ok
    form.reset()
    form.qty.setText("5")
    form.price.setText("30")
    answer_picker(ui_env, {DAY2: 5})
    assert form.submit().ok
    assert ui_env.dialogs.opened.count("LotPickerDialog") == 2


def test_backing_out_of_the_picker_is_cancelled_and_records_nothing(qapp, gl, ui_env):
    buy_lots(gl)
    form = make_form(F.SellForm, gl)
    form.qty.setText("5")
    form.price.setText("30")
    answer_picker(ui_env, {})                               # nothing chosen: OK stays disabled, so it cancels
    assert form.submit().outcome == F.CANCELLED
    assert engine(gl).get_realized_gains() == []
    assert engine(gl).get_quantity_held("SPEC") == D(20)


def test_no_lots_and_not_enough_units_are_refusals_with_the_reason(qapp, gl, ui_env):
    S.seed_holding(gl, "EMPTY", method="SPECIFIC")
    form = make_form(F.SellForm, gl)
    form.qty.setText("1")
    form.price.setText("1")
    assert form.submit() == F.FormResult(F.REFUSED, "'EMPTY' has no open lots to sell.")

    buy_lots(gl)
    form.set_positions([("EMPTY", "Default"), ("SPEC", "Default")], False)
    from ui_drivers import _select_pos
    _select_pos(form.symbol, "SPEC")
    form.qty.setText("99")
    assert form.submit() == F.FormResult(F.REFUSED, "Only 20 units are held; can't sell 99.")
    assert ui_env.dialogs.opened == []                      # it never got as far as the picker


def test_the_select_lots_button_explains_a_problem_in_a_message_box(qapp, gl, ui_env):
    S.seed_holding(gl, "EMPTY", method="SPECIFIC")
    form = make_form(F.SellForm, gl)
    form.qty.setText("1")
    form._on_select_lots()
    assert [(r.kind, r.title) for r in ui_env.messages.records] == [("warning", "No lots")]
    form.qty.setText("x")
    form._on_select_lots()
    assert ui_env.messages.records[-1].title == "Invalid input"


@pytest.mark.parametrize("method,button_hidden,text", [
    ("FIFO", True, "FIFO: the oldest lots are sold first."),
    ("ACB", True, "ACB: sold at the pooled average cost."),
    ("SPECIFIC", False, "Lots are chosen when you record the sale (or click Select lots)."),
])
def test_the_sell_form_says_how_the_sale_will_be_matched(qapp, gl, method, button_hidden, text):
    S.seed_holding(gl, "AAPL", method=method)
    form = make_form(F.SellForm, gl)
    assert form.lots_button.isHidden() is button_hidden
    assert form.lots_label.text() == text


def test_with_no_holdings_the_sell_form_has_no_matching_text(qapp, gl):
    form = make_form(F.SellForm, gl)
    assert form.lots_label.text() == "" and form.lots_button.isHidden()


# -------------------------------------------------------- crypto forms ---

def test_crypto_add_wallet_and_holding_validation(qapp, gl):
    wallet_form = make_crypto_form(F.CryptoAddWalletForm, gl)
    assert wallet_form.submit() == F.FormResult(F.INVALID, "Wallet name is required.")
    wallet_form.name.setText("Ledger")
    assert wallet_form.submit().ok

    hold_form = make_crypto_form(F.CryptoAddHoldingForm, gl)
    assert hold_form.submit() == F.FormResult(F.INVALID, "Asset is required.")
    hold_form.asset.setText("ETH")
    assert hold_form.submit().ok
    h = crypto_engine(gl).get_holding("ETH", "Ledger")
    assert h is not None and h.account_name == "Crypto: ETH (Ledger)"


def test_crypto_sell_form_lot_picker_and_cancel(qapp, gl, ui_env):
    eng = crypto_engine(gl)
    assert eng.add_wallet("Ledger")[0]
    assert eng.add_holding("ETH", "Ledger", "Crypto: ETH (Ledger)", "Crypto \u2014 Held",
                           cost_basis_method="SPECIFIC")[0]
    assert eng.buy("ETH", "Ledger", DAY1, D(10), D(1000), S.CASH)[0]
    assert eng.buy("ETH", "Ledger", DAY2, D(10), D(2000), S.CASH)[0]

    form = make_crypto_form(F.CryptoSellForm, gl)
    form.qty.setText("5")
    form.price.setText("3000")
    answer_picker(ui_env, {})
    assert form.submit().outcome == F.CANCELLED

    answer_picker(ui_env, {DAY2: 5})
    assert form.submit().ok
    assert [r["realized_gain"] for r in eng.get_realized_gains()] == [D("5000.00")]


def test_crypto_reward_form_confirms_price_from_history_when_fmv_is_blank(qapp, gl):
    import price_history
    eng = S.seed_crypto(gl)
    form = make_crypto_form(F.CryptoRewardForm, gl)
    from ui_drivers import _qdate
    form.date.setDate(_qdate(DAY2))
    form.qty.setText("0.5")

    refused = form.submit()
    assert refused.outcome == F.REFUSED and refused.title == "No price on file"

    price_history.record_price(gl, "BTC", DAY1, D("20000"), "manual")
    ask = form.submit()
    assert ask.outcome == F.CONFIRM and ask.title == "Confirm price" and "20000" in ask.message
    assert eng.get_holdings_summary()[0]["quantity_held"] == D(0)

    done = form.submit(confirmed=True)
    assert done.ok
    assert eng.get_holdings_summary()[0]["quantity_held"] == D("0.5")
    assert eng.get_holdings_summary()[0]["total_cost_basis"] == D("10000.00")


def test_crypto_transfer_form_refuses_same_wallet(qapp, gl):
    S.seed_crypto(gl, holding_wallets=("Exchange", "Cold"))
    form = make_crypto_form(F.CryptoTransferForm, gl)
    form.from_wallet.setCurrentText("Exchange")
    form.to_wallet.setCurrentText("Exchange")
    form.qty.setText("1")
    assert form.submit() == F.FormResult(F.REFUSED, "From and To wallets must differ.")


def test_crypto_import_settings_validation(qapp, gl):
    form = make_crypto_form(F.CryptoImportSettingsForm, gl)
    assert form.submit() == F.FormResult(F.REFUSED, "Add a wallet/exchange account first.", title="No wallet")
    S.seed_crypto(gl)
    form = make_crypto_form(F.CryptoImportSettingsForm, gl)
    assert form.submit().ok
    form.cash.setCurrentText(S.CASH)               # a real ledger also has a "Checking Account", which sorts first
    assert form.settings() == F.CryptoImportSettings("Exchange", S.CASH, "Crypto \u2014 Held", "FIFO")


# -------------------------------------------------------------- choices ---

def test_set_positions_keeps_the_current_choice_and_labels_accounts_when_asked(qapp, gl):
    S.seed_investment_accounts(gl, "TFSA")
    S.seed_holding(gl, "AAA")
    S.seed_holding(gl, "BBB", account="TFSA")
    form = make_form(F.BuyForm, gl)
    from ui_drivers import _select_pos
    _select_pos(form.symbol, "BBB", "TFSA")
    assert form.symbol.itemText(1) == "BBB \u2014 TFSA"
    form.set_positions([("AAA", "Default"), ("BBB", "TFSA"), ("CCC", "Default")], True)
    assert form.symbol.currentData() == ("BBB", "TFSA")
    form.set_positions([("AAA", "Default"), ("BBB", "TFSA")], False)
    assert form.symbol.itemText(1) == "BBB"


def test_set_cash_names_keeps_the_current_choice(qapp, gl):
    S.seed_holding(gl, "AAPL")
    gl.create_account("Savings", "Asset", "Cash and Cash Equivalents")
    form = make_form(F.BuyForm, gl)
    form.cash.setCurrentText("Savings")
    form.set_cash_names(["Chequing", "Savings", "Wallet"])
    assert form.cash.currentText() == "Savings"


# --------------------------------------------------------------- theming ---

@pytest.mark.parametrize("cls", FORMS)
def test_themed_flag_chooses_the_combo_type(qapp, gl, cls):
    plain = make_form(cls, gl, themed=False)
    themed = make_form(cls, gl, themed=True)
    assert all(type(c) is QComboBox for c in plain._combos)
    assert all(isinstance(c, ThemedComboBox) for c in themed._combos)
    themed.apply_theme(True)
    assert all(c._is_dark_theme for c in themed._combos)


@pytest.mark.parametrize("cls", FORMS + CRYPTO_FORMS)
def test_forms_set_no_colours_or_fonts_of_their_own(qapp, gl, cls):
    form = make_form(cls, gl) if cls in FORMS else make_crypto_form(cls, gl)
    assert form.styleSheet() == ""
    assert [w for w in form.findChildren(QWidget) if w.styleSheet()] == []


@pytest.mark.parametrize("cls", [F.IncomeForm, F.DripForm, F.SplitForm, F.UndoForm, F.CryptoRewardForm, F.CryptoUndoForm])
def test_explanatory_text_is_named_for_the_host_to_style(qapp, gl, cls):
    form = make_form(cls, gl) if cls in FORMS else make_crypto_form(cls, gl)
    from PySide6.QtWidgets import QLabel
    assert any(l.objectName() == "Muted" and l.text() for l in form.findChildren(QLabel))


def test_the_screens_import_the_moved_classes_from_their_new_homes(qapp):
    import investments_tab, simple_investments_tab, price_refresh_panel
    assert investments_tab.LotPickerDialog is F.LotPickerDialog
    assert investments_tab.PriceRefreshPanel is price_refresh_panel.PriceRefreshPanel
    assert investments_tab.NetworkCallLogDialog is price_refresh_panel.NetworkCallLogDialog
    assert simple_investments_tab.PriceRefreshPanel is price_refresh_panel.PriceRefreshPanel


# ----------------------------------------- what each host does with a result ---

from ui_drivers import FACTORIES as _FACTORIES


@pytest.fixture(params=["pro", "simple"])
def shell(request, gl, ui_env):
    S.seed_holding(gl, "AAPL")
    return _FACTORIES[request.param](gl, ui_env)


def test_a_holding_added_after_the_screen_opened_is_offered_after_refresh(gl, ui_env, shell):
    S.seed_holding(gl, "NEWCO")
    shell.refresh()
    assert shell.buy("NEWCO", DAY1, 1, 10).ok
    assert "NEWCO" in [r["symbol"] for r in shell.holdings_rows()]


def test_backing_out_of_the_lot_picker_shows_nothing_on_either_screen(gl, ui_env):
    S.seed_holding(gl, "SPEC", method="SPECIFIC")
    for name in ("pro", "simple"):
        sh = _FACTORIES[name](gl, ui_env)
        assert sh.buy("SPEC", DAY1, 10, 10).ok
        before = sh.data_modified_count
        out = sh.sell("SPEC", DAY2, 5, 30, lots={})
        assert (out.problems, out.infos) == ([], [])
        assert sh.data_modified_count == before


def test_each_screen_says_a_success_its_own_way(gl, ui_env):
    S.seed_holding(gl, "AAPL")
    pro = _FACTORIES["pro"](gl, ui_env)
    assert pro.buy("AAPL", DAY1, 5, 10).infos == []                  # Pro: the tables refresh, no pop-up
    assert [i.split(":")[0] for i in pro.undo("AAPL").infos] == ["Undone"]
    simple = _FACTORIES["simple"](gl, ui_env)
    assert [i.split(":")[0] for i in simple.buy("AAPL", DAY1, 5, 10).infos] == ["Recorded"]
    assert [i.split(":")[0] for i in simple.undo("AAPL").infos] == ["Recorded"]


def test_a_refusal_is_shown_as_failed_with_the_engines_words_on_both_screens(gl, ui_env, shell):
    out = shell.sell("AAPL", DAY1, 5, 10)                            # nothing held
    assert not out.ok and len(out.problems) == 1 and out.problems[0].startswith("Failed: ")


def test_both_screens_really_build_the_shared_price_panel(gl, ui_env):
    """Simple builds its panel inside a try/except, so a broken import would leave it silently empty."""
    from price_refresh_panel import PriceRefreshPanel
    pro = _FACTORIES["pro"](gl, ui_env)
    simple = _FACTORIES["simple"](gl, ui_env)
    assert isinstance(pro.tab.price_panel, PriceRefreshPanel)
    assert isinstance(simple.tab.price_panel, PriceRefreshPanel)


@pytest.mark.parametrize("simple_handler,pro_handler,dialog_name,form_class", [
    ("_on_buy", "_on_buy", "BuyDialog", F.BuyForm),
    ("_on_sell", "_on_sell", "SellDialog", F.SellForm),
    ("_on_dividend", "_on_dividend", "DividendDialog", F.IncomeForm),
    ("_on_drip", "_on_drip", "DripDialog", F.DripForm),
    ("_on_split", "_on_split", "SplitDialog", F.SplitForm),
    ("_on_undo", "_on_void_last", "UndoDialog", F.UndoForm),
])
def test_each_screen_opens_each_action_on_the_shared_form_with_the_right_combos(
        gl, ui_env, simple_handler, pro_handler, dialog_name, form_class):
    from themed_combo import ThemedComboBox
    S.seed_holding(gl, "AAPL")
    look = lambda host: (type(host.form), host.form.title,
                         all(isinstance(c, ThemedComboBox) for c in host.form._combos),
                         all(type(c) is QComboBox for c in host.form._combos))
    pro = _FACTORIES["pro"](gl, ui_env)
    assert pro.inspect_form(dialog_name, pro_handler, look) == (form_class, form_class.title, False, True)
    simple = _FACTORIES["simple"](gl, ui_env)
    assert simple.inspect_form(dialog_name, simple_handler, look) == (form_class, form_class.title, True, False)
    assert simple.tab.cards.depth() == 0                                   # inspecting closed the card again


@pytest.mark.parametrize("simple_handler,pro_handler,dialog_name,form_class", [
    ("_c_buy", "_on_buy", "CryptoBuyDialog", F.CryptoBuyForm),
    ("_c_sell", "_on_sell", "CryptoSellDialog", F.CryptoSellForm),
    ("_c_transfer", "_on_transfer", "CryptoTransferDialog", F.CryptoTransferForm),
    ("_c_reward", "_on_reward", "CryptoRewardDialog", F.CryptoRewardForm),
    ("_c_undo", "_on_void_last", "CryptoUndoDialog", F.CryptoUndoForm),
    ("_c_add_wallet", "_on_add_wallet", "CryptoAddWalletDialog", F.CryptoAddWalletForm),
    ("_c_add_holding", "_on_add_holding", "CryptoAddHoldingDialog", F.CryptoAddHoldingForm),
    ("_c_import_csv", "_on_import_csv", "CryptoImportSettingsDialog", F.CryptoImportSettingsForm),
])
def test_each_screen_opens_each_crypto_action_on_the_shared_form_with_the_right_combos(
        gl, ui_env, simple_handler, pro_handler, dialog_name, form_class):
    from themed_combo import ThemedComboBox
    S.seed_crypto(gl)
    look = lambda host: (type(host.form), host.form.title,
                         all(isinstance(c, ThemedComboBox) for c in host.form._combos),
                         all(type(c) is QComboBox for c in host.form._combos))
    pro = _FACTORIES["pro"](gl, ui_env)
    assert pro.inspect_form(dialog_name, pro_handler, look, owner=pro.cr) == (
        form_class, form_class.title, False, True)
    simple = _FACTORIES["simple"](gl, ui_env)
    assert simple.inspect_form(dialog_name, simple_handler, look, owner=simple.tab) == (
        form_class, form_class.title, True, False)
    assert simple.tab.cards.depth() == 0


def test_simple_translates_a_locked_period_message_for_its_reader(gl, ui_env):
    """The ledger's own advice names a Pro screen; Simple swaps in advice it can follow."""
    import ledger_messages
    S.seed_holding(gl, "AAPL")
    simple = _FACTORIES["simple"](gl, ui_env)
    simple.tab._on_buy()
    card = simple.tab.cards.current()
    card.form.submit = lambda confirmed=False: F.FormResult(F.REFUSED, "Locked. " + ledger_messages.LOCK_ADVICE_PRO)
    mark = ui_env.messages.mark()
    card._on_ok()
    shown = ui_env.messages.since(mark)[0].text
    assert ledger_messages.LOCK_ADVICE_SIMPLE in shown and ledger_messages.LOCK_ADVICE_PRO not in shown
    assert simple.tab.cards.depth() == 1                              # a refusal leaves the card open
    simple.tab.cards.clear()