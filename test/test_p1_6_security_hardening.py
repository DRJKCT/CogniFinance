"""P1-6 (board card t_91w37fv3): lock the DEK and key the audit chain.

Two holes are pinned here, one acceptance criterion each:

c1 -- locking left the DEK live in process memory: ``_stored_dek_hex`` was
write-only and never cleared, the retired ``GeneralLedger`` kept its
``dek_hex``, and the audit reader / test runner kept their own copies.
After ``_lock_now()`` no reachable object may still hand out the DEK.

c2 -- the transaction-history chain was unkeyed SHA-256 and the verifier read
the hash version from the row itself, so an attacker with database write
access could edit a row, flip its ``hash_version`` to 1 and re-sign the whole
chain with the public (unkeyed) scheme. The stored "last verified" verdict in
``sql_ledger_meta`` was unprotected too.

These tests are the red evidence: they fail against the unfixed code.
"""
import hashlib
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import QApplication

import ledger as ledger_module
from audit import AuditLogReader
from ledger import GeneralLedger

DEK = "ab" * 32


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------
def _ledger(tmp_path):
    gl = GeneralLedger(str(tmp_path / "a.db"), DEK)
    gl.set_base_currency("CAD")
    return gl


def _post(gl, description="coffee", amount="4.50"):
    return gl.record_transaction(
        "2026-01-05", description,
        [("Groceries", amount, "0"), ("Checking Account", "0", amount)],
        actor="tester", surface="test")


def _one_history_row(gl):
    conn, cur = gl._connect()
    try:
        cur.execute(
            "SELECT id, tx_id, change_type, changed_at, date, description, "
            "lines_json, change_reason, prev_hash, row_hash, hash_version "
            "FROM sql_transaction_history ORDER BY id")
        return cur.fetchone()
    finally:
        conn.close()


# --------------------------------------------------------------------------
# c2: keyed audit chain
# --------------------------------------------------------------------------
def test_a_row_version_flip_cannot_resign_the_chain(tmp_path):
    """Edit a row, call it v1, recompute the public hash and the head.

    The unkeyed verifier accepted exactly this: it trusted ``hash_version``
    from the row. With a DEK-keyed MAC and a keyed chain anchor the rewritten
    row no longer verifies.
    """
    gl = _ledger(tmp_path)
    ok, message = _post(gl)
    assert ok, message

    (hid, tx_id, change_type, changed_at, date, description, lines_json,
     change_reason, prev_hash, _row_hash, _version) = _one_history_row(gl)

    tampered_description = "tampered description"
    # The public v1 payload -- every input is available to an attacker who can
    # write the database but not read the key.
    v1_payload = (f"{tx_id}{change_type}{changed_at}{date}"
                  f"{tampered_description}{lines_json}{change_reason or ''}"
                  f"{prev_hash}")
    resigned_hash = hashlib.sha256(v1_payload.encode("utf-8")).hexdigest()

    conn, cur = gl._connect()
    try:
        cur.execute(
            "UPDATE sql_transaction_history SET description = ?, "
            "hash_version = 1, row_hash = ? WHERE id = ?",
            (tampered_description, resigned_hash, hid))
        cur.execute(
            "UPDATE sql_ledger_meta SET value = ? WHERE key = 'history_head_hash'",
            (resigned_hash,))
        conn.commit()
    finally:
        conn.close()

    reopened = GeneralLedger(str(tmp_path / "a.db"), DEK)
    is_valid, message = reopened.verify_audit_chain_integrity()
    assert is_valid is False, (
        "rewriting a row's hash_version and re-signing it with the public "
        "scheme must not satisfy chain verification")
    assert "history" in message.lower() or "tamper" in message.lower() or \
        "anchor" in message.lower() or "mac" in message.lower(), message


