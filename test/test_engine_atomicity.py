"""Slice 4 #15: crypto writes are atomic with their lot rows.

Every rollback assertion reopens the encrypted database through
ledger.open_ledger_connection and checks the durable rows: the in-memory
``gl.transactions`` list is a display cache, so asserting only on it would
pass even if a rolled-back write reached disk.
"""
from decimal import Decimal as D

import crypto_engine
from ledger import GeneralLedger, open_ledger_connection

_DEK = "00" * 32


def _fresh(path):
    gl = GeneralLedger(str(path), _DEK)
    assert gl.set_base_currency("CAD")[0]
    return gl


def _open_durable(db_path):
    return open_ledger_connection(str(db_path), _DEK)


def _durable_transaction_count(db_path):
    conn, cur = _open_durable(db_path)
    try:
        cur.execute("SELECT COUNT(*) FROM sql_transactions")
        return cur.fetchone()[0]
    finally:
        conn.close()


def _durable_lot_count(db_path, wallet_name=None):
    conn, cur = _open_durable(db_path)
    try:
        if wallet_name is None:
            cur.execute("SELECT COUNT(*) FROM sql_crypto_lots")
        else:
            cur.execute(
                "SELECT COUNT(*) FROM sql_crypto_lots l "
                "JOIN sql_crypto_holdings h ON h.id = l.holding_id "
                "JOIN sql_crypto_wallets w ON w.id = h.wallet_id "
                "WHERE w.name = ?",
                (wallet_name,),
            )
        return cur.fetchone()[0]
    finally:
        conn.close()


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
    db = tmp_path / "crypto.db"
    before_txs = _durable_transaction_count(db)
    monkeypatch.setattr(engine, "_log_undo_snapshot", _boom)

    ok, msg = engine.buy("BTC", "Main", "2026-01-10", D("0.5"), D("100"), "Checking Account")

    assert not ok and "nothing was posted" in msg
    # Reopen the database: the failed buy must leave no durable row or lot.
    assert _durable_transaction_count(db) == before_txs, (
        "the rolled-back transaction reached the database"
    )
    assert _durable_lot_count(db) == 0, "the rolled-back buy left a durable lot row"


def test_lot_failure_rolls_back_the_sell(tmp_path, monkeypatch):
    gl, engine = _setup(tmp_path)
    db = tmp_path / "crypto.db"
    assert engine.buy("BTC", "Main", "2026-01-10", D("0.5"), D("100"), "Checking Account")[0]
    before_txs = _durable_transaction_count(db)
    before_lots = _durable_lot_count(db, "Main")
    monkeypatch.setattr(engine, "_log_undo_snapshot", _boom)

    ok, msg = engine.sell("BTC", "Main", "2026-02-01", D("0.2"), D("150"), "Checking Account")

    assert not ok and "nothing was posted" in msg
    assert _durable_transaction_count(db) == before_txs, (
        "the rolled-back transaction reached the database"
    )
    assert _durable_lot_count(db, "Main") == before_lots, (
        "the rolled-back sell changed the durable lot rows"
    )


def test_lot_failure_rolls_back_the_transfer(tmp_path, monkeypatch):
    gl, engine = _setup(tmp_path)
    db = tmp_path / "crypto.db"
    assert engine.buy("BTC", "Main", "2026-01-10", D("1"), D("100"), "Checking Account")[0]
    before_txs = _durable_transaction_count(db)
    monkeypatch.setattr(engine, "_log_undo_snapshot", _boom)

    ok, msg = engine.transfer("BTC", "2026-02-01", D("0.4"), "Main", "Cold")

    assert not ok and "nothing was posted" in msg
    assert _durable_transaction_count(db) == before_txs, (
        "the rolled-back transaction reached the database"
    )
    assert _durable_lot_count(db, "Cold") == 0, (
        "the rolled-back transfer left durable cold-wallet lots"
    )


def test_lot_failure_rolls_back_the_reward(tmp_path, monkeypatch):
    gl, engine = _setup(tmp_path)
    db = tmp_path / "crypto.db"
    before_txs = _durable_transaction_count(db)
    monkeypatch.setattr(engine, "_log_undo_snapshot", _boom)

    ok, msg = engine.record_staking_reward("BTC", "Main", "2026-01-10", D("0.01"), D("100"))

    assert not ok and "nothing was posted" in msg
    assert _durable_transaction_count(db) == before_txs, (
        "the rolled-back transaction reached the database"
    )


def test_undo_restore_failure_rolls_back_the_reversal(tmp_path, monkeypatch):
    gl, engine = _setup(tmp_path)
    db = tmp_path / "crypto.db"
    assert engine.buy("BTC", "Main", "2026-01-10", D("0.5"), D("100"), "Checking Account")[0]
    before_txs = _durable_transaction_count(db)
    monkeypatch.setattr(engine, "_deserialize_lots", _boom)

    ok, msg = engine.void_last_transaction("BTC", "Main")

    assert not ok and "nothing was posted" in msg
    assert _durable_transaction_count(db) == before_txs, (
        "the rolled-back transaction reached the database"
    )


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
