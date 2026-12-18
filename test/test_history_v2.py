"""
test_history_v2.py -- the transaction history's v2 rows and the version-aware verifier.

New rows carry actor, surface, a UTC timestamp and hash_version 2; old rows keep
their v1 payload and verify on that branch. The chain head is checked.
"""
import hashlib
import pathlib
import sys
from datetime import datetime, timezone

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

import pytest

import ledger as ledger_module
from ledger import GeneralLedger

DEK = "ab" * 32


def ledger(tmp_path):
    gl = GeneralLedger(str(tmp_path / "a.db"), DEK)
    gl.set_base_currency("CAD")
    return gl


def post(gl, **kwargs):
    return gl.record_transaction(
        "2026-01-05", "coffee",
        [("Groceries", "4.50", "0"), ("Checking Account", "0", "4.50")],
        **kwargs)


def history_rows(gl):
    conn, cur = gl._connect()
    try:
        cur.execute(
            "SELECT id, tx_id, change_type, changed_at, date, description, "
            "lines_json, change_reason, prev_hash, row_hash, actor, surface, "
            "hash_version FROM sql_transaction_history ORDER BY id")
        return cur.fetchall()
    finally:
        conn.close()


def test_a_new_row_is_v2_with_actor_surface_and_utc(tmp_path):
    gl = ledger(tmp_path)
    ok, message = post(gl, actor="tester", surface="test")
    assert ok, message

    row = history_rows(gl)[-1]
    assert row[10] == "tester"
    assert row[11] == "test"
    assert row[12] == 2
    assert row[3].endswith("+00:00")


def test_the_verifier_accepts_v1_and_v2_rows_in_one_chain(tmp_path):
    gl = ledger(tmp_path)

    # A hand-written row in the old format, chained before the new one.
    conn, cur = gl._connect()
    try:
        changed_at = "2026-01-01T00:00:00"
        prev = ledger_module.HISTORY_CHAIN_GENESIS
        payload = f"{None}created{changed_at}2026-01-01seed[]{''}{prev}"
        row_hash = hashlib.sha256(payload.encode("utf-8")).hexdigest()
        cur.execute(
            "INSERT INTO sql_transaction_history (tx_id, change_type, changed_at, "
            "date, description, lines_json, change_reason, prev_hash, row_hash) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (None, "created", changed_at, "2026-01-01", "seed", "[]", None, prev, row_hash))
        # A legacy row in a migrated database carries the keyed MAC the v4
        # migration backfills for pre-existing rows (the verifier requires it).
        row_id = cur.lastrowid
        cur.execute(
            "UPDATE sql_transaction_history SET row_mac = ? WHERE id = ?",
            (ledger_module._history_row_mac(
                gl._history_chain_key(), row_id, 1, row_hash), row_id))
        ledger_module._update_history_head(cur, gl._history_chain_key())
        conn.commit()
    finally:
        conn.close()

    ok, message = post(gl, actor="tester", surface="test")
    assert ok, message

    ok, message = gl.verify_audit_chain_integrity()
    assert ok, message


def test_tampering_a_v2_row_is_detected(tmp_path):
    gl = ledger(tmp_path)
    ok, message = post(gl, actor="tester", surface="test")
    assert ok, message

    conn, cur = gl._connect()
    try:
        cur.execute("UPDATE sql_transaction_history SET description = 'tampered' "
                    "WHERE id = (SELECT MAX(id) FROM sql_transaction_history)")
        conn.commit()
    finally:
        conn.close()

    ok, message = gl.verify_audit_chain_integrity()
    assert ok is False
    assert "history ID" in message or "Tampering" in message


def test_a_missing_history_head_is_detected(tmp_path):
    gl = ledger(tmp_path)
    ok, message = post(gl)
    assert ok, message

    conn, cur = gl._connect()
    try:
        cur.execute("DELETE FROM sql_ledger_meta WHERE key LIKE 'history_head_%'")
        conn.commit()
    finally:
        conn.close()

    ok, message = gl.verify_audit_chain_integrity()
    assert ok is False
    assert "head" in message.lower()


def test_the_golden_v2_payload_is_pinned(tmp_path):
    gl = ledger(tmp_path)
    gl._event_clock = lambda: datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
    ok, message = post(gl, actor="tester", surface="test")
    assert ok, message

    row = history_rows(gl)[-1]
    (hid, tx_id, change_type, changed_at, date, description, lines_json,
     change_reason, prev_hash, row_hash, actor, surface, hash_version) = row
    assert changed_at == "2026-01-01T12:00:00+00:00"
    payload = ledger_module._history_payload_v2(
        tx_id, change_type, changed_at, date, description, lines_json,
        change_reason, actor, surface, prev_hash)
    assert row_hash == hashlib.sha256(payload.encode("utf-8")).hexdigest()
    # Pinned with the fixed clock, actor and surface above.
    assert row_hash == "f4f670cb9e5696d66e473904b64e5035635a1d25d04ad698a5807a76ade8dd6d"
    assert payload.startswith('[1,"created","2026-01-01T12:00:00+00:00"')
