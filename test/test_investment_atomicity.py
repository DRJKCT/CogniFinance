"""Slice 4 #15: investment buy/sell are atomic with their lot rows."""
from decimal import Decimal as D

import crypto_engine
import investment_engine
from ledger import GeneralLedger


def _fresh(path):
    gl = GeneralLedger(str(path), "00" * 32)
    assert gl.set_base_currency("CAD")[0]
    return gl


def _setup(tmp_path):
    gl = _fresh(tmp_path / "engine.db")
    ok, msg = gl.record_transaction(
        "2026-01-01", "fund",
        [("Checking Account", "50000", "0"), ("Salary Income", "0", "50000")])
    assert ok, msg
    engine = investment_engine.InvestmentEngine(gl)
    assert engine.add_holding("ABC", "ABC Holding", "Investment — Equities")[0]
    return gl, engine


def _boom(*args, **kwargs):
    raise RuntimeError("boom")


def test_buy_posts_and_records_the_lot(tmp_path):
    gl, engine = _setup(tmp_path)
    ok, msg = engine.buy("ABC", "2026-01-10", D("10"), D("20"), "Checking Account")
    assert ok, msg
    assert len(gl.transactions) == 2
    assert engine.get_open_lots("ABC")


def test_lot_failure_rolls_back_the_buy(tmp_path, monkeypatch):
    gl, engine = _setup(tmp_path)
    monkeypatch.setattr(engine, "_log_undo_snapshot", _boom)

    ok, msg = engine.buy("ABC", "2026-01-10", D("10"), D("20"), "Checking Account")

    assert not ok and "nothing was posted" in msg
    assert len(gl.transactions) == 1


def test_lot_failure_rolls_back_the_sell(tmp_path, monkeypatch):
    gl, engine = _setup(tmp_path)
    assert engine.buy("ABC", "2026-01-10", D("10"), D("20"), "Checking Account")[0]
    before_txs = len(gl.transactions)
    before_lots = len(engine.get_open_lots("ABC"))
    monkeypatch.setattr(engine, "_log_undo_snapshot", _boom)

    ok, msg = engine.sell("ABC", "2026-02-01", D("4"), D("30"), "Checking Account")

    assert not ok and "nothing was posted" in msg
    assert len(gl.transactions) == before_txs
    assert len(engine.get_open_lots("ABC")) == before_lots


def test_undo_restore_failure_rolls_back_the_reversal(tmp_path, monkeypatch):
    gl, engine = _setup(tmp_path)
    assert engine.buy("ABC", "2026-01-10", D("10"), D("20"), "Checking Account")[0]
    before_txs = len(gl.transactions)
    monkeypatch.setattr(engine, "_deserialize_lots", _boom)

    ok, msg = engine.void_last_transaction("ABC")

    assert not ok and "nothing was posted" in msg
    assert len(gl.transactions) == before_txs


def test_distribution_failure_rolls_back(tmp_path, monkeypatch):
    gl, engine = _setup(tmp_path)
    before_txs = len(gl.transactions)
    monkeypatch.setattr(engine, "_log_undo_snapshot", _boom)

    ok, msg = engine.record_dividend("ABC", "2026-01-10", D("10"), "Checking Account")

    assert not ok and "nothing was posted" in msg
    assert len(gl.transactions) == before_txs


def test_reinvestment_failure_rolls_back(tmp_path, monkeypatch):
    gl, engine = _setup(tmp_path)
    before_txs = len(gl.transactions)
    monkeypatch.setattr(engine, "_log_undo_snapshot", _boom)

    ok, msg = engine.record_dividend_reinvestment("ABC", "2026-01-10", D("10"), D("0.1"))

    assert not ok and "nothing was posted" in msg
    assert len(gl.transactions) == before_txs


def test_return_of_capital_failure_rolls_back(tmp_path, monkeypatch):
    gl, engine = _setup(tmp_path)
    assert engine.buy("ABC", "2026-01-10", D("10"), D("20"), "Checking Account")[0]
    before_txs = len(gl.transactions)
    monkeypatch.setattr(engine, "_log_undo_snapshot", _boom)

    ok, msg = engine.record_return_of_capital("ABC", "2026-02-01", D("5"), "Checking Account")

    assert not ok and "nothing was posted" in msg
    assert len(gl.transactions) == before_txs


def test_split_failure_leaves_lots_untouched(tmp_path, monkeypatch):
    gl, engine = _setup(tmp_path)
    assert engine.buy("ABC", "2026-01-10", D("10"), D("20"), "Checking Account")[0]
    before_qty = sum((lot.quantity for lot in engine.get_open_lots("ABC")), D("0"))
    monkeypatch.setattr(engine, "_log_undo_snapshot", _boom)

    ok, msg = engine.record_stock_split("ABC", "2026-02-01", D("2"), D("1"))

    assert not ok and "no lots were changed" in msg
    after_qty = sum((lot.quantity for lot in engine.get_open_lots("ABC")), D("0"))
    assert after_qty == before_qty
