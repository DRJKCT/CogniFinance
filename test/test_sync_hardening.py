"""Slice 2 #16: sync-server hardening checks. P3-6: cross-session resend."""
import dataclasses
import json

import desktop_sync_server as dss
from ledger import GeneralLedger, money, open_ledger_connection
from protocol import decrypt_message, encrypt_message, envelope

_DEK = "00" * 32


def _durable_imported_ids(db_path) -> list:
    """Reopen the encrypted DB and read the committed sync rows."""
    conn, cur = open_ledger_connection(str(db_path), _DEK)
    try:
        cur.execute("SELECT imported_id FROM sql_transactions ORDER BY id")
        return [row[0] for row in cur.fetchall()]
    finally:
        conn.close()


# --- P3-6: a batch resent in a new session must be accepted idempotently -----
#
# DesktopLedger idempotency is per-session. A batch resent after a restart (a
# fresh SyncContext with an empty DesktopLedger) used to re-post every id, hit
# the ledger's duplicate imported_id guard and roll the whole batch back, so a
# phone that missed the ACK could never finish its retry. The ledger's
# imported_id column is the cross-session source of truth.


class _FakeHandshake:
    """_handle_sync only needs a confirmed session key from the handshake."""

    def __init__(self, key: bytes):
        self._key = key

    def get_session_key(self) -> bytes:
        return self._key


def _fresh_ledger(path):
    gl = GeneralLedger(str(path), _DEK)
    assert gl.set_base_currency("CAD")[0]
    return gl


def _new_session(gl, session_id: str, key: bytes) -> "dss.SyncContext":
    """A restart is a brand-new session: empty DesktopLedger/replay guard."""
    return dss.SyncContext(
        gl=gl,
        handshake=_FakeHandshake(key),
        session_id=session_id,
        http_token="http-token",
        pairing_code="000000",
        server_port=0,
    )


def _tx(tx_id: str, amount: str = "10.00") -> dict:
    return {
        "transaction_id": tx_id,
        "date": "2026-01-05",
        "description": f"phone {tx_id}",
        "lines": [
            {"account": "Groceries", "type": "DEBIT", "amount": amount},
            {"account": "Checking Account", "type": "CREDIT", "amount": amount},
        ],
    }


def _sync(ctx, key: bytes, transactions: list) -> dict:
    payload = {"transactions": transactions, "package_id": "pkg-1"}
    token = encrypt_message(
        key, envelope("transaction_batch", ctx.session_id, "phone", payload))
    code, body = dss._handle_sync(
        ctx, {"session_id": ctx.session_id, "encrypted_batch": token})
    assert code == 200, body
    return decrypt_message(key, body["encrypted_ack"])["payload"]


def test_resend_in_a_new_session_is_accepted_once(tmp_path):
    key = b"k" * 32
    db = tmp_path / "sync.db"
    batch = [_tx("T1"), _tx("T2")]

    first = _fresh_ledger(db)
    ack = _sync(_new_session(first, "session-a", key), key, batch)
    assert sorted(ack["accepted"]) == ["T1", "T2"]
    assert ack["rejected"] == []
    assert ack["conflicted"] == []

    # The desktop restarts: same database, brand-new ledger/session state, and
    # the phone resends because it never saw the first ACK.
    restarted = GeneralLedger(str(db), _DEK)
    ack2 = _sync(_new_session(restarted, "session-b", key), key, batch)

    assert sorted(ack2["accepted"]) == ["T1", "T2"]
    assert ack2["rejected"] == []
    assert ack2["conflicted"] == []
    # Accepted once: the two committed rows are not duplicated.
    assert sorted(t.imported_id for t in restarted.transactions) == [
        "android_T1", "android_T2"]


def test_new_session_resend_with_edited_content_rejects_only_that_id(tmp_path):
    key = b"k" * 32
    db = tmp_path / "sync-edit.db"

    first = _fresh_ledger(db)
    assert _sync(_new_session(first, "session-a", key), key,
                 [_tx("T1")])["accepted"] == ["T1"]

    restarted = GeneralLedger(str(db), _DEK)
    # T1 was edited on the phone under the same id -- a genuine conflict. T2 is
    # new. The conflict must not roll back T2 or duplicate/overwrite T1.
    ack = _sync(_new_session(restarted, "session-b", key), key,
                [_tx("T1", amount="99.00"), _tx("T2")])

    assert ack["accepted"] == ["T2"]
    assert [item["transaction_id"] for item in ack["conflicted"]] == ["T1"]
    assert ack["rejected"] == []
    by_imported = {t.imported_id: t for t in restarted.transactions}
    assert sorted(by_imported) == ["android_T1", "android_T2"]
    assert any(line.dr == money("10.00") for line in by_imported["android_T1"].lines)


