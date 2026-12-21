"""
test_investments_ui.py -- behaviour of the Investments and Crypto screens.

Most scenarios run against BOTH shells (Pro, Simple) through the drivers in
ui_drivers.py, so "the same action gives the same result" is checked, not
assumed. A scenario that needs something one shell does not offer is skipped
for that shell with a "GAP:" reason; `pytest -rs` lists them.

What these tests do and don't prove
  * They drive the real tab classes, real engines and a real GeneralLedger on a
    real SQLCipher file (in a temp folder, with a throwaway key).
  * Qt runs on the offscreen platform. Nothing here checks how anything looks,
    colours, spacing, or Windows rendering.
  * Message boxes and modal dialogs are replaced by recorders and scripts.
  * They do not touch your real database, your real settings or the network.
  * File/column-mapping dialogs and the background import thread are not run;
    the CSV tests call the poster function each shell would hand to the
    importer, which is where the posting logic lives.
"""
from decimal import Decimal as D

import pytest
from PySide6.QtWidgets import QMessageBox

import ui_support as S
from ui_drivers import FACTORIES

DAY1, DAY2, DAY3 = "2026-01-05", "2026-02-05", "2026-03-05"


# -------------------------------------------------------------- fixtures ---

@pytest.fixture(params=["pro", "simple"])
def make_shell(request, gl, ui_env):
    """Call it AFTER seeding the ledger through the engine; it builds the tab."""
    def make():
        return FACTORIES[request.param](gl, ui_env)
    make.kind = request.param
    return make


@pytest.fixture
def make_pro(gl, ui_env):
    return lambda: FACTORIES["pro"](gl, ui_env)


@pytest.fixture
def make_simple(gl, ui_env):
    return lambda: FACTORIES["simple"](gl, ui_env)


def need(shell, capability):
    if capability not in shell.SUPPORTS:
        pytest.skip(f"GAP: {shell.name} shell has no {capability}")


def inv_engine(gl):
    from investment_engine import InvestmentEngine
    return InvestmentEngine(gl)


def crypto_engine(gl):
    from crypto_engine import CryptoEngine
    return CryptoEngine(gl)


def holding_row(shell, symbol, account=None):
    rows = [r for r in shell.holdings_rows()
            if r["symbol"] == symbol and (account is None or r.get("account") == account)]
    assert len(rows) == 1, f"expected one {symbol} row, found {rows}"
    return rows[0]


# ------------------------------------------------------- opening / refresh ---

def test_opens_empty_and_refreshes(make_shell):
    sh = make_shell()
    assert sh.holdings_rows() == []
    assert sh.realized_rows() == []
    assert sh.held_symbols() == []
    sh.refresh()
    sh.refresh()
    assert sh.holdings_rows() == []


def test_existing_holdings_appear_on_open(gl, make_shell):
    S.seed_holding(gl, "AAPL")
    sh = make_shell()
    assert [r["symbol"] for r in sh.holdings_rows()] == ["AAPL"]
    assert sh.held_symbols() == ["AAPL"]


def test_refresh_is_stable(gl, make_shell):
    S.seed_holding(gl, "AAPL")
    sh = make_shell()
    assert sh.buy("AAPL", DAY1, 10, 100).ok
    before = sh.holdings_rows()
    sh.refresh()
    sh.refresh()
    assert sh.holdings_rows() == before


# -------------------------------------------------------------- buy / sell ---

def test_buy_updates_holdings_and_notifies(gl, make_shell):
    S.seed_holding(gl, "AAPL")
    sh = make_shell()
    out = sh.buy("AAPL", DAY1, 10, 100, fees=5)
    assert out.ok, out.problems
    row = holding_row(sh, "AAPL")
    assert S.money(row["qty_held"]) == D(10)
    assert S.money(row["cost_basis"]) == D("1005.00")          # fees are folded into cost
    assert sh.data_modified_count == 1
    assert inv_engine(gl).get_quantity_held("AAPL") == D(10)


def test_buy_with_a_bad_number_is_refused_and_changes_nothing(gl, make_shell):
    S.seed_holding(gl, "AAPL")
    sh = make_shell()
    out = sh.buy("AAPL", DAY1, "abc", 100)
    assert not out.ok
    assert inv_engine(gl).get_quantity_held("AAPL") == D(0)
    assert sh.data_modified_count == 0


