"""
test_setup_forms.py -- the setup forms (add holding, holding settings, brokerage
account, affiliated purchase, CSV import settings), tested directly and on
both screens.

Expected values are fixed numbers and engine messages, not "Pro equals Simple":
the forms are shared, so a bug in one would be wrong the same way on both
screens and a comparison between screens would never see it.
"""
from decimal import Decimal as D

import pytest
from PySide6.QtWidgets import QMessageBox

import investment_forms as F
import investment_support as IS
import ui_support as S
from ui_drivers import FACTORIES, _select_data, _select_pos, _select_text, _qdate

DAY1, DAY2, DAY3 = "2026-01-05", "2026-02-05", "2026-03-05"


def engine(gl):
    from investment_engine import InvestmentEngine
    return InvestmentEngine(gl)


def make_form(cls, gl, themed=False, cash_names=None):
    eng = engine(gl)
    positions = [(h.symbol, h.investment_account) for h in eng.list_holdings()]
    show = len(eng.list_investment_accounts()) > 1
    cash = cash_names if cash_names is not None else sorted(
        n for n, a in gl.accounts.items() if a.account_type == "Asset")
    return cls(eng, positions=positions, show_account=show, cash_names=cash, themed=themed)


# --------------------------------------------------------------- add holding ---

def test_add_holding_requires_a_symbol(qapp, gl):
    form = make_form(F.AddHoldingForm, gl)
    assert form.submit() == F.FormResult(F.INVALID, "Symbol is required.")
    form.symbol.setText("   ")
    assert form.submit() == F.FormResult(F.INVALID, "Symbol is required.")


def test_add_holding_uses_every_choice_made(qapp, gl):
    S.seed_investment_accounts(gl, "TFSA")
    form = make_form(F.AddHoldingForm, gl)
    form.symbol.setText(" MSFT ")
    _select_text(form.account, "TFSA")
    _select_text(form.report_line, "Investment — Mutual Funds")
    _select_text(form.method, "ACB")
    form.price_currency.setText(" usd ")
    result = form.submit()
    assert result.ok and result.message == "Holding 'MSFT' added to 'TFSA'."
    h = engine(gl).get_holding("MSFT", "TFSA")
    assert (h.cost_basis_method, h.price_currency, h.account_name) == ("ACB", "USD", "Investment: MSFT (TFSA)")


def test_add_holding_uses_a_typed_ledger_account_name_and_blank_currency_means_base(qapp, gl):
    form = make_form(F.AddHoldingForm, gl)
    form.symbol.setText("MSFT")
    form.ledger_name.setText("My Microsoft")
    assert form.submit().ok
    h = engine(gl).get_holding("MSFT", "Default")
    assert (h.account_name, h.price_currency) == ("My Microsoft", None)


def test_add_holding_refusals_carry_the_engines_words(qapp, gl):
    S.seed_holding(gl, "AAPL")
    form = make_form(F.AddHoldingForm, gl)
    form.symbol.setText("AAPL")
    assert form.submit() == F.FormResult(F.REFUSED, "Holding 'AAPL' already exists in 'Default'.")
    form.symbol.setText("NEW")
    form.price_currency.setText("dollars")
    assert form.submit() == F.FormResult(F.REFUSED, "'dollars' is not a valid 3-letter currency code.")


def test_add_holding_reset_clears_what_was_typed_and_keeps_the_choices(qapp, gl):
    form = make_form(F.AddHoldingForm, gl)
    form.symbol.setText("MSFT")
    form.ledger_name.setText("x")
    form.price_currency.setText("USD")
    _select_text(form.method, "ACB")
    form.reset()
    assert (form.symbol.text(), form.ledger_name.text(), form.price_currency.text()) == ("", "", "")
    assert form.method.currentText() == "ACB"


def test_account_pickers_follow_the_accounts_and_keep_the_choice(qapp, gl):
    S.seed_investment_accounts(gl, "TFSA")
    form = make_form(F.AddHoldingForm, gl)
    assert [form.account.itemText(i) for i in range(form.account.count())] == ["Default", "TFSA"]
    form.account.setCurrentText("TFSA")
    form.set_account_names(["Default", "TFSA", "RRSP"])
    assert form.account.currentText() == "TFSA" and form.account.count() == 3


# ----------------------------------------------------------- holding settings ---

