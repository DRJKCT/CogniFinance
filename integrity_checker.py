# integrity_checker.py ver 0.1
# For CogniFinance ver 0.9.73

import os
import sys
import json
import re
import time
from PySide6.QtCore import QObject, QProcess, QProcessEnvironment, Signal
from config import INTEGRITY_COOLDOWN_PATH
from config import atomic_secure_write_json

#: Output that means the database itself is damaged. These lines used to be
#: filtered out before anyone saw them, which let a damaged database report
#: "verified"; they are now a failure in their own right.
CORRUPTION_MARKERS = (
    "hmac check failed",
    "error decrypting page",
    "sqlcipher_codec_ctx_set_error",
)

_FAILURE_RE = re.compile(r"(\d+)\s+(?:failed|error|errors)\b", re.IGNORECASE)
WEEKLY_TESTS = (
    "test_core_finance.py",
    "test_ledger_logic.py",
    "test_ledger_reconciliation_history.py",
    "test_balance_invariant_fuzz.py",
)


def build_pytest_command(test_dir: str, suite: str) -> tuple[str, list[str]]:
    """Build the test command for source runs or the packaged test-runner sidecar."""
    if suite not in {"weekly", "deep"}:
        raise ValueError(f"unknown integrity suite: {suite}")

    if getattr(sys, "frozen", False) and sys.platform == "win32":
        runner_name = "CogniFinance-test-runner.exe"
        runner_path = os.path.join(os.path.dirname(sys.executable), runner_name)
        return runner_path, ["--suite", suite]

    arguments = [
        "-m", "pytest", "-v", "-s", "-p", "no:cacheprovider", "-p", "pytest_timeout",
    ]
    if suite == "weekly":
        arguments.extend(os.path.join(test_dir, name) for name in WEEKLY_TESTS)
    else:
        arguments.append(test_dir)
        arguments.extend(
            f"--ignore={os.path.join(test_dir, name)}" for name in WEEKLY_TESTS
        )
    arguments.extend(["--timeout=120", "--timeout-method=thread"])
    return sys.executable, arguments


def evaluate_run(lines, exit_code: int, label: str = "") -> tuple[bool, str]:
    """Decide what a test run's output means, independent of how it was captured.

    Exit code 0 alone is not success: pytest also exits 0 when it collected and ran
    nothing, and the corruption lines must be read rather than dropped.
    """
    text = "\n".join(lines)
    lowered = text.lower()

    for marker in CORRUPTION_MARKERS:
        if marker in lowered:
            return False, (
                f"{label}INTEGRITY CHECK FAILED: database corruption was reported "
                f"({marker}). Check the Log tab."
            )

    if "no tests ran" in lowered:
        return False, f"{label}INTEGRITY CHECK FAILED: the test run executed no tests."

    failure = _FAILURE_RE.search(text)
    if failure:
        return False, f"{label}INTEGRITY CHECK FAILED: {failure.group(0)} reported."

    if exit_code != 0:
        return False, f"{label}INTEGRITY CHECK FAILED: exit code {exit_code}."

    if "passed" not in lowered:
        return False, f"{label}INTEGRITY CHECK FAILED: no passing tests were reported."

    return True, f"{label}INTEGRITY CHECK PASSED: the integrity test run finished and every test passed."

class IntegrityChecker(QObject):
    """
    Runs the core accounting test suite in a completely separate OS process.
    This bypasses Python's GIL entirely, ensuring the UI remains 100%
    responsive even during heavy SQLCipher fuzz testing.
    """
    log_output = Signal(str)
    finished_signal = Signal(int, str)  # (exit_code: int, summary: str)

    def __init__(self, test_dir: str):
        super().__init__()
        self.test_dir = test_dir
        self._lines: list = []

        self.target_tests = [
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
        """Spawns pytest in a separate OS process."""
        self._lines = []
        self.log_output.emit("Starting background ledger integrity checks...")

        executable, arguments = build_pytest_command(self.test_dir, "weekly")

        env = QProcessEnvironment.systemEnvironment()
        env.insert("PYTHONUNBUFFERED", "1")
        self.process.setProcessEnvironment(env)
        self.process.start(executable, arguments)

    def _read_output(self):
        """Reads the streamed output from the child process and emits it to the UI."""
        raw_data = self.process.readAllStandardOutput().data().decode('utf-8', errors='replace')
        for line in raw_data.splitlines():
            if line.strip():
                self._lines.append(line)
                self.log_output.emit(line)

    def _on_finished(self, exit_code: int, exit_status: QProcess.ExitStatus):
        """Called when the pytest process terminates."""
        self._read_output()

        if exit_status == QProcess.ExitStatus.CrashExit:
            summary = "CRITICAL FAILURE: Process crashed or was terminated unexpectedly."
            self.log_output.emit(f"❌ {summary}")
            self.finished_signal.emit(-1, summary)
            return

        ok, summary = evaluate_run(self._lines, exit_code)
        self.log_output.emit(("✅ " if ok else "❌ ") + summary)
        self.finished_signal.emit(0 if ok else (exit_code or 1), summary)

    def _on_process_error(self, error):
        """Fires if QProcess fails to start or crashes at the OS level."""
        error_msg = self.process.errorString()
        self.log_output.emit(f"❌ CRITICAL OS ERROR: QProcess failed: {error_msg}")
        self.finished_signal.emit(-1, f"QProcess OS Error: {error_msg}")


# =====================================================================
# Cooldown Management
# =====================================================================
def get_cooldown_path() -> str:
    return str(INTEGRITY_COOLDOWN_PATH)

def should_run_integrity_check(cooldown_days: int = 7) -> bool:
    path = get_cooldown_path()
    if not os.path.exists(path):
        return True
    try:
        with open(path, "r") as f:
            data = json.load(f)
            last_run = data.get("last_run", 0)
            return (time.time() - last_run) > (cooldown_days * 86400)
    except Exception:
        return True

def save_cooldown_timestamp():
    try:
        atomic_secure_write_json(
            INTEGRITY_COOLDOWN_PATH,
            {"last_run": time.time()},
        )
    except Exception:
        pass
