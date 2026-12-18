"""P1-4 (card ``t_yv07fpnb``): sync resilience -- replay ids and the held queue.

Two defects, both about a retry that must be possible:

c1. A 409 (in-batch duplicate conflict) or 500 returned *after*
    ``decrypt_and_validate_message`` already recorded the envelope's
    ``message_id`` in the ReplayGuard leaves that id burned: the phone's
    corrected retry under the same message_id is refused as a replay. Only the
    ledger-commit-failure path restored the replay snapshot.
c2. ``SyncContext.reprocess_held`` posted every ready held transaction in one
    all-or-nothing batch and raised on the first failure, so one permanently
    unpostable held id wedged the whole held queue and there was no way to
    discard it.

The route-level tests drive ``desktop_sync_server._handle_sync`` exactly like
``CogniSyncHandler`` does; the held-queue tests use a real ``SyncContext`` and
a real encrypted ledger.
"""
import desktop_sync_server as dss
from ledger import GeneralLedger
from protocol import envelope, encrypt_message, decrypt_message

DEK = "00" * 32
KEY = b"k" * 32


class _FakeHandshake:
    """_handle_sync only needs a confirmed session key from the handshake."""

    def __init__(self, key: bytes):
        self._key = key

    def get_session_key(self) -> bytes:
        return self._key


def _fresh_ledger(path):
    gl = GeneralLedger(str(path), DEK)
    assert gl.set_base_currency("CAD")[0]
    return gl


def _new_session(gl, session_id: str, key: bytes = KEY) -> "dss.SyncContext":
    return dss.SyncContext(
        gl=gl,
        handshake=_FakeHandshake(key),
        session_id=session_id,
        http_token="http-token",
        pairing_code="000000",
        server_port=0,
    )


def _tx(tx_id: str, amount: str = "10.00", account: str = "Groceries") -> dict:
    return {
        "transaction_id": tx_id,
        "date": "2026-01-05",
        "description": f"phone {tx_id}",
        "lines": [
            {"account": account, "type": "DEBIT", "amount": amount},
            {"account": "Checking Account", "type": "CREDIT", "amount": amount},
        ],
    }


def _token(ctx, transactions, message_id: str = None, key: bytes = KEY) -> str:
    """Encrypt a batch, optionally forcing the envelope's message_id.

    A phone-side retry after a non-2xx response reuses the id it already chose
    for the batch; the replay guard is what must not remember the failed one.
    """
    env = envelope(
        "transaction_batch", ctx.session_id, "phone",
        {"transactions": transactions, "package_id": "pkg-p1-4"})
    if message_id is not None:
        env["message_id"] = message_id
    return encrypt_message(key, env)


def _handle(ctx, token: str) -> tuple:
    return dss._handle_sync(
        ctx, {"session_id": ctx.session_id, "encrypted_batch": token})


def _ack(key: bytes, body: dict) -> dict:
    return decrypt_message(key, body["encrypted_ack"])["payload"]


# ---------------------------------------------------------------- c1: replay id


def test_corrected_payload_retries_under_the_same_message_id_after_409(tmp_path):
    """A 409 in-batch duplicate conflict must not burn the envelope id."""
    gl = _fresh_ledger(tmp_path / "replay-409.db")
    ctx = _new_session(gl, "session-replay-409")
    message_id = "phone-message-id-409"

    # Two copies of T1 with different content: the batch is refused before
    # anything is posted, but the envelope's replay id was already recorded.
    code, body = _handle(ctx, _token(
        ctx, [_tx("T1", "10.00"), _tx("T1", "99.00")], message_id))
    assert code == 409, body
    assert gl.transactions == []

    # The phone corrects the payload and retries it under the same message id.
    code, body = _handle(ctx, _token(ctx, [_tx("T1", "10.00")], message_id))
    assert code == 200, body

    ack = _ack(KEY, body)
    assert ack["accepted"] == ["T1"]
    assert ack["rejected"] == []
    assert [tx.imported_id for tx in gl.transactions] == ["android_T1"]


def test_corrected_payload_retries_under_the_same_message_id_after_500(tmp_path):
    """A processing failure after decryption must not burn the envelope id."""
    gl = _fresh_ledger(tmp_path / "replay-500.db")
    ctx = _new_session(gl, "session-replay-500")
    message_id = "phone-message-id-500"

    # Malformed payload: decryption succeeds, then processing raises.
    code, body = _handle(ctx, _token(ctx, "not-a-list", message_id))
    assert code == 500, body
    assert gl.transactions == []

    code, body = _handle(ctx, _token(ctx, [_tx("T1")], message_id))
    assert code == 200, body

    ack = _ack(KEY, body)
    assert ack["accepted"] == ["T1"]
    assert [tx.imported_id for tx in gl.transactions] == ["android_T1"]


