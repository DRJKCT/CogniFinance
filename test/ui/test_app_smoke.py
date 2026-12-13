"""
test_app_smoke.py -- the shell the user actually starts.

Nothing in the suite drove BudgetApp end to end: every screen was tested in
isolation, but the assembly (the stacked widget, the refresh map and the tab list)
was not. This is the stage-1 release path: construct the shell on a real ledger and
visit every screen.
"""
from PyQt6.QtWidgets import QWidget

import ui_main

EXPECTED_TABS = (
    "tab_overview", "tab_reconcile", "tab_transactions", "tab_transactions2",
    "tab_budgets", "tab_recurring", "tab_investments", "tab_charts",
    "tab_reports", "tab_accounts", "tab_balance", "tab_rules", "tab_taxes",
    "tab_sync", "tab_log", "tab_audit", "tab_settings",
    "tab_simple_home", "tab_simple_money", "tab_simple_plans",
    "tab_simple_reports", "tab_simple_sync", "tab_simple_settings",
    "tab_simple_investments", "tab_simple_taxes",
)


class _Signal:
    """Enough of a Qt signal for BudgetApp's connections."""

    def connect(self, *args, **kwargs):
        return None

    def __call__(self, *args, **kwargs):
        return None


class _NoBackgroundRunner:
    """BudgetApp schedules the audit sequence; a smoke test must not start it."""

    def __init__(self, *args, **kwargs):
        self._signals = {}

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return self._signals.setdefault(name, _Signal())

    def start(self, *args, **kwargs):
        raise AssertionError("the background audit must not start in a smoke test")


def build(gl, monkeypatch):
    monkeypatch.setattr(ui_main, "TestRunnerManager", _NoBackgroundRunner)
    return ui_main.BudgetApp(gl.db_path, gl.dek_hex)


def close(app, gl):
    app.close()
    app.deleteLater()
    gl.close()


def test_the_shell_builds_every_screen(qapp, gl, monkeypatch):
    app = build(gl, monkeypatch)
    try:
        assert app.stacked_widget.count() == len(app._tab_names)
        for attr in EXPECTED_TABS:
            assert isinstance(getattr(app, attr), QWidget), attr
    finally:
        close(app, gl)


def test_every_screen_refreshes_without_raising(qapp, gl, monkeypatch):
    app = build(gl, monkeypatch)
    try:
        for index in range(app.stacked_widget.count()):
            app._refresh_current_tab(index)
            qapp.processEvents()
    finally:
        close(app, gl)
