"""
test_pro_layout.py -- the Pro Investments & Crypto layout: toolbars over inner
tabs, actions in dialogs, and the open-lots panes.

The actions themselves (what each one records) are tested through the drivers
in test_investments_ui.py and test_form_parity.py; this file is about where
things are and how the dialogs behave.
"""
from decimal import Decimal as D

import pytest
from PySide6.QtWidgets import QComboBox, QGroupBox, QPushButton

import investment_dialogs as DLG
import investment_forms as F
import ui_support as S
from ui_drivers import FACTORIES, _qdate, _select_pos

J, FEB, M = "2026-01-05", "2026-02-05", "2026-03-05"


@pytest.fixture
def pro(gl, ui_env):
    S.seed_investment_accounts(gl, "TFSA")
    e = S.seed_holding(gl, "AAPL", "Default", "FIFO")
    S.seed_holding(gl, "AAPL", "TFSA", "ACB")
    S.seed_holding(gl, "XYZ", "Default", "FIFO")
    for step in (e.buy("AAPL", J, D(10), D(10), S.CASH, fees=D(1), investment_account="Default"),
                 e.buy("AAPL", FEB, D(10), D(20), S.CASH, investment_account="Default"),
                 e.buy("AAPL", J, D(5), D(12), S.CASH, investment_account="TFSA"),
                 e.buy("AAPL", FEB, D(5), D(14), S.CASH, investment_account="TFSA")):
        assert step[0]
    return FACTORIES["pro"](gl, ui_env)


def lots_rows(inv):
    t = inv.lots_page.table
    return [[t.item(r, c).text() for c in range(t.columnCount())] for r in range(t.rowCount())]


def select_position(inv, symbol, account):
    table = inv.holdings_page.table
    for r in range(table.rowCount()):
        if table.item(r, 0).text() == symbol and table.item(r, 1).text() == account:
            table.selectRow(r)
            return
    raise AssertionError(f"{symbol}/{account} is not in the holdings table")


# ---------------------------------------------------------------- layout ---

def test_the_toolbar_has_the_actions_in_order(pro):
    assert list(pro.inv.toolbar_buttons) == ["Buy", "Sell", "Income", "DRIP", "Split", "Undo", "Add Holding",
                                             "Import CSV..."]
    assert all(isinstance(b, QPushButton) for b in pro.inv.toolbar_buttons.values())


def test_the_inner_tabs_hold_the_right_pages(pro):
    inv = pro.inv
    assert [inv.tabs.tabText(i) for i in range(inv.tabs.count())] == ["Holdings", "Activity", "Tax", "Setup"]
    holdings, activity, tax, setup = (inv.tabs.widget(i) for i in range(4))
    assert holdings.isAncestorOf(inv.holdings_page) and holdings.isAncestorOf(inv.lots_page)
    assert activity.isAncestorOf(inv.realized_page) and activity.isAncestorOf(inv.dist_page)
    assert tax.isAncestorOf(inv.tax_page)
    assert setup.isAncestorOf(inv.account_form) and setup.isAncestorOf(inv.settings_form)
    assert not holdings.isAncestorOf(inv.account_form)


def test_no_action_forms_are_left_inline(pro):
    inv = pro.inv
    for gone in ("buy_form", "sell_form", "div_form", "drip_form", "split_form", "undo_form", "add_holding_form",
                 "import_form"):
        assert not hasattr(inv, gone), gone
    assert set(inv._action_forms) == {inv.settings_form, inv.account_form}
    titles = {b.title() for b in inv.findChildren(QGroupBox)}
    assert titles.isdisjoint({"Buy", "Sell", "Income & Distributions", "Dividend Reinvested (DRIP)", "Stock Split",
                              "Undo", "Add Holding", "Import CSV"})


def test_the_parent_interface_is_unchanged(gl, ui_env, pro):
    tab = pro.tab
    for name in ("gl", "refresh_all", "data_modified"):
        assert hasattr(tab, name)
    assert tab.investments_subtab.held_symbols() == ["AAPL", "XYZ"]       # what the price panel asks for
    assert tab.crypto_subtab.held_assets() == []
    before = pro.data_modified_count
    assert pro.buy("XYZ", J, 1, 5).ok
    assert pro.data_modified_count == before + 1
    tab.refresh_all()


# --------------------------------------------------------------- toolbar ---

