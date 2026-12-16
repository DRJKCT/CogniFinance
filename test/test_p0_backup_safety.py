"""P0-2: create_encrypted_backup must be atomic and never destroy the
previous backup.

Red test for the defect: the old implementation ran
``os.remove(backup_path)`` before ATTACH/sqlcipher_export, so a failed
export deleted the last good backup and left a partial file behind.
"""
import pytest
from sqlcipher3 import dbapi2 as sqlcipher3

import ledger
from ledger import GeneralLedger

DEK_HEX = "a" * 64


@pytest.fixture
def populated_ledger(tmp_path):
    gl = GeneralLedger(str(tmp_path / "main.db"), DEK_HEX)
    gl.create_account("Checking Account", "Asset")
    gl.create_account("Salary Income", "Revenue")
    ok, msg = gl.record_transaction(
        "2026-01-01",
        "Salary",
        [("Checking Account", 100.00, 0), ("Salary Income", 0, 100.00)],
    )
    assert ok is True, msg
    return gl


class _FailingExportCursor:
    """Delegates every statement except the export itself."""

    def __init__(self, real_cursor):
        self._real = real_cursor

    def execute(self, sql, *args, **kwargs):
        if "sqlcipher_export" in sql:
            raise sqlcipher3.OperationalError("simulated export failure")
        return self._real.execute(sql, *args, **kwargs)

    def __getattr__(self, name):
        return getattr(self._real, name)


def _transaction_descriptions(db_path, dek_hex=DEK_HEX):
    conn, cur = ledger.open_ledger_connection(str(db_path), dek_hex)
    try:
        cur.execute("SELECT description FROM sql_transactions ORDER BY id")
        return [row[0] for row in cur.fetchall()]
    finally:
        conn.close()


def test_failed_export_preserves_previous_backup(populated_ledger, tmp_path, monkeypatch):
    gl = populated_ledger
    backup_path = tmp_path / "backup.db"
    tmp_backup_path = tmp_path / "backup.db.tmp"

    ok, msg = gl.create_encrypted_backup(str(backup_path))
    assert ok is True, msg
    previous_bytes = backup_path.read_bytes()

    real_connect = gl._connect

    def failing_connect():
        conn, cur = real_connect()
        return conn, _FailingExportCursor(cur)

    monkeypatch.setattr(gl, "_connect", failing_connect)

    ok, msg = gl.create_encrypted_backup(str(backup_path))

    assert ok is False
    assert "simulated export failure" in msg
    # The previous backup is still there, byte-for-byte, and still readable.
    assert backup_path.exists(), "the previous backup was destroyed before a successful export"
    assert backup_path.read_bytes() == previous_bytes, (
        "the previous backup was replaced by a partial export"
    )
    assert not tmp_backup_path.exists()
    assert _transaction_descriptions(backup_path) == ["Salary"]


def test_successful_backup_replaces_destination_atomically(populated_ledger, tmp_path):
    gl = populated_ledger
    backup_path = tmp_path / "backup.db"

    ok, msg = gl.create_encrypted_backup(str(backup_path))
    assert ok is True, msg

    ok, msg = gl.record_transaction(
        "2026-01-02",
        "Groceries",
        [("Checking Account", 0, 10.00), ("Salary Income", 10.00, 0)],
    )
    assert ok is True, msg

    ok, msg = gl.create_encrypted_backup(str(backup_path))
    assert ok is True, msg
    assert not (tmp_path / "backup.db.tmp").exists()
    assert _transaction_descriptions(backup_path) == ["Salary", "Groceries"]