def test_a_committed_batch_still_consumes_its_message_id(tmp_path):
    """The fix must not make successful batches replayable."""
    gl = _fresh_ledger(tmp_path / "replay-success.db")
    ctx = _new_session(gl, "session-replay-success")

    token = _token(ctx, [_tx("T1")], "phone-message-id-success")
    code, body = _handle(ctx, token)
    assert code == 200, body

    code, _body = _handle(ctx, token)
    assert code == 403, (
        "a committed batch must stay replay-protected: its message id is spent")


# ------------------------------------------------------------ c2: held queue


_GOOD_HELD = {
    "transaction_id": "held-good",
    "date": "2026-01-07",
    "description": "Held coffee",
    "lines": [
        {"account": "Groceries", "type": "DEBIT", "amount": "12.00"},
        {"account": "Checking Account", "type": "CREDIT", "amount": "12.00"},
    ],
}

# Permanently unpostable: its accounts exist, but the amount never parses.
_BAD_HELD = {
    "transaction_id": "held-bad",
    "date": "2026-01-08",
    "description": "Held bad amount",
    "lines": [
        {"account": "Groceries", "type": "DEBIT", "amount": "not-a-number"},
        {"account": "Checking Account", "type": "CREDIT", "amount": "5.00"},
    ],
}


def _held_context(gl, held: dict) -> "dss.SyncContext":
    ctx = _new_session(gl, "session-held-queue")
    ctx.held_transactions = dict(held)
    return ctx


def test_a_failing_held_id_is_rejected_alone_and_the_queue_keeps_moving(tmp_path):
    gl = _fresh_ledger(tmp_path / "held-per-id.db")
    # The bad id is first: under the old all-or-nothing batch it raised before
    # the good id was even attempted.
    ctx = _held_context(gl, {
        "held-bad": dict(_BAD_HELD),
        "held-good": dict(_GOOD_HELD),
    })

    result = ctx.reprocess_held()  # must not raise

    assert result["posted"] == ["held-good"]
    assert [tx.imported_id for tx in gl.transactions] == ["android_held-good"]
    assert set(ctx.held_transactions) == {"held-bad"}
    assert [item["transaction_id"] for item in result["rejected"]] == ["held-bad"]
    assert "held-good" in ctx.desktop_ledger.accepted

    # A retry keeps moving: the good id is gone, only the bad id is tried and
    # rejected again -- still without raising.
    again = ctx.reprocess_held()
    assert again["posted"] == []
    assert [item["transaction_id"] for item in again["rejected"]] == ["held-bad"]
    assert set(ctx.held_transactions) == {"held-bad"}
    assert [tx.imported_id for tx in gl.transactions] == ["android_held-good"]


def test_a_failing_held_id_can_be_discarded(tmp_path):
    gl = _fresh_ledger(tmp_path / "held-discard.db")
    ctx = _new_session(gl, "session-held-discard")

    # A held transaction whose account was never defined (real sync path) ...
    code, body = _handle(
        ctx, _token(ctx, [_tx("held-unknown", account="Never Defined")]))
    assert code == 200, body
    assert "held-unknown" in ctx.held_transactions
    assert ctx.unknown_accounts == {"Never Defined"}

    # ... plus one that cannot post even though its accounts exist.
    with ctx._state_lock:
        ctx.held_transactions["held-bad"] = dict(_BAD_HELD)

    result = ctx.reprocess_held()
    assert result["posted"] == []
    assert [item["transaction_id"] for item in result["rejected"]] == ["held-bad"]
    assert result["still_missing"] == ["Never Defined"]
    assert set(ctx.held_transactions) == {"held-bad", "held-unknown"}

    # The permanently unpostable id can be discarded on its own.
    assert ctx.discard_held("held-bad") is True
    assert "held-bad" not in ctx.held_transactions
    assert "held-bad" not in ctx.desktop_ledger.accepted
    assert set(ctx.held_transactions) == {"held-unknown"}
    assert ctx.unknown_accounts == {"Never Defined"}

    # Discarding the last held transaction clears the account prompt too.
    assert ctx.discard_held("held-unknown") is True
    assert ctx.held_transactions == {}
    assert ctx.unknown_accounts == set()

    # Idempotent and unknown ids report False, they do not raise.
    assert ctx.discard_held("held-unknown") is False
    assert ctx.discard_held("never-held") is False

    code, status = dss._handle_status(ctx, {})
    assert code == 200
    assert status["held_transaction_ids"] == []
    assert status["held_transaction_count"] == 0