def test_holding_settings_show_the_selected_holdings_current_values(qapp, gl):
    S.seed_holding(gl, "AAPL", method="FIFO")
    S.seed_holding(gl, "MSFT", method="ACB", price_currency="USD")
    form = make_form(F.HoldingSettingsForm, gl)
    _select_pos(form.symbol, "MSFT", "Default")
    assert (form.method.currentText(), form.price_currency.text()) == ("ACB", "USD")
    _select_pos(form.symbol, "AAPL", "Default")
    assert (form.method.currentText(), form.price_currency.text()) == ("FIFO", "")


def test_changing_a_method_asks_first_and_changes_nothing_until_confirmed(qapp, gl):
    eng = S.seed_holding(gl, "AAPL", method="FIFO")
    assert eng.buy("AAPL", DAY1, D(10), D(10), S.CASH)[0] and eng.buy("AAPL", DAY2, D(10), D(20), S.CASH)[0]
    form = make_form(F.HoldingSettingsForm, gl)
    _select_text(form.method, "ACB")
    ask = form.submit_method()
    assert ask.outcome == F.CONFIRM and ask.title == "Change cost basis method?"
    assert ask.message == ("Change AAPL from FIFO to ACB?\n\n"
                           "Its 2 open lots will be merged into one lot at their average cost. Total cost basis is "
                           "preserved, but individual lot dates and costs are discarded, and Undo can't reverse "
                           "this.\n\nSales already recorded are not affected.")
    assert eng.get_holding("AAPL").cost_basis_method == "FIFO" and len(eng.get_open_lots("AAPL")) == 2
    done = form.submit_method(confirmed=True)
    assert done.ok
    assert eng.get_holding("AAPL").cost_basis_method == "ACB" and len(eng.get_open_lots("AAPL")) == 1


def test_the_question_has_no_merge_warning_when_there_is_nothing_to_merge(qapp, gl):
    S.seed_holding(gl, "AAPL", method="ACB")
    form = make_form(F.HoldingSettingsForm, gl)
    _select_text(form.method, "FIFO")
    assert form.submit_method().message == "Change AAPL from ACB to FIFO?\n\nSales already recorded are not affected."


def test_choosing_the_method_it_already_has_is_no_change_not_an_error(qapp, gl):
    S.seed_holding(gl, "AAPL", method="FIFO")
    form = make_form(F.HoldingSettingsForm, gl)
    assert form.submit_method() == F.FormResult(F.NO_CHANGE, "'AAPL' already uses FIFO.")


def test_holding_settings_with_no_holding_or_a_vanished_one(qapp, gl):
    assert make_form(F.HoldingSettingsForm, gl).submit_method() == F.FormResult(F.REFUSED, F.NO_HOLDING)
    assert make_form(F.HoldingSettingsForm, gl).submit_currency() == F.FormResult(F.REFUSED, F.NO_HOLDING)
    S.seed_holding(gl, "AAPL")
    form = make_form(F.HoldingSettingsForm, gl)
    form.set_positions([("GONE", "Default")], False)        # a position the engine doesn't know
    assert form.submit_method() == F.FormResult(F.REFUSED, "'GONE' was not found.")


def test_price_currency_is_set_cleared_and_validated(qapp, gl):
    eng = S.seed_holding(gl, "AAPL")
    form = make_form(F.HoldingSettingsForm, gl)
    form.price_currency.setText("usd")
    assert form.submit_currency() == F.FormResult(F.OK, "'AAPL' prices are now quoted in USD.")
    assert eng.get_holding("AAPL").price_currency == "USD"
    form.price_currency.setText("")
    assert form.submit_currency() == F.FormResult(F.OK, "'AAPL' prices are now quoted in CAD (base).")
    assert eng.get_holding("AAPL").price_currency is None
    form.price_currency.setText("dollars")
    assert form.submit_currency() == F.FormResult(F.REFUSED, "'dollars' is not a valid 3-letter currency code.")


def test_holding_settings_are_not_cleared_by_reset(qapp, gl):
    S.seed_holding(gl, "AAPL", price_currency="USD")
    form = make_form(F.HoldingSettingsForm, gl)
    form.reset()
    assert form.price_currency.text() == "USD"


# ---------------------------------------------------------- brokerage account ---

