# test/test_p0_dek_cleanup.py
"""P0-3: the DEK temp file must not outlive the checker process.

The plaintext DEK is written to a 0600 temp file and handed to the child by
path. Two paths used to leak it:

* a QProcess FailedToStart (or any errorOccurred) never reaches _on_finished,
  so _on_process_error emitted without clearing the file;
* app shutdown calls TestRunnerManager.cleanup(), which blocks the child's
  signals before terminating it, so the child's _on_finished never runs.

Plain pytest + tmp_path; no qtbot/pytest-qt in this project. QProcess.start is
monkeypatched so no subprocess is spawned.

Slice 4 low-backlog (board card t_p7vxo2i5) also requires that the DEK never
travels in the child's environment (every process it spawns would inherit it);
the last test asserts the file-path handoff and that no passphrase variable is
exported.
"""

import os

from PySide6.QtCore import QProcess

from deep_integrity_checker import DeepIntegrityChecker
from TestRunnerManager import TestRunnerManager


def _new_checker(tmp_path):
    return DeepIntegrityChecker(str(tmp_path / "tests"), str(tmp_path), "a" * 64)


def test_process_error_clears_passphrase_file_and_path(tmp_path, monkeypatch):
    checker = _new_checker(tmp_path)
    seen_paths = []

    def fake_start(_executable, _arguments):
        # The DEK file must exist when the child is about to be spawned.
        seen_paths.append(checker._passphrase_path)
        assert checker._passphrase_path is not None
        assert os.path.exists(checker._passphrase_path)
        # Simulate the OS refusing to launch the process.
        checker._on_process_error(QProcess.ProcessError.FailedToStart)

    monkeypatch.setattr(checker.process, "start", fake_start)

    checker.start()

    assert len(seen_paths) == 1
    assert not os.path.exists(seen_paths[0])
    assert checker._passphrase_path is None


def test_cleanup_removes_child_key_file(tmp_path, monkeypatch):
    checker = _new_checker(tmp_path)
    monkeypatch.setattr(checker.process, "start", lambda *_args, **_kwargs: None)

    checker.start()  # writes the DEK file, process never actually starts
    leaked_path = checker._passphrase_path
    assert leaked_path is not None
    assert os.path.exists(leaked_path)

    manager = TestRunnerManager(str(tmp_path), str(tmp_path / "tests"), None, "a" * 64)
    manager.deep_checker = checker

    manager.cleanup()  # blocks the child's signals before terminating it

    assert not os.path.exists(leaked_path)
    assert checker._passphrase_path is None


def test_cleanup_without_dek_file_is_a_noop(tmp_path):
    """A checker whose start() never ran has no _passphrase_path yet."""
    checker = _new_checker(tmp_path)
    assert getattr(checker, "_passphrase_path", None) is None

    manager = TestRunnerManager(str(tmp_path), str(tmp_path / "tests"), None, "a" * 64)
    manager.deep_checker = checker

    manager.cleanup()


def test_the_child_gets_the_dek_by_file_not_in_its_environment(tmp_path, monkeypatch):
    """Slice 4 low-backlog: the DEK must never be exported as an environment
    variable, because every process the child starts inherits its environment
    and a crash dump / process listing would expose the key. The child gets a
    path to a 0600 temp file instead."""
    checker = _new_checker(tmp_path)
    captured = {}

    monkeypatch.setattr(
        checker.process, "setProcessEnvironment",
        lambda env: captured.setdefault("env", env),
    )
    monkeypatch.setattr(checker.process, "start", lambda *_a, **_k: None)

    chmods = []
    real_chmod = os.chmod

    def spy_chmod(path, mode, *args, **kwargs):
        chmods.append((str(path), mode))
        return real_chmod(path, mode, *args, **kwargs)

    monkeypatch.setattr(os, "chmod", spy_chmod)

    checker.start()

    env = captured["env"]
    assert not env.contains("COGNIFINANCE_DB_PASSPHRASE")
    # The only passphrase-related entry the child sees is a file path.
    entries = [e for e in env.toStringList() if "PASSPHRASE" in e]
    assert env.contains("COGNIFINANCE_DB_PASSPHRASE_FILE")
    dek_path = env.value("COGNIFINANCE_DB_PASSPHRASE_FILE")
    assert entries == [f"COGNIFINANCE_DB_PASSPHRASE_FILE={dek_path}"]

    assert dek_path and os.path.exists(dek_path)
    with open(dek_path, encoding="utf-8") as handle:
        assert handle.read() == "a" * 64
    assert (dek_path, 0o600) in chmods

    # The same path is what cleanup removes (already covered, asserted here so
    # the handoff path cannot drift from the cleanup path).
    checker._clear_passphrase_file()
    assert not os.path.exists(dek_path)
