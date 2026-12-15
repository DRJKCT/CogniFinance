"""Slice 4 #15: crypto writes are atomic with their lot rows."""
from decimal import Decimal as D

import crypto_engine
from ledger import GeneralLedger


def _fresh(path):
    gl = GeneralLedger(str(path), "00" * 32)
    assert gl.set_base_currency("CAD")[0]
    return gl


def _setup(tmp_path):
    gl = _fresh(tmp_path / "crypto.db")
    ok, msg = gl.record_transaction(
        "2026-01-01", "fund",
        [("Checking Account", "50000", "0"), ("Salary Income", "0", "50000")])
    assert ok, msg
    engine = crypto_engine.CryptoEngine(gl)
    assert engine.add_wallet("Main")[0]
    assert engine.add_wallet("Cold")[0]
    assert engine.add_holding("BTC", "Main", "BTC Holding", "Crypto — Held")[0]
    assert engine.add_holding("BTC", "Cold", "BTC Cold", "Crypto — Held")[0]
    return gl, engine


def _boom(*args, **kwargs):
    raise RuntimeError("boom")


def test_buy_posts_and_records_the_lot(tmp_path):
    gl, engine = _setup(tmp_path)
    ok, msg = engine.buy("BTC", "Main", "2026-01-10", D("0.5"), D("100"), "Checking Account")
    assert ok, msg
    assert len(gl.transactions) == 2
    assert engine.get_open_lots("BTC", "Main")


def test_lot_failure_rolls_back_the_buy(tmp_path, monkeypatch):
    gl, engine = _setup(tmp_path)
    monkeypatch.setattr(engine, "_log_undo_snapshot", _boom)

    ok, msg = engine.buy("BTC", "Main", "2026-01-10", D("0.5"), D("100"), "Checking Account")

    assert not ok and "nothing was posted" in msg
    assert len(gl.transactions) == 1


def test_lot_failure_rolls_back_the_sell(tmp_path, monkeypatch):
    gl, engine = _setup(tmp_path)
    assert engine.buy("BTC", "Main", "2026-01-10", D("0.5"), D("100"), "Checking Account")[0]
    before_txs = len(gl.transactions)
    before_lots = len(engine.get_open_lots("BTC", "Main"))
    monkeypatch.setattr(engine, "_log_undo_snapshot", _boom)

    ok, msg = engine.sell("BTC", "Main", "2026-02-01", D("0.2"), D("150"), "Checking Account")

    assert not ok and "nothing was posted" in msg
    assert len(gl.transactions) == before_txs
    assert len(engine.get_open_lots("BTC", "Main")) == before_lots


def test_lot_failure_rolls_back_the_transfer(tmp_path, monkeypatch):
    gl, engine = _setup(tmp_path)
    assert engine.buy("BTC", "Main", "2026-01-10", D("1"), D("100"), "Checking Account")[0]
    before_txs = len(gl.transactions)
    monkeypatch.setattr(engine, "_log_undo_snapshot", _boom)

    ok, msg = engine.transfer("BTC", "2026-02-01", D("0.4"), "Main", "Cold")

    assert not ok and "nothing was posted" in msg
    assert len(gl.transactions) == before_txs
    assert engine.get_open_lots("BTC", "Cold") == []


def test_lot_failure_rolls_back_the_reward(tmp_path, monkeypatch):
    gl, engine = _setup(tmp_path)
    before_txs = len(gl.transactions)
    monkeypatch.setattr(engine, "_log_undo_snapshot", _boom)

    ok, msg = engine.record_staking_reward("BTC", "Main", "2026-01-10", D("0.01"), D("100"))

    assert not ok and "nothing was posted" in msg
    assert len(gl.transactions) == before_txs


def test_undo_restore_failure_rolls_back_the_reversal(tmp_path, monkeypatch):
    gl, engine = _setup(tmp_path)
    assert engine.buy("BTC", "Main", "2026-01-10", D("0.5"), D("100"), "Checking Account")[0]
    before_txs = len(gl.transactions)
    monkeypatch.setattr(engine, "_deserialize_lots", _boom)

    ok, msg = engine.void_last_transaction("BTC", "Main")

    assert not ok and "nothing was posted" in msg
    assert len(gl.transactions) == before_txs


def test_sell_preserves_acquiring_tx_on_remaining_lots(tmp_path):
    gl, engine = _setup(tmp_path)
    assert engine.buy("BTC", "Main", "2026-01-10", D("0.5"), D("100"), "Checking Account")[0]
    buy_id = gl.last_posted_id
    assert engine.sell("BTC", "Main", "2026-02-01", D("0.2"), D("150"), "Checking Account")[0]

    conn, cur = gl._connect()
    try:
        cur.execute("SELECT acquiring_tx_id FROM sql_crypto_lots")
        ids = [row[0] for row in cur.fetchall()]
    finally:
        conn.close()
    assert ids and all(acq == buy_id for acq in ids)


def test_transfer_preserves_acquiring_tx_on_both_sides(tmp_path):
    gl, engine = _setup(tmp_path)
    assert engine.buy("BTC", "Main", "2026-01-10", D("1"), D("100"), "Checking Account")[0]
    buy_id = gl.last_posted_id
    assert engine.transfer("BTC", "2026-02-01", D("0.4"), "Main", "Cold")[0]

    conn, cur = gl._connect()
    try:
        cur.execute("SELECT acquiring_tx_id FROM sql_crypto_lots")
        ids = [row[0] for row in cur.fetchall()]
    finally:
        conn.close()
    assert len(ids) == 2 and all(acq == buy_id for acq in ids)
