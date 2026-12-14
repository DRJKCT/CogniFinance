"""Slice 2 #7: first-run schema bootstrap without a hidden window."""
from bootstrap import initialize_database
from ledger import GeneralLedger


def test_bootstrap_creates_ledger_and_engine_tables(tmp_path):
    path = tmp_path / "fresh.db"
    initialize_database(str(path), "00" * 32)

    gl = GeneralLedger(str(path), "00" * 32)
    try:
        assert "Checking Account" in gl.accounts
        conn, cur = gl._connect()
        try:
            cur.execute("SELECT name FROM sqlite_master WHERE type='table'")
            names = {row[0] for row in cur.fetchall()}
        finally:
            conn.close()
    finally:
        gl.close()

    assert {
        "sql_accounts",
        "sql_investment_lots",
        "sql_crypto_lots",
        "sql_price_history",
        "sql_network_call_log",
        "sql_price_fetch_settings",
    } <= names
