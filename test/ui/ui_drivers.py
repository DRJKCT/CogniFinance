"""
ui_drivers.py -- the ONLY place that knows how each shell is laid out.

The scenario tests (test_investments_ui.py) call the same methods on either
shell: driver.buy(...), driver.sell(...), driver.holdings_rows(), and so on.
Each driver turns that into what a person would do on its own screen: open the
dialog, fill it and press OK (Pro), or open the slide-in card, fill it and press
the button (Simple).

When the UI is reworked, this is the file that gets rewritten, one shell at a
time. The scenarios and the parity table stay put, so a refactor is judged
against the same behaviour as before.

An action a shell does not offer raises NotAvailable. SUPPORTS lists what each
shell offers TODAY; test_ui_parity.py checks that list against the declared
capability table, so closing (or opening) a gap is always a visible edit.
"""
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Union

from PySide6.QtCore import QDate
from PySide6.QtWidgets import QComboBox, QDialogButtonBox

import ui_support as S
from investment_dialogs import ActionFormCard


class NotAvailable(Exception):
    """This shell has no screen for the requested action."""


@dataclass
class Outcome:
    """What the person would have seen. `ok` is False when a warning or error
    box appeared; `problems` holds their text."""
    ok: bool
    problems: List[str] = field(default_factory=list)
    infos: List[str] = field(default_factory=list)


# Every capability either shell might offer. Keep these ids in sync with
# CAPABILITIES in test_ui_parity.py.
ALL_INV_ACTIONS = {
    "inv.add_holding", "inv.buy", "inv.sell", "inv.sell_specific_lots", "inv.income", "inv.drip",
    "inv.split", "inv.undo", "inv.account_save", "inv.change_method", "inv.set_price_currency",
    "inv.affiliated_purchase", "inv.superficial_apply", "inv.csv_import",
}
ALL_INV_VIEWS = {
    "inv.view.market_value", "inv.view.realized_lot_detail", "inv.view.distributions",
    "inv.view.superficial_losses",
}
ALL_CRYPTO_ACTIONS = {
    "crypto.add_wallet", "crypto.add_holding", "crypto.buy", "crypto.sell", "crypto.transfer",
    "crypto.undo", "crypto.reward", "crypto.csv_import",
}
ALL_CRYPTO_VIEWS = {"crypto.view.market_value"}


# --------------------------------------------------------------- helpers ---

def _qdate(text: str) -> QDate:
    d = QDate.fromString(text, "yyyy-MM-dd")
    assert d.isValid(), f"bad date {text!r}"
    return d


def _select_pos(combo: QComboBox, symbol: str, account: str = "Default"):
    """Pick (symbol, brokerage account/wallet) in a position picker, by item data."""
    for i in range(combo.count()):
        if combo.itemData(i) == (symbol, account):
            combo.setCurrentIndex(i)
            return
    offered = [combo.itemData(i) for i in range(combo.count())]
    raise AssertionError(f"({symbol!r}, {account!r}) is not offered in the picker; it offers {offered}")


def _select_text(combo: QComboBox, text: str):
    i = combo.findText(text)
    assert i >= 0, f"{text!r} is not offered; the picker has {[combo.itemText(n) for n in range(combo.count())]}"
    combo.setCurrentIndex(i)


def _select_data(combo: QComboBox, data):
    i = combo.findData(data)
    assert i >= 0, f"no item with data {data!r}"
    combo.setCurrentIndex(i)


class ShellDriver:
    name = "?"
    SUPPORTS: set = set()

    def __init__(self, tab, env: S.UiEnv):
        self.tab = tab
        self.env = env
        self.data_modified_count = 0
        tab.data_modified.connect(self._count)

    def _count(self):
        self.data_modified_count += 1

    def _run(self, fn: Callable) -> Outcome:
        mark = self.env.messages.mark()
        fn()
        new = self.env.messages.since(mark)
        problems = [f"{r.title}: {r.text}" for r in new if r.kind in ("warning", "critical")]
        infos = [f"{r.title}: {r.text}" for r in new if r.kind == "information"]
        return Outcome(ok=not problems, problems=problems, infos=infos)

    def _need(self, capability: str):
        if capability not in self.SUPPORTS:
            raise NotAvailable(f"{self.name} shell has no {capability!r}")