def test_sell_fifo_records_realized_gain(gl, make_shell):
    S.seed_holding(gl, "AAPL")
    sh = make_shell()
    assert sh.buy("AAPL", DAY1, 10, 10).ok
    assert sh.buy("AAPL", DAY2, 10, 20).ok
    out = sh.sell("AAPL", DAY3, 5, 30)
    assert out.ok, out.problems
    realized = sh.realized_rows()
    assert len(realized) == 1
    assert S.money(realized[0]["realized_gain"]) == D("100.00")      # 5 x (30 - 10): oldest lot first
    row = holding_row(sh, "AAPL")
    assert S.money(row["qty_held"]) == D(15)
    assert S.money(row["cost_basis"]) == D("250.00")                 # 5 x 10 + 10 x 20


def test_selling_more_than_held_is_refused(gl, make_shell):
    S.seed_holding(gl, "AAPL")
    sh = make_shell()
    assert sh.buy("AAPL", DAY1, 10, 10).ok
    before = sh.data_modified_count
    out = sh.sell("AAPL", DAY2, 99, 30)
    assert not out.ok
    assert sh.realized_rows() == []
    assert S.money(holding_row(sh, "AAPL")["qty_held"]) == D(10)
    assert sh.data_modified_count == before


def test_sell_specific_lots_uses_the_chosen_lot(gl, make_shell):
    S.seed_holding(gl, "AAPL", method="SPECIFIC")
    sh = make_shell()
    need(sh, "inv.sell_specific_lots")
    assert sh.buy("AAPL", DAY1, 10, 10).ok
    assert sh.buy("AAPL", DAY2, 10, 20).ok
    out = sh.sell("AAPL", DAY3, 5, 30, lots={DAY2: 5})
    assert out.ok, out.problems
    assert [S.money(r["realized_gain"]) for r in sh.realized_rows()] == [D("50.00")]    # 5 x (30 - 20)


def test_cancelling_the_lot_picker_records_nothing(gl, make_shell):
    S.seed_holding(gl, "AAPL", method="SPECIFIC")
    sh = make_shell()
    need(sh, "inv.sell_specific_lots")
    assert sh.buy("AAPL", DAY1, 10, 10).ok
    sh.sell("AAPL", DAY3, 5, 30, lots={})        # nothing chosen: the picker will not allow OK
    assert sh.realized_rows() == []
    assert S.money(holding_row(sh, "AAPL")["qty_held"]) == D(10)


def test_last_price_column_shows_a_stored_price(gl, make_shell):
    import price_history
    S.seed_holding(gl, "AAPL")
    price_history.record_price(gl, "AAPL", "2026-11-16", D("120"), "manual")
    sh = make_shell()
    assert sh.buy("AAPL", DAY1, 10, 100).ok
    assert S.money(holding_row(sh, "AAPL")["last_price"]) == D("120")


# ------------------------------------------------------- income / actions ---

def test_dividend_with_withholding_is_recorded_without_touching_lots(gl, make_shell):
    S.seed_holding(gl, "AAPL")
    sh = make_shell()
    assert sh.buy("AAPL", DAY1, 10, 10).ok
    out = sh.income("AAPL", DAY2, 50, dist_type="dividend", withholding=5)
    assert out.ok, out.problems
    rows = inv_engine(gl).get_distributions()
    assert len(rows) == 1
    assert rows[0]["dist_type"] == "dividend"
    assert (rows[0]["gross_amount"], rows[0]["withholding_tax"], rows[0]["net_amount"]) == (D(50), D(5), D(45))
    assert S.money(holding_row(sh, "AAPL")["cost_basis"]) == D("100.00")     # income never moves cost


def test_return_of_capital_lowers_cost_basis(gl, make_shell):
    from investment_engine import RETURN_OF_CAPITAL
    S.seed_holding(gl, "AAPL")
    sh = make_shell()
    assert sh.buy("AAPL", DAY1, 10, 10).ok
    out = sh.income("AAPL", DAY2, 20, dist_type=RETURN_OF_CAPITAL)
    assert out.ok, out.problems
    assert S.money(holding_row(sh, "AAPL")["cost_basis"]) == D("80.00")


