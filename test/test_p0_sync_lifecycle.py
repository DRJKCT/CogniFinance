"""P0-4 (board card ``t_jxccpeo4``): the sync server's lifecycle.

Two defects, one session:

1. ``_handle_sync`` called ``SyncContext.request_shutdown()`` after *every*
   committed batch. The HTTP handler then stops ``serve_forever``, so the
   ACK's own advice -- "define the account on the desktop, then sync again" --
   can never be followed: the first batch ends the session. The explicit
   ``/api/shutdown`` route and the 5-minute UI timeout are the intended stops.
2. Auto-lock had no guard for a live sync server: locking closed the ledger
   while the server kept posting into the retired instance. The integrity
   audit already defers while sync is active; the lock must too.

The route-level tests drive ``desktop_sync_server._handle_sync`` exactly like
``CogniSyncHandler`` does; the lock tests use the real ``BudgetApp`` lock path.
"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

pytest.importorskip("PySide6")

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from types import SimpleNamespace

from PySide6.QtCore import QEvent
from PySide6.QtWidgets import QApplication

import desktop_sync_server as dss
import ui_config
import ui_main
from ledger import GeneralLedger
from protocol import decrypt_message, encrypt_message, envelope

DEK = "ab" * 32
KEY = b"k" * 32


# ---------------------------------------------------- route-level sync helpers ---

class _FakeHandshake:
    """_handle_sync only needs a confirmed session key."""

    def __init__(self, key: bytes):
        self._key = key

    def get_session_key(self) -> bytes:
        return self._key


def _fresh_ledger(path):
    gl = GeneralLedger(str(path), DEK)
    assert gl.set_base_currency("CAD")[0]
    return gl


def _new_session(gl, session_id: str, key: bytes) -> "dss.SyncContext":
    return dss.SyncContext(
        gl=gl,
        handshake=_FakeHandshake(key),
        session_id=session_id,
        http_token="http-token",
        pairing_code="000000",
        server_port=0,
    )


def _tx(tx_id: str, amount: str = "10.00",
        account: str = "Groceries") -> dict:
    return {
        "transaction_id": tx_id,
        "date": "2026-01-05",
        "description": f"phone {tx_id}",
        "lines": [
            {"account": account, "type": "DEBIT", "amount": amount},
            {"account": "Checking Account", "type": "CREDIT", "amount": amount},
        ],
    }


def _sync(ctx, key: bytes, transactions: list) -> dict:
    payload = {"transactions": transactions, "package_id": "pkg-lifecycle"}
    token = encrypt_message(
        key, envelope("transaction_batch", ctx.session_id, "phone", payload))
    code, body = dss._handle_sync(
        ctx, {"session_id": ctx.session_id, "encrypted_batch": token})
    assert code == 200, body
    return decrypt_message(key, body["encrypted_ack"])["payload"]


# ------------------------------------------------------------ 1. no shutdown ---

def test_two_batches_succeed_in_one_session(tmp_path):
    gl = _fresh_ledger(tmp_path / "two-batches.db")
    ctx = _new_session(gl, "session-two-batches", KEY)

    first = _sync(ctx, KEY, [_tx("T1")])
    assert first["accepted"] == ["T1"], first
    assert ctx.is_shutdown_requested is False, (
        "a committed batch must not stop the sync server; "
        "the session has to stay open for the next batch")

    second = _sync(ctx, KEY, [_tx("T2")])
    assert second["accepted"] == ["T2"], second
    assert ctx.is_shutdown_requested is False
    assert sorted(tx.imported_id for tx in gl.transactions) == [
        "android_T1", "android_T2"]


def test_a_held_account_can_be_defined_then_resynced(tmp_path):
    """The ACK says 'define the account, then sync again' -- and it must work."""
    gl = _fresh_ledger(tmp_path / "held-resync.db")
    ctx = _new_session(gl, "session-held", KEY)
    held_tx = _tx("T-held", account="New Expense Account")

    first = _sync(ctx, KEY, [held_tx])
    assert first["accepted"] == [], first
    assert [item["transaction_id"] for item in first["rejected"]] == ["T-held"]
    assert "T-held" in ctx.held_transactions
    assert ctx.is_shutdown_requested is False, (
        "the held batch must not stop the server: the user is about to define "
        "the account and sync again")

    ok, msg = ctx.create_account("New Expense Account", "Expense")
    assert ok, msg
    second = _sync(ctx, KEY, [held_tx])
    assert second["accepted"] == ["T-held"], second
    assert any(tx.imported_id == "android_T-held" for tx in gl.transactions)


def test_the_explicit_shutdown_route_still_stops_the_server(tmp_path):
    gl = _fresh_ledger(tmp_path / "explicit-shutdown.db")
    ctx = _new_session(gl, "session-shutdown", KEY)

    code, body = dss._handle_shutdown(ctx, {"session_id": ctx.session_id})

    assert code == 200
    assert body["status"] == "shutting_down"
    assert ctx.is_shutdown_requested is True


# --------------------------------------------------------------- 2. lock guard ---

class _Signal:
    def connect(self, *args, **kwargs):
        return None

    def __call__(self, *args, **kwargs):
        return None


class _NoBackgroundRunner:
    """BudgetApp schedules audits; a lifecycle test must not start one."""

    def __init__(self, *args, **kwargs):
        self._signals = {}

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return self._signals.setdefault(name, _Signal())

    def start(self, *args, **kwargs):
        raise AssertionError("the background audit must not start in this test")


@pytest.fixture
def shell(tmp_path, monkeypatch):
    """The real BudgetApp on a real encrypted ledger."""
    monkeypatch.setattr(ui_main, "TestRunnerManager", _NoBackgroundRunner)
    app = ui_main.BudgetApp(str(tmp_path / "ledger.db"), DEK)
    try:
        yield app
    finally:
        for sync_tab in _sync_tabs(app):
            sync_tab.sync_server = None
        # Drain the queued 0 ms Qt callbacks while the widgets still exist.
        # Deleting the shell first leaves them to fire on deleted objects in a
        # later test's event loop, which aborts the process (the same reason
        # test_app_smoke drains before deleting).
        QApplication.processEvents()
        app.close()
        app.deleteLater()
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)


def _sync_tabs(app):
    """The SyncTab in each presentation (Simple Mode embeds its own copy)."""
    tabs = [app.tab_sync, app.tab_simple_sync._sync_tab]
    return tabs


def _live_sync_server(app, ctx):
    """A stand-in for a CogniSyncServer with the given context."""
    return SimpleNamespace(
        sync_context=ctx,
        server_port=0,
        server_close=lambda: None,
        shutdown=lambda: None,
    )


def _attach_server(app, ctx, *, simple=False):
    tab = app.tab_simple_sync._sync_tab if simple else app.tab_sync
    server = _live_sync_server(app, ctx)
    tab.sync_server = server
    return server


def test_lock_is_deferred_while_a_sync_server_is_live(shell):
    live_gl = shell.gl
    ctx = dss.SyncContext(
        gl=live_gl,
        handshake=_FakeHandshake(KEY),
        session_id="session-during-lock",
        http_token="http-token",
        pairing_code="000000",
        server_port=0,
    )
    _attach_server(shell, ctx)

    shell._lock_now()

    assert shell._is_locked is False, (
        "auto-lock locked the books under a live sync server")
    assert shell.gl is live_gl, "the live ledger was retired by the lock"
    assert getattr(shell, "_retired_gl", None) is None
    assert getattr(shell, "_lock_screen", None) is None, (
        "the lock screen covered the app while sync was still live")

    # The server is still writing to the live ledger, not to a retired one.
    ack = _sync(ctx, KEY, [_tx("T-live")])
    assert ctx.gl is shell.gl
    assert ack["accepted"] == ["T-live"], ack
    assert any(tx.imported_id == "android_T-live"
               for tx in shell.gl.transactions)


def test_lock_is_deferred_by_the_simple_modes_embedded_sync_server(shell):
    """Simple Mode's SyncTab is a separate widget; the guard must see it too."""
    live_gl = shell.gl
    ctx = dss.SyncContext(
        gl=live_gl,
        handshake=_FakeHandshake(KEY),
        session_id="session-simple-lock",
        http_token="http-token",
        pairing_code="000000",
        server_port=0,
    )
    _attach_server(shell, ctx, simple=True)

    shell._lock_now()

    assert shell._is_locked is False, (
        "auto-lock ignored the live sync server embedded in Simple Mode")
    assert shell.gl is live_gl
    assert ctx.gl is live_gl


def test_lock_proceeds_once_the_sync_server_has_stopped(shell):
    live_gl = shell.gl
    ctx = dss.SyncContext(
        gl=live_gl,
        handshake=_FakeHandshake(KEY),
        session_id="session-after-lock",
        http_token="http-token",
        pairing_code="000000",
        server_port=0,
    )
    _attach_server(shell, ctx)
    shell._lock_now()
    assert shell._is_locked is False, "test setup: the first lock must defer"

    shell.tab_sync.sync_server = None
    shell._lock_now()

    assert shell._is_locked is True, (
        "the lock never ran after the sync server stopped")
    assert getattr(shell, "_retired_gl", None) is live_gl
    assert ui_config.is_ledger_locked() is True
