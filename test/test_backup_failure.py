"""Slice 1 #3: backup failure propagation and prune safety."""
import os
import time
from pathlib import Path

import backup_manager
import ui_main


class _Ledger:
    def __init__(self, ok=True, msg="ok"):
        self.transactions = [1, 2, 3]
        self.ok = ok
        self.msg = msg
        self.calls = []

    def checkpoint(self):
        self.calls.append("checkpoint")

    def create_encrypted_backup(self, path):
        self.calls.append(path)
        return self.ok, self.msg


class _Notifications:
    def __init__(self):
        self.calls = []

    def add(self, *args, **kwargs):
        self.calls.append((args, kwargs))


class _AutoApp:
    _tour_parts = None

    def __init__(self, ok, msg):
        self.gl = _Ledger(ok=ok, msg=msg)
        self.notifications = _Notifications()


def _old_backup(backup_dir):
    backup_dir.mkdir(parents=True, exist_ok=True)
    old = backup_dir / "old_backup.db"
    old.write_text("old", encoding="utf-8")
    old_time = time.time() - 40 * 86400
    os.utime(old, (old_time, old_time))
    return old


def test_manual_backup_returns_failure_and_keeps_health(tmp_path):
    manager = backup_manager.BackupManager(str(tmp_path))
    ledger = _Ledger(ok=False, msg="disk full")

    ok, msg = manager.execute_manual_backup(ledger, str(tmp_path / "x.db"))

    assert ok is False and "disk full" in msg
    assert manager._load_status()["last_manual_backup"] == 0.0


def test_manual_backup_success_resets_health(tmp_path):
    manager = backup_manager.BackupManager(str(tmp_path))
    ledger = _Ledger(ok=True, msg="ok")

    ok, _msg = manager.execute_manual_backup(ledger, str(tmp_path / "x.db"))

    assert ok is True
    assert manager._load_status()["last_manual_backup"] > 0


def test_failed_auto_backup_notifies_and_keeps_old_files():
    old = _old_backup(Path(ui_main.BACKUP_DIR))
    app = _AutoApp(ok=False, msg="no space")

    ui_main.BudgetApp._run_silent_auto_backup(app, "close")

    assert app.notifications.calls
    assert old.exists(), "a failed backup must not prune the previous backups"


def test_successful_auto_backup_prunes_old_files():
    old = _old_backup(Path(ui_main.BACKUP_DIR))
    app = _AutoApp(ok=True, msg="ok")

    ui_main.BudgetApp._run_silent_auto_backup(app, "close")

    assert not old.exists()
