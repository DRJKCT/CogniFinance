"""Slice 3 #13 at behaviour level: the Simple "Show Reconciliation tab" toggle.

The old test stopped at "the checkbox emits, and it is in _collect_widgets".
A checkbox wired to nothing passes that. This drives the real toggle through
the real BudgetApp: the sidebar must stop offering the Reconciliation screen
immediately, and the saved choice must come back when the whole shell is built
again (a restart).

Only the background audit runner and the config file location are stubbed --
the sidebar, the tabs and `BudgetApp._apply_sidebar_for_mode` are the real
ones, so a toggle that is not wired to the sidebar cannot pass.
"""
import json

from PySide6.QtCore import QEvent
from PySide6.QtWidgets import QApplication, QToolButton

import ui_config
import ui_main

RECONCILE = "Reconciliation"


class _Signal:
    """Enough of a Qt signal for BudgetApp's connections."""

    def connect(self, *args, **kwargs):
        return None

    def __call__(self, *args, **kwargs):
        return None


class _NoBackgroundRunner:
    """BudgetApp schedules the audit sequence; a test must not start it."""

    def __init__(self, *args, **kwargs):
        self._signals = {}

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return self._signals.setdefault(name, _Signal())

    def start(self, *args, **kwargs):
        return None


def _sandbox_config(monkeypatch, tmp_path):
    """Point every config writer at a file under tmp_path, never the real one."""
    path = tmp_path / "ui_config.json"
    monkeypatch.setattr(ui_config, "UI_CONFIG_PATH", path)
    # ui_main imported the constant by value for the theme writer.
    monkeypatch.setattr(ui_main, "UI_CONFIG_PATH", path)
    return path


def _build(gl, monkeypatch):
    monkeypatch.setattr(ui_main, "TestRunnerManager", _NoBackgroundRunner)
    return ui_main.BudgetApp(gl.db_path, gl.dek_hex)


def _close(app, qapp):
    """Drain the shell's queued 0 ms table-fitting callbacks while its widgets
    are still alive, then delete it.

    Tabs queue `QTimer.singleShot(0, ...)` callbacks that touch their tables.
    A shell deleted without draining them leaves those callbacks to fire in a
    later test, on a deleted QTableWidget, and the UI conftest rightly fails
    that unrelated test.
    """
    qapp.processEvents()
    app.close()
    app.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)


def _reconcile_button(app):
    return app.sidebar.buttons[app._tab_names.index(RECONCILE)]


def _expand_more(app):
    """Open Simple Mode's "More" reveal, where the advanced screens live."""
    toggles = [w for w in getattr(app.sidebar, "_group_widgets", [])
               if isinstance(w, QToolButton)]
    assert toggles, "Simple Mode with advanced screens on must offer the More group"
    toggles[0].setChecked(True)


def test_the_real_simple_toggle_hides_the_sidebar_entry_immediately(
        qapp, tmp_path, gl, monkeypatch):
    _sandbox_config(monkeypatch, tmp_path)
    app = _build(gl, monkeypatch)
    try:
        app._apply_simple_mode(True, persist=False)
        # The toggle starts on; make the state explicit before driving it.
        app.tab_simple_settings.show_reconcile_check.setChecked(True)
        app._apply_sidebar_for_mode()
        _expand_more(app)

        button = _reconcile_button(app)
        assert button.isVisibleTo(app.sidebar), (
            "with advanced screens on, the Simple sidebar must offer Reconciliation")

        # Drive the real toggle the user clicks, not a signal spy.
        app.tab_simple_settings.show_reconcile_check.setChecked(False)

        assert not button.isVisibleTo(app.sidebar), (
            "unchecking Show Reconciliation must hide the Reconciliation entry "
            "immediately, not only after a restart")
        assert app.tab_settings.show_reconcile_check.isChecked() is False, (
            "the two Settings screens share one value")
        assert app._show_advanced_screens() is False
    finally:
        _close(app, qapp)


def test_the_saved_toggle_still_hides_the_entry_after_a_restart(
        qapp, tmp_path, gl, monkeypatch, ui_env):
    config_path = _sandbox_config(monkeypatch, tmp_path)

    first = _build(gl, monkeypatch)
    try:
        first._apply_simple_mode(True, persist=False)
        first.tab_simple_settings.show_reconcile_check.setChecked(False)
        # The real Save button path, which persists the shared "settings" section.
        first.tab_simple_settings._save_settings()
    finally:
        _close(first, qapp)

    saved = json.loads(config_path.read_text(encoding="utf-8"))
    assert saved["settings"]["show_reconcile"] is False, (
        "Save must write the toggle into the shared settings section")

    # A restart: a brand new shell over the same saved config.
    second = _build(gl, monkeypatch)
    try:
        assert second.tab_simple_settings.show_reconcile_check.isChecked() is False, (
            "the Simple Settings screen must reload the saved value")
        assert second.tab_settings.show_reconcile_check.isChecked() is False, (
            "the Pro Settings screen must reload the same saved value")

        second._apply_simple_mode(True, persist=False)

        assert not any(isinstance(w, QToolButton)
                       for w in getattr(second.sidebar, "_group_widgets", [])), (
            "a saved 'Show Reconciliation = off' must start with no advanced group")
        assert not _reconcile_button(second).isVisibleTo(second.sidebar)
    finally:
        _close(second, qapp)
