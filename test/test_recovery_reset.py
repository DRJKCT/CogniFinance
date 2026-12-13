"""
test_recovery_reset.py -- the passphrase reset that follows a successful
recovery.

The sequence is: change the envelope, write the new escrow to a temp file,
then swap it into place. Each step's failure has a defined outcome, and the
recovery key is required before anything is changed.
"""
import os

import pytest

import crypto_envelope
import passphrase_recovery as pr


def make_creds(tmp_path):
    """A real envelope and a real escrow, both under the sandboxed paths."""
    db = str(tmp_path / "ledger.db")
    crypto_envelope.create_new_envelope("old-primary", "recovery-key")
    pr.write_recovery_escrow(db, "old-primary", "recovery-key")
    return db


def bytes_of(path):
    with open(path, "rb") as handle:
        return handle.read()


def test_a_missing_recovery_key_aborts_before_any_change(tmp_path):
    db = make_creds(tmp_path)
    envelope_before = bytes_of(crypto_envelope.ENVELOPE_PATH)
    escrow = pr.escrow_path_for(db)
    escrow_before = bytes_of(escrow)

    with pytest.raises(pr.RecoveryResetError) as caught:
        pr.reset_after_recovery(db, "old-primary", "new-primary", None)

    assert caught.value.passphrase_changed is False
    assert bytes_of(crypto_envelope.ENVELOPE_PATH) == envelope_before
    assert bytes_of(escrow) == escrow_before
    assert not os.path.exists(escrow + ".tmp")


def test_a_failed_passphrase_change_leaves_the_envelope_and_the_old_escrow_alone(tmp_path, monkeypatch):
    db = make_creds(tmp_path)
    envelope_before = bytes_of(crypto_envelope.ENVELOPE_PATH)
    escrow = pr.escrow_path_for(db)
    escrow_before = bytes_of(escrow)

    def refuse(old, new):
        raise RuntimeError("disk full")

    monkeypatch.setattr(pr, "change_primary_passphrase", refuse)

    with pytest.raises(pr.RecoveryResetError) as caught:
        pr.reset_after_recovery(db, "old-primary", "new-primary", "recovery-key")

    assert caught.value.passphrase_changed is False
    assert bytes_of(crypto_envelope.ENVELOPE_PATH) == envelope_before
    assert bytes_of(escrow) == escrow_before
    assert not os.path.exists(escrow + ".tmp")


def test_a_failed_escrow_write_removes_the_temp_and_keeps_the_old_escrow(tmp_path, monkeypatch):
    db = make_creds(tmp_path)
    escrow = pr.escrow_path_for(db)
    escrow_before = bytes_of(escrow)

    def refuse(*args, **kwargs):
        raise OSError("no space left on device")

    monkeypatch.setattr(pr, "write_recovery_escrow", refuse)

    with pytest.raises(pr.RecoveryResetError) as caught:
        pr.reset_after_recovery(db, "old-primary", "new-primary", "recovery-key")

    assert caught.value.passphrase_changed is True
    assert not os.path.exists(escrow + ".tmp")
    assert bytes_of(escrow) == escrow_before
    # The passphrase change itself succeeded before the escrow failed.
    crypto_envelope.unlock_with_primary("new-primary")


def test_a_failed_swap_keeps_the_new_passphrase_and_names_the_recovery_file(tmp_path, monkeypatch):
    db = make_creds(tmp_path)
    escrow = pr.escrow_path_for(db)
    escrow_before = bytes_of(escrow)

    def refuse(source, target):
        raise OSError("cannot rename")

    monkeypatch.setattr(pr, "_swap_into_place", refuse)

    with pytest.raises(pr.RecoveryResetError) as caught:
        pr.reset_after_recovery(db, "old-primary", "new-primary", "recovery-key")

    message = str(caught.value).lower()
    assert caught.value.passphrase_changed is True
    assert "recovery" in message and "regenerat" in message
    assert not os.path.exists(escrow + ".tmp")
    assert bytes_of(escrow) == escrow_before
    assert crypto_envelope.unlock_with_primary("new-primary")


def test_a_successful_reset_changes_the_envelope_and_the_escrow(tmp_path):
    db = make_creds(tmp_path)

    pr.reset_after_recovery(db, "old-primary", "new-primary", "recovery-key")

    assert crypto_envelope.unlock_with_primary("new-primary")
    assert pr.read_recovery_escrow(db, "recovery-key") == "new-primary"
    assert not os.path.exists(pr.escrow_path_for(db) + ".tmp")