def test_drip_adds_shares_at_the_reinvested_amount(gl, make_shell):
    S.seed_holding(gl, "AAPL")
    sh = make_shell()
    assert sh.buy("AAPL", DAY1, 10, 10).ok
    out = sh.drip("AAPL", DAY2, amount=20, shares=2)
    assert out.ok, out.problems
    row = holding_row(sh, "AAPL")
    assert S.money(row["qty_held"]) == D(12)
    assert S.money(row["cost_basis"]) == D("120.00")


def test_drip_records_the_withholding_the_type_and_a_lot_net_of_withholding(gl, make_shell):
    S.seed_holding(gl, "AAPL")
    sh = make_shell()
    assert sh.buy("AAPL", DAY1, 10, 10).ok
    out = sh.drip("AAPL", DAY2, amount=20, shares=2, dist_type="dividend_eligible", withholding=3)
    assert out.ok, out.problems
    [dist] = inv_engine(gl).get_distributions()
    assert (dist["dist_type"], dist["gross_amount"], dist["withholding_tax"], dist["reinvested"]) == (
        "dividend_eligible", D(20), D(3), True)
    row = holding_row(sh, "AAPL")
    assert S.money(row["qty_held"]) == D(12)
    assert S.money(row["cost_basis"]) == D("117.00")            # 100 + (20 gross - 3 withholding)


@pytest.mark.parametrize("dist_type", ["dividend", "dividend_eligible", "interest", "capital_gain_distribution"])
def test_income_is_recorded_under_the_type_that_was_chosen(gl, make_shell, dist_type):
    S.seed_holding(gl, "AAPL")
    sh = make_shell()
    assert sh.buy("AAPL", DAY1, 10, 10).ok
    assert sh.income("AAPL", DAY2, 7, dist_type=dist_type).ok
    assert [d["dist_type"] for d in inv_engine(gl).get_distributions()] == [dist_type]


def test_sell_fees_reduce_the_proceeds(gl, make_shell):
    S.seed_holding(gl, "AAPL")
    sh = make_shell()
    assert sh.buy("AAPL", DAY1, 10, 10).ok
    assert sh.sell("AAPL", DAY2, 5, 30, fees=5).ok
    assert [S.money(r["realized_gain"]) for r in sh.realized_rows()] == [D("95.00")]      # 150 - 5 fees - 50 cost


def test_buy_and_sell_use_the_cash_account_that_was_chosen(gl, make_shell):
    S.seed_holding(gl, "AAPL")
    gl.create_account("Savings", "Asset", "Cash and Cash Equivalents")
    sh = make_shell()
    sh.refresh()
    before = {n: a.get_balance() for n, a in gl.accounts.items()}
    assert sh.buy("AAPL", DAY1, 10, 10, cash="Savings").ok
    after = {n: a.get_balance() for n, a in gl.accounts.items()}
    moved = {n for n in after if after[n] != before[n]}
    assert "Savings" in moved and S.CASH not in moved


def test_split_changes_units_not_cost(gl, make_shell):
    S.seed_holding(gl, "AAPL")
    sh = make_shell()
    assert sh.buy("AAPL", DAY1, 10, 10).ok
    out = sh.split("AAPL", DAY2, 2, 1)
    assert out.ok, out.problems
    row = holding_row(sh, "AAPL")
    assert S.money(row["qty_held"]) == D(20)
    assert S.money(row["cost_basis"]) == D("100.00")


def test_undo_reverses_the_last_transaction(gl, make_shell):
    S.seed_holding(gl, "AAPL")
    sh = make_shell()
    assert sh.buy("AAPL", DAY1, 10, 10).ok
    assert sh.buy("AAPL", DAY2, 5, 20).ok
    out = sh.undo("AAPL")
    assert out.ok, out.problems
    assert S.money(holding_row(sh, "AAPL")["qty_held"]) == D(10)


# --------------------------------------------------------------- accounts ---

def test_account_added_then_status_changed_after_confirmation(gl, make_shell):
    sh = make_shell()
    assert sh.save_account("RRSP", "sheltered").ok
    eng = inv_engine(gl)
    assert eng.get_investment_account("RRSP").tax_status == "sheltered"
    assert sh.save_account("RRSP", "taxable").ok            # confirmation is answered "Yes"
    assert eng.get_investment_account("RRSP").tax_status == "taxable"