# ------------------------------------------------------------------- Shared dialog/card driver ---

class DialogDriver(ShellDriver):
    """Both screens open the shared forms (investment_forms.py) in dialogs (Pro)
    or on slide-in cards (Simple). `_owner` handles investments; `_crypto_owner`
    handles crypto."""

    _owner = None
    _crypto_owner = None

    def _dialog(self, class_name: str, handler: Callable, fill: Callable) -> Outcome:
        def script(dlg):
            fill(dlg)
            dlg._on_ok()
        self.env.dialogs.register(class_name, script)
        return self._run(handler)

    def _form_dialog(self, class_name: str, handler: Callable, fill: Callable, button: int = 0) -> Outcome:
        """Open an action's form, fill it and press its button."""
        return self._dialog(class_name, handler, fill)

    def add_holding(self, symbol, account="Default", ledger_name="", report_line="Investment \u2014 Equities",
                    method="FIFO", price_currency=""):
        self._need("inv.add_holding")

        def fill(d):
            f = d.form
            f.symbol.setText(symbol)
            _select_text(f.account, account)
            f.ledger_name.setText(ledger_name)
            _select_text(f.report_line, report_line)
            _select_text(f.method, method)
            f.price_currency.setText(price_currency)
        return self._form_dialog("AddHoldingDialog", self._owner._on_add_holding, fill)

    def buy(self, symbol, date, qty, price, fees="0", account="Default", cash=S.CASH):
        self._need("inv.buy")

        def fill(d):
            f = d.form
            _select_pos(f.symbol, symbol, account)
            f.date.setDate(_qdate(date))
            f.qty.setText(str(qty))
            f.price.setText(str(price))
            f.fees.setText(str(fees))
            _select_text(f.cash, cash)
        return self._form_dialog("BuyDialog", self._owner._on_buy, fill)

    def sell(self, symbol, date, qty, price, fees="0", account="Default", cash=S.CASH,
             lots: Union[None, str, Dict[str, object]] = None):
        """`lots` answers the lot picker for a SPECIFIC-method holding: an order
        name ('fifo', 'lifo', 'hifo') or {date_acquired: quantity}. Recording the
        sale opens the picker itself, so there is no separate step for it."""
        self._need("inv.sell")
        if lots is not None:
            self._need("inv.sell_specific_lots")
            self.env.dialogs.register("LotPickerDialog", lambda dlg: answer_lot_picker(dlg, lots))

        def fill(d):
            f = d.form
            _select_pos(f.symbol, symbol, account)
            f.date.setDate(_qdate(date))
            f.qty.setText(str(qty))
            f.price.setText(str(price))
            f.fees.setText(str(fees))
            _select_text(f.cash, cash)
        return self._form_dialog("SellDialog", self._owner._on_sell, fill)

    def income(self, symbol, date, amount, dist_type="dividend", withholding="0", account="Default", cash=S.CASH):
        self._need("inv.income")

        def fill(d):
            f = d.form
            _select_pos(f.symbol, symbol, account)
            _select_data(f.dist_type, dist_type)
            f.date.setDate(_qdate(date))
            f.amount.setText(str(amount))
            if f.withholding.isEnabled():
                f.withholding.setText("" if str(withholding) in ("0", "") else str(withholding))
            _select_text(f.cash, cash)
        return self._form_dialog("DividendDialog", self._owner._on_dividend, fill)

    def drip(self, symbol, date, amount, shares, dist_type="dividend", withholding="0", account="Default"):
        self._need("inv.drip")

        def fill(d):
            f = d.form
            _select_pos(f.symbol, symbol, account)
            _select_data(f.dist_type, dist_type)
            f.date.setDate(_qdate(date))
            f.amount.setText(str(amount))
            f.withholding.setText("" if str(withholding) in ("0", "") else str(withholding))
            f.quantity.setText(str(shares))
        return self._form_dialog("DripDialog", self._owner._on_drip, fill)

    def split(self, symbol, date, new_shares, old_shares, account="Default"):
        self._need("inv.split")

        def fill(d):
            f = d.form
            _select_pos(f.symbol, symbol, account)
            f.date.setDate(_qdate(date))
            f.new_shares.setText(str(new_shares))
            f.old_shares.setText(str(old_shares))
        return self._form_dialog("SplitDialog", self._owner._on_split, fill)

    def undo(self, symbol, account="Default"):
        self._need("inv.undo")

        def fill(d):
            _select_pos(d.form.symbol, symbol, account)
        return self._form_dialog("UndoDialog", self._owner._on_void_last if hasattr(self._owner, "_on_void_last")
                            else self._owner._on_undo, fill)

    def csv_poster(self, brokerage="Default", cash=S.CASH, report_line="Investment \u2014 Equities",
                   method="FIFO", dividend_type="dividend"):
        """The function the shell would hand to the CSV importer, built from the
        choices made in its import-settings dialog."""
        self._need("inv.csv_import")

        def fill(d):
            f = d.form
            _select_text(f.account, brokerage)
            _select_text(f.cash, cash)
            _select_text(f.report_line, report_line)
            _select_text(f.method, method)
            _select_data(f.dividend_type, dividend_type)
        captured = []
        self._owner.import_manager.start_csv_import = lambda poster, dialog_caption="": captured.append(poster)
        self._form_dialog("InvestmentImportSettingsDialog", self._owner._on_import_csv, fill)
        assert captured, "the shell did not start an import"
        return captured[0]

    # ----- crypto: shared actions -----

    _crypto_handler_style = "pro"      # which of the two names a shell's crypto owner answers to

    def _c_handler(self, pro_name: str, simple_name: str):
        """The crypto owner's handler. Chosen by shell, not by hasattr: Simple's one tab also
        has investment handlers called `_on_buy` and so on."""
        return getattr(self._crypto_owner, simple_name if self._crypto_handler_style == "simple" else pro_name)

    def c_add_wallet(self, name, kind="wallet"):
        self._need("crypto.add_wallet")

        def fill(d):
            f = d.form
            f.name.setText(name)
            _select_text(f.kind, kind)
        return self._form_dialog("CryptoAddWalletDialog", self._c_handler("_on_add_wallet", "_c_add_wallet"), fill)

    def c_add_holding(self, asset, wallet, account_name="", report_line="Crypto \u2014 Held", method="FIFO"):
        self._need("crypto.add_holding")

        def fill(d):
            f = d.form
            f.asset.setText(asset)
            _select_text(f.wallet, wallet)
            f.account_name.setText(account_name)
            _select_text(f.report_line, report_line)
            _select_text(f.method, method)
        return self._form_dialog("CryptoAddHoldingDialog", self._c_handler("_on_add_holding", "_c_add_holding"), fill)

    def c_buy(self, asset, wallet, date, qty, price, fees="0", cash=S.CASH):
        self._need("crypto.buy")

        def fill(d):
            f = d.form
            _select_pos(f.asset, asset, wallet)
            f.date.setDate(_qdate(date))
            f.qty.setText(str(qty))
            f.price.setText(str(price))
            f.fees.setText(str(fees))
            _select_text(f.cash, cash)
        return self._form_dialog("CryptoBuyDialog", self._c_handler("_on_buy", "_c_buy"), fill)

    def c_sell(self, asset, wallet, date, qty, price, fees="0", cash=S.CASH,
               lots: Union[None, str, Dict[str, object]] = None):
        self._need("crypto.sell")
        if lots is not None:
            self.env.dialogs.register("LotPickerDialog", lambda dlg: answer_lot_picker(dlg, lots))

        def fill(d):
            f = d.form
            _select_pos(f.asset, asset, wallet)
            f.date.setDate(_qdate(date))
            f.qty.setText(str(qty))
            f.price.setText(str(price))
            f.fees.setText(str(fees))
            _select_text(f.cash, cash)
        return self._form_dialog("CryptoSellDialog", self._c_handler("_on_sell", "_c_sell"), fill)

    def c_transfer(self, asset, from_wallet, to_wallet, date, qty, fee="0", fee_in_kind=True):
        self._need("crypto.transfer")

        def fill(d):
            f = d.form
            _select_text(f.asset, asset)
            _select_text(f.from_wallet, from_wallet)
            _select_text(f.to_wallet, to_wallet)
            f.date.setDate(_qdate(date))
            f.qty.setText(str(qty))
            f.fee.setText(str(fee))
            f.fee_in_kind.setChecked(fee_in_kind)
        return self._form_dialog("CryptoTransferDialog", self._c_handler("_on_transfer", "_c_transfer"), fill)

    def c_reward(self, asset, wallet, date, qty, fmv="", kind="staking"):
        self._need("crypto.reward")

        def fill(d):
            f = d.form
            _select_pos(f.asset, asset, wallet)
            f.date.setDate(_qdate(date))
            _select_text(f.kind, kind)
            f.qty.setText(str(qty))
            f.fmv.setText("" if fmv is None else str(fmv))
        return self._form_dialog("CryptoRewardDialog", self._c_handler("_on_reward", "_c_reward"), fill)

    def c_undo(self, asset, wallet):
        self._need("crypto.undo")

        def fill(d):
            _select_pos(d.form.asset, asset, wallet)
        return self._form_dialog("CryptoUndoDialog", self._c_handler("_on_void_last", "_c_undo"), fill)

    def inspect_form(self, class_name: str, handler_name: str, inspect: Callable, owner=None):
        """Open an action's form WITHOUT submitting it, hand the host (which has
        `.form`) to `inspect`, then cancel. Returns what `inspect` returned."""
        box = {}
        target = owner or self._owner

        def script(dlg):
            box["r"] = inspect(dlg)
            dlg.reject()
        self.env.dialogs.register(class_name, script)
        getattr(target, handler_name)()
        return box["r"]


