"""P0-2 (board card ``t_i0u7oyyf``): every ledger consumer follows the unlock.

A lock closes the books; the unlock opens a *new* ``GeneralLedger`` on the same
file. Anything built against the old instance must be re-pointed, not just the
tabs somebody remembered to list. The reported failure: after a lock -> unlock,
``tab_overview`` / ``tab_accounts`` / ``tab_balance``, the ``ImportManager`` and
any ``SyncContext`` started before the lock still act on the abandoned ledger,
so an account created after the unlock is invisible to the live ledger and
posts fail.

These tests take the production lock -> unlock path and then exercise the
consumers that used to be left behind: the Accounts screen (create), the
Add/Edit screen (post), the import path and the sync path.
"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

pytest.importorskip("PySide6")

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from types import SimpleNamespace

from PySide6.QtCore import QEvent
from PySide6.QtWidgets import (
    QApplication, QComboBox, QDialog, QFileDialog, QLineEdit, QMessageBox,
)

import desktop_sync_server as dss
import ui_helpers
import ui_main
from ledger import GeneralLedger
from protocol import decrypt_message, encrypt_message, envelope

DEK = "ab" * 32
PASSPHRASE = "the passphrase that unlocks the books"


# --------------------------------------------------------------------- shell ---

class _Signal:
    """Enough of a Qt signal for BudgetApp's connections."""

    def connect(self, *args, **kwargs):
        return None

    def __call__(self, *args, **kwargs):
        return None


class _NoBackgroundRunner:
    """BudgetApp schedules audits; these tests must not start background work."""

    def __init__(self, *args, **kwargs):
        self._signals = {}

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return self._signals.setdefault(name, _Signal())

    def start(self, *args, **kwargs):
        raise AssertionError("the background audit must not start in this test")


class _MessageRecorder:
    """Record message boxes instead of blocking on them."""

    def __init__(self):
        self.records = []

    def install(self, monkeypatch):
        def make(kind):
            def fn(parent, title, text, *args, **kwargs):
                self.records.append((kind, str(title), str(text)))
                if kind == "question":
                    return QMessageBox.StandardButton.Yes
                return QMessageBox.StandardButton.Ok
            return staticmethod(fn)

        for kind in ("warning", "information", "critical", "question"):
            monkeypatch.setattr(QMessageBox, kind, make(kind))


@pytest.fixture
def shell(tmp_path, monkeypatch):
    """The real BudgetApp on a real encrypted ledger, as the user starts it."""
    db_path = tmp_path / "ledger.db"

    monkeypatch.setattr(ui_main, "TestRunnerManager", _NoBackgroundRunner)
    # A recovery/primary unlock must never touch the developer's OS keyring.
    monkeypatch.setattr(ui_main, "keyring", None)
    monkeypatch.setattr(ui_main, "unlock_with_primary",
                        lambda _passphrase: bytes.fromhex(DEK))
    _MessageRecorder().install(monkeypatch)

    # A fresh ledger seeds its chart of accounts (Checking Account/Groceries...).
    app = ui_main.BudgetApp(str(db_path), DEK)
    try:
        yield app
    finally:
        # Drain the queued 0 ms Qt callbacks while the widgets still exist.
        # Deleting the shell first leaves them to fire on deleted objects in a
        # later test's event loop, which aborts the process (the same reason
        # test_app_smoke drains before deleting).
        QApplication.processEvents()
        app.close()
        app.deleteLater()
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)


def _lock_then_unlock(app):
    """Drive the production lock -> unlock sequence; return (old, new) ledgers."""
    old_gl = app.gl
    app._lock_now()
    assert app._is_locked is True, "the lock did not engage"
    app._on_lock_screen_unlocked(PASSPHRASE, False)
    assert app._is_locked is False, "the unlock did not engage"
    assert app.gl is not old_gl, "the unlock must open a new ledger instance"
    return old_gl, app.gl


# ------------------------------------------------------- c1: every consumer ---

def test_lock_then_unlock_rebinds_every_ledger_consumer(shell):
    old_gl, new_gl = _lock_then_unlock(shell)

    stale = ui_helpers.objects_referencing(shell, old_gl)
    assert stale == [], (
        "these objects still hold the retired ledger after unlock: "
        + ", ".join(f"{type(obj).__name__}.{attr}" for obj, attr in stale))

    for name in ("tab_overview", "tab_accounts", "tab_balance"):
        assert getattr(shell, name).ledger is new_gl, (
            f"{name} still points at the retired ledger")

    # The ImportManager is not in the Qt child tree and keeps its own copy.
    assert shell.import_manager.gl is new_gl, (
        "ImportManager still imports into the retired ledger")


# ------------------------------- c2: an account created after unlock is usable ---

