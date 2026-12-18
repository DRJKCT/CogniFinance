"""Slice 1 #3: backup failure propagation and prune safety.

The 30-day pruner must only ever remove its own ``auto_backup_*`` files: the
same directory also holds ``pre_migration_*`` safety backups written by
schema_migrations and any manual backup the user saved there.
"""
import logging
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


def _aged(backup_dir: Path, name: str) -> Path:
    """A file old enough for the 30-day pruner to consider it."""
    backup_dir.mkdir(parents=True, exist_ok=True)
    aged = backup_dir / name
    aged.write_text("old", encoding="utf-8")
    old_time = time.time() - 40 * 86400
    os.utime(aged, (old_time, old_time))
    return aged


def _old_auto_backup(backup_dir: Path) -> Path:
    return _aged(backup_dir, "auto_backup_close_2020-01-01_00-00-00.db")


# ---------------------------------------------------------------------------
# manual backup health is untouched by failures
# ---------------------------------------------------------------------------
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


# ---------------------------------------------------------------------------
# pruning: only auto_backup_* files, and only when the backup succeeded
# ---------------------------------------------------------------------------
def test_failed_auto_backup_notifies_and_keeps_old_files():
    old = _old_auto_backup(Path(ui_main.BACKUP_DIR))
    app = _AutoApp(ok=False, msg="no space")

    ui_main.BudgetApp._run_silent_auto_backup(app, "close")

    assert app.notifications.calls
    assert old.exists(), "a failed backup must not prune the previous backups"


def test_successful_auto_backup_prunes_only_old_auto_backups(caplog):
    backup_dir = Path(ui_main.BACKUP_DIR)
    old_auto = _old_auto_backup(backup_dir)
    old_migration = _aged(
        backup_dir, "pre_migration_investment_v2_20200101_000000.db"
    )
    old_manual = _aged(backup_dir, "cognifinance_manual_backup_2020-01-01.db")
    old_other = _aged(backup_dir, "ledger_storage_backup.db")
    recent_auto = _aged(backup_dir, "auto_backup_close_2099-01-01_00-00-00.db")
    now = time.time()
    os.utime(recent_auto, (now, now))

    app = _AutoApp(ok=True, msg="ok")
    with caplog.at_level(logging.INFO, logger="ui_main"):
        ui_main.BudgetApp._run_silent_auto_backup(app, "close")

    assert not old_auto.exists(), "an expired auto backup must be pruned"
    assert recent_auto.exists(), "a fresh auto backup must be kept"
    assert old_migration.exists(), "pre_migration safety backups must never be pruned"
    assert old_manual.exists(), "manual backups must never be pruned"
    assert old_other.exists(), "files this module did not create must never be pruned"

    assert old_auto.name in caplog.text, "each pruned backup must be logged"
    assert app.notifications.calls, "the user should be told that old backups were removed"
    assert any("backup" in str(call[0]).lower() for call in app.notifications.calls)