class FakeAccountEngine:
    """Records what the account logic does, so it can be checked with no ledger."""
    def __init__(self, accounts=None):
        self.accounts = dict(accounts or {})
        self.calls = []

    def get_investment_account(self, name):
        from types import SimpleNamespace
        status = self.accounts.get(name)
        return None if status is None else SimpleNamespace(name=name, tax_status=status)

    def add_investment_account(self, name, status):
        self.calls.append(("add", name, status))
        return True, "added"

    def set_investment_account_tax_status(self, name, status):
        self.calls.append(("status", name, status))
        return True, "changed"


def test_saving_an_account_needs_a_name():
    assert IS.save_brokerage_account(FakeAccountEngine(), "  ", "taxable") == IS.FormResult(
        IS.INVALID, "Account name is required.")


def test_a_new_account_is_added_without_asking():
    eng = FakeAccountEngine()
    assert IS.save_brokerage_account(eng, " RRSP ", "sheltered") == IS.FormResult(IS.OK, "added")
    assert eng.calls == [("add", "RRSP", "sheltered")]


def test_the_same_status_is_no_change():
    eng = FakeAccountEngine({"TFSA": "sheltered"})
    assert IS.save_brokerage_account(eng, "TFSA", "sheltered") == IS.FormResult(
        IS.NO_CHANGE, "'TFSA' is already sheltered.")
    assert eng.calls == []


def test_a_status_change_asks_first_and_touches_nothing_until_confirmed():
    eng = FakeAccountEngine({"TFSA": "sheltered"})
    ask = IS.save_brokerage_account(eng, "TFSA", "taxable")
    assert ask == IS.FormResult(
        IS.CONFIRM,
        "Change 'TFSA' from sheltered to taxable?\n\nThis changes how its gains are reported. No recorded "
        "transactions, lots or cost basis are affected.", "Change tax status?")
    assert eng.calls == []
    assert IS.save_brokerage_account(eng, "TFSA", "taxable", confirmed=True) == IS.FormResult(IS.OK, "changed")
    assert eng.calls == [("status", "TFSA", "taxable")]


def test_run_with_confirmation_asks_once_and_only_acts_on_yes():
    eng = FakeAccountEngine({"TFSA": "sheltered"})
    asked = []
    action = lambda confirmed: IS.save_brokerage_account(eng, "TFSA", "taxable", confirmed)

    def no(title, text):
        asked.append((title, text))
        return False
    assert IS.run_with_confirmation(action, no) == IS.FormResult(IS.CANCELLED)
    assert eng.calls == [] and [t for t, _ in asked] == ["Change tax status?"]

    result = IS.run_with_confirmation(action, lambda t, x: True)
    assert result.ok and eng.calls == [("status", "TFSA", "taxable")]


def test_run_with_confirmation_does_not_ask_when_nothing_needs_asking():
    eng = FakeAccountEngine()
    asked = []
    result = IS.run_with_confirmation(lambda c: IS.save_brokerage_account(eng, "New", "taxable", c),
                                      lambda t, x: asked.append(t) or True)
    assert result.ok and asked == []


def test_the_account_form_follows_the_same_rules_on_a_real_engine(qapp, gl):
    form = make_form(F.BrokerageAccountForm, gl)
    form.name.setText("RRSP")
    _select_text(form.status, "sheltered")
    assert form.submit().ok
    assert engine(gl).get_investment_account("RRSP").tax_status == "sheltered"
    _select_text(form.status, "taxable")
    assert form.submit().outcome == F.CONFIRM
    assert engine(gl).get_investment_account("RRSP").tax_status == "sheltered"
    assert form.submit(confirmed=True).ok
    assert engine(gl).get_investment_account("RRSP").tax_status == "taxable"
    form.reset()
    assert form.name.text() == ""


# ------------------------------------------------------ affiliated purchase ---

def test_affiliated_purchase_records_with_its_note_and_clears_what_was_typed(qapp, gl):
    form = make_form(F.AffiliatedPurchaseForm, gl)
    form.symbol.setText("AAPL")
    form.date.setDate(_qdate(DAY2))
    form.quantity.setText("5")
    form.note.setText("spouse")
    result = form.submit()
    assert result == F.FormResult(F.OK, "Recorded 5 AAPL acquired by an affiliated person on 2026-02-05.")
    assert engine(gl).list_affiliated_acquisitions() == [
        {"id": 1, "symbol": "AAPL", "date": DAY2, "quantity": D(5), "note": "spouse"}]
    form.reset()
    assert (form.symbol.text(), form.quantity.text(), form.note.text()) == ("", "", "")
    assert form.date.date().toString("yyyy-MM-dd") == DAY2


