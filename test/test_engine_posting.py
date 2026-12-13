"""Collected replacement for test_engines.py.

test_engines.py compared the current engines against an ``old`` package that is
not in the tree, so its import-time skip was hiding zero useful coverage. This
test exercises the current investment and crypto engines directly.
"""
from decimal import Decimal as D

import crypto_engine
import investment_engine
from ledger import GeneralLedger


def _ok(result, label):
    assert result[0], f"{label}: {result[1]}"


def _fresh(path):
    gl = GeneralLedger(str(path), "00" * 32)
    _ok(gl.set_base_currency("CAD"), "base")
    return gl


def _fund(gl):
    _ok(gl.record_transaction(
        "2026-01-01", "fund",
        [("Checking Account", "50000", "0"), ("Salary Income", "0", "50000")]), "fund")


def test_investment_engine_lots_and_void(tmp_path):
    gl = _fresh(tmp_path / "ie.db")
    engine = investment_engine.InvestmentEngine(gl)
    _fund(gl)
    _ok(engine.add_holding("ABC", "ABC Holding", "Investment — Equities"), "holding")
    _ok(engine.buy("ABC", "2026-01-05", D("10"), D("100.333"),
                   "Checking Account", fees=D("4.95")), "buy")
    assert engine.get_quantity_held("ABC") == D("10")
    _ok(engine.sell("ABC", "2026-03-01", D("4"), D("130.55"),
                    "Checking Account", fees=D("4.95")), "sell")
    assert engine.get_quantity_held("ABC") == D("6")
    assert engine.get_open_lots("ABC")
    _ok(engine.void_last_transaction("ABC"), "undo sell")
    assert engine.get_quantity_held("ABC") == D("10")


def test_crypto_engine_lots_and_void(tmp_path):
    gl = _fresh(tmp_path / "ce.db")
    engine = crypto_engine.CryptoEngine(gl)
    _fund(gl)
    _ok(engine.add_wallet("Main"), "wallet")
    _ok(engine.add_holding("BTC", "Main", "BTC Holding", "Crypto — Held"), "holding")
    _ok(engine.buy("BTC", "Main", "2026-01-10", D("0.5"), D("43210.123"),
                   "Checking Account", fees=D("9.99")), "buy")
    assert engine.get_open_lots("BTC", "Main")
    _ok(engine.sell("BTC", "Main", "2026-04-01", D("0.2"), D("60000"),
                    "Checking Account"), "sell")
    _ok(engine.record_staking_reward("BTC", "Main", "2026-04-05",
                                     D("0.001"), D("61000")), "stake")
    _ok(engine.void_last_transaction("BTC", "Main"), "undo stake")