def test_declining_the_status_change_leaves_it_alone(gl, ui_env, make_shell):
    sh = make_shell()
    assert sh.save_account("RRSP", "sheltered").ok
    ui_env.messages.question_answer = QMessageBox.StandardButton.No
    sh.save_account("RRSP", "taxable")
    assert inv_engine(gl).get_investment_account("RRSP").tax_status == "sheltered"


def test_same_symbol_in_two_accounts_stays_separate(gl, make_shell):
    S.seed_investment_accounts(gl, "TFSA")
    S.seed_holding(gl, "AAPL", account="Default")
    S.seed_holding(gl, "AAPL", account="TFSA")
    sh = make_shell()
    assert sh.buy("AAPL", DAY1, 10, 10, account="TFSA").ok
    assert S.money(holding_row(sh, "AAPL", "TFSA")["qty_held"]) == D(10)
    assert S.money(holding_row(sh, "AAPL", "Default")["qty_held"]) == D(0)
    assert sh.held_symbols() == ["AAPL"]          # one price lookup for both positions


# -------------------------------------------------------------- CSV poster ---

CSV_ROWS = [
    S.csv_row("buy", "AAPL", DAY1, quantity=10, price=10, fee=1),
    S.csv_row("buy", "AAPL", DAY2, quantity=5, price=12),
    S.csv_row("sell", "AAPL", DAY3, quantity=3, price=15),
    S.csv_row("dividend", "AAPL", "2026-03-10", price="5.50", withholding="0.50"),
    S.csv_row("drip", "AAPL", "2026-03-15", amount=3, quantity="0.25"),
    S.csv_row("split", "AAPL", "2026-03-20", split_new=2, split_old=1),
    S.csv_row("roc", "AAPL", "2026-03-25", price=2),
]


def test_csv_poster_posts_every_supported_row_the_same_way(gl, make_shell):
    sh = make_shell()
    need(sh, "inv.csv_import")
    poster = sh.csv_poster()
    results = [poster(row) for row in CSV_ROWS]
    assert all(ok for ok, _msg in results), results
    sh.refresh()
    row = holding_row(sh, "AAPL")
    # 10 @ 10.10 (fee folded in) + 5 @ 12 - 3 sold + 0.25 reinvested, doubled by the split.
    assert S.money(row["qty_held"]) == D("24.50")
    assert S.money(row["cost_basis"]) == D("131.70")        # 133.70 less 2.00 return of capital
    assert [S.money(r["realized_gain"]) for r in sh.realized_rows()] == [D("14.70")]
    # The income rows were filed with the right type and amounts, not just "something was posted".
    dists = inv_engine(gl).get_distributions()
    cash_div = [d for d in dists if d["dist_type"] == "dividend" and not d["reinvested"]]
    drip = [d for d in dists if d["reinvested"]]
    roc = [d for d in dists if d["dist_type"] == "return_of_capital"]
    assert len(dists) == 3 and len(cash_div) == len(drip) == len(roc) == 1
    assert (cash_div[0]["gross_amount"], cash_div[0]["withholding_tax"]) == (D("5.50"), D("0.50"))
    assert drip[0]["gross_amount"] == D("3.00")
    assert roc[0]["basis_reduction"] == D("2.00")


def test_csv_dividend_rows_use_the_dividend_type_chosen_in_the_settings(gl, make_shell):
    sh = make_shell()
    need(sh, "inv.csv_import")
    poster = sh.csv_poster(dividend_type="dividend_eligible")
    assert poster(S.csv_row("buy", "AAPL", DAY1, quantity=10, price=10))[0]
    assert poster(S.csv_row("dividend", "AAPL", DAY2, price=4))[0]
    types = [d["dist_type"] for d in inv_engine(gl).get_distributions()]
    assert types == ["dividend_eligible"]


def test_csv_poster_creates_the_holding_with_the_chosen_method_and_account(gl, make_shell):
    S.seed_investment_accounts(gl, "TFSA")
    sh = make_shell()
    need(sh, "inv.csv_import")
    poster = sh.csv_poster(brokerage="TFSA", method="ACB")
    assert poster(S.csv_row("buy", "VTI", DAY1, quantity=3, price=100))[0]
    h = inv_engine(gl).get_holding("VTI", "TFSA")
    assert h is not None and h.cost_basis_method == "ACB"
    assert inv_engine(gl).get_holding("VTI", "Default") is None


