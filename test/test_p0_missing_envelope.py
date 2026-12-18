"""P0-3: a ledger DB without its envelope must explain itself, not exit silently.

The startup state is classified by a pure helper (``main._classify_startup``)
so all three on-disk combinations are testable without launching the GUI.
The database-only state must reach a blocking QMessageBox that names the
missing envelope path; only after the user dismisses it does the app exit.
"""
import sys

import pytest

import main


class _FakeMessageBox:
    """Stand-in for QMessageBox that records calls instead of showing a dialog."""

    calls = []

    @classmethod
    def critical(cls, parent, title, text, *args, **kwargs):
        cls.calls.append({"parent": parent, "title": title, "text": text})
        return None


@pytest.fixture
def fake_messagebox(monkeypatch):
    _FakeMessageBox.calls = []
    monkeypatch.setattr(main, "QMessageBox", _FakeMessageBox)
    return _FakeMessageBox


# --- the classification helper ------------------------------------------------

def test_missing_database_and_envelope_is_first_run():
    assert main._classify_startup(db_exists=False, envelope_exists=False) == "first_run"


def test_present_envelope_is_modern():
    assert main._classify_startup(db_exists=True, envelope_exists=True) == "modern"


def test_envelope_without_database_stays_on_the_modern_unlock_path():
    # Existing behaviour: the envelope always selects the normal unlock path;
    # the new branch must not capture any envelope-present state.
    assert main._classify_startup(db_exists=False, envelope_exists=True) == "modern"


def test_database_without_envelope_is_legacy_or_orphaned():
    assert main._classify_startup(db_exists=True, envelope_exists=False) == "legacy_or_orphaned"


# --- the database-only branch reaches the dialog -------------------------------

def test_db_only_startup_shows_dialog_naming_envelope_before_exiting(
        tmp_path, monkeypatch, fake_messagebox):
    db_path = tmp_path / "ledger_storage.db"
    db_path.write_bytes(b"encrypted database placeholder")
    envelope_path = tmp_path / ".SecurityBackup" / "ledger_metadata.json"

    class _FakeApp:
        def setWindowIcon(self, icon):
            pass

    monkeypatch.setattr(main, "DB_DIR", str(tmp_path))
    monkeypatch.setattr(main, "DB_PATH", db_path)
    monkeypatch.setattr(main, "ENVELOPE_PATH", envelope_path)
    monkeypatch.setattr(main, "ensure_directories", lambda: None)
    monkeypatch.setattr(main, "QApplication", lambda argv: _FakeApp())
    monkeypatch.setattr(main, "QIcon", lambda path: object())
    monkeypatch.setattr(main, "apply_stylesheet", lambda *args, **kwargs: None)

    with pytest.raises(SystemExit) as exit_info:
        main.main()

    assert exit_info.value.code == 1
    assert len(fake_messagebox.calls) == 1
    call = fake_messagebox.calls[0]
    assert call["title"]
    text = call["text"]
    assert str(envelope_path) in text, "dialog must name the missing envelope path"
    assert str(db_path) in text, "dialog must name the database it cannot unlock"
    assert "missing" in text.lower()
    assert "cannot be unlocked" in text.lower()
