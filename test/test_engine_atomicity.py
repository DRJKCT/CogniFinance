"""Slice 4 #15: crypto buy posts and writes its lot in one batch."""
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
    assert engine.add_holding("BTC", "Main", "BTC Holding", "Crypto — Held")[0]
    return gl, engine


def test_buy_posts_and_records_the_lot(tmp_path):
    gl, engine = _setup(tmp_path)
    ok, msg = engine.buy("BTC", "Main", "2026-01-10", D("0.5"), D("100"), "Checking Account")
    assert ok, msg
    assert len(gl.transactions) == 2
    assert engine.get_open_lots("BTC", "Main")


def test_lot_failure_rolls_back_the_ledger_post(tmp_path, monkeypatch):
    gl, engine = _setup(tmp_path)
    monkeypatch.setattr(engine, "_log_undo_snapshot",
                        lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))

    ok, msg = engine.buy("BTC", "Main", "2026-01-10", D("0.5"), D("100"), "Checking Account")

    assert not ok and "nothing was posted" in msg
    assert len(gl.transactions) == 1
