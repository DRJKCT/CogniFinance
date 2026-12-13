"""
test_unlock_dialog.py -- the dialog the user meets before anything else.

The recovery reset is covered at the function level in test/test_recovery_reset.py;
this drives the dialog that calls it, which is the stage-1 startup path that had no
Qt-level test.
"""
from PyQt6.QtWidgets import QDialog

import crypto_envelope
import main
import passphrase_recovery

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


def test_a_recovered_passphrase_resets_and_reescrows_through_the_dialog(
        qapp, tmp_path, monkeypatch, ui_env):
    db_path = prepare(monkeypatch, tmp_path)

    class FakeRecoveryDialog:
        def __init__(self, *args, **kwargs):
            self.recovered_passphrase = PRIMARY
            self.recovery_passphrase_used = RECOVERY

        def exec(self):
            return QDialog.DialogCode.Accepted

    class FakeSetPassphraseDialog:
        def __init__(self, *args, **kwargs):
            self.passphrase = NEW
            self.save_to_keyring = False

        def exec(self):
            return QDialog.DialogCode.Accepted

    monkeypatch.setattr(main, "RecoveryUnlockDialog", FakeRecoveryDialog)
    monkeypatch.setattr(main, "SetPassphraseDialog", FakeSetPassphraseDialog)

    dialog = main.UnlockDialog()
    try:
        mark = ui_env.messages.mark()
        dialog._on_forgot_passphrase()

        assert dialog.passphrase == NEW
        assert crypto_envelope.unlock_with_primary(NEW)
        assert passphrase_recovery.read_recovery_escrow(db_path, RECOVERY) == NEW
        assert ui_env.messages.problems_since(mark) == []
    finally:
        dialog.deleteLater()


def test_a_recovery_without_its_key_changes_nothing(qapp, tmp_path, monkeypatch, ui_env):
    db_path = prepare(monkeypatch, tmp_path)
    envelope_before = crypto_envelope.ENVELOPE_PATH.read_bytes()
    escrow_path = passphrase_recovery.escrow_path_for(db_path)
    escrow_before = escrow_path and open(escrow_path, "rb").read()

    class FakeRecoveryDialog:
        def __init__(self, *args, **kwargs):
            self.recovered_passphrase = PRIMARY
            self.recovery_passphrase_used = None

        def exec(self):
            return QDialog.DialogCode.Accepted

    monkeypatch.setattr(main, "RecoveryUnlockDialog", FakeRecoveryDialog)

    dialog = main.UnlockDialog()
    try:
        mark = ui_env.messages.mark()
        dialog._on_forgot_passphrase()

        assert dialog.passphrase != NEW
        assert crypto_envelope.ENVELOPE_PATH.read_bytes() == envelope_before
        assert open(escrow_path, "rb").read() == escrow_before
        assert any("Recovery Key Missing" in record.title
                   for record in ui_env.messages.problems_since(mark))
    finally:
        dialog.deleteLater()
