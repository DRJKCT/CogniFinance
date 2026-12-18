"""
backup_manager.py ver 1.0
For CogniFinance ver 0.9.73
Handles the core logic for manual external backups, restore operations,
and backup health tracking. Completely isolated from the UI layer.
"""
import os
import json
import math
import time
import shutil
import logging
from datetime import datetime
from ledger import GeneralLedger, open_ledger_connection
from config import BACKUP_STATUS_PATH
from config import atomic_secure_write_json
import schema_migrations

logger = logging.getLogger(__name__)

#: Tables every CogniFinance ledger database must have. A backup that lacks
#: them is a foreign SQLCipher database, not a ledger.
LEDGER_REQUIRED_TABLES = ("sql_transactions", "sql_accounts", "sql_ledger_meta")

#: Columns the current build's ledger code relies on. A candidate missing one
#: of these was written by an older, incompatible build; restoring it and
#: re-creating the tables at next launch is how data used to get scrambled.
LEDGER_REQUIRED_COLUMNS = {
    "sql_transactions": ("id", "date", "description", "is_voided", "reverses_tx_id"),
    "sql_accounts": ("id", "name", "account_type", "label"),
    "sql_ledger_meta": ("key", "value"),
}

#: Defaults used when the persisted health file is absent, unreadable or of the
#: wrong shape. The Overview refresh calls get_backup_health() on every render,
#: so this state must never be able to raise: one bad state file would otherwise
#: break the whole refresh chain.
_DEFAULT_BACKUP_STATUS = {"last_manual_backup": 0.0, "tx_count_at_backup": 0}


def _quarantine_state_file(path: str) -> None:
    """Rename an untrustworthy state file aside so its bytes are preserved.

    Never deleted: the bad content is evidence for support, and the next launch
    starts from the defaults instead of hitting the same crash every time.
    """
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    target = f"{path}.corrupt-{stamp}"
    try:
        os.replace(path, target)
        logger.warning(f"Quarantined unreadable state file {path} as {target}")
    except OSError as e:  # best effort: defaults are still returned below
        logger.warning(f"Could not quarantine unreadable state file {path}: {e}")


