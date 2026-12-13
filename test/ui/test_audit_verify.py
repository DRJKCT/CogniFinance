"""
test_audit_verify.py -- the audit tab runs the hash-chain verifier itself and
records the result where the reader shows it.

Before this, the verifier existed but had no production caller: only tests ran it,
and the audit tab displayed a "last verification" value that nothing wrote.
"""
from audit_tab import AuditTab


def seeded(gl):
    gl.create_account("Groceries", "Expense")
    ok, message = gl.post_simple_transaction(
        "2026-01-05", "Coffee", "Chequing", "Groceries", "5.00")
    assert ok, message
    return gl


def test_the_tab_verifies_a_sound_chain_and_records_it(qapp, gl):
    seeded(gl)
    tab = AuditTab(gl.db_path, gl.dek_hex, ledger=gl)

    tab.verify_now()

    assert "passed" in tab.integrity_status.text().lower()
    assert "passed" in (tab.reader.account_events_status() or "").lower()


def test_a_tampered_chain_is_reported_and_recorded_as_failed(qapp, gl):
    seeded(gl)
    conn, cur = gl._connect()
    cur.execute("DELETE FROM sql_ledger_meta WHERE key LIKE 'history_head_%'")
    conn.commit()
    conn.close()

    tab = AuditTab(gl.db_path, gl.dek_hex, ledger=gl)
    tab.verify_now()

    assert "failed" in tab.integrity_status.text().lower()
    assert "failed" in (tab.reader.account_events_status() or "").lower()