def test_csv_poster_sends_every_row_type_to_the_chosen_brokerage_account(gl, make_shell):
    """The same symbol is already held in the Default account, so a row that
    forgot its destination would be ambiguous (or land in the wrong place)."""
    S.seed_investment_accounts(gl, "TFSA")
    eng = S.seed_holding(gl, "AAPL", account="Default")
    assert eng.buy("AAPL", DAY1, D(1), D(50), S.CASH)[0]
    sh = make_shell()
    need(sh, "inv.csv_import")
    poster = sh.csv_poster(brokerage="TFSA")
    results = [poster(row) for row in CSV_ROWS]
    assert all(ok for ok, _msg in results), results
    assert eng.get_quantity_held("AAPL", "TFSA") == D("24.50")
    assert eng.get_quantity_held("AAPL", "Default") == D(1)                # untouched
    dists = eng.get_distributions()
    assert len(dists) == 3 and {d["investment_account"] for d in dists} == {"TFSA"}
    assert eng.get_realized_gains() and {r["investment_account"] for r in eng.get_realized_gains()} == {"TFSA"}


def test_csv_poster_refuses_rows_it_cannot_handle(gl, make_shell):
    S.seed_holding(gl, "SPEC", method="SPECIFIC")
    sh = make_shell()
    need(sh, "inv.csv_import")
    poster = sh.csv_poster()
    ok, _ = poster(S.csv_row("staking", "AAPL", DAY1, quantity=1, price=1))
    assert not ok                                           # crypto-only action
    assert poster(S.csv_row("buy", "SPEC", DAY1, quantity=5, price=10))[0]
    ok, _ = poster(S.csv_row("sell", "SPEC", DAY2, quantity=1, price=11))
    assert not ok                                           # a CSV can't say which lots


# ------------------------------------------------------------------ crypto ---

def test_crypto_screen_opens_with_seeded_holding(gl, make_shell):
    S.seed_crypto(gl)
    sh = make_shell()
    assert [r["asset"] for r in sh.c_holdings_rows()] == ["BTC"]
    assert sh.held_assets() == ["BTC"]


def test_crypto_buy_then_sell_records_gain(gl, make_shell):
    S.seed_crypto(gl)
    sh = make_shell()
    assert sh.c_buy("BTC", "Exchange", DAY1, 1, 20000, fees=10).ok
    out = sh.c_sell("BTC", "Exchange", DAY2, "0.5", 30000)
    assert out.ok, out.problems
    realized = sh.c_realized_rows()
    assert len(realized) == 1
    assert S.money(realized[0]["realized_gain"]) == D("4995.00")      # 15000 - 0.5 x 20010
    assert S.money(sh.c_holdings_rows()[0]["qty_held"]) == D("0.5")


def test_crypto_oversell_is_refused(gl, make_shell):
    S.seed_crypto(gl)
    sh = make_shell()
    assert sh.c_buy("BTC", "Exchange", DAY1, 1, 20000).ok
    out = sh.c_sell("BTC", "Exchange", DAY2, 5, 30000)
    assert not out.ok
    assert sh.c_realized_rows() == []


def test_crypto_sell_specific_lots_uses_the_chosen_lot(gl, make_shell):
    eng = crypto_engine(gl)
    assert eng.add_wallet("Ledger")[0]
    assert eng.add_holding("ETH", "Ledger", "Crypto: ETH (Ledger)", "Crypto \u2014 Held",
                           cost_basis_method="SPECIFIC")[0]
    sh = make_shell()
    assert sh.c_buy("ETH", "Ledger", DAY1, 10, 1000).ok
    assert sh.c_buy("ETH", "Ledger", DAY2, 10, 2000).ok
    out = sh.c_sell("ETH", "Ledger", DAY3, 5, 3000, lots={DAY2: 5})
    assert out.ok, out.problems
    assert [S.money(r["realized_gain"]) for r in sh.c_realized_rows()] == [D("5000.00")]


