"""Slice 4 #15: investment buy/sell (and superficial-loss application) are
atomic with their lot rows.

Every rollback assertion reopens the encrypted database through
ledger.open_ledger_connection and checks the durable rows: the in-memory
``gl.transactions`` list is a display cache, so asserting only on it would
pass even if a rolled-back write reached disk.
"""
from decimal import Decimal as D

import crypto_engine
import investment_engine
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


def _durable_lot_rows(db_path):
    conn, cur = _open_durable(db_path)
    try:
        cur.execute(
            "SELECT quantity, cost_basis_per_unit FROM sql_investment_lots ORDER BY id"
        )
        return [tuple(row) for row in cur.fetchall()]
    finally:
        conn.close()


def _durable_superficial_applied_count(db_path):
    conn, cur = _open_durable(db_path)
    try:
        cur.execute("SELECT COUNT(*) FROM sql_investment_superficial_applied")
        return cur.fetchone()[0]
    finally:
        conn.close()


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
    db = tmp_path / "engine.db"
    before_txs = _durable_transaction_count(db)
    monkeypatch.setattr(engine, "_log_undo_snapshot", _boom)

    ok, msg = engine.buy("ABC", "2026-01-10", D("10"), D("20"), "Checking Account")

    assert not ok and "nothing was posted" in msg
    # Reopen the database: the failed buy must leave no durable row or lot.
    assert _durable_transaction_count(db) == before_txs, (
        "the rolled-back transaction reached the database"
    )
    assert _durable_lot_rows(db) == [], "the rolled-back buy left a durable lot row"


def test_lot_failure_rolls_back_the_sell(tmp_path, monkeypatch):
    gl, engine = _setup(tmp_path)
    db = tmp_path / "engine.db"
    assert engine.buy("ABC", "2026-01-10", D("10"), D("20"), "Checking Account")[0]
    before_txs = _durable_transaction_count(db)
    before_lots = _durable_lot_rows(db)
    monkeypatch.setattr(engine, "_log_undo_snapshot", _boom)

    ok, msg = engine.sell("ABC", "2026-02-01", D("4"), D("30"), "Checking Account")

    assert not ok and "nothing was posted" in msg
    assert _durable_transaction_count(db) == before_txs, (
        "the rolled-back transaction reached the database"
    )
    assert _durable_lot_rows(db) == before_lots, (
        "the rolled-back action changed the durable lot rows"
    )


def test_undo_restore_failure_rolls_back_the_reversal(tmp_path, monkeypatch):
    gl, engine = _setup(tmp_path)
    db = tmp_path / "engine.db"
    assert engine.buy("ABC", "2026-01-10", D("10"), D("20"), "Checking Account")[0]
    before_txs = _durable_transaction_count(db)
    monkeypatch.setattr(engine, "_deserialize_lots", _boom)

    ok, msg = engine.void_last_transaction("ABC")

    assert not ok and "nothing was posted" in msg
    assert _durable_transaction_count(db) == before_txs, (
        "the rolled-back transaction reached the database"
    )


def test_distribution_failure_rolls_back(tmp_path, monkeypatch):
    gl, engine = _setup(tmp_path)
    db = tmp_path / "engine.db"
    before_txs = _durable_transaction_count(db)
    monkeypatch.setattr(engine, "_log_undo_snapshot", _boom)

    ok, msg = engine.record_dividend("ABC", "2026-01-10", D("10"), "Checking Account")

    assert not ok and "nothing was posted" in msg
    assert _durable_transaction_count(db) == before_txs, (
        "the rolled-back transaction reached the database"
    )


def test_reinvestment_failure_rolls_back(tmp_path, monkeypatch):
    gl, engine = _setup(tmp_path)
    db = tmp_path / "engine.db"
    before_txs = _durable_transaction_count(db)
    monkeypatch.setattr(engine, "_log_undo_snapshot", _boom)

    ok, msg = engine.record_dividend_reinvestment("ABC", "2026-01-10", D("10"), D("0.1"))

    assert not ok and "nothing was posted" in msg
    assert _durable_transaction_count(db) == before_txs, (
        "the rolled-back transaction reached the database"
    )


