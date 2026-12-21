"""Slice 3 #5: sync state reaches the Simple tab, not just a signal.

The two tests below are the old signal-level checks: "a signal fired" and "a
pixmap attribute was copied". A Simple tab that ignores the signal passes
both. The last test drives a real status result through the real
SyncTab._apply_status path -- the one the status poll uses -- and asks the
widgets the user actually sees, so ignoring the signal fails it.
"""
from types import SimpleNamespace

from PySide6.QtGui import QPixmap

import desktop_sync_server as dss
import simple_sync_tab
import sync_tab
from ledger import GeneralLedger


class _FakeHandshake:
    """SyncContext only needs a confirmed session key for these UI tests."""

    def get_session_key(self):
        return b"k" * 32


def _fresh(tmp_path):
    gl = GeneralLedger(str(tmp_path / "sync.db"), "00" * 32)
    assert gl.set_base_currency("CAD")[0]
    return gl


def _held_bad_tx():
    return {
        "transaction_id": "held-bad",
        "date": "2026-01-08",
        "description": "Held bad amount",
        "lines": [
            {"account": "Groceries", "type": "DEBIT", "amount": "not-a-number"},
            {"account": "Checking Account", "type": "CREDIT", "amount": "5.00"},
        ],
    }


def test_stop_emits_state_changed(qapp, tmp_path):
    tab = sync_tab.SyncTab(_fresh(tmp_path))
    heard = []
    tab.sync_state_changed.connect(lambda: heard.append(True))
    try:
        tab._stop_mobile_sync_internal(from_server=True)
        assert heard
    finally:
        tab.deleteLater()


def test_simple_tab_copies_the_qr_pixmap(qapp, tmp_path):
    tab = simple_sync_tab.SimpleSyncTab(_fresh(tmp_path))
    try:
        tab._sync_tab.sync_qr_pixmap = QPixmap(10, 10)
        tab._sync_ui_from_embedded()
        assert tab._sync_qr_pixmap is not None
    finally:
        tab.deleteLater()


def test_a_sync_status_update_reaches_the_visible_simple_screen(qapp, tmp_path):
    """A real SyncTab status result must reach the Simple widgets.

    `_apply_status` is the real method the status bridge calls; it only
    needs a non-None server as its "a sync is running" sentinel, so an
    empty object stands in for the server. Everything after it -- the
    sync_state_changed.emit(), the Simple tab's signal connection and the
    copy onto its labels/pixmap -- is the production path.
    """
    tab = simple_sync_tab.SimpleSyncTab(_fresh(tmp_path))
    try:
        embedded = tab._sync_tab
        # A real QR image, as start_mobile_sync renders one.
        embedded._render_sync_qr({"port": 4778, "desktop_ip": "127.0.0.1"})
        assert embedded.sync_qr_pixmap is not None
        embedded.sync_server = SimpleNamespace()

        embedded._apply_status({
            "handshake_confirmed": True,
            "reconnect_available": False,
            "peer_fingerprint": "phone-abc123",
            "unknown_accounts": ["Gifts", "Side Hustle"],
            "held_transaction_count": 3,
            "last_sync_cursor": "cursor-9",
        })

        # The labels on the Simple screen the user is looking at.
        assert tab.sync_state_label.text() == "Connected — handshake confirmed"
        assert tab.sync_handshake_label.text() == "Handshake: confirmed"
        assert tab.sync_peer_label.text() == "Phone identity: phone-abc123"
        assert tab.sync_last_cursor_label.text() == "Last sync cursor: cursor-9"
        assert tab.sync_accounts_label.text() == "Unknown accounts: Gifts, Side Hustle"
        assert tab.sync_held_label.text() == "Held transactions: 3"
        assert tab.sync_create_account_button.isEnabled() is True
        assert tab.sync_reprocess_button.isEnabled() is True

        # The QR image the Simple screen actually shows.
        assert tab._sync_qr_pixmap is embedded.sync_qr_pixmap
        shown = tab.sync_qr_label.pixmap()
        assert shown is not None and not shown.isNull(), (
            "the Simple screen must show the pixmap it copied from the running sync")
    finally:
        tab.deleteLater()


def _status_result(held_count=1, held_ids=None):
    return {
        "handshake_confirmed": True,
        "reconnect_available": False,
        "peer_fingerprint": "phone-abc123",
        "unknown_accounts": [],
        "held_transaction_count": held_count,
        "held_transaction_ids": held_ids or [],
        "last_sync_cursor": "cursor-9",
    }


def test_the_discard_held_control_discards_through_the_sync_context(qapp, tmp_path):
    """A permanently unpostable held id needs a user-visible way out."""
    tab = sync_tab.SyncTab(_fresh(tmp_path))
    try:
        ctx = dss.SyncContext(
            gl=tab.gl,
            handshake=_FakeHandshake(),
            session_id="session-discard-ui",
            http_token="http-token",
            pairing_code="000000",
            server_port=0,
        )
        ctx.held_transactions = {"held-bad": _held_bad_tx()}
        tab.sync_server = SimpleNamespace(sync_context=ctx)
        tab.poll_mobile_sync_status = lambda: None

        # The status result the poller applies arms the held-transaction actions.
        tab._apply_status(_status_result(held_ids=["held-bad"]))
        assert tab.sync_discard_button.isEnabled() is True

        assert tab.discard_sync_held("held-bad") is True
        assert "held-bad" not in ctx.held_transactions
        assert "Discarded held transaction held-bad." in tab.sync_log.toPlainText()
    finally:
        tab.deleteLater()


def test_the_simple_tab_mirrors_the_discard_held_control(qapp, tmp_path):
    tab = simple_sync_tab.SimpleSyncTab(_fresh(tmp_path))
    try:
        tab._sync_tab.sync_discard_button.setEnabled(True)
        tab._sync_ui_from_embedded()
        assert tab.sync_discard_button.isEnabled() is True
    finally:
        tab.deleteLater()
