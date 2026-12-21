"""
test_app_smoke.py -- the shell the user actually starts.

Nothing in the suite drove BudgetApp end to end: every screen was tested in
isolation, but the assembly (the stacked widget, the refresh map and the tab list)
was not. This is the stage-1 release path: construct the shell on a real ledger and
visit every screen.
"""
from pathlib import Path

from PySide6.QtCore import QEvent
from PySide6.QtWidgets import QApplication, QWidget

import config
import ui_config
import ui_main

#: The real file the app saves window geometry to. Derived from config.BASE_DIR
#: (which conftest never redirects) rather than config.UI_CONFIG_PATH, so this
#: stays the user's real path even after the autouse fixture patches the
#: UI_CONFIG_PATH constants to a temp file.
REAL_UI_CONFIG_PATH = config.BASE_DIR / "SystemState" / "ui_config.json"

EXPECTED_TABS = (
    "tab_overview", "tab_reconcile", "tab_transactions", "tab_transactions2",
    "tab_budgets", "tab_recurring", "tab_investments", "tab_charts",
    "tab_reports", "tab_accounts", "tab_balance", "tab_rules", "tab_taxes",
    "tab_sync", "tab_log", "tab_audit", "tab_settings",
    "tab_simple_home", "tab_simple_money", "tab_simple_plans",
    "tab_simple_reports", "tab_simple_sync", "tab_simple_settings",
    "tab_simple_investments", "tab_simple_taxes", "tab_simple_review",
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


def close(app, gl, qapp):
    """Drain the shell's queued 0 ms table callbacks, then delete it.

    Tabs queue ``QTimer.singleShot(0, ...)`` callbacks that touch their tables.
    Deleting the shell without draining them leaves the callbacks to fire in a
    later test, on a deleted QTableWidget, and the UI conftest fails that
    unrelated test as an exception escaped inside a Qt slot.
    """
    qapp.processEvents()
    app.close()
    app.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
    gl.close()


def test_the_shell_builds_every_screen(qapp, gl, monkeypatch):
    app = build(gl, monkeypatch)
    try:
        assert app.stacked_widget.count() == len(app._tab_names)
        for attr in EXPECTED_TABS:
            assert isinstance(getattr(app, attr), QWidget), attr
    finally:
        close(app, gl, qapp)


def _real_ui_config_snapshot():
    """Content and mtime of the user's real UI config, or None when absent."""
    try:
        stat = REAL_UI_CONFIG_PATH.stat()
    except FileNotFoundError:
        return None
    return REAL_UI_CONFIG_PATH.read_bytes(), stat.st_mtime_ns


def test_closing_the_shell_leaves_the_real_ui_config_untouched(qapp, gl, monkeypatch):
    """The close path saves the window size; it must not touch the real file.

    Regression: every UI gate rewrote the developer's real
    ``CogniSuite\\SystemState\\ui_config.json`` with the offscreen window size
    because conftest redirected the other state paths but not UI_CONFIG_PATH.
    """
    before = _real_ui_config_snapshot()

    attempted = []
    write_json = ui_config.atomic_secure_write_json

    def record_target(target, obj):
        attempted.append(Path(target))
        return write_json(target, obj)

    monkeypatch.setattr(ui_config, "atomic_secure_write_json", record_target)

    app = build(gl, monkeypatch)
    close(app, gl, qapp)

    # The close path must still persist the geometry ...
    assert attempted, "closing the shell must persist the window geometry"
    # ... and must never aim it at the user's real file. Recording the target
    # keeps this red even where writing outside the workspace is refused (then
    # _save_window_geometry swallows the failure), so the gate proves routing
    # instead of depending on write permissions.
    real = REAL_UI_CONFIG_PATH.resolve()
    offenders = [target for target in attempted if target.resolve() == real]
    assert offenders == [], f"the UI gate wrote the real ui_config: {offenders}"
    assert _real_ui_config_snapshot() == before


def test_every_screen_refreshes_without_raising(qapp, gl, monkeypatch):
    app = build(gl, monkeypatch)
    try:
        for index in range(app.stacked_widget.count()):
            app._refresh_current_tab(index)
            qapp.processEvents()
    finally:
        close(app, gl, qapp)
