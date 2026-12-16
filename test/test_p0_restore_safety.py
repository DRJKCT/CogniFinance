"""P0-1: execute_restore must validate restore candidates and keep the snapshot.

The failure this pins down: a corrupt, 0-byte or wrong-DEK file used to be
copied over the live encrypted database after a successful-looking message,
and the pre-restore snapshot was deleted.  These tests are deliberately
PyQt6-free: they drive BackupManager.execute_restore with real
GeneralLedger instances on tmp_path.
"""
from pathlib import Path

import backup_manager
from ledger import GeneralLedger, open_ledger_connection

DEK = "ab" * 32
OTHER_DEK = "cd" * 32


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def _seed_one_row(gl: GeneralLedger, description: str) -> None:
    ok, message = gl.record_transaction(
        "2026-01-01",
        description,
        [("Checking Account", 100, 0), ("Uncategorized Income", 0, 100)],
    )
    assert ok, message


def _live_ledger(tmp_path: Path, description: str = "live-original") -> GeneralLedger:
    gl = GeneralLedger(str(tmp_path / "live.db"), DEK)
    _seed_one_row(gl, description)
    return gl


def _descriptions(gl: GeneralLedger) -> list[str]:
    return [tx.description for tx in gl.get_transactions()]


def _backup_from(
    tmp_path: Path,
    name: str,
    description: str,
    dek: str = DEK,
) -> str:
    """Create a real encrypted backup whose rows are ``description``."""
    source = GeneralLedger(str(tmp_path / name), dek)
    _seed_one_row(source, description)
    backup_path = str(tmp_path / (name + ".backup"))
    ok, message = source.create_encrypted_backup(backup_path)
    assert ok, message
    source.close()
    return backup_path


def _close_spy(gl: GeneralLedger) -> list[str]:
    """Record whether the restore path called ledger.close()."""
    calls: list[str] = []
    original = gl.close

    def spy() -> None:
        calls.append("close")
        original()

    gl.close = spy
    return calls


def _assert_live_db_intact(tmp_path: Path, gl: GeneralLedger) -> None:
    """The same ledger can still query, and a fresh open sees the original row."""
    assert _descriptions(gl) == ["live-original"]
    fresh = GeneralLedger(str(tmp_path / "live.db"), DEK)
    try:
        assert [tx.description for tx in fresh.transactions] == ["live-original"]
    finally:
        fresh.close()


def _snapshot_files(tmp_path: Path) -> list[Path]:
    return [p for p in tmp_path.iterdir() if "snapshot" in p.name.lower()]


# ---------------------------------------------------------------------------
# c1: invalid candidates are refused before the live DB is touched
# ---------------------------------------------------------------------------
def test_corrupt_candidate_is_rejected_and_live_db_untouched(tmp_path):
    gl = _live_ledger(tmp_path)
    close_calls = _close_spy(gl)
    candidate = tmp_path / "corrupt.db"
    candidate.write_bytes(b"this is definitely not a sqlcipher database" * 8)

    ok, message = backup_manager.BackupManager(str(tmp_path)).execute_restore(
        gl, str(candidate)
    )

    assert ok is False
    assert message
    assert close_calls == [], "an invalid candidate must not close the live ledger"
    _assert_live_db_intact(tmp_path, gl)
    assert _snapshot_files(tmp_path) == [], (
        "candidate must be validated before any snapshot of the live DB is made"
    )


def test_zero_byte_candidate_is_rejected_and_live_db_untouched(tmp_path):
    gl = _live_ledger(tmp_path)
    close_calls = _close_spy(gl)
    candidate = tmp_path / "empty.db"
    candidate.write_bytes(b"")

    ok, message = backup_manager.BackupManager(str(tmp_path)).execute_restore(
        gl, str(candidate)
    )

    assert ok is False
    assert message
    assert close_calls == [], "an invalid candidate must not close the live ledger"
    _assert_live_db_intact(tmp_path, gl)
    assert _snapshot_files(tmp_path) == []


def test_wrong_dek_candidate_is_rejected_and_live_db_untouched(tmp_path):
    gl = _live_ledger(tmp_path)
    candidate = _backup_from(tmp_path, "other_dek_source.db", "other-dek-row", dek=OTHER_DEK)
    close_calls = _close_spy(gl)

    ok, message = backup_manager.BackupManager(str(tmp_path)).execute_restore(
        gl, candidate
    )

    assert ok is False
    assert message
    assert close_calls == [], "an invalid candidate must not close the live ledger"
    _assert_live_db_intact(tmp_path, gl)
    assert _snapshot_files(tmp_path) == []


# ---------------------------------------------------------------------------
# c2: a valid restore verifies the reopened DB and keeps the snapshot
# ---------------------------------------------------------------------------
def test_valid_restore_replaces_live_db_and_keeps_pre_restore_snapshot(tmp_path):
    gl = _live_ledger(tmp_path)
    candidate = _backup_from(tmp_path, "backup_source.db", "backup-row")
    close_calls = _close_spy(gl)

    ok, message = backup_manager.BackupManager(str(tmp_path)).execute_restore(
        gl, candidate
    )

    assert ok is True, message
    assert "restart" in message.lower(), "success message semantics must be kept"
    assert close_calls == ["close"], "the live ledger must be closed for the copy"

    snapshots = _snapshot_files(tmp_path)
    assert len(snapshots) == 1, "exactly one pre-restore snapshot must be kept"
    snapshot = snapshots[0]
    assert snapshot.parent == tmp_path, "the snapshot lives next to the live DB"
    assert str(snapshot) in message, "the success message must name the snapshot"

    # The kept snapshot holds the pre-restore rows.
    conn, cur = open_ledger_connection(str(snapshot), DEK)
    try:
        cur.execute("SELECT description FROM sql_transactions ORDER BY id")
        snapshot_rows = [row[0] for row in cur.fetchall()]
    finally:
        conn.close()
    assert "live-original" in snapshot_rows

    # The live DB now holds the backup's rows and opens with the same DEK.
    fresh = GeneralLedger(str(tmp_path / "live.db"), DEK)
    try:
        assert [tx.description for tx in fresh.transactions] == ["backup-row"]
    finally:
        fresh.close()
