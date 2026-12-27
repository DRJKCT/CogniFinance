# test/conftest.py
import os
import tempfile
import sys
from pathlib import Path

# Qt must be told to run headless before any PySide6 import happens below.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

# Quarantined by name: these modules assert at import time and hardcode POSIX
# "/tmp" paths, which on Windows resolve to a C:\tmp that does not exist on this
# machine. They abort collection rather than skip, so they are ignored until they
# are ported to tmp_path. See docs/briefs/04-what-is-safe-next.md step 1.
collect_ignore = [
    "test_dialogs.py",
    "test_home_tab.py",
    "test_posters.py",
    "test_imports.py",
]

project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

import pytest
import config
import passphrase_recovery
import crypto_envelope
import integrity_checker
import deep_integrity_checker
import backup_manager
import ui_main
import ui_config
import main
import ledger
import TestRunnerManager
import desktop_sync_server
# protocol.py's PairingAttemptLimiter needs no patch -- every test call
# site passes state_path explicitly, so the module-level default is
# never reached.

_SESSION_APP = None


@pytest.fixture(scope="session", autouse=True)
def _one_qapplication():
    """One QApplication for the whole session.

    Engine tests build ``QApplication.instance() or QApplication([])`` inside a
    function-scoped fixture. When that instance is the only reference it dies with
    the test, and a later test builds another; recreating the application object in
    one process leaves Qt's animation driver unable to advance. That is why the
    slide-card animation tests timed out only when the whole suite ran in one
    process, and why they passed when test/ui ran alone. Holding one session-wide
    instance stops the churn.
    """
    global _SESSION_APP
    from PySide6.QtWidgets import QApplication

    _SESSION_APP = QApplication.instance() or QApplication([])
    yield _SESSION_APP

@pytest.fixture(autouse=True)
def sandbox_security_dir(monkeypatch):
    with tempfile.TemporaryDirectory() as tmpdir:
        d = Path(tmpdir)

        # config.py source of truth
        monkeypatch.setattr(config, "SECURITY_DIR", d)
        monkeypatch.setattr(config, "BACKUP_DIR", d / "BackupData")
        monkeypatch.setattr(config, "RECOVERY_ESCROW_PATH", d / ".recovery_escrow.json")
        monkeypatch.setattr(config, "AUDIT_CONFIG_PATH", d / ".cognifinance_audit.json")
        monkeypatch.setattr(config, "SYNC_LOG_PATH", d / ".cognifinance_sync.log")
        monkeypatch.setattr(config, "SYNC_IDENTITY_PATH", d / ".cognifinance_sync_identity.key")
        monkeypatch.setattr(config, "DEEP_COOLDOWN_PATH", d / ".deep_integrity_cooldown.json")
        monkeypatch.setattr(config, "INTEGRITY_COOLDOWN_PATH", d / ".integrity_check_cooldown.json")
        monkeypatch.setattr(config, "PAIRING_LOCKOUT_PATH", d / ".cognifinance_pairing_lockout.json")
        monkeypatch.setattr(config, "TRUST_STORE_PATH", d / ".cognifinance_trusted_devices.json")
        monkeypatch.setattr(config, "PAIRED_PHONE_PATH", d / ".cognifinance_paired_phone.json")
        monkeypatch.setattr(config, "UNLOCK_LOCKOUT_PATH", d / ".unlock_lockout.json")
        monkeypatch.setattr(config, "BACKUP_STATUS_PATH", d / "backup_status.json")
        monkeypatch.setattr(config, "NOTIFICATIONS_PATH", d / "notifications.json")
        # ui_config.json is shared by the theme/window-size writer and Settings;
        # leaving it real made every UI gate rewrite the developer's window size.
        monkeypatch.setattr(config, "UI_CONFIG_PATH", d / "ui_config.json")
        # The import run log lives under STATE_DIR and may hold plaintext file
        # names; no test may write the real user log. import_manager reads
        # config.IMPORT_RUN_LOG_PATH at call time, so patching config is enough.
        monkeypatch.setattr(config, "IMPORT_RUN_LOG_PATH", d / "import_runs.jsonl")

        # Modules with their own value-imported copy of a path constant
        monkeypatch.setattr(passphrase_recovery, "RECOVERY_ESCROW_PATH", d / ".recovery_escrow.json")
        monkeypatch.setattr(crypto_envelope, "ENVELOPE_PATH", d / "ledger_metadata.json")
        monkeypatch.setattr(crypto_envelope, "SECURITY_DIR", d)
        monkeypatch.setattr(integrity_checker, "INTEGRITY_COOLDOWN_PATH", d / ".integrity_check_cooldown.json")
        monkeypatch.setattr(TestRunnerManager, "AUDIT_CONFIG_PATH", d / ".cognifinance_audit.json")
        monkeypatch.setattr(deep_integrity_checker, "DEEP_COOLDOWN_PATH", d / ".deep_integrity_cooldown.json")
        monkeypatch.setattr(backup_manager, "BACKUP_STATUS_PATH", d / "backup_status.json")
        monkeypatch.setattr(ui_main, "NOTIFICATIONS_PATH", d / "notifications.json")
        monkeypatch.setattr(ui_main, "BACKUP_DIR", d / "BackupData")
        monkeypatch.setattr(ledger, "BACKUP_DIR", d / "BackupData")

        # By-value imports of UI_CONFIG_PATH: these modules keep their own copy,
        # so patching config alone would not redirect them.
        monkeypatch.setattr(ui_config, "UI_CONFIG_PATH", d / "ui_config.json")
        monkeypatch.setattr(ui_main, "UI_CONFIG_PATH", d / "ui_config.json")
        monkeypatch.setattr(main, "UI_CONFIG_PATH", d / "ui_config.json")

        # desktop_sync_server.py aliased imports (call-time usage, patchable)
        monkeypatch.setattr(desktop_sync_server, "SYNC_LOG_PATH", d / ".cognifinance_sync.log")
        monkeypatch.setattr(desktop_sync_server, "PAIRED_PHONE_PATH", d / ".cognifinance_paired_phone.json")
        monkeypatch.setattr(desktop_sync_server, "DEFAULT_IDENTITY_PATH", d / ".cognifinance_sync_identity.key")
        monkeypatch.setattr(desktop_sync_server, "DEFAULT_TRUST_STORE_PATH", d / ".cognifinance_trusted_devices.json")

        yield


@pytest.fixture(autouse=True)
def isolate_local_ai_config(monkeypatch):
    """Keep the default local-model config path non-existent for every test.

    Local AI Slice 3b: the default ``PdfWorksheetThread`` builds its model
    source from ``config.LOCAL_AI_CONFIG_PATH`` at construction time.  Slice 3c
    writes the owner's real config to ``STATE_DIR/local_ai.json`` outside the
    repo; without this fixture every suite that constructs the default thread
    (or calls ``build_model_row_source``) would silently pick up that real
    config.  Point the path at a non-existent file in a per-test temp directory
    (restored by ``monkeypatch``); a test that wants a model config monkeypatches
    ``config.LOCAL_AI_CONFIG_PATH`` explicitly afterwards.
    """
    with tempfile.TemporaryDirectory() as tmpdir:
        monkeypatch.setattr(
            config, "LOCAL_AI_CONFIG_PATH", Path(tmpdir) / "local_ai.json")
        yield
