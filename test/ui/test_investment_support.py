"""
test_investment_support.py -- the shared, Qt-free module both screens call.

Three kinds of check:
  * the module itself (helpers, routing of CSV rows to engine calls, wording);
  * that it really has no Qt in it;
  * that both screens use THESE functions rather than private copies, so a
    copy creeping back in fails here.
"""
import subprocess
import sys
from decimal import Decimal as D
from types import SimpleNamespace

import pytest

import investment_support as IS
import portfolio_valuation as PV
import ui_support as S

DASH = "\u2014"


# ------------------------------------------------------------- no Qt here ---

def test_the_shared_module_does_not_import_qt():
    code = ("import sys, investment_support; "
            "sys.exit(1 if any(m.startswith(('PySide6', 'PyQt5', 'PySide')) for m in sys.modules) else 0)")
    import os
    import conftest
    root = str(conftest.ROOT)
    env = dict(os.environ, PYTHONPATH=os.pathsep.join([root, os.environ.get("PYTHONPATH", "")]))
    result = subprocess.run([sys.executable, "-c", code], env=env, cwd=root, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


# ------------------------------------------- both screens share the helpers ---

SHARED_NAMES = {
    "_decimal_from_field": "decimal_from_field",
    "_fmt_qty": "fmt_qty",
    "_report_lines_for": "report_lines_for",
}


@pytest.mark.parametrize("module_name", ["investments_tab", "simple_investments_tab"])
def test_screens_use_the_shared_helpers_not_copies(qapp, module_name):
    module = __import__(module_name)
    for local, shared in SHARED_NAMES.items():
        if hasattr(module, local):          # a screen needn't carry every alias, but one it carries is the shared one
            assert getattr(module, local) is getattr(IS, shared), f"{module_name}.{local} is a private copy"
    assert module.build_investment_poster is IS.build_investment_poster
    assert module.build_crypto_poster is IS.build_crypto_poster


def test_pro_uses_the_shared_valuation_wording(qapp):
    import investments_tab
    assert investments_tab._valuation_total_text is IS.valuation_total_text
    assert investments_tab.valuation_cells is IS.valuation_cells


# ------------------------------------------------------------------ helpers ---

@pytest.mark.parametrize("text,expected", [("12", D("12")), (" 1,234.50 ", D("1234.50")), ("-3", D("-3")),
                                           ("0.000001", D("0.000001"))])
def test_decimal_from_field_accepts_typed_numbers(text, expected):
    assert IS.decimal_from_field(text, "Qty") == expected


@pytest.mark.parametrize("text,message", [("", "Qty is required."), ("   ", "Qty is required."), (None, "Qty is required."),
                                          ("abc", "Qty must be a number."), ("1.2.3", "Qty must be a number.")])
def test_decimal_from_field_names_the_field_in_its_error(text, message):
    with pytest.raises(ValueError, match=message.replace(".", r"\.")):
        IS.decimal_from_field(text, "Qty")


@pytest.mark.parametrize("value,expected", [(D("12.00"), "12"), (D("0.50"), "0.5"), (D("1E+3"), "1000"),
                                            (D("0"), "0"), (D("-0.0"), "0"), (D("0.00000001"), "0.00000001")])
def test_fmt_qty_has_no_trailing_zeros_or_exponent(value, expected):
    assert IS.fmt_qty(value) == expected


def test_report_lines_for_matches_the_ledgers_metadata():
    from ledger import REPORT_LINE_METADATA
    for sub in ("Investments", "Digital Assets"):
        expected = [rl for rl, (t, s) in REPORT_LINE_METADATA.items() if t == "Asset" and s == sub]
        assert IS.report_lines_for(sub) == expected and expected
    assert IS.report_lines_for("No Such Subcategory") == []


# ----------------------------------------------------------- poster wording ---

def test_poster_messages_have_no_defaults():
    with pytest.raises(TypeError):
        IS.InvestmentPosterMessages()
    with pytest.raises(TypeError):
        IS.CryptoPosterMessages()


# -------------------------------------------- poster routing, no ledger at all ---

class RecordingEngine:
    """Records the engine calls a poster makes, so routing can be checked with
    no ledger, no Qt, and nothing that can fail for another reason."""
    def __init__(self, holdings=None):
        self.calls = []
        self.holdings = dict(holdings or {})      # (symbol, account) -> method

    def default_ledger_account_name(self, symbol, account):
        return f"Inv:{symbol}@{account}"

    def get_holding(self, symbol, account):
        method = self.holdings.get((symbol, account))
        return None if method is None else SimpleNamespace(cost_basis_method=method)

    def add_holding(self, *args, **kwargs):
        self.calls.append(("add_holding", args, kwargs))
        self.holdings[(args[0], kwargs.get("investment_account", args[1] if len(args) > 1 else None))] = \
            kwargs.get("cost_basis_method")
        return True, "added"

    def __getattr__(self, name):
        def call(*args, **kwargs):
            self.calls.append((name, args, kwargs))
            return True, name
        return call


MSG = IS.InvestmentPosterMessages(specific_lots_sell="[{symbol}] use the thing")
CMSG = IS.CryptoPosterMessages(transfer_rows="[transfer] use the other thing")


def _inv_poster(engine, **over):
    kw = dict(brokerage="TFSA", cash_account="Cash", report_line="Inv Line", method="ACB",
              dividend_type="dividend_eligible", messages=MSG)
    kw.update(over)
    return IS.build_investment_poster(engine, **kw)


def test_investment_rows_route_to_the_right_engine_call():
    eng = RecordingEngine(holdings={("AAA", "TFSA"): "FIFO"})
    poster = _inv_poster(eng)
    rows = [
        S.csv_row("buy", "AAA", "2026-01-01", quantity=2, price=3, fee=1),
        S.csv_row("sell", "AAA", "2026-01-02", quantity=1, price=4, fee="0.5"),
        S.csv_row("dividend", "AAA", "2026-01-03", price=5, withholding="0.5"),
        S.csv_row("interest", "AAA", "2026-01-04", price=6),
        S.csv_row("capital_gain_distribution", "AAA", "2026-01-05", price=7),
        S.csv_row("roc", "AAA", "2026-01-06", price=8),
        S.csv_row("drip", "AAA", "2026-01-07", amount=9, quantity="0.5", withholding="0.1"),
        S.csv_row("split", "AAA", "2026-01-08", split_new=2, split_old=1),
    ]
    assert all(poster(r) == (True, r_name) for r, r_name in zip(rows, [
        "buy", "sell", "record_distribution", "record_distribution", "record_distribution",
        "record_return_of_capital", "record_dividend_reinvestment", "record_stock_split"]))
    names = [c[0] for c in eng.calls]
    assert names == ["buy", "sell", "record_distribution", "record_distribution", "record_distribution",
                     "record_return_of_capital", "record_dividend_reinvestment", "record_stock_split"]
    kinds = [c[2].get("dist_type") for c in eng.calls if c[0] == "record_distribution"]
    assert kinds == ["dividend_eligible", "interest", "capital_gain_distribution"]
    assert all(c[2]["investment_account"] == "TFSA" for c in eng.calls)       # every call names the account
    assert eng.calls[0][1] == ("AAA", "2026-01-01", D(2), D(3), "Cash") and eng.calls[0][2]["fees"] == D(1)


def test_new_symbols_are_added_with_the_chosen_line_method_and_account():
    eng = RecordingEngine()
    assert _inv_poster(eng)(S.csv_row("buy", "NEW", "2026-01-01", quantity=1, price=1)) == (True, "buy")
    name, args, kwargs = eng.calls[0]
    assert name == "add_holding"
    assert args == ("NEW", "Inv:NEW@TFSA", "Inv Line")
    assert kwargs == {"cost_basis_method": "ACB", "investment_account": "TFSA"}


def test_a_split_never_creates_a_holding():
    eng = RecordingEngine()
    _inv_poster(eng)(S.csv_row("split", "NEW", "2026-01-01", split_new=2, split_old=1))
    assert [c[0] for c in eng.calls] == ["record_stock_split"]


def test_specific_lot_sell_uses_the_screens_own_sentence():
    eng = RecordingEngine(holdings={("SPEC", "TFSA"): "SPECIFIC"})
    ok, msg = _inv_poster(eng)(S.csv_row("sell", "SPEC", "2026-01-01", quantity=1, price=1))
    assert (ok, msg) == (False, "[SPEC] use the thing")
    assert eng.calls == []                                                    # nothing was sold


@pytest.mark.parametrize("action", ["staking", "reward", "airdrop"])
def test_crypto_only_actions_are_refused_for_investments(action):
    eng = RecordingEngine()
    ok, msg = _inv_poster(eng)(S.csv_row(action, "AAA", "2026-01-01", quantity=1, price=1))
    assert (ok, msg) == (False, f"'{action}' rows aren't supported for investment CSV import (crypto only).")
    assert eng.calls == []


def test_unknown_investment_action_is_refused_after_the_holding_exists():
    eng = RecordingEngine(holdings={("AAA", "TFSA"): "FIFO"})
    assert _inv_poster(eng)(S.csv_row("netting", "AAA", "2026-01-01")) == (
        False, "'netting' rows aren't supported for investment CSV import yet.")


def test_a_failed_add_holding_stops_the_row():
    class Failing(RecordingEngine):
        def add_holding(self, *a, **k):
            return False, "no such report line"
    eng = Failing()
    assert _inv_poster(eng)(S.csv_row("buy", "NEW", "2026-01-01", quantity=1, price=1)) == (False, "no such report line")
    assert eng.calls == []


class RecordingCrypto(RecordingEngine):
    def add_holding(self, *args, **kwargs):
        self.calls.append(("add_holding", args, kwargs))
        self.holdings[(args[0], args[1])] = kwargs.get("cost_basis_method")
        return True, "added"


def _crypto_poster(engine):
    return IS.build_crypto_poster(engine, wallet="Cold", cash_account="Cash", report_line="Crypto Line",
                                  method="FIFO", messages=CMSG)


def test_crypto_rows_route_and_new_assets_get_a_wallet_named_account():
    eng = RecordingCrypto()
    poster = _crypto_poster(eng)
    assert poster(S.csv_row("buy", "BTC", "2026-01-01", quantity=1, price=2, fee=3))[0]
    assert poster(S.csv_row("sell", "BTC", "2026-01-02", quantity=1, price=2))[0]
    assert poster(S.csv_row("airdrop", "BTC", "2026-01-03", quantity="0.5", price=9))[0]
    names = [c[0] for c in eng.calls]
    assert names == ["add_holding", "buy", "sell", "record_staking_reward"]
    assert eng.calls[0][1] == ("BTC", "Cold", "Crypto: BTC (Cold)", "Crypto Line")
    assert eng.calls[0][2] == {"cost_basis_method": "FIFO"}
    assert eng.calls[3][2] == {"kind": "airdrop"}
    assert eng.calls[3][1] == ("BTC", "Cold", "2026-01-03", D("0.5"), D(9))


def test_crypto_refusals_and_the_screens_transfer_sentence():
    eng = RecordingCrypto()
    poster = _crypto_poster(eng)
    for action in ("transfer_in", "transfer_out"):
        assert poster(S.csv_row(action, "BTC", "2026-01-01", quantity=1)) == (False, "[transfer] use the other thing")
    for action in ("drip", "split", "interest", "roc", "capital_gain_distribution"):
        assert poster(S.csv_row(action, "BTC", "2026-01-01", quantity=1)) == (
            False, f"'{action}' rows aren't supported for crypto CSV import.")
    assert poster(S.csv_row("netting", "BTC", "2026-01-01", quantity=1)) == (
        False, "'netting' rows aren't supported for crypto CSV import yet.")
    assert [c[0] for c in eng.calls] == ["add_holding"]       # only the unknown-action row got as far as creating one


# ------------------------------------------------------ valuation wording ---

def _vrow(**kw):
    base = dict(status=PV.OK, price=D("12"), price_date="2026-11-16", price_currency=None,
                price_currency_source=None, stale=False, stale_days=2, quantity_held=D("10"),
                fx_rate=D("1"), market_value=D("120.00"), unrealized_gain=D("20.00"), unrealized_pct=D("20.00"))
    base.update(kw)
    return base


def test_valuation_cells_for_a_gain_a_loss_and_flat():
    gain = IS.valuation_cells(_vrow(), "CAD")
    assert [c.text for c in gain] == ["12", "2026-11-16", "120.00", "20.00", "20.00%"]
    assert gain.unrealized.tone == gain.unrealized_pct.tone == IS.TONE_GAIN
    loss = IS.valuation_cells(_vrow(unrealized_gain=D("-5.00"), unrealized_pct=D("-4.00")), "CAD")
    assert loss.unrealized.tone == loss.unrealized_pct.tone == IS.TONE_LOSS
    flat = IS.valuation_cells(_vrow(unrealized_gain=D("0.00"), unrealized_pct=D("0.00")), "CAD")
    assert flat.unrealized.tone is None


def test_only_a_fully_valued_row_gets_a_gain_colour():
    closed = IS.valuation_cells(_vrow(status=PV.CLOSED, unrealized_gain=D("-5.00")), "CAD")
    assert closed.unrealized.tone is None


def test_valuation_cells_explain_a_foreign_quote_and_stale_price():
    cells = IS.valuation_cells(_vrow(price_currency="USD", price_currency_source="price", fx_rate=D("1.37"),
                                     market_value=D("164.40"), stale=True, stale_days=9), "CAD")
    assert cells.price == IS.Cell("12 USD", "Quoted in USD (recorded with the price).", None)
    assert cells.price_date == IS.Cell("2026-11-16", "This price is 9 days old.", IS.TONE_STALE)
    assert cells.market_value.tooltip == "10 x 12 USD x 1.37 = 164.40 CAD"


def test_valuation_cells_when_nothing_can_be_valued():
    nothing = IS.valuation_cells(_vrow(status=PV.NO_PRICE, price=None, price_date=None, market_value=None,
                                       unrealized_gain=None, unrealized_pct=None), "CAD")
    assert [c.text for c in nothing] == [DASH] * 5
    assert "import prices" in nothing.market_value.tooltip
    no_rate = IS.valuation_cells(_vrow(status=PV.NO_FX_RATE, price_currency="EUR", price_currency_source="price",
                                       fx_rate=None, market_value=None, unrealized_gain=None, unrealized_pct=None),
                                 "CAD")
    assert no_rate.market_value.tooltip == "No EUR->CAD exchange rate on file, so this can't be converted."
