"""
backup_manager.py ver 1.0
For CogniFinance ver 0.9.73
Handles the core logic for manual external backups, restore operations,
and backup health tracking. Completely isolated from the UI layer.
"""
import os
import json
import time
import shutil
import logging
from datetime import datetime
from ledger import GeneralLedger, open_ledger_connection
from config import BACKUP_STATUS_PATH
from config import atomic_secure_write_json

logger = logging.getLogger(__name__)

class BackupManager:
    def __init__(self, db_dir: str):
        self.db_dir = db_dir
        self.status_path = str(BACKUP_STATUS_PATH)

    # ==========================================
    # Health Tracking & State Management
    # ==========================================
    def _load_status(self) -> dict:
        if os.path.exists(self.status_path):
            try:
                with open(self.status_path, 'r', encoding='utf-8') as f:
                    return json.load(f)
            except (json.JSONDecodeError, OSError):
                pass
        return {"last_manual_backup": 0.0, "tx_count_at_backup": 0}

    def _save_status(self, status: dict):
        try:
            atomic_secure_write_json(self.status_path, status)
        except OSError as e:
            logger.warning(f"Could not save backup status: {e}")

    def get_backup_health(self, current_tx_count: int) -> tuple[str, str]:
        """Returns (color_hex, html_message) for the Overview tab."""
        status = self._load_status()
        last_ts = status.get("last_manual_backup", 0.0)
        tx_at_backup = status.get("tx_count_at_backup", 0)

        entries_since = max(0, current_tx_count - tx_at_backup)

        if last_ts == 0:
            days_since = 9999
            last_date_str = "Never"
        else:
            days_since = (time.time() - last_ts) / 86400
            last_date_str = datetime.fromtimestamp(last_ts).strftime("%Y-%m-%d")

        # Determine health tier
        if entries_since >= 50 or days_since >= 28:
            color = "#c62828"  # Red
        elif entries_since >= 25 or days_since >= 14:
            color = "#f57c00"  # Amber
        else:
            color = "#2e7d32"  # Green

        # Build detail message
        details = []
        if entries_since > 0:
            details.append(f"{entries_since} new entries")
        if last_ts > 0:
            details.append(f"{int(days_since)} days ago")

        detail_str = ", ".join(details) if details else "No activity since backup"
        msg = f"Last manual backup: <b>{last_date_str}</b> ({detail_str})"

        return color, msg

    def reset_backup_status(self, current_tx_count: int):
        """Resets the counters after a successful manual backup."""
        status = {
            "last_manual_backup": time.time(),
            "tx_count_at_backup": current_tx_count
        }
        self._save_status(status)

    # ==========================================
    # Core Backup & Restore Operations
    # ==========================================
    def execute_manual_backup(self, ledger: GeneralLedger, target_path: str) -> tuple[bool, str]:
        """
        Creates an encrypted backup at the target path.
        Returns (success: bool, message: str).
        """
        try:
            ledger.checkpoint()
            ok, msg = ledger.create_encrypted_backup(target_path)
        except Exception as e:
            return False, str(e)
        if not ok:
            return False, msg
        self.reset_backup_status(len(ledger.transactions))
        return True, target_path

    def _validate_restore_candidate(self, ledger: GeneralLedger, source_path: str) -> tuple[bool, str]:
        """
        Check that ``source_path`` is a non-empty encrypted database that this
        ledger can unlock and that contains at least one schema object.

        Called before the live database is touched: a candidate that fails here
        must leave the running ledger open and unharmed.
        """
        if not os.path.exists(source_path):
            return False, f"Restore failed: backup file not found: {source_path}"
        if not os.path.isfile(source_path):
            return False, f"Restore failed: backup path is not a file: {source_path}"
        try:
            size = os.path.getsize(source_path)
        except OSError as e:
            return False, f"Restore failed: could not read backup file: {e}"
        if size <= 0:
            return False, "Restore failed: backup file is empty (0 bytes)."

        try:
            conn, cur = open_ledger_connection(source_path, ledger.dek_hex)
            try:
                cur.execute("SELECT count(*) FROM sqlite_master")
                schema_objects = cur.fetchone()[0]
            finally:
                conn.close()
        except Exception as e:
            return False, (
                "Restore failed: backup is not a readable encrypted database for "
                f"this passphrase ({e})."
            )
        if schema_objects <= 0:
            return False, "Restore failed: backup database contains no schema."
        return True, ""

    @staticmethod
    def _rollback_restore(live_db: str, snapshot_path: str, error: Exception) -> str:
        """Put the pre-restore snapshot back after a post-validation failure."""
        try:
            shutil.copy2(snapshot_path, live_db)
            for ext in ("-wal", "-shm"):
                leftover = live_db + ext
                if os.path.exists(leftover):
                    os.remove(leftover)
        except Exception as rollback_error:
            return (
                f"Restore failed: {error}. ROLLBACK FAILED: {rollback_error}. "
                f"The pre-restore snapshot is still at {snapshot_path}."
            )
        return f"Restore failed: {error}. Original DB restored from snapshot."

    def execute_restore(self, ledger: GeneralLedger, source_path: str) -> tuple[bool, str]:
        """
        Safely overwrites the live database with a selected backup file.
        Returns (success: bool, message: str).

        The candidate is validated (non-empty, opens with this ledger's DEK, has
        a schema) BEFORE the live database is touched, so an invalid file is
        refused with the ledger left open. A pre-restore snapshot is kept next
        to the live database for recovery and named in the success message.
        WARNING: If successful, the ledger connection is permanently closed.
        The caller MUST terminate the application immediately.
        """
        live_db = str(ledger.db_path)
        snapshot_path = live_db + ".pre_restore_snapshot"

        # 1. Validate the candidate. On failure nothing has been touched and the
        #    live ledger is still open (close() has not been called).
        valid, error = self._validate_restore_candidate(ledger, source_path)
        if not valid:
            return False, error

        # 2. Create the safety snapshot. It is deliberately kept on success.
        try:
            ledger.checkpoint()
            shutil.copy2(live_db, snapshot_path)
        except Exception as e:
            return False, f"Could not create safety snapshot of current DB: {e}"

        # 3. Close active connection to release file locks
        try:
            ledger.close()
        except Exception:
            pass

        # 4. Overwrite live DB with the validated backup
        try:
            shutil.copy2(source_path, live_db)

            # CRITICAL: Delete WAL and SHM files to prevent corruption on next launch
            for ext in ["-wal", "-shm"]:
                wal_path = live_db + ext
                if os.path.exists(wal_path):
                    os.remove(wal_path)
        except Exception as e:
            # Rollback: Restore the safety snapshot if the copy fails
            return False, self._rollback_restore(live_db, snapshot_path, e)

        # 5. Verify the file that was just put in place opens with this DEK and
        #    still has a schema; a bad copy must not masquerade as success.
        try:
            conn, cur = open_ledger_connection(live_db, ledger.dek_hex)
            try:
                cur.execute("SELECT count(*) FROM sqlite_master")
                schema_objects = cur.fetchone()[0]
            finally:
                conn.close()
            if schema_objects <= 0:
                raise ValueError("restored database contains no schema")
        except Exception as e:
            return False, self._rollback_restore(live_db, snapshot_path, e)

        # Drop any WAL/SHM the verification connection may have created so the
        # next launch reads the copied file alone.
        for ext in ["-wal", "-shm"]:
            leftover = live_db + ext
            if os.path.exists(leftover):
                os.remove(leftover)

        # 6. Keep the snapshot on purpose: it is the user's recovery copy.
        return True, (
            f"Restore successful. Pre-restore snapshot kept at {snapshot_path}. "
            "App must be restarted."
        )
