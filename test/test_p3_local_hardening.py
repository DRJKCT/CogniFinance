"""P3-7 local hardening (board card ``t_sxg6v8n8``).

Four local defects, each driven through the production path a user or the
startup code actually takes:

1. ``BudgetApp._on_lock_screen_unlocked`` caches the passphrase in the OS
   keyring even after a *recovery* unlock. ``main.py`` deliberately refuses to
   cache the recovery passphrase, so the lock screen must too.
2. A malformed ``ui_config.json`` (e.g. ``{"window_width": "1200"}``) makes
   ``main._load_saved_geometry`` hand a string back to the startup size
   arithmetic, which then raises ``TypeError``. Only finite positive numbers
   may be used; anything else must fall back to the screen defaults.
3. ``desktop_sync_server``'s GnuCash-style account-type inference has no
   caller, so "Create Missing Account" defaults every unknown account to
   ``Asset`` (``Expenses:Groceries`` becomes an Asset). The inference must feed
   the combo's default.
4. The status-poll worker emits on ``_status_bridge`` unguarded. If the widget
   is destroyed mid-flight the ``RuntimeError`` kills the thread before
   ``finished`` is emitted, and ``_status_in_flight`` stays ``True`` forever.
"""
import json
import threading
import time
from types import SimpleNamespace

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QComboBox, QDialog, QFormLayout

import main
import sync_tab
import ui_config
import ui_main


# ------------------------------------------------------------------ helpers ---

def _write_json(path, data):
    path.write_text(json.dumps(data), encoding="utf-8")


class _KeyringRecorder:
    """Stand-in for the OS keyring module."""

    def __init__(self):
        self.calls = []

    def set_password(self, service, key, value):
        self.calls.append((service, key, value))


class _Ledger:
    db_path = "C:/nowhere/ledger.db"


def _unlock_app():
    """A BudgetApp stand-in for the lock-screen handler.

    A real ``BudgetApp`` would open a real encrypted database; the handler only
    needs ``gl.db_path`` plus the three helpers it calls afterwards.
    """
    app = SimpleNamespace(
        gl=_Ledger(),
        _lock_screen=SimpleNamespace(save_to_keyring=True),
    )
    app._rebind_ledger_to_tabs = lambda dek_hex: None
    app._set_ledger_locked = lambda locked: None
    app._reset_auto_lock_timer = lambda: None
    return app


def _run_unlock(monkeypatch, passphrase, used_recovery):
    app = _unlock_app()
    keyring = _KeyringRecorder()
    monkeypatch.setattr(ui_main, "keyring", keyring)
    monkeypatch.setattr(ui_main, "GeneralLedger", lambda *a, **k: app.gl)
    monkeypatch.setattr(ui_main, "unlock_with_primary", lambda p: b"\x01" * 32)
    monkeypatch.setattr(ui_main, "unlock_with_recovery", lambda p: b"\x02" * 32)
    ui_main.BudgetApp._on_lock_screen_unlocked(app, passphrase, used_recovery)
    return keyring


# ------------------------------------------------- 1. recovery keyring cache ---

def test_recovery_unlock_never_caches_the_passphrase(monkeypatch):
    keyring = _run_unlock(monkeypatch, "recovery words, not the primary one", True)

    assert keyring.calls == [], (
        "the recovery passphrase must never be written to the OS keyring; "
        f"got {keyring.calls!r}")


def test_primary_unlock_still_caches_the_passphrase_when_offered(monkeypatch):
    keyring = _run_unlock(monkeypatch, "the primary passphrase", False)

    assert [call[2] for call in keyring.calls] == ["the primary passphrase"]


# ------------------------------------------------ 2. malformed saved geometry ---

def _saved_geometry(tmp_path, monkeypatch, data, raw=None):
    path = tmp_path / "ui_config.json"
    if raw is not None:
        path.write_text(raw, encoding="utf-8")
    else:
        _write_json(path, data)
    monkeypatch.setattr(ui_config, "UI_CONFIG_PATH", path)
    return main._load_saved_geometry()


def test_a_string_window_size_is_ignored(tmp_path, monkeypatch):
    saved = _saved_geometry(tmp_path, monkeypatch,
                            {"window_width": "1200", "window_height": "800"})

    assert saved == (None, None)


