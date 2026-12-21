"""Slice 1 #4: passphrase whitespace, candidate fallback and matched variant.

A successful unlock makes LockScreen.submit() call main.clear_lockout_state(),
which removes main.LOCKOUT_STATE_PATH. main bound that constant at import, so the
sandboxed config.UNLOCK_LOCKOUT_PATH that test/conftest.py installs never reached
it: without ``isolated_lockout_state`` below a passing lock-screen test deleted
the user's real persisted lockout file.
"""
import json
import os

import pytest
from PySide6.QtWidgets import QDialog, QWidget

import crypto_envelope
import lock_screen
import main
import passphrase_recovery

#: The user's real persisted lockout file, captured at import time -- before any
#: fixture has a chance to patch main.LOCKOUT_STATE_PATH. Nothing here may touch it.
REAL_LOCKOUT_STATE_PATH = str(main.LOCKOUT_STATE_PATH)


def _lockout_snapshot(path):
    """(mtime_ns, size, bytes) for ``path``, or None when it does not exist."""
    try:
        stat = os.stat(path)
    except OSError:
        return None
    try:
        with open(path, "rb") as handle:
            payload = handle.read()
    except OSError:
        payload = None
    return stat.st_mtime_ns, stat.st_size, payload


@pytest.fixture(autouse=True)
def isolated_lockout_state(tmp_path, monkeypatch):
    """Keep every test in this file away from the real lockout file.

    The tests unlock for real, so the clear-on-success path is exercised against
    main.LOCKOUT_STATE_PATH. Pointing it at ``tmp_path`` and fingerprinting the
    real file before and after is what makes that isolation observable.
    """
    real_before = _lockout_snapshot(REAL_LOCKOUT_STATE_PATH)
    sandbox_path = tmp_path / "lockout.json"
    monkeypatch.setattr(main, "LOCKOUT_STATE_PATH", str(sandbox_path))

    assert str(main.LOCKOUT_STATE_PATH) == str(sandbox_path)
    assert str(main.LOCKOUT_STATE_PATH) != REAL_LOCKOUT_STATE_PATH

    yield sandbox_path

    # Explicit isolation assertion: the real lockout file was neither removed,
    # created nor rewritten while this test ran.
    assert os.path.exists(REAL_LOCKOUT_STATE_PATH) == (real_before is not None), (
        f"a lock-screen test removed the real lockout file: {REAL_LOCKOUT_STATE_PATH}")
    assert _lockout_snapshot(REAL_LOCKOUT_STATE_PATH) == real_before, (
        f"a lock-screen test touched the real lockout file: {REAL_LOCKOUT_STATE_PATH}")


def _seed_sandboxed_lockout(sandbox_path):
    """A persisted lockout file the unlock should clear -- in the sandbox."""
    sandbox_path.write_text(json.dumps({"attempts": 0, "locked_until": 0}),
                            encoding="utf-8")


def _prepare(monkeypatch, tmp_path, primary):
    crypto_envelope.create_new_envelope(primary, "RECOVERY-KEY-1234-5678")
    db_path = str(tmp_path / "ledger.db")
    monkeypatch.setattr(main, "DB_PATH", db_path)
    monkeypatch.setattr(main, "LOCKOUT_STATE_PATH", str(tmp_path / "lockout.json"))
    monkeypatch.setattr(main, "ENVELOPE_PATH", crypto_envelope.ENVELOPE_PATH)
    passphrase_recovery.write_recovery_escrow(db_path, primary, "RECOVERY-KEY-1234-5678")
    return db_path


def test_exact_spaced_passphrase_unlocks(qapp, tmp_path, monkeypatch):
    primary = "  spaced pass  "
    _prepare(monkeypatch, tmp_path, primary)
    dialog = main.UnlockDialog()
    try:
        dialog.passphrase_edit.setText(primary)
        dialog.accept()

        assert dialog.result() == QDialog.DialogCode.Accepted
        assert dialog.passphrase == primary
    finally:
        dialog.deleteLater()


