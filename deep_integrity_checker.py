# deep_integrity_checker.py ver 0.2
# For CogniFinance ver 0.9.73

import os
import sys
import json
import time
import tempfile
from PyQt6.QtCore import QObject, QProcess, QProcessEnvironment, pyqtSignal
from config import DEEP_COOLDOWN_PATH
from config import atomic_secure_write_json
from integrity_checker import evaluate_run

class DeepIntegrityChecker(QObject):
    """
    Runs the heavy security, structural, and network test suite
    in a completely separate OS process every 90-180 days.
    """
    log_output = pyqtSignal(str)
    finished_signal = pyqtSignal(int, str)  # (exit_code: int, summary: str)

    def __init__(self, test_dir: str, db_dir: str, dek_hex: str):
        super().__init__()
        self.test_dir = test_dir
        self.db_dir = db_dir
        self.dek_hex = dek_hex
        self._lines: list = []

        self.weekly_files_to_ignore = [
            os.path.join(test_dir, "test_core_finance.py"),
            os.path.join(test_dir, "test_ledger_logic.py"),
            os.path.join(test_dir, "test_ledger_reconciliation_history.py"),
            os.path.join(test_dir, "test_balance_invariant_fuzz.py"),
        ]

        self.process = QProcess(self)
        self.process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.process.readyReadStandardOutput.connect(self._read_output)
        self.process.finished.connect(self._on_finished)
        self.process.errorOccurred.connect(self._on_process_error)

    def start(self):
        self._lines = []
        executable = sys.executable
        arguments = ["-m", "pytest", "-v", "-s", "-p", "no:cacheprovider", self.test_dir]

        for f in self.weekly_files_to_ignore:
            arguments.append(f"--ignore={f}")

        arguments.extend(["--timeout=120", "--timeout-method=thread"])

        env = QProcessEnvironment.systemEnvironment()
        env.insert("PYTHONUNBUFFERED", "1")
        db_path = os.path.join(self.db_dir, "ledger_storage.db")
        env.insert("COGNIFINANCE_DB_PATH", db_path)
        fd, passphrase_path = tempfile.mkstemp(prefix="cogni-dek-", suffix=".txt")
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(self.dek_hex)
        os.chmod(passphrase_path, 0o600)
        self._passphrase_path = passphrase_path
        env.insert("COGNIFINANCE_DB_PASSPHRASE_FILE", passphrase_path)
        self.process.setProcessEnvironment(env)
        # The child now owns the plaintext key through its 0600 file; the
        # parent must not keep a second copy in memory for the rest of the
        # process lifetime (the checker outlives the run in TestRunnerManager).
        self.dek_hex = None

        self.log_output.emit("Starting QUARTERLY deep security and structural checks...")
        self.process.start(executable, arguments)

    def _read_output(self):
        raw_data = self.process.readAllStandardOutput().data().decode('utf-8', errors='replace')
        for line in raw_data.splitlines():
            if line.strip():
                self._lines.append(line)
                self.log_output.emit(line)

    def _clear_passphrase_file(self):
        path = getattr(self, "_passphrase_path", None)
        self._passphrase_path = None
        if path:
            try:
                os.remove(path)
            except OSError:
                pass

    def _on_finished(self, exit_code: int, exit_status: QProcess.ExitStatus):
        self._read_output()
        self._clear_passphrase_file()

        if exit_status == QProcess.ExitStatus.CrashExit:
            summary = "DEEP CHECK CRASHED: Process terminated unexpectedly."
            self.log_output.emit(f"❌ {summary}")
            self.finished_signal.emit(-1, summary)
            return

        ok, summary = evaluate_run(self._lines, exit_code, label="DEEP ")
        self.log_output.emit(("✅ " if ok else "❌ ") + summary)
        self.finished_signal.emit(0 if ok else (exit_code or 1), summary)

    def _on_process_error(self, error):
        # A FailedToStart never reaches _on_finished, so clear the plaintext
        # DEK file here too; otherwise a failed launch leaks the key.
        self._clear_passphrase_file()
        error_msg = self.process.errorString()
        self.log_output.emit(f"❌ OS ERROR: {error_msg}")
        self.finished_signal.emit(-1, f"QProcess OS Error: {error_msg}")


# =====================================================================
# Deep Cooldown Management
# =====================================================================
def get_deep_cooldown_path() -> str:
    return str(DEEP_COOLDOWN_PATH)

def should_run_deep_check(cooldown_days: int = 90) -> bool:
    path = get_deep_cooldown_path()
    if not os.path.exists(path):
        return True
    try:
        with open(path, "r") as f:
            data = json.load(f)
            last_run = data.get("last_run", 0)
            return (time.time() - last_run) > (cooldown_days * 86400)
    except Exception:
        return True

def save_deep_cooldown_timestamp():
    try:
        atomic_secure_write_json(
            DEEP_COOLDOWN_PATH,
            {"last_run": time.time()},
        )
    except Exception:
        pass
