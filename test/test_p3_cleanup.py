"""P3-1 cleanup and nits.

Each test pins one item from the P3-1 card so a reintroduced dead owner, a
re-diverged duplicate or a regressed residual fails here instead of silently
surviving. Dead-owner tests assert the name is gone; residual tests assert the
visible behaviour that the cleanup had to fix.
"""
import importlib.util
import inspect
from decimal import Decimal as D
from pathlib import Path

import pytest

import crypto_engine
import currency
import csv_posters
import desktop_sync_server
import graphs
import html_renderers
import integrity_checker
import investment_engine
import investment_forms
import investment_support
import investments_tab
import investment_tax_feed
import ledger
import lot_matcher
import merchant_normalization
import ofx_import
import portfolio_valuation
import protocol
import reconcile_tab
import reconciliation_matcher
import recurring_engine
import report_builders
import report_engine
import simple_investments_tab
import superficial_loss
import sync_tab
import transaction_dialogs
import ui_main

ROOT = Path(__file__).resolve().parent.parent


def _fresh_ledger(tmp_path, name="p3_cleanup.db"):
    gl = ledger.GeneralLedger(str(tmp_path / name), "00" * 32)
    assert gl.set_base_currency("CAD")[0]
    return gl


# ---------------------------------------------------------------------------
# Dead / duplicate owners removed
# ---------------------------------------------------------------------------
def test_dead_owner_modules_and_index_are_gone():
    assert importlib.util.find_spec("tax_manager") is None
    assert importlib.util.find_spec("code_index") is None
    assert not (ROOT / "index.json").exists()


def test_dead_owner_functions_are_gone():
    assert not hasattr(ledger.GeneralLedger, "create_hot_backup")
    assert not hasattr(reconcile_tab.ReconcileTab, "_account_amount")
    assert not hasattr(protocol, "_spake2_debug")


def test_other_expenses_group_is_removed(tmp_path):
    gl = _fresh_ledger(tmp_path)
    data = gl.income_statement_data("2026-01-01", "2026-01-31")
    assert "other_expenses" not in data["groups"]
    # and the report builder no longer renders a section for it
    assert "other_expenses" not in inspect.getsource(report_builders)


def test_the_closing_flag_is_gone():
    assert "self._closing" not in inspect.getsource(ui_main.BudgetApp.__init__)
    assert "self._closing" not in inspect.getsource(ui_main.BudgetApp.closeEvent)


def test_the_unreachable_trust_store_removal_branch_is_gone():
    source = inspect.getsource(desktop_sync_server._handle_identity_announce)
    assert "trust_store.remove" not in source
    assert "old_fingerprint" not in source


# ---------------------------------------------------------------------------
# Duplicates unified
# ---------------------------------------------------------------------------
ZERO_OWNERS = [
    ledger,
    graphs,
    crypto_engine,
    csv_posters,
    html_renderers,
    investment_engine,
    investment_forms,
    investment_support,
    investments_tab,
    investment_tax_feed,
    lot_matcher,
    portfolio_valuation,
    reconciliation_matcher,
    simple_investments_tab,
    superficial_loss,
    transaction_dialogs,
]

CENT_OWNERS = [
    ledger,
    investment_support,
    investment_tax_feed,
    portfolio_valuation,
    recurring_engine,
    superficial_loss,
]


@pytest.mark.parametrize("module", ZERO_OWNERS, ids=[m.__name__ for m in ZERO_OWNERS])
def test_zero_has_one_owner(module):
    assert module.ZERO is currency.ZERO


@pytest.mark.parametrize("module", CENT_OWNERS, ids=[m.__name__ for m in CENT_OWNERS])
def test_cent_has_one_owner(module):
    assert module.CENT is currency.CENT


# ---------------------------------------------------------------------------
# Residuals
# ---------------------------------------------------------------------------
def test_expenses_by_category_honors_a_later_plus_one_sign(tmp_path):
    """An explicit +1 that comes after a -1 must win in the filtered map too.

    The raw aggregate treats a later dict entry's sign as the winner. The
    filtered (Expense-only) map used to strip an explicit +1 down to a plain
    name, so it could no longer override an earlier -1 and the tax summary
    disagreed with the exported detail by twice the amount.
    """
    gl = _fresh_ledger(tmp_path)
    ok, msg = gl.create_account("Office Supplies", "Expense")
    assert ok, msg
    ok, msg = gl.record_transaction(
        "2026-01-05", "pens",
        [("Office Supplies", "100.00", "0"), ("Checking Account", "0", "100.00")])
    assert ok, msg

    category_map = {
        "first": ["Office Supplies"],
        "second": [{"account": "Office Supplies", "sign": -1}],
        "third": [{"account": "Office Supplies", "sign": 1}],
    }
    raw = gl.aggregate_by_category("2026-01-01", "2026-01-31", category_map)
    filtered = gl.expenses_by_category("2026-01-01", "2026-01-31", category_map)

    assert raw["third"] == D("100.00")
    assert raw["first"] == raw["second"] == D("0.00")
    assert filtered["third"] == raw["third"]
    assert filtered["first"] == raw["first"]
    assert filtered["second"] == raw["second"]