def test_duplicate_id_racing_the_pre_check_does_not_roll_back_the_batch(
        tmp_path, monkeypatch):
    key = b"k" * 32
    db = tmp_path / "sync-race.db"

    first = _fresh_ledger(db)
    assert _sync(_new_session(first, "session-a", key), key,
                 [_tx("T1")])["accepted"] == ["T1"]

    restarted = GeneralLedger(str(db), _DEK)
    real_lookup = dss._find_committed_ledger_transaction
    calls = {"count": 0}

    def racing_lookup(gl, tx):
        calls["count"] += 1
        if calls["count"] == 1:
            # Simulate the id becoming committed just after the pre-check.
            return (False, None)
        return real_lookup(gl, tx)

    monkeypatch.setattr(dss, "_find_committed_ledger_transaction", racing_lookup)
    ack = _sync(_new_session(restarted, "session-b", key), key,
                [_tx("T1"), _tx("T2")])

    # The duplicate-imported_id failure is settled as accept-once; the batch is
    # not rolled back and T2 still commits.
    assert sorted(ack["accepted"]) == ["T1", "T2"]
    assert ack["rejected"] == []
    assert ack["conflicted"] == []
    assert sorted(t.imported_id for t in restarted.transactions) == [
        "android_T1", "android_T2"]


def test_commit_failure_does_not_mislabel_previously_accepted_retry(tmp_path):
    key = b"k" * 32
    db = tmp_path / "sync-fail.db"
    gl = _fresh_ledger(db)
    ctx = _new_session(gl, "session-a", key)

    assert _sync(ctx, key, [_tx("T1")])["accepted"] == ["T1"]

    # Second batch retries the already-accepted T1 and adds T2; force the
    # ledger commit to fail so the batch rolls back.
    def failing_commit():
        raise RuntimeError("simulated commit failure")

    original_commit = gl.commit_transaction
    gl.commit_transaction = failing_commit
    try:
        ack = _sync(ctx, key, [_tx("T1"), _tx("T2")])
    finally:
        gl.commit_transaction = original_commit

    rejected_ids = [item["transaction_id"] for item in ack["rejected"]]
    # T1 was accepted by an earlier batch: it must not be reported as a
    # ledger-commit failure, and only the genuinely rolled-back T2 is rejected.
    assert "T1" not in rejected_ids
    assert "T1" in ack["accepted"]
    assert rejected_ids == ["T2"]
    # Reopen the database: the failed batch's T2 is not durable, and T1's
    # committed row is still the only transaction on disk.
    assert _durable_imported_ids(db) == ["android_T1"], (
        "the failed batch's T2 reached the database, or T1's committed row was lost"
    )


def test_income_inference_uses_a_valid_account_type():
    patterns = dict(dss.ACCOUNT_TYPE_PATTERNS)
    assert patterns["Income:"] == "Revenue"
    assert patterns["Revenue:"] == "Revenue"
    assert patterns["Income:"] in dss.ACCOUNT_TYPES


def test_fingerprint_is_published_through_one_secure_write(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(dss, "atomic_secure_write",
                        lambda path, data: calls.append((str(path), data)))

    target = str(tmp_path / "paired.json")
    dss._save_paired_phone_fingerprint("AB:CD", target)

    assert len(calls) == 1
    assert json.loads(calls[0][1])["fingerprint"] == "AB:CD"
    assert not (tmp_path / "paired.json.tmp").exists()


def test_sync_context_declares_one_unknown_account_hook():
    names = [field.name for field in dataclasses.fields(dss.SyncContext)]
    assert names.count("on_unknown_accounts") == 1


def test_batch_dedupes_identical_and_rejects_differing_ids():
    same_a = {"transaction_id": "T1", "amount": "10"}
    same_b = {"transaction_id": "T1", "amount": "10"}
    different = {"transaction_id": "T1", "amount": "99"}
    equivalent = lambda a, b: a == b

    deduped, conflict = dss._dedupe_batch([same_a, same_b], equivalent)
    assert conflict is None and deduped == [same_a]

    _deduped, conflict = dss._dedupe_batch([same_a, different], equivalent)
    assert conflict == "T1"