def test_affiliated_purchase_checks_before_recording(qapp, gl):
    form = make_form(F.AffiliatedPurchaseForm, gl)
    form.symbol.setText("AAPL")
    form.quantity.setText("many")
    assert form.submit() == F.FormResult(F.INVALID, "Units must be a number.")
    form.quantity.setText("5")
    form.symbol.setText("")
    assert form.submit() == F.FormResult(F.REFUSED, "Symbol is required.")
    assert engine(gl).list_affiliated_acquisitions() == []


# --------------------------------------------------------- CSV import settings ---

def test_import_settings_are_returned_as_chosen(qapp, gl):
    S.seed_investment_accounts(gl, "TFSA")
    form = make_form(F.ImportSettingsForm, gl)
    assert form.submit().ok
    _select_text(form.account, "TFSA")
    _select_text(form.cash, S.CASH)
    _select_text(form.report_line, "Investment — Bonds")
    _select_text(form.method, "ACB")
    _select_data(form.dividend_type, "dividend_non_eligible")
    assert form.settings() == F.ImportSettings("TFSA", S.CASH, "Investment — Bonds", "ACB", "dividend_non_eligible")


def test_import_offers_exactly_the_dividend_types_that_make_sense_for_a_csv(qapp, gl):
    form = make_form(F.ImportSettingsForm, gl)
    assert [form.dividend_type.itemData(i) for i in range(form.dividend_type.count())] == [
        "dividend", "dividend_eligible", "dividend_non_eligible", "foreign_income"]


def test_import_without_a_cash_or_brokerage_account_says_which(qapp, gl):
    no_cash = make_form(F.ImportSettingsForm, gl, cash_names=[])
    assert no_cash.submit() == F.FormResult(F.REFUSED, "Add a cash/asset account first.", "No cash account")
    no_brokerage = make_form(F.ImportSettingsForm, gl)
    no_brokerage.set_account_names([])
    assert no_brokerage.submit() == F.FormResult(F.REFUSED, "Add a brokerage account first.", "No brokerage account")


def test_import_settings_make_no_engine_call(qapp, gl):
    before = S.ledger_state(gl)
    form = make_form(F.ImportSettingsForm, gl)
    assert form.submit().ok
    assert S.ledger_state(gl) == before


# ------------------------------------------------------- the same, on screens ---

@pytest.fixture(params=["pro", "simple"])
def shell(request, gl, ui_env):
    return FACTORIES[request.param](gl, ui_env)


def test_declining_a_tax_status_change_leaves_it_and_shows_the_question(gl, ui_env, shell):
    assert shell.save_account("RRSP", "sheltered").ok
    ui_env.messages.question_answer = QMessageBox.StandardButton.No
    mark = ui_env.messages.mark()
    shell.save_account("RRSP", "taxable")
    questions = [r for r in ui_env.messages.since(mark) if r.kind == "question"]
    assert [(q.title, q.text) for q in questions] == [(
        "Change tax status?",
        "Change 'RRSP' from sheltered to taxable?\n\nThis changes how its gains are reported. No recorded "
        "transactions, lots or cost basis are affected.")]
    assert engine(gl).get_investment_account("RRSP").tax_status == "sheltered"


def test_saving_an_account_with_the_status_it_has_says_so_on_both_screens(gl, ui_env, shell):
    assert shell.save_account("RRSP", "sheltered").ok
    out = shell.save_account("RRSP", "sheltered")
    assert out.ok and [i.split(":")[0] for i in out.infos][-1] == "No change"
    assert out.infos[-1] == "No change: 'RRSP' is already sheltered."


def test_saving_an_account_needs_a_name_on_both_screens(gl, ui_env, shell):
    out = shell.save_account("", "taxable")
    assert not out.ok and out.problems == ["Invalid input: Account name is required."]


def test_a_new_account_clears_the_name_box_on_both_screens(gl, ui_env, shell):
    assert shell.save_account("RRSP", "sheltered").ok
    name_box = shell.inv.account_form.name if shell.name == "pro" else shell.tab.acct_name
    assert name_box.text() == ""


