"""
test_unlock_dialog.py -- the dialog the user meets before anything else.

The recovery reset is covered at the function level in test/test_recovery_reset.py;
this drives the dialogs that call it, which is the stage-1 startup path that had no
Qt-level test.

The recovery tests here drive the REAL RecoveryUnlockDialog and SetPassphraseDialog
classes through their own buttons and accept path; only QDialog.exec is scripted, so
the dialogs never block. An earlier version replaced both classes with fakes that
already supplied recovery_passphrase_used, which meant the flag the caller depends on
was never proved to come from the real dialog.
"""
from PySide6.QtWidgets import QDialog, QDialogButtonBox

import crypto_envelope
import main
import passphrase_recovery
import passphrase_recovery_dialogs

PRIMARY = "old-primary-passphrase"
RECOVERY = "RECOVERY-KEY-1234-5678"
NEW = "new-primary-passphrase"


def prepare(monkeypatch, tmp_path):
    """An envelope, a lockout file and a db path, all under the sandbox."""
    crypto_envelope.create_new_envelope(PRIMARY, RECOVERY)
    db_path = str(tmp_path / "ledger.db")
    monkeypatch.setattr(main, "DB_PATH", db_path)
    monkeypatch.setattr(main, "LOCKOUT_STATE_PATH", str(tmp_path / "lockout.json"))
    # main imported ENVELOPE_PATH by value; point it at the sandboxed one.
    monkeypatch.setattr(main, "ENVELOPE_PATH", crypto_envelope.ENVELOPE_PATH)
    passphrase_recovery.write_recovery_escrow(db_path, PRIMARY, RECOVERY)
    return db_path


def _click_ok(dialog):
    dialog.buttons.button(QDialogButtonBox.StandardButton.Ok).click()


def test_the_right_passphrase_is_accepted(qapp, tmp_path, monkeypatch):
    prepare(monkeypatch, tmp_path)
    dialog = main.UnlockDialog()
    try:
        dialog.passphrase_edit.setText(PRIMARY)
        dialog.accept()

        assert dialog.result() == QDialog.DialogCode.Accepted
        assert dialog.passphrase == PRIMARY
        assert dialog.used_recovery is False
    finally:
        dialog.deleteLater()


def test_a_wrong_passphrase_is_refused_and_the_lockout_starts(qapp, tmp_path, monkeypatch):
    prepare(monkeypatch, tmp_path)
    dialog = main.UnlockDialog()
    try:
        dialog.passphrase_edit.setText("not-the-passphrase")
        dialog.accept()

        assert dialog.result() != QDialog.DialogCode.Accepted
        assert dialog.attempts == 1
        assert "Wrong passphrase" in dialog.status_label.text()
    finally:
        dialog.countdown_timer.stop()
        dialog.deleteLater()


def test_quit_escapes_a_lockout_without_unlocking(qapp, tmp_path, monkeypatch):
    """A lockout may block the unlock attempt and Cancel, but never the exit.

    The dialog used to have no way out while the countdown ran: Ok and Cancel
    were disabled and reject() was a no-op, so the user was trapped. Quit is
    the explicit path out; it must not unlock anything.
    """
    prepare(monkeypatch, tmp_path)
    dialog = main.UnlockDialog()
    try:
        rejected = []
        dialog.rejected.connect(lambda: rejected.append(True))

        dialog.passphrase_edit.setText("not-the-passphrase")
        dialog.accept()

        assert dialog.locked is True
        assert not dialog.buttons.button(QDialogButtonBox.StandardButton.Ok).isEnabled()
        assert not dialog.buttons.button(QDialogButtonBox.StandardButton.Cancel).isEnabled()

        # The normal Cancel/Esc path stays blocked while locked ...
        dialog.reject()
        assert rejected == []

        # ... but Quit always closes the dialog, as a rejection.
        assert dialog.quit_button.isEnabled()
        dialog.quit_button.click()

        assert rejected == [True]
        assert dialog.passphrase == ""
        assert not dialog.countdown_timer.isActive()
    finally:
        dialog.countdown_timer.stop()
        dialog.deleteLater()