def test_new_history_rows_carry_a_keyed_mac_and_chain_anchor(tmp_path):
    """Every new row is HMAC'd with a DEK-derived key and the chain is keyed."""
    gl = _ledger(tmp_path)
    ok, message = _post(gl)
    assert ok, message

    conn, cur = gl._connect()
    try:
        cur.execute(
            "SELECT row_mac FROM sql_transaction_history ORDER BY id DESC LIMIT 1")
        row_mac = cur.fetchone()[0]
        cur.execute(
            "SELECT value FROM sql_ledger_meta WHERE key = 'history_chain_anchor'")
        anchor_row = cur.fetchone()
    finally:
        conn.close()

    assert row_mac, "a history row carries no DEK-keyed MAC"
    assert len(row_mac) == 64
    assert anchor_row is not None and anchor_row[0], \
        "the history chain has no keyed anchor"
    assert anchor_row[0] != ledger_module.HISTORY_CHAIN_GENESIS


def test_an_old_unkeyed_chain_is_migrated_and_still_verifies(tmp_path):
    """Migration path: a chain written by the previous build is keyed on open.

    Simulate a pre-keyed database by dropping back to schema v3 with no row
    MACs and no chain anchor, then reopen. The upgrade must backfill the MACs,
    write the anchor and leave the chain verifiable.
    """
    gl = _ledger(tmp_path)
    ok, message = _post(gl)
    assert ok, message
    ok, message = _post(gl, description="second")
    assert ok, message

    conn, cur = gl._connect()
    try:
        cur.execute("UPDATE sql_module_schema_version SET version = 3 "
                    "WHERE module = 'ledger'")
        cur.execute("UPDATE sql_transaction_history SET row_mac = NULL")
        cur.execute("DELETE FROM sql_ledger_meta "
                    "WHERE key = 'history_chain_anchor'")
        conn.commit()
    finally:
        conn.close()

    upgraded = GeneralLedger(str(tmp_path / "a.db"), DEK)
    conn, cur = upgraded._connect()
    try:
        cur.execute("SELECT COUNT(*) FROM sql_transaction_history "
                    "WHERE row_mac IS NULL OR row_mac = ''")
        assert cur.fetchone()[0] == 0, "migration left rows without a keyed MAC"
        cur.execute("SELECT value FROM sql_ledger_meta "
                    "WHERE key = 'history_chain_anchor'")
        assert cur.fetchone() is not None
    finally:
        conn.close()

    is_valid, message = upgraded.verify_audit_chain_integrity()
    assert is_valid, message


def test_the_stored_verdict_is_tamper_evident(tmp_path):
    """A rewritten "last verified" value must not read back as authentic."""
    gl = _ledger(tmp_path)
    ok, message = _post(gl)
    assert ok, message
    is_valid, verify_message = gl.verify_audit_chain_integrity()
    assert is_valid, verify_message
    gl.record_chain_verification(True, verify_message)

    reader = AuditLogReader(gl.db_path, gl.dek_hex)
    authentic = reader.account_events_status()
    assert authentic and "passed" in authentic.lower()

    conn, cur = gl._connect()
    try:
        cur.execute(
            "UPDATE sql_ledger_meta SET value = replace(value, 'passed', 'FAILED') "
            "WHERE key = 'account_last_verify'")
        conn.commit()
    finally:
        conn.close()

    tampered = AuditLogReader(gl.db_path, gl.dek_hex).account_events_status()
    assert tampered is not None, "a tampered verdict must be surfaced, not hidden"
    assert "passed" not in tampered.lower(), (
        "the reader presented an edited verdict as an authentic pass")
    assert "advisory" in tampered.lower() or "not authenticated" in tampered.lower()


# --------------------------------------------------------------------------
# c1: locking clears every DEK reference
# --------------------------------------------------------------------------
class _Signal:
    def connect(self, *args, **kwargs):
        return None

    def __call__(self, *args, **kwargs):
        return None


class _NoBackgroundRunner:
    """BudgetApp schedules audits; no background work may start here."""

    def __init__(self, *args, **kwargs):
        self._signals = {}
        self.dek_hex = None

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return self._signals.setdefault(name, _Signal())

    def start(self, *args, **kwargs):
        raise AssertionError("the background audit must not start in this test")


