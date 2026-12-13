"""
test_csv_shared_poster.py -- phase 1 checks: the CSV posters, and the helpers
both shells share.

* The cross-shell tests feed the SAME rows to Pro and to Simple on two fresh
  ledgers and require the complete resulting state to match, not just a few
  figures. They passed before the posters were merged and must keep passing.
* The message tests pin the one place the shells are ALLOWED to differ: the
  sentence that tells the person where to go instead (their own screen's
  control). Change those strings only on purpose.
"""
import pytest

import ui_support as S
from ui_drivers import FACTORIES

DAY1, DAY2, DAY3 = "2026-01-05", "2026-02-05", "2026-03-05"

INVESTMENT_ROWS = [
    S.csv_row("buy", "AAPL", DAY1, quantity=10, price=10, fee=1),
    S.csv_row("buy", "AAPL", DAY2, quantity=5, price="12.5"),
    S.csv_row("buy", "XYZ", DAY2, quantity=100, price="3.25", fee="2.5"),
    S.csv_row("sell", "AAPL", DAY3, quantity=3, price=15, fee="0.75"),
    S.csv_row("sell", "XYZ", DAY3, quantity=100, price=2),                       # a loss
    S.csv_row("dividend", "AAPL", "2026-03-10", price="5.50", withholding="0.50"),
    S.csv_row("interest", "AAPL", "2026-03-11", price="1.10"),
    S.csv_row("capital_gain_distribution", "AAPL", "2026-03-12", price="2.20"),
    S.csv_row("drip", "AAPL", "2026-03-15", amount=3, quantity="0.25", withholding="0.30"),
    S.csv_row("split", "AAPL", "2026-03-20", split_new=2, split_old=1),
    S.csv_row("roc", "AAPL", "2026-03-25", price=2),
    S.csv_row("staking", "AAPL", DAY3, quantity=1, price=1),                     # refused
    S.csv_row("transfer_in", "AAPL", DAY3, quantity=1, price=1),                 # refused
    S.csv_row("sell", "NEVER_BOUGHT", DAY3, quantity=1, price=1),                # refused by the engine
]

CRYPTO_ROWS = [
    S.csv_row("buy", "BTC", DAY1, quantity=1, price=20000, fee=10),
    S.csv_row("buy", "ETH", DAY1, quantity=4, price=1500),
    S.csv_row("sell", "BTC", DAY2, quantity="0.25", price=30000, fee=5),
    S.csv_row("staking", "ETH", DAY2, quantity="0.1", price=1800),
    S.csv_row("airdrop", "ETH", DAY3, quantity="0.2", price=1900),
    S.csv_row("transfer_out", "BTC", DAY3, quantity=1, price=0),                 # refused
    S.csv_row("drip", "BTC", DAY3, amount=1, quantity=1),                        # refused
    S.csv_row("sell", "BTC", DAY3, quantity=50, price=1),                        # refused: oversell
]


def _run(poster, rows):
    return [poster(r) for r in rows]


def _two_ledgers(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    return S.make_ledger(tmp_path / "a"), S.make_ledger(tmp_path / "b")


def test_investment_csv_rows_produce_identical_state_on_both_shells(tmp_path, ui_env):
    gl_a, gl_b = _two_ledgers(tmp_path)
    for g in (gl_a, gl_b):
        S.seed_investment_accounts(g, "TFSA")
    pro = FACTORIES["pro"](gl_a, ui_env)
    simple = FACTORIES["simple"](gl_b, ui_env)
    res_pro = _run(pro.csv_poster(brokerage="TFSA", method="FIFO", dividend_type="dividend_eligible"), INVESTMENT_ROWS)
    res_simple = _run(simple.csv_poster(brokerage="TFSA", method="FIFO", dividend_type="dividend_eligible"),
                      INVESTMENT_ROWS)
    assert [ok for ok, _ in res_pro] == [ok for ok, _ in res_simple]
    assert [ok for ok, _ in res_pro].count(False) == 3                  # the three refused rows, nothing else
    assert S.ledger_state(gl_a) == S.ledger_state(gl_b)


def test_crypto_csv_rows_produce_identical_state_on_both_shells(tmp_path, ui_env):
    gl_a, gl_b = _two_ledgers(tmp_path)
    for g in (gl_a, gl_b):
        S.seed_crypto(g, wallets=("Exchange",), asset="DOGE")
    pro = FACTORIES["pro"](gl_a, ui_env)
    simple = FACTORIES["simple"](gl_b, ui_env)
    res_pro = _run(pro.c_csv_poster(wallet="Exchange"), CRYPTO_ROWS)
    res_simple = _run(simple.c_csv_poster(wallet="Exchange"), CRYPTO_ROWS)
    assert [ok for ok, _ in res_pro] == [ok for ok, _ in res_simple]
    assert [ok for ok, _ in res_pro].count(False) == 3
    assert S.ledger_state(gl_a) == S.ledger_state(gl_b)


# Where each shell sends the person instead. These are deliberately different.
SPECIFIC_LOTS_MESSAGE = {
    "pro": ("'SPEC' uses specific-lot identification and a CSV can't say which lots were sold. "
            "Record this sale in the Sell box, or switch the holding to FIFO or ACB first."),
    "simple": ("'SPEC' uses specific-lot identification and a CSV can't say which lots were sold. "
               "Record this sale with Sell instead."),
}
TRANSFER_MESSAGE = {
    "pro": ("Transfer rows aren't supported via CSV import (no counterpart wallet in a single row) "
            "-- use the Transfer form instead."),
    "simple": "Transfer rows aren't supported via CSV import; use the Transfer button.",
}
SHARED_MESSAGES = [
    ("staking", "'staking' rows aren't supported for investment CSV import (crypto only)."),
    ("netting", "'netting' rows aren't supported for investment CSV import yet."),
]


@pytest.fixture(params=["pro", "simple"])
def shell(request, gl, ui_env):
    S.seed_holding(gl, "SPEC", method="SPECIFIC")
    return FACTORIES[request.param](gl, ui_env)


def test_specific_lot_sell_message_is_each_shells_own(shell):
    poster = shell.csv_poster()
    assert poster(S.csv_row("buy", "SPEC", DAY1, quantity=5, price=10))[0]
    ok, msg = poster(S.csv_row("sell", "SPEC", DAY2, quantity=1, price=11))
    assert (ok, msg) == (False, SPECIFIC_LOTS_MESSAGE[shell.name])


def test_shared_investment_refusals_read_the_same_on_both_shells(shell):
    poster = shell.csv_poster()
    for action, expected in SHARED_MESSAGES:
        assert poster(S.csv_row(action, "SPEC", DAY1, quantity=1, price=1)) == (False, expected)


def test_crypto_transfer_message_is_each_shells_own(gl, ui_env):
    S.seed_crypto(gl)
    for name in ("pro", "simple"):
        poster = FACTORIES[name](gl, ui_env).c_csv_poster()
        for action in ("transfer_in", "transfer_out"):
            assert poster(S.csv_row(action, "BTC", DAY1, quantity=1, price=0)) == (False, TRANSFER_MESSAGE[name])
        assert poster(S.csv_row("drip", "BTC", DAY1, quantity=1, price=0)) == (
            False, "'drip' rows aren't supported for crypto CSV import.")
        assert poster(S.csv_row("netting", "BTC", DAY1, quantity=1, price=0)) == (
            False, "'netting' rows aren't supported for crypto CSV import yet.")