def test_the_real_recovery_dialog_reports_the_key_that_worked(
        qapp, tmp_path, monkeypatch):
    """The flag main.UnlockDialog checks must come from the real dialog.

    A wrong key must leave it unset; a right key must set it to exactly what
    the user typed, because that is what the caller re-escrows under.
    """
    prepare(monkeypatch, tmp_path)
    assert main.RecoveryUnlockDialog is passphrase_recovery_dialogs.RecoveryUnlockDialog

    dialog = main.RecoveryUnlockDialog(main.DB_PATH)
    try:
        dialog.recovery_edit.setText("not-the-recovery-key")
        _click_ok(dialog)
        assert dialog.result() != QDialog.DialogCode.Accepted
        assert dialog.recovery_passphrase_used is None
        assert "didn't work" in dialog.status_label.text()

        dialog.recovery_edit.setText(RECOVERY)
        _click_ok(dialog)
        assert dialog.result() == QDialog.DialogCode.Accepted
        assert dialog.recovered_passphrase == PRIMARY
        assert dialog.recovery_passphrase_used == RECOVERY
    finally:
        dialog.deleteLater()


def test_a_recovered_passphrase_resets_and_reescrows_through_the_real_dialogs(
        qapp, tmp_path, monkeypatch, ui_env):
    db_path = prepare(monkeypatch, tmp_path)
    seen = {}

    def drive_recovery(dialog):
        seen["recovery"] = dialog
        dialog.recovery_edit.setText(RECOVERY)
        _click_ok(dialog)

    def drive_set_passphrase(dialog):
        seen["set_passphrase"] = dialog
        dialog.passphrase_edit.setText(NEW)
        dialog.confirm_edit.setText(NEW)
        _click_ok(dialog)

    # Only QDialog.exec is scripted (by ui_env); the classes main uses are real.
    ui_env.dialogs.register("RecoveryUnlockDialog", drive_recovery)
    ui_env.dialogs.register("SetPassphraseDialog", drive_set_passphrase)

    dialog = main.UnlockDialog()
    try:
        mark = ui_env.messages.mark()
        dialog._on_forgot_passphrase()

        assert type(seen["recovery"]) is passphrase_recovery_dialogs.RecoveryUnlockDialog
        assert type(seen["set_passphrase"]) is main.SetPassphraseDialog
        assert seen["recovery"].recovery_passphrase_used == RECOVERY
        assert dialog.passphrase == NEW
        assert crypto_envelope.unlock_with_primary(NEW)
        assert passphrase_recovery.read_recovery_escrow(db_path, RECOVERY) == NEW
        assert ui_env.messages.problems_since(mark) == []
    finally:
        dialog.deleteLater()


def test_a_recovery_that_lost_its_key_changes_nothing(
        qapp, tmp_path, monkeypatch, ui_env):
    """The caller's "recovery key missing" precondition still protects the files.

    A real successful recovery always sets recovery_passphrase_used, so this
    scripts the real dialog to recover and then drops the flag -- the state
    the caller's precondition guards against, which a real recovery cannot
    produce but a future caller refactor could.
    """
    db_path = prepare(monkeypatch, tmp_path)
    envelope_before = crypto_envelope.ENVELOPE_PATH.read_bytes()
    escrow_path = passphrase_recovery.escrow_path_for(db_path)
    with open(escrow_path, "rb") as handle:
        escrow_before = handle.read()

    def drive_recovery_then_drop_the_key(dialog):
        dialog.recovery_edit.setText(RECOVERY)
        _click_ok(dialog)
        assert dialog.recovery_passphrase_used == RECOVERY
        dialog.recovery_passphrase_used = None

    ui_env.dialogs.register("RecoveryUnlockDialog", drive_recovery_then_drop_the_key)

    dialog = main.UnlockDialog()
    try:
        mark = ui_env.messages.mark()
        dialog._on_forgot_passphrase()

        assert dialog.passphrase != NEW
        assert crypto_envelope.ENVELOPE_PATH.read_bytes() == envelope_before
        with open(escrow_path, "rb") as handle:
            assert handle.read() == escrow_before
        assert any("Recovery Key Missing" in record.title
                   for record in ui_env.messages.problems_since(mark))
    finally:
        dialog.deleteLater()