@pytest.mark.parametrize("width, height, expected", [
    (float("nan"), 700, (None, 700)),
    (700, float("inf"), (700, None)),
    (float("-inf"), float("nan"), (None, None)),
])
def test_non_finite_window_sizes_are_ignored(
        tmp_path, monkeypatch, width, height, expected):
    saved = _saved_geometry(tmp_path, monkeypatch,
                            {"window_width": width, "window_height": height})

    assert saved == expected


@pytest.mark.parametrize("width, height, expected", [
    (None, 700, (None, 700)),
    (True, 700, (None, 700)),
    (-1, 700, (None, 700)),
    (0, 700, (None, 700)),
    (1200, False, (1200, None)),
])
def test_missing_boolean_and_non_positive_window_sizes_fall_back(
        tmp_path, monkeypatch, width, height, expected):
    saved = _saved_geometry(tmp_path, monkeypatch,
                            {"window_width": width, "window_height": height})

    assert saved == expected


def test_a_finite_float_window_size_is_coerced_to_int(tmp_path, monkeypatch):
    saved = _saved_geometry(tmp_path, monkeypatch,
                            {"window_width": 1000.9, "window_height": 700.2})

    assert saved == (1000, 700)


def test_saved_geometry_is_safe_for_the_startup_clamp(tmp_path, monkeypatch):
    """The startup path clamps the saved size against the screen geometry.

    Passing a string (or NaN) to ``min``/``max`` raises; the coerced pair must
    work exactly like the live-screen default.
    """
    saved = _saved_geometry(tmp_path, monkeypatch,
                            {"window_width": "1200", "window_height": "800"})
    screen_w, screen_h = 1920, 1080
    last_w, last_h = saved
    assert last_w is None and last_h is None
    win_w = int(screen_w * 0.85)
    win_h = int(screen_h * 0.85)
    if last_w and last_h:  # pragma: no cover - exercised only on green
        win_w = max(min(last_w, screen_w), 960)
        win_h = max(min(last_h, screen_h), 600)
    assert isinstance(win_w, int) and isinstance(win_h, int)


# ------------------------------------------- 3. account-type inference wired ---

class _RecordingCreateDialog(QDialog):
    """A Create Missing Account dialog that records the combo's default."""

    defaults = []

    def exec(self):
        combo = self.findChild(QComboBox)
        _RecordingCreateDialog.defaults.append(combo.currentText())
        return QDialog.DialogCode.Rejected


class _SyncContext:
    def __init__(self, names):
        self.unknown_accounts = set(names)
        self._state_lock = threading.Lock()


def test_create_missing_account_defaults_to_the_inferred_type(monkeypatch):
    _RecordingCreateDialog.defaults = []
    tab = sync_tab.SyncTab(object())
    try:
        tab.sync_server = SimpleNamespace(sync_context=_SyncContext([
            "Expenses:Groceries", "Income:Salary", "Liabilities:Visa",
        ]))
        tab.poll_mobile_sync_status = lambda: None
        monkeypatch.setattr(sync_tab, "QDialog", _RecordingCreateDialog)

        tab.create_sync_accounts()

        assert _RecordingCreateDialog.defaults == [
            "Expense", "Revenue", "Liability"], (
            "Create Missing Account must offer the inferred type, not always "
            f"Asset; got {_RecordingCreateDialog.defaults!r}")
    finally:
        tab.deleteLater()


# ----------------------------------------------------- 4. status poll guard ---

def test_a_destroyed_poller_cannot_leave_the_in_flight_flag_stuck(monkeypatch):
    from shiboken6 import Shiboken

    tab = sync_tab.SyncTab(object())
    try:
        tab.sync_server = object()
        monkeypatch.setattr(
            sync_tab.SyncTab, "_request_status",
            staticmethod(lambda server, path: None))
        # The widget (and its bridge QObject) is destroyed while a poll is in
        # flight: emitting on the bridge now raises RuntimeError.
        Shiboken.delete(tab._status_bridge)
        tab._status_in_flight = False

        tab.poll_mobile_sync_status()

        deadline = time.monotonic() + 5.0
        while tab._status_in_flight and time.monotonic() < deadline:
            time.sleep(0.01)
        assert tab._status_in_flight is False, (
            "a poll worker whose bridge was destroyed must clear the "
            "in-flight flag so the poller keeps running")
    finally:
        tab.deleteLater()