def test_stripped_fallback_unlocks_and_stores_the_working_variant(qapp, tmp_path, monkeypatch):
    primary = "normal-passphrase"
    _prepare(monkeypatch, tmp_path, primary)
    dialog = main.UnlockDialog()
    try:
        dialog.passphrase_edit.setText(f"  {primary}  ")
        dialog.accept()

        assert dialog.result() == QDialog.DialogCode.Accepted
        assert dialog.passphrase == primary
    finally:
        dialog.deleteLater()


def test_lock_screen_attempts_a_whitespace_only_passphrase(qapp, isolated_lockout_state):
    _seed_sandboxed_lockout(isolated_lockout_state)
    parent = QWidget()
    screen = lock_screen.LockScreen(parent, verify=lambda p: (p == "   ", False))
    heard = []
    screen.unlocked.connect(lambda p, r: heard.append(p))
    try:
        screen.passphrase_edit.setText("   ")
        screen.submit()

        assert heard == ["   "], heard
        # The clear on success must land on the sandboxed file, not the real one.
        assert not isolated_lockout_state.exists(), (
            "the unlock did not clear the sandboxed lockout file")
    finally:
        screen._clock_timer.stop()
        screen.deleteLater()
        parent.deleteLater()


def test_lock_screen_emits_the_candidate_that_worked(qapp, isolated_lockout_state):
    _seed_sandboxed_lockout(isolated_lockout_state)
    parent = QWidget()
    screen = lock_screen.LockScreen(parent, verify=lambda p: (p == "trimmed", False))
    heard = []
    screen.unlocked.connect(lambda p, r: heard.append(p))
    try:
        screen.passphrase_edit.setText("  trimmed  ")
        screen.submit()

        assert heard == ["trimmed"], heard
        assert screen.attempts == 0
        assert not isolated_lockout_state.exists(), (
            "the unlock did not clear the sandboxed lockout file")
    finally:
        screen._clock_timer.stop()
        screen.deleteLater()
        parent.deleteLater()


def test_unlocking_never_removes_the_real_lockout_file(qapp, isolated_lockout_state):
    """The regression this file was fixed for: clear goes to the sandbox copy."""
    _seed_sandboxed_lockout(isolated_lockout_state)
    real_before = _lockout_snapshot(REAL_LOCKOUT_STATE_PATH)
    parent = QWidget()
    screen = lock_screen.LockScreen(parent, verify=lambda p: (p == "right", False))
    heard = []
    screen.unlocked.connect(lambda p, r: heard.append(p))
    try:
        screen.passphrase_edit.setText("right")
        screen.submit()

        assert heard == ["right"], heard
        assert str(main.LOCKOUT_STATE_PATH) != REAL_LOCKOUT_STATE_PATH
        assert not isolated_lockout_state.exists(), (
            "the sandboxed lockout file should have been the one cleared")
        assert os.path.exists(REAL_LOCKOUT_STATE_PATH) == (real_before is not None), (
            f"the unlock removed the real lockout file: {REAL_LOCKOUT_STATE_PATH}")
        assert _lockout_snapshot(REAL_LOCKOUT_STATE_PATH) == real_before, (
            f"the unlock touched the real lockout file: {REAL_LOCKOUT_STATE_PATH}")
    finally:
        screen._clock_timer.stop()
        screen.deleteLater()
        parent.deleteLater()


def test_both_candidates_failing_counts_one_attempt(qapp, monkeypatch):
    import lock_screen as ls

    monkeypatch.setattr(ls, "_save_lockout", lambda *a, **k: None)
    parent = QWidget()
    screen = ls.LockScreen(parent, verify=lambda _p: (False, False))
    try:
        screen.passphrase_edit.setText("  wrong  ")
        screen.submit()

        assert screen.attempts == 1, screen.attempts
    finally:
        screen.deleteLater()
        parent.deleteLater()
