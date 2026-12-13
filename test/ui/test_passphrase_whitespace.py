"""Slice 1 #4: passphrase whitespace, candidate fallback and matched variant."""
from PyQt6.QtWidgets import QDialog, QWidget

import crypto_envelope
import lock_screen
import main
import passphrase_recovery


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


def test_lock_screen_attempts_a_whitespace_only_passphrase(qapp):
    parent = QWidget()
    screen = lock_screen.LockScreen(parent, verify=lambda p: (p == "   ", False))
    heard = []
    screen.unlocked.connect(lambda p, r: heard.append(p))
    try:
        screen.passphrase_edit.setText("   ")
        screen.submit()

        assert heard == ["   "], heard
    finally:
        screen._clock_timer.stop()
        screen.deleteLater()
        parent.deleteLater()


def test_lock_screen_emits_the_candidate_that_worked(qapp):
    parent = QWidget()
    screen = lock_screen.LockScreen(parent, verify=lambda p: (p == "trimmed", False))
    heard = []
    screen.unlocked.connect(lambda p, r: heard.append(p))
    try:
        screen.passphrase_edit.setText("  trimmed  ")
        screen.submit()

        assert heard == ["trimmed"], heard
        assert screen.attempts == 0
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