def test_merchant_normalization_strips_trailing_noise_after_upper_casing():
    key, display = merchant_normalization.normalize_merchant("starbucks seattle wa")
    assert key == "STARBUCKS SEATTLE"
    assert display == "STARBUCKS SEATTLE"

    key, _display = merchant_normalization.normalize_merchant(
        "corner shop seattle wa 98101")
    assert key == "CORNER SHOP SEATTLE"


def test_ofx_balance_warning_reuses_the_shared_statement_sign_helper(
        monkeypatch, tmp_path):
    gl = _fresh_ledger(tmp_path)
    ok, msg = gl.record_transaction(
        "2026-12-01", "CARD PURCHASE",
        [("Groceries", "100.00", "0"), ("Credit Card", "0", "100.00")])
    assert ok, msg

    calls = []
    real = ofx_import.statement_balance_in_ledger_sign

    def tracked(account, balance):
        calls.append((account.account_type, balance))
        return real(account, balance)

    monkeypatch.setattr(ofx_import, "statement_balance_in_ledger_sign", tracked)

    # A card statement is in bank sign: -100.00 owed == +100.00 credit-normal.
    meta = {"account": "Credit Card", "ending_balance": "-100.00",
            "end_date": "2026-12-31"}
    assert ofx_import._balance_warning(gl, meta) is None
    assert calls, "the warning must normalise through the shared sign helper"
    assert calls[0][0] == "Liability"


def test_report_engine_money_uses_the_one_formatter():
    assert report_engine._money(D("1234.5"), "JPY") == "\u00a51,235"
    assert report_engine._money(D("-2.5"), "USD") == "($2.50)"


def test_the_no_code_formatter_follows_the_default_base_currency(monkeypatch):
    """The historical dollar look must come from DEFAULT_BASE_CURRENCY, not a literal."""
    monkeypatch.setattr(currency, "DEFAULT_BASE_CURRENCY", "GBP")
    assert currency.format_money(D("1.5")) == "\u00a31.50"


def test_the_integrity_pass_message_does_not_overclaim_the_suite():
    ok, summary = integrity_checker.evaluate_run(["4 passed in 2.0s"], 0)
    assert ok
    assert "self-test suite" not in summary.lower()


def test_cooldown_helpers_take_no_unused_db_dir(monkeypatch, tmp_path):
    path = tmp_path / ".integrity_cooldown.json"
    monkeypatch.setattr(integrity_checker, "INTEGRITY_COOLDOWN_PATH", path)

    assert integrity_checker.should_run_integrity_check() is True
    integrity_checker.save_cooldown_timestamp()
    assert integrity_checker.should_run_integrity_check(cooldown_days=7) is False


def test_deep_cooldown_helpers_take_no_unused_db_dir(monkeypatch, tmp_path):
    import deep_integrity_checker

    path = tmp_path / ".deep_cooldown.json"
    monkeypatch.setattr(deep_integrity_checker, "DEEP_COOLDOWN_PATH", path)

    assert deep_integrity_checker.should_run_deep_check() is True
    deep_integrity_checker.save_deep_cooldown_timestamp()
    assert deep_integrity_checker.should_run_deep_check(cooldown_days=90) is False


def test_a_failed_sync_server_start_resets_the_server(monkeypatch, tmp_path):
    gl = _fresh_ledger(tmp_path)
    tab = sync_tab.SyncTab(gl)
    try:
        class _FakeServer:
            def __init__(self, *args, **kwargs):
                self.bootstrap_data = {}

        class _BoomThread:
            def __init__(self, *args, **kwargs):
                raise RuntimeError("thread could not be started")

        messages = []

        class _Box:
            @staticmethod
            def critical(*args, **kwargs):
                messages.append(args)

        monkeypatch.setattr(sync_tab, "CogniSyncServer", _FakeServer)
        monkeypatch.setattr(sync_tab.threading, "Thread", _BoomThread)
        monkeypatch.setattr(sync_tab, "QMessageBox", _Box)

        tab.start_mobile_sync()

        assert tab.sync_server is None, (
            "a failed start must not leave the tab pointing at a dead server")
        assert messages, "the failure must still be surfaced to the user"
    finally:
        tab.deleteLater()