@pytest.fixture
def shell(tmp_path, monkeypatch):
    import ui_main

    db_path = tmp_path / "ledger.db"
    monkeypatch.setattr(ui_main, "TestRunnerManager", _NoBackgroundRunner)
    monkeypatch.setattr(ui_main, "keyring", None)
    monkeypatch.setattr(ui_main, "unlock_with_primary",
                        lambda _passphrase: bytes.fromhex(DEK))
    app = ui_main.BudgetApp(str(db_path), DEK)
    try:
        yield app
    finally:
        QApplication.processEvents()
        app.close()
        app.deleteLater()


def _dek_holders(root):
    """Every reachable object still handing out a non-empty DEK string."""
    import ui_helpers

    holders = []
    seen = set()

    def check(obj, path):
        if obj is None or id(obj) in seen:
            return
        seen.add(id(obj))
        for attr in ("dek_hex", "_dek_hex", "_stored_dek_hex"):
            try:
                value = getattr(obj, attr, None)
            except Exception:
                continue
            if isinstance(value, str) and value:
                holders.append(f"{path}.{attr}")

    for obj in ui_helpers.iter_objects(root):
        path = type(obj).__name__
        check(obj, path)
        for attr in ("reader", "import_manager", "test_manager", "gl",
                     "ledger", "_retired_gl", "sync_context", "deep_checker",
                     "weekly_checker", "supply_chain_auditor"):
            try:
                child = getattr(obj, attr, None)
            except Exception:
                continue
            check(child, f"{path}.{attr}")
            # The audit checkers are parentless QObjects: they are not in the
            # Qt tree, so the explicit traversal has to reach through them.
            for nested in ("deep_checker", "weekly_checker",
                           "supply_chain_auditor"):
                check(getattr(child, nested, None), f"{path}.{attr}.{nested}")
    return holders


def test_lock_clears_every_dek_reference(shell):
    retired = shell.gl
    assert getattr(shell, "_stored_dek_hex", None), (
        "precondition: the shell cached the DEK while unlocked")

    shell._lock_now()
    assert shell._is_locked is True

    assert not getattr(shell, "_stored_dek_hex", None), \
        "_stored_dek_hex survived the lock"
    assert not getattr(shell.gl, "dek_hex", None), \
        "the ledger the shell still points at kept its DEK"
    assert not getattr(retired, "dek_hex", None), \
        "the retired GeneralLedger kept its DEK"
    assert not getattr(getattr(shell, "_retired_gl", None), "dek_hex", None)

    reader = getattr(shell.tab_audit, "reader", None)
    assert not getattr(reader, "dek_hex", None), \
        "the audit reader kept the DEK after the lock"
    assert not getattr(shell.test_manager, "dek_hex", None), \
        "the test runner kept the DEK after the lock"

    leaked = _dek_holders(shell)
    assert leaked == [], f"live DEK still reachable at: {leaked}"


def test_unlock_rebinds_the_key_holders_it_cleared(shell):
    """The unlock path must put the fresh DEK back where the lock removed it."""
    shell._lock_now()
    shell._on_lock_screen_unlocked("passphrase", False)
    assert shell._is_locked is False
    assert shell.test_manager.dek_hex == shell.gl.dek_hex
    assert shell.tab_audit.reader.dek_hex == shell.gl.dek_hex


def test_lock_clears_the_deep_audit_checker_key(shell, tmp_path):
    """A checker left over from a deep audit is a parentless DEK holder.

    ``TestRunnerManager`` keeps ``self.deep_checker`` after the run and the
    checker stores the DEK; it is a parentless QObject, so the Qt-tree walk
    cannot find it. The lock must clear it explicitly.
    """
    from deep_integrity_checker import DeepIntegrityChecker

    checker = DeepIntegrityChecker(str(tmp_path / "tests"), str(tmp_path), DEK)
    shell.test_manager.deep_checker = checker
    try:
        shell._lock_now()
        assert not getattr(checker, "dek_hex", None), (
            "the deep-audit checker kept the DEK after the lock")
        assert not getattr(checker, "_passphrase_path", None)
        leaked = _dek_holders(shell)
        assert leaked == [], f"live DEK still reachable at: {leaked}"
    finally:
        shell.test_manager.deep_checker = None