# ------------------------------------------------------------------- Pro ---

class ProDriver(DialogDriver):
    """Drives InvestmentsAndCryptoTab: toolbar dialogs + inner tabs."""
    name = "pro"
    SUPPORTS = (ALL_INV_ACTIONS | ALL_INV_VIEWS | ALL_CRYPTO_ACTIONS | ALL_CRYPTO_VIEWS)

    def __init__(self, tab, env):
        super().__init__(tab, env)
        self.inv = tab.investments_subtab
        self.cr = tab.crypto_subtab
        self._owner = self.inv
        self._crypto_owner = self.cr

    # ----- investments: actions -----

    def save_account(self, name, tax_status="taxable"):
        self._need("inv.account_save")
        s, f = self.inv, self.inv.account_form
        f.name.setText(name)
        _select_text(f.status, tax_status)
        return self._run(s._on_save_account)

    def change_method(self, symbol, method, account="Default"):
        self._need("inv.change_method")
        s, f = self.inv, self.inv.settings_form
        _select_pos(f.symbol, symbol, account)
        _select_text(f.method, method)
        return self._run(s._on_change_method)

    def set_price_currency(self, symbol, currency, account="Default"):
        self._need("inv.set_price_currency")
        s, f = self.inv, self.inv.settings_form
        _select_pos(f.symbol, symbol, account)
        f.price_currency.setText(currency)
        return self._run(s._on_set_price_currency)

    def add_affiliated_purchase(self, symbol, date, units, note=""):
        self._need("inv.affiliated_purchase")
        s, f = self.inv, self.inv.tax_page.affiliated.form
        f.symbol.setText(symbol)
        f.date.setDate(_qdate(date))
        f.quantity.setText(str(units))
        f.note.setText(note)
        return self._run(s.tax_page.affiliated.record)

    def apply_superficial(self, realized_id):
        self._need("inv.superficial_apply")
        s = self.inv
        table = s.tax_page.superficial.table
        for r in range(table.rowCount()):
            item = table.item(r, 0)
            if item is not None and item.data(0x0100) == realized_id:     # Qt.UserRole
                table.selectRow(r)
                return self._run(s.tax_page.superficial.apply_selected)
        raise AssertionError(f"no superficial-loss row for realized id {realized_id}")

    # ----- investments: views -----

    def holdings_rows(self):
        return S.read_table(self.inv.holdings_page.table)

    def realized_rows(self):
        return S.read_table(self.inv.realized_page.table)

    def distributions_rows(self):
        self._need("inv.view.distributions")
        return S.read_table(self.inv.dist_page.table)

    def superficial_rows(self):
        self._need("inv.view.superficial_losses")
        t = self.inv.tax_page.superficial.table
        rows = S.read_table(t)
        for r, row in enumerate(rows):
            item = t.item(r, 0)
            row["realized_id"] = item.data(0x0100) if item else None
        return rows

    def held_symbols(self):
        return self.inv.held_symbols()

    def refresh(self):
        self.tab.refresh_all()

    # ----- crypto: CSV & views -----

    def c_csv_poster(self, wallet="Exchange", cash=S.CASH, report_line="Crypto \u2014 Held", method="FIFO"):
        self._need("crypto.csv_import")

        def fill(d):
            f = d.form
            _select_text(f.wallet, wallet)
            _select_text(f.cash, cash)
            _select_text(f.report_line, report_line)
            _select_text(f.method, method)
        captured = []
        self.cr.import_manager.start_csv_import = lambda poster, dialog_caption="": captured.append(poster)
        self._form_dialog("CryptoImportSettingsDialog", self.cr._on_import_csv, fill)
        assert captured, "the shell did not start an import"
        return captured[0]

    def c_holdings_rows(self):
        return S.read_table(self.cr.holdings_page.table)

    def c_realized_rows(self):
        return S.read_table(self.cr.realized_page.table)

    def held_assets(self):
        return self.cr.held_assets()