TOOLBAR_DIALOGS = [
    ("Buy", "BuyDialog", F.BuyForm, "Record Buy"),
    ("Sell", "SellDialog", F.SellForm, "Record Sell"),
    ("Income", "DividendDialog", F.IncomeForm, "Record"),
    ("DRIP", "DripDialog", F.DripForm, "Record Reinvested Dividend"),
    ("Split", "SplitDialog", F.SplitForm, "Record Split"),
    ("Undo", "UndoDialog", F.UndoForm, "Void Most Recent Transaction"),
    ("Add Holding", "AddHoldingDialog", F.AddHoldingForm, "Add Holding"),
    ("Import CSV...", "InvestmentImportSettingsDialog", F.ImportSettingsForm, "Import CSV..."),
]


@pytest.mark.parametrize("caption,dialog_name,form_class,ok_text", TOOLBAR_DIALOGS)
def test_each_toolbar_button_opens_its_shared_form_in_a_dialog(pro, ui_env, caption, dialog_name, form_class, ok_text):
    seen = {}

    def script(dlg):
        seen["dialog"] = type(dlg)
        seen["form"] = type(dlg.form)
        seen["ok"] = dlg.buttons.button(dlg.buttons.StandardButton.Ok).text()
        seen["plain_combos"] = all(type(c) is QComboBox for c in dlg.form._combos)
        seen["title"] = dlg.windowTitle()
        dlg.reject()
    ui_env.dialogs.register(dialog_name, script)
    pro.inv.toolbar_buttons[caption].click()                       # through Qt, as a person would
    assert seen["dialog"] is getattr(DLG, dialog_name) and seen["form"] is form_class
    assert seen["ok"] == ok_text and seen["title"] == form_class.title and seen["plain_combos"]


def test_cancelling_a_dialog_records_nothing_and_refreshes_nothing(pro, ui_env):
    before = pro.data_modified_count
    ui_env.dialogs.register("BuyDialog", lambda dlg: dlg.reject())
    pro.inv.toolbar_buttons["Buy"].click()
    assert pro.data_modified_count == before and ui_env.messages.records == []


def test_a_dialog_stays_open_with_what_was_typed_after_a_refusal(pro, ui_env):
    seen = {}

    def script(dlg):
        f = dlg.form
        _select_pos(f.symbol, "XYZ", "Default")
        f.date.setDate(_qdate(M))
        f.qty.setText("5")
        f.price.setText("10")
        dlg._on_ok()                                              # nothing held: refused
        seen["typed"] = (f.qty.text(), f.price.text())
        seen["result"] = dlg.result
        seen["accepted"] = dlg.result != ""
        dlg.reject()
    ui_env.dialogs.register("SellDialog", script)
    mark = ui_env.messages.mark()
    pro.inv._on_sell()
    assert seen == {"typed": ("5", "10"), "result": "", "accepted": False}
    assert [r.kind for r in ui_env.messages.since(mark)] == ["warning"]
    assert pro.data_modified_count == 0


def test_a_dialog_closes_on_success_and_the_next_one_starts_fresh(pro, ui_env):
    assert pro.buy("XYZ", J, 5, 10, fees=2).ok
    seen = {}

    def script(dlg):
        f = dlg.form
        seen["typed"] = (f.qty.text(), f.price.text(), f.fees.text())
        dlg.reject()
    ui_env.dialogs.register("BuyDialog", script)
    pro.inv._on_buy()
    assert seen["typed"] == ("", "", "0")


# ---------------------------------------------------------- preselection ---

@pytest.mark.parametrize("handler,dialog_name", [("_on_buy", "BuyDialog"), ("_on_sell", "SellDialog"),
                                                 ("_on_dividend", "DividendDialog"), ("_on_drip", "DripDialog"),
                                                 ("_on_split", "SplitDialog"), ("_on_void_last", "UndoDialog")])
def test_a_dialog_starts_on_the_holding_selected_in_the_holdings_tab(pro, ui_env, handler, dialog_name):
    seen = []
    ui_env.dialogs.register(dialog_name, lambda dlg: (seen.append(dlg.form.symbol.currentData()), dlg.reject()))
    select_position(pro.inv, "AAPL", "TFSA")                      # the same symbol in another account
    getattr(pro.inv, handler)()
    select_position(pro.inv, "XYZ", "Default")
    getattr(pro.inv, handler)()
    assert seen == [("AAPL", "TFSA"), ("XYZ", "Default")]


def test_with_nothing_selected_a_dialog_starts_on_the_first_holding(pro, ui_env):
    assert pro.inv.holdings_page.selected_position() is None
    seen = []
    ui_env.dialogs.register("BuyDialog", lambda dlg: (seen.append(dlg.form.symbol.currentData()), dlg.reject()))
    pro.inv._on_buy()
    assert seen == [pro.inv.held_positions()[0]]