def test_crypto_transfer_between_wallets(gl, make_shell):
    S.seed_crypto(gl, holding_wallets=("Exchange", "Cold"))
    sh = make_shell()
    assert sh.c_buy("BTC", "Exchange", DAY1, 2, 20000).ok
    out = sh.c_transfer("BTC", "Exchange", "Cold", DAY2, 1)
    assert out.ok, out.problems
    qty = {(r["asset"], r["wallet"]): S.money(r["qty_held"]) for r in sh.c_holdings_rows()}
    assert qty[("BTC", "Exchange")] == D(1)
    assert qty[("BTC", "Cold")] == D(1)


def test_crypto_transfer_to_same_wallet_is_refused(gl, make_shell):
    S.seed_crypto(gl)
    sh = make_shell()
    assert sh.c_buy("BTC", "Exchange", DAY1, 2, 20000).ok
    assert not sh.c_transfer("BTC", "Exchange", "Exchange", DAY2, 1).ok


def test_crypto_undo_reverses_the_last_buy(gl, make_shell):
    S.seed_crypto(gl)
    sh = make_shell()
    assert sh.c_buy("BTC", "Exchange", DAY1, 1, 20000).ok
    assert sh.c_buy("BTC", "Exchange", DAY2, 1, 25000).ok
    assert sh.c_undo("BTC", "Exchange").ok
    assert S.money(sh.c_holdings_rows()[0]["qty_held"]) == D(1)


def test_crypto_add_wallet_holding_and_reward(gl, make_shell):
    sh = make_shell()
    assert sh.c_add_wallet("Ledger", "wallet").ok
    assert sh.c_add_holding("ETH", "Ledger", "Crypto: ETH (Ledger)").ok
    out = sh.c_reward("ETH", "Ledger", DAY1, "0.1", 2000)
    assert out.ok, out.problems
    assert S.money(sh.c_holdings_rows()[0]["qty_held"]) == D("0.1")


def test_crypto_market_value_and_unrealized_columns(gl, make_shell):
    import price_history
    S.seed_crypto(gl)
    price_history.record_price(gl, "BTC", "2026-11-16", D("25000"), "manual")
    sh = make_shell()
    assert sh.c_buy("BTC", "Exchange", DAY1, 2, 20000).ok
    row = sh.c_holdings_rows()[0]
    assert S.money(row["market_value"]) == D("50000.00")
    assert S.money(row["unrealized"]) == D("10000.00")


def test_crypto_csv_poster_creates_holdings_and_posts_rows(gl, make_shell):
    S.seed_crypto(gl, wallets=("Exchange",), asset="ETH")
    sh = make_shell()
    need(sh, "crypto.csv_import")
    poster = sh.c_csv_poster()
    rows = [
        S.csv_row("buy", "BTC", DAY1, quantity=1, price=20000),
        S.csv_row("sell", "BTC", DAY2, quantity="0.25", price=30000),
        S.csv_row("staking", "BTC", DAY3, quantity="0.01", price=31000),
    ]
    results = [poster(r) for r in rows]
    assert all(ok for ok, _ in results), results
    ok, _ = poster(S.csv_row("transfer_out", "BTC", DAY3, quantity=1, price=0))
    assert not ok
    sh.refresh()
    held = {r["asset"]: S.money(r["qty_held"]) for r in sh.c_holdings_rows()}
    assert held["BTC"] == D("0.76")                          # 1 - 0.25 + 0.01 staked


# ------------------------------------------------- Pro-only behaviour ---

def test_pro_add_holding_form(gl, make_pro):
    pro = make_pro()
    out = pro.add_holding("MSFT", method="ACB", price_currency="USD")
    assert out.ok, out.problems
    h = inv_engine(gl).get_holding("MSFT")
    assert h.cost_basis_method == "ACB" and h.price_currency == "USD"
    assert pro.held_symbols() == ["MSFT"]


def test_pro_add_holding_requires_a_symbol(gl, make_pro):
    pro = make_pro()
    assert not pro.add_holding("").ok


def test_pro_change_method_to_acb_merges_lots(gl, make_pro):
    S.seed_holding(gl, "AAPL")
    pro = make_pro()
    assert pro.buy("AAPL", DAY1, 10, 10).ok
    assert pro.buy("AAPL", DAY2, 10, 20).ok
    assert pro.change_method("AAPL", "ACB").ok
    eng = inv_engine(gl)
    assert eng.get_holding("AAPL").cost_basis_method == "ACB"
    assert len(eng.get_open_lots("AAPL")) == 1
    assert S.money(holding_row(pro, "AAPL")["cost_basis"]) == D("300.00")      # total cost is preserved