# ---------------------------------------------------------------- Simple ---

class SimpleDriver(DialogDriver):
    """Drives SimpleInvestmentsTab: slide-in cards for both halves."""
    name = "simple"
    SUPPORTS = (ALL_INV_ACTIONS | ALL_INV_VIEWS | ALL_CRYPTO_ACTIONS | ALL_CRYPTO_VIEWS)

    def __init__(self, tab, env):
        super().__init__(tab, env)
        self._owner = tab
        self._crypto_owner = tab
        self._crypto_handler_style = "simple"

    # Simple opens each form on a slide-in card (non-blocking), so a script can't
    # answer it from inside exec(): open it, fill the card, press its button.

    def _card_open(self, handler: Callable):
        handler()
        card = self.tab.cards.current()
        assert isinstance(card, ActionFormCard), f"expected a form card, found {card!r}"
        return card

    def _form_dialog(self, class_name: str, handler: Callable, fill: Callable, button: int = 0) -> Outcome:
        def drive():
            card = self._card_open(handler)
            fill(card)
            card.action_buttons[button].click()
        return self._run(drive)

    def inspect_form(self, class_name: str, handler_name: str, inspect: Callable, owner=None):
        card = self._card_open(getattr(owner or self._owner, handler_name))
        result = inspect(card)
        card._on_cancel()
        return result

    def change_method(self, symbol, method, account="Default"):
        self._need("inv.change_method")

        def fill(c):
            _select_pos(c.form.symbol, symbol, account)
            _select_text(c.form.method, method)
        return self._form_dialog("HoldingSettingsCard", self.tab._on_holding_settings, fill, button=0)

    def set_price_currency(self, symbol, currency, account="Default"):
        self._need("inv.set_price_currency")

        def fill(c):
            _select_pos(c.form.symbol, symbol, account)
            c.form.price_currency.setText(currency)
        return self._form_dialog("HoldingSettingsCard", self.tab._on_holding_settings, fill, button=1)

    # ----- investments: actions -----

    def save_account(self, name, tax_status="taxable"):
        self._need("inv.account_save")
        t = self.tab
        t.acct_name.setText(name)
        _select_text(t.acct_status, tax_status)
        return self._run(t._on_save_account)

    # ----- investments: the tax views and their actions (in the "Tax review" card) -----

    def add_affiliated_purchase(self, symbol, date, units, note=""):
        self._need("inv.affiliated_purchase")
        page = self.tab.tax_page.affiliated
        f = page.form
        f.symbol.setText(symbol)
        f.date.setDate(_qdate(date))
        f.quantity.setText(str(units))
        f.note.setText(note)
        return self._run(page.record)

    def apply_superficial(self, realized_id):
        self._need("inv.superficial_apply")
        sup = self.tab.tax_page.superficial
        table = sup.table
        for r in range(table.rowCount()):
            item = table.item(r, 0)
            if item is not None and item.data(0x0100) == realized_id:
                table.selectRow(r)
                return self._run(sup.apply_selected)
        raise AssertionError(f"no superficial-loss row for realized id {realized_id}")

    def distributions_rows(self):
        self._need("inv.view.distributions")
        return S.read_table(self.tab.dist_page.table)

    def superficial_rows(self):
        self._need("inv.view.superficial_losses")
        t = self.tab.tax_page.superficial.table
        rows = S.read_table(t)
        for r, row in enumerate(rows):
            item = t.item(r, 0)
            row["realized_id"] = item.data(0x0100) if item else None
        return rows

    # ----- investments: views -----

    def holdings_rows(self):
        return S.read_table(self.tab.holdings_page.table)

    def realized_rows(self):
        return S.read_table(self.tab.realized_page.table)

    def held_symbols(self):
        return self.tab.held_symbols()

    def refresh(self):
        self.tab.refresh()

    # ----- crypto: CSV & views -----

    def c_csv_poster(self, wallet="Exchange", cash=S.CASH, report_line="Crypto \u2014 Held", method="FIFO"):
        self._need("crypto.csv_import")

        def fill(c):
            f = c.form
            _select_text(f.wallet, wallet)
            _select_text(f.cash, cash)
            _select_text(f.report_line, report_line)
            _select_text(f.method, method)
        captured = []
        self.tab.crypto_import_manager.start_csv_import = lambda poster, dialog_caption="": captured.append(poster)
        self._form_dialog("CryptoImportSettingsCard", self.tab._c_import_csv, fill)
        assert captured, "the shell did not start an import"
        return captured[0]

    def c_holdings_rows(self):
        return S.read_table(self.tab.crypto_holdings_page.table)

    def c_realized_rows(self):
        return S.read_table(self.tab.crypto_realized_page.table)

    def held_assets(self):
        return self.tab.held_assets()


# --------------------------------------------------------- lot picker -----

def answer_lot_picker(dlg, lots):
    """Do what a person does in the lot picker: choose an order or type
    quantities, then press OK -- which is only possible when the picker
    considers the selection valid."""
    if isinstance(lots, str):
        dlg.fill(lots)
    else:
        for lot, edit in zip(dlg._lots, dlg._edits):
            q = lots.get(lot.date_acquired)
            edit.setText("" if q is None else str(q))
    ok_button = dlg.buttons.button(QDialogButtonBox.StandardButton.Ok)
    if ok_button.isEnabled():
        dlg.accept()
    else:
        dlg.reject()


# ------------------------------------------------------------- factories ---

def make_pro(gl, env) -> ProDriver:
    import investments_tab
    return ProDriver(investments_tab.InvestmentsAndCryptoTab(gl), env)


def make_simple(gl, env) -> SimpleDriver:
    import simple_investments_tab
    return SimpleDriver(simple_investments_tab.SimpleInvestmentsTab(gl), env)


FACTORIES = {"pro": make_pro, "simple": make_simple}