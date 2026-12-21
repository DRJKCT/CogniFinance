"""
test_audit_account_events.py -- the audit tab's separate account-event section.

The section reads the account chain only, tolerates a database written before
the chain existed, and can be rebound to a new ledger.
"""
import os
import pathlib
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

pytest.importorskip("PySide6")

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from PySide6.QtWidgets import QApplication

from audit import AuditLogReader
from audit_tab import AuditTab
from ledger import GeneralLedger

DEK = "ab" * 32


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def _ledger(tmp_path, name):
    return GeneralLedger(str(tmp_path / name), DEK)


def test_the_reader_returns_account_events(tmp_path):
    gl = _ledger(tmp_path, "a.db")
    gl.create_account("Wallet", "Asset")
    reader = AuditLogReader(str(tmp_path / "a.db"), DEK)

    events = reader.get_account_events()
    assert events[0]["stored_name"] == "Wallet"
    assert events[0]["event"] == "create"
    assert reader.account_events_status() is None


def test_the_tab_tolerates_a_database_without_the_table(app, tmp_path):
    gl = _ledger(tmp_path, "a.db")
    conn, cur = gl._connect()
    try:
        cur.execute("DROP TABLE sql_account_events")
        conn.commit()
    finally:
        conn.close()

    tab = AuditTab(str(tmp_path / "a.db"), DEK)
    assert tab.account_events_table.rowCount() == 0
    assert "unverified" in tab.account_events_status.text()


def test_the_tab_can_be_rebound(app, tmp_path):
    a = _ledger(tmp_path, "a.db")
    b = _ledger(tmp_path, "b.db")
    b.create_account("Wallet", "Asset")

    tab = AuditTab(str(tmp_path / "a.db"), DEK)
    tab.rebind(str(tmp_path / "b.db"), DEK)

    assert tab.reader.db_path == str(tmp_path / "b.db")
    assert tab.account_events_table.rowCount() >= 1