def test_preselect_ignores_a_holding_that_is_not_offered(gl, qapp):
    from investment_engine import InvestmentEngine
    S.seed_holding(gl, "AAA")
    form = F.BuyForm(InvestmentEngine(gl), positions=[("AAA", "Default")], show_account=False,
                     cash_names=[S.CASH])
    assert not form.preselect("ZZZ", "Default") and form.symbol.currentData() == ("AAA", "Default")
    assert form.preselect("AAA") and not form.preselect(None)
    assert not F.SplitForm(InvestmentEngine(gl)).preselect("AAA")          # no holdings offered at all


# --------------------------------------------------------------- lot pane ---

def test_the_lot_pane_starts_empty_with_a_hint(pro):
    assert lots_rows(pro.inv) == []
    assert pro.inv.lots_page.title_label.text() == "Open lots"
    assert pro.inv.lots_page.total_label.text() == "Select a holding to see its open lots."


def test_selecting_a_holding_shows_its_open_lots(pro):
    select_position(pro.inv, "AAPL", "Default")
    assert pro.inv.lots_page.title_label.text() == "Open lots \u2014 AAPL [Default]"
    assert lots_rows(pro.inv) == [["2026-01-05", "10", "10.1000", "101.00"], ["2026-02-05", "10", "20.0000", "200.00"]]
    assert pro.inv.lots_page.total_label.text() == "2 open lot(s) \u2014 20 units, cost 301.00"
    select_position(pro.inv, "AAPL", "TFSA")                        # the other account's lots, not the first match
    assert pro.inv.lots_page.title_label.text() == "Open lots \u2014 AAPL [TFSA]"
    assert lots_rows(pro.inv) == [["Pooled (ACB)", "10", "13.0000", "130.00"]]      # TFSA is average-cost: one pooled lot
    assert pro.inv.lots_page.total_label.text() == "1 open lot(s) \u2014 10 units, cost 130.00"
    select_position(pro.inv, "XYZ", "Default")
    assert lots_rows(pro.inv) == [] and pro.inv.lots_page.total_label.text() == "No open lots."


def test_an_average_cost_position_shows_its_one_pooled_lot(pro, gl):
    assert pro.change_method("AAPL", "ACB").ok
    select_position(pro.inv, "AAPL", "Default")
    assert lots_rows(pro.inv) == [["Pooled (ACB)", "20", "15.0500", "301.00"]]
    assert pro.inv.lots_page.table.item(0, 0).toolTip() == (
        "An average has no acquisition date. Last added to on 2026-02-05.")


def test_the_lot_pane_follows_an_action_and_the_selection_survives(pro):
    select_position(pro.inv, "AAPL", "TFSA")
    assert pro.sell("AAPL", M, 3, 20, account="TFSA").ok             # the dialog's success refreshes the screen
    assert pro.inv.holdings_page.selected_position() == ("AAPL", "TFSA")
    assert lots_rows(pro.inv) == [["Pooled (ACB)", "7", "13.0000", "91.00"]]         # 3 of the 10 pooled units sold
    assert pro.undo("AAPL", account="TFSA").ok
    assert pro.inv.holdings_page.selected_position() == ("AAPL", "TFSA")
    assert lots_rows(pro.inv) == [["Pooled (ACB)", "10", "13.0000", "130.00"]]


def test_refreshing_keeps_the_selected_holding_and_never_picks_one_for_you(pro):
    pro.inv.refresh_all()
    assert pro.inv.holdings_page.selected_position() is None
    select_position(pro.inv, "XYZ", "Default")
    pro.inv.refresh_all()
    assert pro.inv.holdings_page.selected_position() == ("XYZ", "Default")
    assert pro.inv.lots_page.title_label.text() == "Open lots \u2014 XYZ [Default]"


def test_a_holding_that_disappears_clears_the_pane(pro, gl):
    select_position(pro.inv, "XYZ", "Default")
    pro.inv.holdings_page.engine = pro.inv.engine
    pro.inv.lots_page.show_position("GONE", "Default")
    assert lots_rows(pro.inv) == [] and pro.inv.lots_page.total_label.text() == "No open lots."


# ------------------------------------------------------- holdings position API ---

def test_the_holdings_page_reports_the_account_of_the_selected_row(pro):
    page = pro.inv.holdings_page
    picked = []
    page.position_selected.connect(lambda s, a: picked.append((s, a)))
    select_position(pro.inv, "AAPL", "TFSA")
    assert picked == [("AAPL", "TFSA")] and page.selected_position() == ("AAPL", "TFSA")
    assert page.restore_selection("AAPL", "Default") == "AAPL"
    assert page.selected_position() == ("AAPL", "Default") and picked == [("AAPL", "TFSA")]     # restoring is silent
    assert page.restore_selection("AAPL", "Nowhere") == "AAPL"                                  # falls back to the first row