def test_pro_set_price_currency(gl, make_pro):
    S.seed_holding(gl, "AAPL")
    pro = make_pro()
    assert pro.set_price_currency("AAPL", "usd").ok
    assert inv_engine(gl).get_holding("AAPL").price_currency == "USD"


def test_pro_market_value_and_unrealized_columns(gl, make_pro):
    import price_history
    S.seed_holding(gl, "AAPL")
    price_history.record_price(gl, "AAPL", "2026-11-16", D("12"), "manual")
    pro = make_pro()
    assert pro.buy("AAPL", DAY1, 10, 10).ok
    row = holding_row(pro, "AAPL")
    assert S.money(row["market_value"]) == D("120.00")
    assert S.money(row["unrealized"]) == D("20.00")


def test_pro_distributions_history_lists_income(gl, make_pro):
    S.seed_holding(gl, "AAPL")
    pro = make_pro()
    assert pro.buy("AAPL", DAY1, 10, 10).ok
    assert pro.income("AAPL", DAY2, 50, withholding=5).ok
    rows = pro.distributions_rows()
    assert len(rows) == 1 and rows[0]["symbol"] == "AAPL"


def _superficial_setup(pro):
    assert pro.buy("AAPL", "2026-01-02", 10, 100).ok
    assert pro.sell("AAPL", "2026-01-20", 10, 80).ok          # a 200 loss
    assert pro.buy("AAPL", "2026-01-25", 10, 80).ok           # bought back inside the 61-day window


def test_pro_superficial_loss_is_found_and_can_be_added_to_cost_base(gl, make_pro):
    S.seed_holding(gl, "AAPL")
    pro = make_pro()
    _superficial_setup(pro)
    rows = pro.superficial_rows()
    assert len(rows) == 1
    assert S.money(rows[0]["loss"]) == D("200.00")
    assert S.money(rows[0]["denied"]) == D("200.00")
    before = S.money(holding_row(pro, "AAPL")["cost_basis"])
    out = pro.apply_superficial(rows[0]["realized_id"])
    assert out.ok, out.problems
    after = S.money(holding_row(pro, "AAPL")["cost_basis"])
    assert after == before + D("200.00")


def test_pro_affiliated_purchase_is_recorded_and_listed(gl, make_pro):
    S.seed_holding(gl, "AAPL")
    pro = make_pro()
    assert pro.add_affiliated_purchase("AAPL", "2026-01-10", 5, note="spouse").ok
    assert len(inv_engine(gl).list_affiliated_acquisitions()) == 1
    assert pro.inv.tax_page.affiliated.table.rowCount() == 1


# ------------------------------------------------ Simple-only behaviour ---

def test_simple_dark_mode_restyles_screen_and_dialogs(gl, ui_env, make_simple):
    from simple_theme import DARK, LIGHT
    S.seed_holding(gl, "AAPL")
    sh = make_simple()
    sh.tab.set_dark_mode(True)
    assert DARK["card"] in sh.tab.styleSheet()
    sh.tab._on_buy()
    card = sh.tab.cards.current()
    assert all(c._is_dark_theme for c in card.form._combos)
    sh.tab.cards.clear()
    sh.tab.set_dark_mode(False)
    assert LIGHT["card"] in sh.tab.styleSheet()


def test_simple_half_switch_shows_each_half(gl, make_simple):
    sh = make_simple()
    sh.tab._show_half(1)
    assert sh.tab.stack.currentIndex() == 1
    sh.tab._show_half(0)
    assert sh.tab.stack.currentIndex() == 0


def test_simple_rebinds_engines_when_the_ledger_is_replaced(gl, tmp_path, make_simple):
    """ui_main swaps tab.gl after an unlock and calls refresh()."""
    S.seed_holding(gl, "AAPL")
    sh = make_simple()
    (tmp_path / "second").mkdir()
    other = S.make_ledger(tmp_path / "second")
    sh.tab.gl = other
    sh.tab.ledger = other
    sh.tab.refresh()
    assert sh.tab.engine.gl is other
    assert sh.tab.crypto_engine.gl is other
    assert sh.holdings_rows() == []
    assert sh.c_holdings_rows() == []