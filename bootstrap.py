"""First-run schema bootstrap without constructing a window.

The old first-run path built a hidden BudgetApp because the investment, crypto
and price tables are created lazily by their tabs. This seam owns that schema
work explicitly, so the app never needs a second window, timers or log handler.
"""
from ledger import GeneralLedger


def initialize_database(db_path: str, dek_hex: str) -> None:
    """Create the ledger schema and every lazily-created engine table."""
    gl = GeneralLedger(str(db_path), dek_hex)
    try:
        from investment_engine import InvestmentEngine
        from crypto_engine import CryptoEngine
        import network_call_log
        import price_fetch
        import price_history

        InvestmentEngine(gl)
        CryptoEngine(gl)
        network_call_log._init_db(gl)
        price_fetch._init_db(gl)
        price_history._init_db(gl)
    finally:
        gl.close()