def test_return_of_capital_failure_rolls_back(tmp_path, monkeypatch):
    gl, engine = _setup(tmp_path)
    db = tmp_path / "engine.db"
    assert engine.buy("ABC", "2026-01-10", D("10"), D("20"), "Checking Account")[0]
    before_txs = _durable_transaction_count(db)
    monkeypatch.setattr(engine, "_log_undo_snapshot", _boom)

    ok, msg = engine.record_return_of_capital("ABC", "2026-02-01", D("5"), "Checking Account")

    assert not ok and "nothing was posted" in msg
    assert _durable_transaction_count(db) == before_txs, (
        "the rolled-back transaction reached the database"
    )


def _superficial_loss_analysis(engine):
    """A real superficial loss: 10 units bought at 10, sold at 8 inside the
    61-day window, then 10 replacement units bought back at 8."""
    assert engine.buy("ABC", "2025-12-01", D("10"), D("10"), "Checking Account")[0]
    assert engine.sell("ABC", "2026-02-02", D("10"), D("8"), "Checking Account")[0]
    assert engine.buy("ABC", "2026-02-10", D("10"), D("8"), "Checking Account")[0]
    [row] = [r for r in engine.analyze_superficial_losses() if r["symbol"] == "ABC"]
    assert row["pending"] == D("20.00")
    return row


def test_superficial_loss_lot_failure_rolls_back_the_ledger(tmp_path, monkeypatch):
    gl, engine = _setup(tmp_path)
    db = tmp_path / "engine.db"
    row = _superficial_loss_analysis(engine)
    before_txs = _durable_transaction_count(db)
    before_lots = _durable_lot_rows(db)
    before_applied = _durable_superficial_applied_count(db)
    monkeypatch.setattr(engine, "_log_undo_snapshot", _boom)

    ok, msg = engine.apply_superficial_loss(row["realized_id"])

    assert not ok and "nothing was posted" in msg
    assert _durable_transaction_count(db) == before_txs, (
        "the rolled-back transaction reached the database"
    )
    assert _durable_lot_rows(db) == before_lots, (
        "the rolled-back action changed the durable lot rows"
    )
    assert _durable_superficial_applied_count(db) == before_applied, (
        "the rolled-back superficial-loss application left a durable applied row"
    )


def test_superficial_loss_apply_posts_and_raises_cost_basis_together(tmp_path):
    gl, engine = _setup(tmp_path)
    row = _superficial_loss_analysis(engine)
    before_txs = len(gl.transactions)

    ok, msg = engine.apply_superficial_loss(row["realized_id"])

    assert ok, msg
    assert len(gl.transactions) == before_txs + 1
    [lot] = engine.get_open_lots("ABC")
    assert lot.cost_basis_per_unit == D("10.00")   # 8 + 20 / 10
    conn, cur = gl._connect()
    try:
        cur.execute("SELECT COUNT(*) FROM sql_investment_superficial_applied")
        assert cur.fetchone()[0] == 1
    finally:
        conn.close()
    [after] = engine.analyze_superficial_losses()
    assert (after["applied"], after["pending"], after["status"]) == (D("20.00"), D("0"), "applied")


def test_split_failure_leaves_lots_untouched(tmp_path, monkeypatch):
    gl, engine = _setup(tmp_path)
    db = tmp_path / "engine.db"
    assert engine.buy("ABC", "2026-01-10", D("10"), D("20"), "Checking Account")[0]
    before_lots = _durable_lot_rows(db)
    monkeypatch.setattr(engine, "_log_undo_snapshot", _boom)

    ok, msg = engine.record_stock_split("ABC", "2026-02-01", D("2"), D("1"))

    assert not ok and "no lots were changed" in msg
    assert _durable_lot_rows(db) == before_lots, (
        "the rolled-back action changed the durable lot rows"
    )