def test_an_account_created_after_unlock_can_be_posted_to(shell, monkeypatch):
    _old_gl, new_gl = _lock_then_unlock(shell)

    def fill_add_account_dialog(dialog):
        # The dialog holds the name edit and two combos (type + currency); the
        # currency combo's own line edit already carries the base currency.
        name_edit = next(
            (edit for edit in dialog.findChildren(QLineEdit)
             if not edit.text().strip()), None)
        assert name_edit is not None, "the Add Account dialog has no name field"
        name_edit.setText("Post-Unlock Account")
        dialog.findChildren(QComboBox)[0].setCurrentText("Expense")
        dialog.accept()
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(QDialog, "exec", fill_add_account_dialog)

    # The Accounts screen is one of the three that used to keep the old ledger.
    shell.add_new_account()
    assert "Post-Unlock Account" in new_gl.accounts, (
        "an account created on the Accounts screen after unlock is invisible to "
        "the live ledger")

    # Post to it through the Add/Edit screen, whose dropdowns the unlock refreshes.
    add_edit = shell.tab_transactions2
    from_index = add_edit.tx_from.findData("Checking Account")
    to_index = add_edit.tx_to.findData("Post-Unlock Account")
    assert from_index >= 0
    assert to_index >= 0, (
        "the Add/Edit screen never saw the account created after unlock")
    add_edit.tx_from.setCurrentIndex(from_index)
    add_edit.tx_to.setCurrentIndex(to_index)
    add_edit.tx_desc.setText("Post-unlock spend")
    add_edit.tx_amount.setText("12.34")
    add_edit.post_quick_transaction()

    posted = [tx for tx in new_gl.transactions
              if tx.description == "Post-unlock spend"]
    assert posted, "posting to the account created after unlock failed"


# ----------------------------------------------- c3: import path uses new gl ---

def test_the_import_path_uses_the_ledger_reopened_by_the_unlock(
        shell, tmp_path, monkeypatch):
    _old_gl, new_gl = _lock_then_unlock(shell)

    csv_path = _write_csv(tmp_path)
    monkeypatch.setattr(
        QFileDialog, "getOpenFileNames",
        staticmethod(lambda *args, **kwargs: ([str(csv_path)], "")))

    shell.import_manager.import_ledger_csv()

    imported = [tx for tx in new_gl.transactions
                if tx.description == "Imported after unlock"]
    assert imported, (
        "the import path wrote into the retired ledger; the live ledger never "
        "saw the imported transaction")


def _write_csv(tmp_path):
    """A ledger CSV that creates its own account and posts one transaction."""
    path = tmp_path / "after_unlock.csv"
    path.write_text(
        "Date,Description,Account,Type,Debit,Credit\n"
        "2026-01-05,Imported after unlock,Imported Account,Expense,12.34,\n"
        "2026-01-05,Imported after unlock,Checking Account,Asset,,12.34\n",
        encoding="utf-8")
    return path


# ----------------------------------------------------- c3: sync path uses new gl ---

class _FakeHandshake:
    """_handle_sync only needs a confirmed session key."""

    def __init__(self, key: bytes):
        self._key = key

    def get_session_key(self) -> bytes:
        return self._key


def _sync(ctx, key: bytes, transactions: list) -> dict:
    payload = {"transactions": transactions, "package_id": "pkg-unlock"}
    token = encrypt_message(
        key, envelope("transaction_batch", ctx.session_id, "phone", payload))
    code, body = dss._handle_sync(
        ctx, {"session_id": ctx.session_id, "encrypted_batch": token})
    assert code == 200, body
    return decrypt_message(key, body["encrypted_ack"])["payload"]


def _phone_tx(tx_id: str) -> dict:
    return {
        "transaction_id": tx_id,
        "date": "2026-01-05",
        "description": f"phone {tx_id}",
        "lines": [
            {"account": "Groceries", "type": "DEBIT", "amount": "10.00"},
            {"account": "Checking Account", "type": "CREDIT", "amount": "10.00"},
        ],
    }


def test_a_sync_context_started_before_the_unlock_is_rebound(shell):
    """A SyncContext owns its own ``gl``; the unlock must move that too."""
    key = b"k" * 32
    old_gl = shell.gl
    ctx = dss.SyncContext(
        gl=old_gl,
        handshake=_FakeHandshake(key),
        session_id="session-before-lock",
        http_token="http-token",
        pairing_code="000000",
        server_port=0,
    )
    server = SimpleNamespace(sync_context=ctx)
    shell.tab_sync.sync_server = server

    try:
        # Simulate the unlock: reopen the same database and rebind.
        new_gl = GeneralLedger(old_gl.db_path, old_gl.dek_hex)
        shell.gl = new_gl
        shell._retired_gl = old_gl
        shell._rebind_ledger_to_tabs(new_gl.dek_hex)

        assert ctx.gl is new_gl, (
            "the sync server started before the lock still writes into the "
            "retired ledger")

        ack = _sync(ctx, key, [_phone_tx("T-unlock")])
        assert ack["accepted"] == ["T-unlock"], ack
        assert any(tx.imported_id == "android_T-unlock"
                   for tx in new_gl.transactions), (
            "the sync batch did not reach the ledger reopened by the unlock")
    finally:
        shell.tab_sync.sync_server = None