class BackupManager:
    def __init__(self, db_dir: str):
        self.db_dir = db_dir
        self.status_path = str(BACKUP_STATUS_PATH)

    # ==========================================
    # Health Tracking & State Management
    # ==========================================
    def _load_status(self) -> dict:
        """Load the persisted backup health, degrading to defaults on rubbish.

        The file is user-writable state: it can hold valid JSON of the wrong
        shape (a list, ``null``, a null timestamp). Validating here -- instead
        of letting ``get_backup_health`` fail on ``.get``/arithmetic -- keeps a
        corrupt file from breaking the Overview refresh.
        """
        status = dict(_DEFAULT_BACKUP_STATUS)
        if not os.path.exists(self.status_path):
            return status
        try:
            with open(self.status_path, 'r', encoding='utf-8') as f:
                raw = json.load(f)
        except (json.JSONDecodeError, OSError, UnicodeDecodeError):
            _quarantine_state_file(self.status_path)
            return status

        if not isinstance(raw, dict):
            _quarantine_state_file(self.status_path)
            return status
        if not any(key in raw for key in _DEFAULT_BACKUP_STATUS):
            # An object with none of the fields this file is defined to hold is
            # not a backup status (an empty {} from another writer, say):
            # quarantine it and start from defaults.
            _quarantine_state_file(self.status_path)
            return status

        # Salvage individual numeric fields; a present-but-invalid field means
        # the file cannot be trusted, so it is quarantined and defaults used.
        malformed = False
        now = time.time()
        for key, want_int in (("last_manual_backup", False),
                              ("tx_count_at_backup", True)):
            if key not in raw:
                continue
            value = raw[key]
            # A finite-but-absurd timestamp (e.g. 1e300) would still overflow
            # datetime.fromtimestamp() downstream, so bound it to a plausible
            # clock: no more than a day in the future.
            upper = None if want_int else now + 86400
            if (isinstance(value, bool)
                    or not isinstance(value, (int, float))
                    or not math.isfinite(value)
                    or value < 0
                    or (upper is not None and value > upper)):
                malformed = True
                continue
            status[key] = int(value) if want_int else float(value)
        if malformed:
            _quarantine_state_file(self.status_path)
            return dict(_DEFAULT_BACKUP_STATUS)
        return status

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

    @staticmethod
    def _known_schema_versions() -> dict[str, int]:
        """Newest schema version this build supports, per module.

        ``run_migrations`` records the ledger's version when the live ledger
        opens, so it is always present here. The investment engine is the only
        other versioned module; its migration list is read directly so a
        backup containing investment tables is recognised even when that
        engine was never constructed in this process.
        """
        known = schema_migrations.known_max_versions()
        try:
            from investment_engine import INVESTMENT_MIGRATIONS
        except Exception:  # pragma: no cover - the engine ships with the app
            pass
        else:
            investment_max = max(m.version for m in INVESTMENT_MIGRATIONS)
            known["investment"] = max(known.get("investment", 0), investment_max)
        return known

    def _validate_restore_candidate(
        self, ledger: GeneralLedger, source_path: str, known_versions: dict[str, int] | None = None
    ) -> tuple[bool, str]:
        """
        Check that ``source_path`` is a non-empty encrypted database this ledger
        can unlock AND that it is a CogniFinance ledger this build can read:
        the ledger's own tables and columns are present, and every module
        schema version is exactly the one this build writes.

        Returns ``(False, reason)`` without the "Restore failed: " prefix.

        Called before the live database is touched: a candidate that fails
        here must leave the running ledger open and unharmed.
        """
        if not os.path.exists(source_path):
            return False, f"backup file not found: {source_path}"
        if not os.path.isfile(source_path):
            return False, f"backup path is not a file: {source_path}"
        try:
            size = os.path.getsize(source_path)
        except OSError as e:
            return False, f"could not read backup file: {e}"
        if size <= 0:
            return False, "backup file is empty (0 bytes)."

        if known_versions is None:
            known_versions = self._known_schema_versions()
        try:
            conn, cur = open_ledger_connection(source_path, ledger.dek_hex)
            try:
                cur.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
                tables = {row[0] for row in cur.fetchall()}
                missing_tables = [t for t in LEDGER_REQUIRED_TABLES if t not in tables]
                if missing_tables:
                    return False, (
                        "the selected file is not a CogniFinance ledger database "
                        f"(missing table(s): {', '.join(missing_tables)})."
                    )
                for table, columns in LEDGER_REQUIRED_COLUMNS.items():
                    cur.execute(f"PRAGMA table_info({table})")
                    present = {row[1] for row in cur.fetchall()}
                    missing_columns = [c for c in columns if c not in present]
                    if missing_columns:
                        return False, (
                            "the selected backup was written by an older, incompatible "
                            f"version of CogniFinance ({table} is missing column(s): "
                            f"{', '.join(missing_columns)}). Open it with the matching "
                            "version first, then back it up again."
                        )
                if schema_migrations.VERSION_TABLE in tables:
                    cur.execute(
                        f"SELECT module, version FROM {schema_migrations.VERSION_TABLE}"
                    )
                    version_rows = cur.fetchall()
                else:
                    version_rows = []
                for module, raw_version in version_rows:
                    try:
                        version = int(raw_version)
                    except (TypeError, ValueError):
                        return False, (
                            "the selected backup has an invalid schema version for "
                            f"module '{module}' ({raw_version!r})."
                        )
                    supported = known_versions.get(module)
                    if supported is None:
                        # The version table doubles as a done-once marker store
                        # for data steps (schema_migrations.set_version), so an
                        # unknown v1 row is a data marker, not a module. Real
                        # schema modules are numbered from 2; an unknown module
                        # at v2+ belongs to a newer build.
                        if version <= 1:
                            continue
                        return False, (
                            "the selected backup contains schema module "
                            f"'{module}', which this build does not know: it was "
                            "written by a newer version of CogniFinance."
                        )
                    if version > supported:
                        return False, (
                            "the selected backup was written by a newer version of "
                            f"CogniFinance ({module} schema v{version}; this build "
                            f"supports up to v{supported}). Update CogniFinance "
                            "before restoring it."
                        )
                    if version < supported:
                        return False, (
                            "the selected backup was written by an older version of "
                            f"CogniFinance ({module} schema v{version}; this build is "
                            f"at v{supported}). Restore a backup from this build, or "
                            "open it with the matching version and back it up again."
                        )
            finally:
                conn.close()
        except Exception as e:
            return False, (
                "backup is not a readable encrypted database for "
                f"this passphrase ({e})."
            )
        return True, ""

    @staticmethod
    def _new_snapshot_path(live_db: str) -> str:
        """Return a fresh, timestamped pre-restore snapshot path.

        The timestamp keeps two restores from sharing one snapshot, and an
        existing file is never overwritten: if the timestamped name is
        already taken (two restores inside the same second), a numeric
        suffix is added instead of clobbering the earlier copy.
        """
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        base = f"{live_db}.pre_restore_{stamp}"
        candidate = base + ".db"
        suffix = 1
        while os.path.exists(candidate):
            candidate = f"{base}_{suffix}.db"
            suffix += 1
        return candidate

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
        the ledger's own tables/columns, and its schema versions match this
        build) BEFORE the live database is touched, so an invalid or foreign
        file is refused with the ledger left open. A timestamped pre-restore
        snapshot is kept next to the live database for recovery and named in
        the success message; it is never overwritten by a later restore.
        WARNING: If successful, the ledger connection is permanently closed.
        The caller MUST terminate the application immediately.
        """
        live_db = str(ledger.db_path)
        # Timestamped so a second restore keeps the first restore's snapshot;
        # the chosen path never overwrites an existing file.
        snapshot_path = self._new_snapshot_path(live_db)
        known_versions = self._known_schema_versions()

        # 1. Validate the candidate. On failure nothing has been touched and the
        #    live ledger is still open (close() has not been called).
        valid, error = self._validate_restore_candidate(ledger, source_path, known_versions)
        if not valid:
            return False, f"Restore failed: {error}"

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

        # 5. Verify the file that was just put in place: it must still open
        #    with this DEK as a CogniFinance ledger at this build's schema
        #    versions; a bad copy must not masquerade as success.
        valid, error = self._validate_restore_candidate(ledger, live_db, known_versions)
        if not valid:
            return False, self._rollback_restore(live_db, snapshot_path, ValueError(error))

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