def test_the_selection_follows_its_holding_when_the_rows_move(pro, gl):
    """A new holding that sorts above the selected one shifts its row; the selection (and the lot pane)
    must stay with the holding, not with the row number."""
    select_position(pro.inv, "XYZ", "Default")
    row_before = pro.inv.holdings_page.table.selectionModel().selectedRows()[0].row()
    S.seed_holding(gl, "AAA")
    pro.inv.refresh_all()
    assert pro.inv.holdings_page.table.selectionModel().selectedRows()[0].row() == row_before + 1
    assert pro.inv.holdings_page.selected_position() == ("XYZ", "Default")
    assert pro.inv.lots_page.title_label.text() == "Open lots \u2014 XYZ [Default]"


def test_cancelling_the_import_settings_dialog_starts_no_import(pro, ui_env):
    started = []
    pro.inv.import_manager.start_csv_import = lambda *a, **k: started.append(True)
    ui_env.dialogs.register("InvestmentImportSettingsDialog", lambda dlg: dlg.reject())
    pro.inv.toolbar_buttons["Import CSV..."].click()
    assert started == [] and ui_env.messages.records == []


# ----------------------------------------------------------- Pro Crypto layout ---

CRYPTO_TOOLBAR_DIALOGS = [
    ("Buy", "CryptoBuyDialog", F.CryptoBuyForm, "Record Buy"),
    ("Sell", "CryptoSellDialog", F.CryptoSellForm, "Record Sell"),
    ("Transfer", "CryptoTransferDialog", F.CryptoTransferForm, "Record Transfer"),
    ("Reward", "CryptoRewardDialog", F.CryptoRewardForm, "Record Income"),
    ("Undo", "CryptoUndoDialog", F.CryptoUndoForm, "Void Most Recent Transaction"),
    ("Add Wallet", "CryptoAddWalletDialog", F.CryptoAddWalletForm, "Add Wallet"),
    ("Add Holding", "CryptoAddHoldingDialog", F.CryptoAddHoldingForm, "Add Holding"),
    ("Import CSV...", "CryptoImportSettingsDialog", F.CryptoImportSettingsForm, "Import CSV..."),
]


def test_crypto_toolbar_and_inner_tabs_have_no_scroll_wrapper(pro):
    cr = pro.cr
    assert list(cr.toolbar_buttons) == [
        "Buy", "Sell", "Transfer", "Reward", "Undo", "Add Wallet", "Add Holding", "Import CSV..."]
    assert [cr.tabs.tabText(i) for i in range(cr.tabs.count())] == ["Holdings", "Activity"]
    holdings, activity = cr.tabs.widget(0), cr.tabs.widget(1)
    assert holdings.isAncestorOf(cr.holdings_page) and holdings.isAncestorOf(cr.lots_page)
    assert activity.isAncestorOf(cr.realized_page)
    assert pro.tab.sub_tabs.widget(1) is cr


@pytest.mark.parametrize("caption,dialog_name,form_class,ok_text", CRYPTO_TOOLBAR_DIALOGS)
def test_crypto_toolbar_button_opens_its_shared_form_in_a_dialog(pro, ui_env, caption, dialog_name, form_class, ok_text):
    seen = {}

    def script(dlg):
        seen["dialog"] = type(dlg)
        seen["form"] = type(dlg.form)
        seen["ok"] = dlg.buttons.button(dlg.buttons.StandardButton.Ok).text()
        seen["plain_combos"] = all(type(c) is QComboBox for c in dlg.form._combos)
        dlg.reject()
    ui_env.dialogs.register(dialog_name, script)
    pro.cr.toolbar_buttons[caption].click()
    assert seen["dialog"] is getattr(DLG, dialog_name) and seen["form"] is form_class
    assert seen["ok"] == ok_text and seen["plain_combos"]


def test_crypto_lot_pane_shows_open_lots_for_selected_holding(pro, gl):
    eng = S.seed_crypto(gl)
    assert eng.buy("BTC", "Exchange", J, D(1), D(20000), S.CASH)[0]
    pro.refresh()
    pro.cr.holdings_page.table.selectRow(0)
    assert pro.cr.lots_page.title_label.text() == "Open lots \u2014 BTC [Exchange]"
    assert pro.cr.lots_page.table.rowCount() == 1
    assert pro.cr.lots_page.table.item(0, 0).text() == J