def test_pro_declining_a_method_change_changes_nothing_and_accepting_merges(gl, ui_env):
    eng = S.seed_holding(gl, "AAPL", method="FIFO")
    assert eng.buy("AAPL", DAY1, D(10), D(10), S.CASH)[0] and eng.buy("AAPL", DAY2, D(10), D(20), S.CASH)[0]
    pro = FACTORIES["pro"](gl, ui_env)
    ui_env.messages.question_answer = QMessageBox.StandardButton.No
    pro.change_method("AAPL", "ACB")
    assert eng.get_holding("AAPL").cost_basis_method == "FIFO" and len(eng.get_open_lots("AAPL")) == 2
    ui_env.messages.question_answer = QMessageBox.StandardButton.Yes
    assert pro.change_method("AAPL", "ACB").ok
    assert eng.get_holding("AAPL").cost_basis_method == "ACB" and len(eng.get_open_lots("AAPL")) == 1


def test_pro_choosing_the_current_method_says_so_politely(gl, ui_env):
    S.seed_holding(gl, "AAPL", method="FIFO")
    pro = FACTORIES["pro"](gl, ui_env)
    out = pro.change_method("AAPL", "FIFO")
    assert out.ok and out.infos == ["No change: 'AAPL' already uses FIFO."]


def test_pro_add_holding_dialog_opens_fresh_each_time(gl, ui_env):
    pro = FACTORIES["pro"](gl, ui_env)
    assert pro.add_holding("MSFT", price_currency="USD").ok
    seen = {}

    def script(dlg):
        f = dlg.form
        seen["typed"] = (f.symbol.text(), f.ledger_name.text(), f.price_currency.text())
        dlg.reject()
    ui_env.dialogs.register("AddHoldingDialog", script)
    pro.inv._on_add_holding()
    assert seen["typed"] == ("", "", "")


def test_pro_affiliated_form_starts_fresh_after_a_success(gl, ui_env):
    S.seed_holding(gl, "AAPL")
    pro = FACTORIES["pro"](gl, ui_env)
    assert pro.add_affiliated_purchase("AAPL", DAY1, 5, note="spouse").ok
    a = pro.inv.tax_page.affiliated.form
    assert (a.symbol.text(), a.quantity.text(), a.note.text()) == ("", "", "")


# ---- the settings that go with an import, and the pickers, on both screens ----

def _clean_up(shell):
    """A refusal leaves a form open (a dialog is closed by its script; a card stays): close it."""
    if shell.name == "simple":
        shell.tab.cards.clear()


@pytest.mark.parametrize("missing,title,text", [
    ("cash", "No cash account", "Add a cash/asset account first."),
    ("account", "No brokerage account", "Add a brokerage account first."),
])
def test_an_import_that_cannot_go_ahead_says_why_and_never_starts(gl, ui_env, shell, missing, title, text):
    started = []
    owner = shell.inv if shell.name == "pro" else shell.tab
    owner.import_manager.start_csv_import = lambda *a, **k: started.append(shell.name)
    out = shell._form_dialog("InvestmentImportSettingsDialog", owner._on_import_csv,
                             lambda d: getattr(d.form, missing).clear())
    _clean_up(shell)
    assert out.problems == [f"{title}: {text}"]
    assert started == []


def test_the_pickers_include_an_account_added_after_the_screen_opened(gl, ui_env, shell):
    assert shell.save_account("RRSP", "sheltered").ok
    accounts = lambda host: [host.form.account.itemText(i) for i in range(host.form.account.count())]
    assert "RRSP" in shell.inspect_form("InvestmentImportSettingsDialog", "_on_import_csv", accounts)
    assert shell.add_holding("MSFT", account="RRSP").ok
    assert shell.add_holding("MSFT2", account="RRSP", price_currency="USD").ok


def test_the_import_settings_form_is_the_shared_one_with_themed_combos_on_simple_only(gl, ui_env, shell):
    from PySide6.QtWidgets import QComboBox
    from themed_combo import ThemedComboBox
    S.seed_investment_accounts(gl, "TFSA")
    shell.refresh()
    seen = shell.inspect_form("InvestmentImportSettingsDialog", "_on_import_csv", lambda host: (
        type(host.form), all(isinstance(c, ThemedComboBox) for c in host.form._combos),
        all(type(c) is QComboBox for c in host.form._combos),
        [host.form.account.itemText(i) for i in range(host.form.account.count())]))
    assert seen == (F.ImportSettingsForm, shell.name == "simple", shell.name == "pro", ["Default", "TFSA"])
