"""
test_ui_parity.py -- keeps Pro and Simple from drifting apart unnoticed.

Two checks, both cheap, both about DECLARATIONS rather than behaviour (the
behaviour is test_investments_ui.py's job):

1. CAPABILITIES: every screen-level capability, and whether Pro and Simple each
   offer it. The table must agree with what the drivers actually support, so
   adding a feature to one shell without updating this table fails the run,
   and closing a gap is a one-line edit here.

2. ENGINE_METHODS: every public method on InvestmentEngine and CryptoEngine,
   and what it is for. A new engine method that is not classified here fails
   the run. That is the "engine grew, UI did not" case.

`pytest -s -k gap_report` prints the current gaps.
"""
import inspect

from ui_drivers import ProDriver, SimpleDriver

TARGET_BOTH = {"pro": True, "simple": True}
PRO_ONLY = {"pro": True, "simple": False}

# capability id -> which shells offer it TODAY. `PRO_ONLY` entries are the gaps.
CAPABILITIES = {
    # investments: actions
    "inv.add_holding":          TARGET_BOTH,      # Simple: More -> Add holding
    "inv.buy":                  TARGET_BOTH,
    "inv.sell":                 TARGET_BOTH,
    "inv.sell_specific_lots":   TARGET_BOTH,
    "inv.income":               TARGET_BOTH,      # includes return of capital
    "inv.drip":                 TARGET_BOTH,
    "inv.split":                TARGET_BOTH,
    "inv.undo":                 TARGET_BOTH,
    "inv.account_save":         TARGET_BOTH,
    "inv.change_method":        TARGET_BOTH,      # Simple: More -> Holding settings
    "inv.set_price_currency":   TARGET_BOTH,
    "inv.affiliated_purchase":  TARGET_BOTH,      # Simple: More -> Tax review
    "inv.superficial_apply":    TARGET_BOTH,      # Simple: More -> Tax review
    "inv.csv_import":           TARGET_BOTH,
    # investments: what is shown
    "inv.view.market_value":          TARGET_BOTH,
    "inv.view.realized_lot_detail":   TARGET_BOTH,
    "inv.view.distributions":         TARGET_BOTH,   # Simple: More -> Income history
    "inv.view.superficial_losses":    TARGET_BOTH,   # Simple: More -> Tax review
    # crypto
    "crypto.add_wallet":        TARGET_BOTH,      # Simple: More -> Add wallet
    "crypto.add_holding":       TARGET_BOTH,      # Simple: More -> Add holding
    "crypto.buy":               TARGET_BOTH,
    "crypto.sell":              TARGET_BOTH,
    "crypto.transfer":          TARGET_BOTH,
    "crypto.undo":              TARGET_BOTH,
    "crypto.reward":            TARGET_BOTH,
    "crypto.csv_import":        TARGET_BOTH,
    "crypto.view.market_value": TARGET_BOTH,
}

# Tokens for engine methods that are not a screen capability.
READ = "read"            # data the screens read; no action of its own
HELPER = "helper"        # convenience wrapper or naming helper
TAX_FEED = "tax_feed"    # consumed by investment_tax_feed / the tax tab, not by these screens, by design
UNEXPOSED = "unexposed"  # a real feature with NO screen on either shell today

INVESTMENT_ENGINE_METHODS = {
    "add_holding": "inv.add_holding",
    "add_investment_account": "inv.account_save",
    "analyze_superficial_losses": "inv.view.superficial_losses",
    "apply_superficial_loss": "inv.superficial_apply",
    "buy": "inv.buy",
    "default_ledger_account_name": HELPER,
    "delete_affiliated_acquisition": "inv.affiliated_purchase",
    "export_realized_lots_csv": "inv.view.realized_lot_detail",
    "get_corporate_actions": UNEXPOSED,
    "get_distribution_totals": "inv.view.distributions",
    "get_distributions": "inv.view.distributions",
    "get_holding": READ,
    "get_holding_by_id": READ,
    "get_holdings_summary": READ,
    "get_investment_account": READ,
    "get_open_lots": READ,
    "get_quantity_held": READ,
    "get_realized_gains": READ,
    "get_realized_lot_rows": "inv.view.realized_lot_detail",
    "get_realized_lots": "inv.view.realized_lot_detail",
    "get_sheltered_activity": TAX_FEED,
    "get_superficial_exclusions": TAX_FEED,
    "get_tax_exclusions": TAX_FEED,
    "list_affiliated_acquisitions": "inv.affiliated_purchase",
    "list_holdings": READ,
    "list_investment_accounts": READ,
    "record_affiliated_acquisition": "inv.affiliated_purchase",
    "record_distribution": "inv.income",
    "record_dividend": HELPER,
    "record_dividend_reinvestment": "inv.drip",
    "record_return_of_capital": "inv.income",
    "record_stock_split": "inv.split",
    "rename_investment_account": UNEXPOSED,
    "sell": "inv.sell",
    "set_cost_basis_method": "inv.change_method",
    "set_investment_account_tax_status": "inv.account_save",
    "set_price_currency": "inv.set_price_currency",
    "void_last_transaction": "inv.undo",
}

