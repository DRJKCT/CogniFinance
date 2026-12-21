"""P0-6: a restore candidate must be a CogniFinance ledger this build can read.

The defect: ``_validate_restore_candidate`` only checked that the file was
non-empty, opened with the DEK and held at least one ``sqlite_master``
object. A foreign, older or newer SQLCipher database was therefore copied
over the live database and reported as a successful restore, and the
migration runner silently accepted a stored version newer than this build.

These tests are PySide6-free: they drive BackupManager.execute_restore with
real GeneralLedger instances on tmp_path, and the down-version guard through
schema_migrations.run_migrations.
"""
from pathlib import Path

import pytest

import backup_manager
import schema_migrations
from ledger import GeneralLedger, open_ledger_connection

DEK = "ab" * 32
VERSION_TABLE = schema_migrations.VERSION_TABLE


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
    gl.checkpoint()
    return gl


def _backup_from(tmp_path: Path, name: str, description: str) -> str:
    source = GeneralLedger(str(tmp_path / name), DEK)
    _seed_one_row(source, description)
    backup_path = str(tmp_path / (name + ".backup"))
    ok, message = source.create_encrypted_backup(backup_path)
    assert ok, message
    source.close()
    return backup_path


def _close_spy(gl: GeneralLedger) -> list[str]:
    calls: list[str] = []
    original = gl.close

    def spy() -> None:
        calls.append("close")
        original()

    gl.close = spy
    return calls


def _live_db_bytes(tmp_path: Path) -> bytes:
    return (tmp_path / "live.db").read_bytes()


def _snapshot_files(tmp_path: Path) -> list[Path]:
    return [p for p in tmp_path.iterdir() if "pre_restore" in p.name.lower()]


def _version_rows(path: str) -> dict[str, int]:
    conn, cur = open_ledger_connection(path, DEK)
    try:
        cur.execute(f"SELECT name FROM sqlite_master WHERE type = 'table' AND name = ?",
                    (VERSION_TABLE,))
        if cur.fetchone() is None:
            return {}
        cur.execute(f"SELECT module, version FROM {VERSION_TABLE}")
        return {str(module): int(version) for module, version in cur.fetchall()}
    finally:
        conn.close()


def _set_version(path: str, module: str, version: int) -> None:
    conn, cur = open_ledger_connection(path, DEK)
    try:
        cur.execute(
            f"INSERT INTO {VERSION_TABLE} (module, version, updated_at) VALUES (?, ?, '') "
            f"ON CONFLICT(module) DO UPDATE SET version = excluded.version",
            (module, version),
        )
        conn.commit()
    finally:
        conn.close()


def _max_version(path: str, module: str) -> int | None:
    return _version_rows(path).get(module)


def _assert_rejected_before_touching_live(
    tmp_path: Path, gl: GeneralLedger, candidate: str, needle: str
) -> str:
    before = _live_db_bytes(tmp_path)
    close_calls = _close_spy(gl)

    ok, message = backup_manager.BackupManager(str(tmp_path)).execute_restore(
        gl, candidate
    )

    assert ok is False, message
    assert needle.lower() in message.lower(), message
    assert close_calls == [], "an invalid candidate must not close the live ledger"
    assert _live_db_bytes(tmp_path) == before, "the live DB must be byte-identical"
    assert _snapshot_files(tmp_path) == [], "no snapshot may be taken for a rejected candidate"
    # The same live ledger is still usable and still holds its own row.
    assert [tx.description for tx in gl.get_transactions()] == ["live-original"]
    return message


# ---------------------------------------------------------------------------
# c1: foreign, older and newer databases are rejected untouched
# ---------------------------------------------------------------------------
def test_foreign_database_is_rejected_and_live_db_untouched(tmp_path):
    gl = _live_ledger(tmp_path)
    candidate = str(tmp_path / "foreign.db")
    conn, cur = open_ledger_connection(candidate, DEK)
    try:
        cur.execute("CREATE TABLE foreign_app_state (id INTEGER PRIMARY KEY, value TEXT)")
        cur.execute("INSERT INTO foreign_app_state (value) VALUES ('not a ledger')")
        conn.commit()
    finally:
        conn.close()

    _assert_rejected_before_touching_live(tmp_path, gl, candidate, "ledger")


