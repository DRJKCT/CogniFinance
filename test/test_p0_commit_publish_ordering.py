"""P0-9: a committed batch must never be reported as a failed commit.

commit_transaction() committed the durable batch first and then published the
pending rows into the in-memory accounts/transactions. If the publish loop
raised, the except branch called conn.rollback() after the commit (a no-op),
threw away the batch state and re-raised -- so the database held the rows while
memory had only been half-applied, and every caller reported "Ledger commit
failed" / "nothing was posted" for rows that were in fact durable.

The commit is the point of no return. Publishing is a display step: if it
fails, memory must be resynchronized from the database and the call must
return normally ("committed but not displayed"), never attempt a rollback.
"""
from decimal import Decimal

from ledger import GeneralLedger

D = Decimal


def _fresh(path):
    gl = GeneralLedger(str(path), "00" * 32)
    assert gl.set_base_currency("CAD")[0]
    return gl


def _post(gl, date="2026-01-05", description="row", amount="10"):
    ok, msg = gl.record_transaction(
        date, description,
        [("Checking Account", amount, "0"), ("Groceries", "0", amount)])
    assert ok, msg
    return gl.last_posted_id


class _RecordingConnection:
    """Delegating proxy so a test can see commit/rollback on the real batch."""

    def __init__(self, conn):
        self._conn = conn
        self.commit_calls = 0
        self.rollback_calls = 0

    def commit(self):
        self.commit_calls += 1
        return self._conn.commit()

    def rollback(self):
        self.rollback_calls += 1
        return self._conn.rollback()

    def close(self):
        return self._conn.close()

    def __getattr__(self, name):
        return getattr(self._conn, name)


class _ExplodingList(list):
    """The in-memory publish step's transactions list, failing every append."""

    def append(self, item):
        raise RuntimeError("in-memory publish failed")


def _disk_rows(path):
    """Rows as a freshly opened ledger reads them back from disk."""
    gl = GeneralLedger(str(path), "00" * 32)
    return [(t.id, t.date, t.description) for t in gl.transactions]


def _balances(gl):
    return {name: acc.get_balance() for name, acc in gl.accounts.items()}


def test_publish_failure_does_not_roll_back_a_committed_batch(tmp_path, caplog):
    path = tmp_path / "publish.db"
    gl = _fresh(path)
    gl.begin_transaction()
    proxy = _RecordingConnection(gl._active_transaction_conn)
    gl._active_transaction_conn = proxy
    tx_id = _post(gl, "2026-01-05", "batch row", "10")
    gl.transactions = _ExplodingList()  # force the in-memory publish to fail

    gl.commit_transaction()  # must not raise: the batch is already durable

    assert proxy.commit_calls == 1
    assert proxy.rollback_calls == 0, "rollback was attempted after a successful commit"
    assert "committed" in caplog.text.lower()
    assert "publish" in caplog.text.lower()

    # The row is durable: a brand-new ledger opened on the same encrypted file
    # reads it back, proving the commit really happened.
    disk = _disk_rows(path)
    assert (tx_id, "2026-01-05", "batch row") in disk

    # Memory was resynchronized from the database instead of being left
    # half-applied.
    assert [(t.id, t.date, t.description) for t in gl.transactions] == disk
    fresh = GeneralLedger(str(path), "00" * 32)
    assert _balances(gl) == _balances(fresh)
    assert gl.running_balance_as_of("Checking Account", "2026-01-31") == D("10")

    # The last posted id survives the reload and names the committed row.
    assert gl.last_posted_id == tx_id


def test_normal_commit_still_publishes_and_keeps_last_posted_id(tmp_path):
    path = tmp_path / "normal.db"
    gl = _fresh(path)
    gl.begin_transaction()
    proxy = _RecordingConnection(gl._active_transaction_conn)
    gl._active_transaction_conn = proxy
    tx_id = _post(gl, "2026-01-05", "normal row", "10")

    gl.commit_transaction()

    assert proxy.commit_calls == 1
    assert proxy.rollback_calls == 0
    assert [(t.id, t.date, t.description) for t in gl.transactions] == [
        (tx_id, "2026-01-05", "normal row")]
    assert gl.last_posted_id == tx_id
    assert _disk_rows(path) == [(tx_id, "2026-01-05", "normal row")]


def test_rollback_still_discards_the_batch_and_writes_nothing(tmp_path):
    path = tmp_path / "rollback.db"
    gl = _fresh(path)
    gl.begin_transaction()
    proxy = _RecordingConnection(gl._active_transaction_conn)
    gl._active_transaction_conn = proxy
    _post(gl, "2026-01-05", "discard me")

    gl.rollback_transaction()

    assert proxy.rollback_calls == 1
    assert gl.transactions == []
    assert _disk_rows(path) == []
