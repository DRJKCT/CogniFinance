"""Slice 3 #5: sync state reaches the Simple tab and the QR pixmap is copied."""
from PyQt6.QtGui import QPixmap

import simple_sync_tab
import sync_tab
from ledger import GeneralLedger


def _fresh(tmp_path):
    gl = GeneralLedger(str(tmp_path / "sync.db"), "00" * 32)
    assert gl.set_base_currency("CAD")[0]
    return gl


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
