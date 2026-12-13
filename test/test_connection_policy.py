"""
test_connection_policy.py -- one connection policy for the whole app.

The ledger and the audit reader used to open the encrypted database with two
copies of the same pragmas. The copies had already drifted: the audit copy had
lost the sqlite_master probe and the "invalid passphrase" translation, so a wrong
key raised a raw database error from one and a ValueError from the other.
"""
import pytest

import audit
from ledger import GeneralLedger, open_ledger_connection

DEK = "ab" * 32
WRONG = "00" * 32


def make_db(tmp_path):
    path = str(tmp_path / "ledger.db")
    gl = GeneralLedger(path, DEK)
    gl.close()
    return path


def test_the_shared_opener_opens_the_ledger_database(tmp_path):
    path = make_db(tmp_path)

    conn, cur = open_ledger_connection(path, DEK)
    try:
        cur.execute("SELECT count(*) FROM sqlite_master")
        assert cur.fetchone()[0] > 0
    finally:
        conn.close()


def test_the_shared_opener_translates_a_wrong_key(tmp_path):
    path = make_db(tmp_path)

    with pytest.raises(ValueError, match="Failed to unlock"):
        open_ledger_connection(path, WRONG)


def test_the_audit_reader_uses_the_same_translation(tmp_path):
    path = make_db(tmp_path)
    reader = audit.AuditLogReader(path, WRONG)

    with pytest.raises(ValueError, match="Failed to unlock"):
        reader.get_account_events()