CRYPTO_ENGINE_METHODS = {
    "add_holding": "crypto.add_holding",
    "add_wallet": "crypto.add_wallet",
    "buy": "crypto.buy",
    "get_holding": READ,
    "get_holdings_summary": READ,
    "get_open_lots": READ,
    "get_realized_gains": READ,
    "get_wallet": READ,
    "list_holdings": READ,
    "list_wallets": READ,
    "record_staking_reward": "crypto.reward",
    "sell": "crypto.sell",
    "transfer": "crypto.transfer",
    "void_last_transaction": "crypto.undo",
}

NON_CAPABILITY_TOKENS = {READ, HELPER, TAX_FEED, UNEXPOSED}


def _public_methods(cls):
    return {name for name, fn in inspect.getmembers(cls, inspect.isfunction) if not name.startswith("_")}


# ---------------------------------------------------------------- checks ---

def test_capability_table_matches_what_the_drivers_support():
    pro, simple = ProDriver.SUPPORTS, SimpleDriver.SUPPORTS
    declared_pro = {c for c, v in CAPABILITIES.items() if v["pro"]}
    declared_simple = {c for c, v in CAPABILITIES.items() if v["simple"]}
    assert pro == declared_pro, (
        f"Pro drifted from the table. Offered but undeclared: {sorted(pro - declared_pro)}; "
        f"declared but not offered: {sorted(declared_pro - pro)}")
    assert simple == declared_simple, (
        f"Simple drifted from the table. Offered but undeclared: {sorted(simple - declared_simple)}; "
        f"declared but not offered: {sorted(declared_simple - simple)}")


def test_every_capability_used_by_the_engine_map_is_declared():
    used = {v for table in (INVESTMENT_ENGINE_METHODS, CRYPTO_ENGINE_METHODS)
            for v in table.values() if v not in NON_CAPABILITY_TOKENS}
    assert used <= set(CAPABILITIES), f"engine map names unknown capabilities: {sorted(used - set(CAPABILITIES))}"


def test_every_public_investment_engine_method_is_classified():
    from investment_engine import InvestmentEngine
    actual = _public_methods(InvestmentEngine)
    declared = set(INVESTMENT_ENGINE_METHODS)
    assert actual == declared, (
        f"InvestmentEngine changed. New (classify them in this file, and decide whether either shell "
        f"needs a screen): {sorted(actual - declared)}; removed: {sorted(declared - actual)}")


def test_every_public_crypto_engine_method_is_classified():
    from crypto_engine import CryptoEngine
    actual = _public_methods(CryptoEngine)
    declared = set(CRYPTO_ENGINE_METHODS)
    assert actual == declared, (
        f"CryptoEngine changed. New (classify them in this file, and decide whether either shell "
        f"needs a screen): {sorted(actual - declared)}; removed: {sorted(declared - actual)}")


def test_gap_report(capsys):
    """Never fails. Run with -s to see where the shells differ today."""
    pro_only = sorted(c for c, v in CAPABILITIES.items() if v["pro"] and not v["simple"])
    simple_only = sorted(c for c, v in CAPABILITIES.items() if v["simple"] and not v["pro"])
    unexposed = sorted(f"{eng}.{name}" for eng, table in (("investment", INVESTMENT_ENGINE_METHODS),
                                                           ("crypto", CRYPTO_ENGINE_METHODS))
                       for name, v in table.items() if v == UNEXPOSED)
    with capsys.disabled():
        print("\n--- UI gap report ---")
        print(f"On Pro, missing from Simple ({len(pro_only)}):")
        for c in pro_only:
            print(f"   {c}")
        print(f"On Simple, missing from Pro ({len(simple_only)}): {simple_only or 'none'}")
        print(f"Engine features with no screen on either shell ({len(unexposed)}): {unexposed or 'none'}")