def test_older_database_is_rejected_and_live_db_untouched(tmp_path):
    gl = _live_ledger(tmp_path)
    candidate = _backup_from(tmp_path, "older_source.db", "older-row")
    current = _max_version(candidate, "ledger")
    assert current is not None and current > 2, "this build has at least v3 ledger schema"
    _set_version(candidate, "ledger", current - 1)

    _assert_rejected_before_touching_live(tmp_path, gl, candidate, "older")


def test_newer_database_is_rejected_and_live_db_untouched(tmp_path):
    gl = _live_ledger(tmp_path)
    candidate = _backup_from(tmp_path, "newer_source.db", "newer-row")
    current = _max_version(candidate, "ledger")
    assert current is not None
    _set_version(candidate, "ledger", current + 1)

    _assert_rejected_before_touching_live(tmp_path, gl, candidate, "newer")


def test_unknown_module_schema_is_rejected_and_live_db_untouched(tmp_path):
    gl = _live_ledger(tmp_path)
    candidate = _backup_from(tmp_path, "unknown_source.db", "unknown-row")
    _set_version(candidate, "future_module", 2)

    _assert_rejected_before_touching_live(tmp_path, gl, candidate, "newer")


def test_truncated_candidate_is_rejected_and_live_db_untouched(tmp_path):
    gl = _live_ledger(tmp_path)
    good = _backup_from(tmp_path, "truncated_source.db", "truncated-row")
    candidate = tmp_path / "truncated.db"
    candidate.write_bytes(Path(good).read_bytes()[:512])

    _assert_rejected_before_touching_live(
        tmp_path, gl, str(candidate), "readable encrypted database"
    )


# ---------------------------------------------------------------------------
# c2: a valid backup still restores, including investment schema versions
# ---------------------------------------------------------------------------
def test_valid_backup_still_restores_and_verifies(tmp_path):
    gl = _live_ledger(tmp_path)
    candidate = _backup_from(tmp_path, "valid_source.db", "valid-row")

    ok, message = backup_manager.BackupManager(str(tmp_path)).execute_restore(
        gl, candidate
    )

    assert ok is True, message
    assert "restart" in message.lower()
    assert len(_snapshot_files(tmp_path)) == 1
    fresh = GeneralLedger(str(tmp_path / "live.db"), DEK)
    try:
        assert [tx.description for tx in fresh.transactions] == ["valid-row"]
    finally:
        fresh.close()


def test_valid_backup_with_investment_schema_restores(tmp_path):
    from investment_engine import InvestmentEngine

    gl = _live_ledger(tmp_path)
    source_path = str(tmp_path / "invest_source.db")
    source = GeneralLedger(source_path, DEK)
    try:
        InvestmentEngine(source)
        _seed_one_row(source, "invest-row")
        candidate = str(tmp_path / "invest.backup")
        ok, message = source.create_encrypted_backup(candidate)
        assert ok, message
    finally:
        source.close()
    assert "investment" in _version_rows(candidate)

    ok, message = backup_manager.BackupManager(str(tmp_path)).execute_restore(
        gl, candidate
    )

    assert ok is True, message
    fresh = GeneralLedger(str(tmp_path / "live.db"), DEK)
    try:
        assert [tx.description for tx in fresh.transactions] == ["invest-row"]
    finally:
        fresh.close()


# ---------------------------------------------------------------------------
# the migration runner's down-version guard
# ---------------------------------------------------------------------------
def test_migration_runner_refuses_database_from_newer_build(tmp_path):
    gl = _live_ledger(tmp_path)
    migrations = [
        schema_migrations.Migration(2, "two", lambda conn, cur: None),
        schema_migrations.Migration(3, "three", lambda conn, cur: None),
    ]
    schema_migrations.run_migrations(gl, "guardtest", migrations, lambda cur: False)

    conn, cur = gl._connect()
    try:
        schema_migrations.set_version(cur, "guardtest", 99)
        conn.commit()
    finally:
        conn.close()

    with pytest.raises(schema_migrations.MigrationError) as ctx:
        schema_migrations.run_migrations(gl, "guardtest", migrations, lambda cur: False)

    message = str(ctx.value)
    assert "newer" in message.lower()
    assert "99" in message and "3" in message
    # Nothing was downgraded: the stored version is untouched and the DB opens.
    conn, cur = gl._connect()
    try:
        assert schema_migrations.get_version(cur, "guardtest") == 99
    finally:
        conn.close()