def test_lock_defers_while_an_integrity_audit_is_running(shell):
    """A running audit keeps the DEK file/env alive; do not close under it."""
    shell.test_manager.is_audit_running = lambda: True
    try:
        shell._lock_now()
        assert shell._is_locked is False, (
            "the shell locked while the deep audit child was still running")
        assert getattr(shell.gl, "dek_hex", None), (
            "the books were closed under a running audit")
        assert "audit" in shell.statusBar().currentMessage().lower()
    finally:
        shell.test_manager.is_audit_running = lambda: False

    # Once the audit is done the ordinary lock path must still work.
    shell._lock_now()
    assert shell._is_locked is True
    assert not getattr(shell.gl, "dek_hex", None)


def test_the_runner_drops_the_checker_reference_after_a_deep_run(tmp_path):
    """The finished checker (and the DEK it holds) must not stay reachable."""
    from TestRunnerManager import TestRunnerManager
    from deep_integrity_checker import DeepIntegrityChecker

    manager = TestRunnerManager(str(tmp_path), str(tmp_path / "tests"), None, DEK)
    manager.deep_checker = DeepIntegrityChecker(
        str(tmp_path / "tests"), str(tmp_path), DEK)

    manager._on_deep_audit_finished(0, "DEEP OK")

    assert manager.deep_checker is None, (
        "TestRunnerManager kept the finished checker with its DEK")


def test_the_runner_reports_a_running_audit(tmp_path):
    from PySide6.QtCore import QProcess

    from TestRunnerManager import TestRunnerManager

    manager = TestRunnerManager(str(tmp_path), str(tmp_path / "tests"), None, DEK)
    assert manager.is_audit_running() is False

    class _RunningProcess:
        @staticmethod
        def state():
            return QProcess.ProcessState.Running

    manager.deep_checker = type("_Checker", (), {"process": _RunningProcess()})()
    assert manager.is_audit_running() is True


def test_the_deep_checker_drops_its_dek_once_the_child_key_file_exists(
        tmp_path, monkeypatch):
    """start() writes the key file for the child, then must forget the key."""
    from deep_integrity_checker import DeepIntegrityChecker

    checker = DeepIntegrityChecker(str(tmp_path / "tests"), str(tmp_path), DEK)
    monkeypatch.setattr(checker.process, "start", lambda *_args, **_kwargs: None)

    checker.start()
    try:
        assert not getattr(checker, "dek_hex", None), (
            "DeepIntegrityChecker kept the DEK after handing it to the child")
        key_path = checker._passphrase_path
        assert key_path and os.path.exists(key_path)
        with open(key_path, encoding="utf-8") as handle:
            assert handle.read() == DEK
    finally:
        checker._clear_passphrase_file()


def test_a_forced_rekey_of_a_mixed_chain_is_refused(tmp_path):
    """A downgraded version marker must not bless a partially rewritten chain."""
    from schema_migrations import MigrationError

    gl = _ledger(tmp_path)
    ok, message = _post(gl)
    assert ok, message
    ok, message = _post(gl, description="second")
    assert ok, message

    conn, cur = gl._connect()
    try:
        cur.execute("UPDATE sql_module_schema_version SET version = 3 "
                    "WHERE module = 'ledger'")
        cur.execute("UPDATE sql_transaction_history SET row_mac = NULL "
                    "WHERE id = (SELECT MIN(id) FROM sql_transaction_history)")
        conn.commit()
    finally:
        conn.close()

    with pytest.raises(MigrationError):
        GeneralLedger(str(tmp_path / "a.db"), DEK)
