"""Reviewer scratch: independently probe the SINGLE-FILE cancel nuance.

One headerless-bank PDF through the default PdfWorksheetThread with a slow
fake runtime; cancel while the model read is in flight. Prints WorksheetData
.cancelled, the file failure code, rows, final progress message, posted
transactions, and whether the child died. Fake env lives under the inherited
DSH temp (outside the repo)."""
import json
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(r"C:\Users\Jeremy\Project\CogniFinance_working")
sys.path.insert(0, str(ROOT))
base = Path(tempfile.gettempdir()) / "rev_slice3b_single_cancel"
base.mkdir(parents=True, exist_ok=True)
fake_root = base / "fake_project"
fake_root.mkdir(exist_ok=True)
weights = base / "weights.gguf"
weights.write_bytes(b"single cancel weights " * 64)
import hashlib  # noqa: E402
sha = hashlib.sha256(weights.read_bytes()).hexdigest()
manifest = {
    "id": "fake-model", "family": "fake", "revision": "fake/model@0000000",
    "quantisation": "Q4_K_M", "sha256": sha,
    "size_bytes": weights.stat().st_size, "license_spdx": "Apache-2.0",
    "commercial_ok": True, "context_tokens": 24096,
}
(base / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
log = base / "fake.log"
try:
    log.unlink()
except OSError:
    pass
command = [
    sys.executable, str(ROOT / "test" / "fake_model_runtime.py"),
    "--host", "{host}", "--port", "{port}", "--weights", "{weights}",
    "--mode", "slow", "--delay", "10", "--log", str(log),
]
cfg = base / "local_ai.json"
cfg.write_text(json.dumps({
    "enabled": True,
    "runtime": {"command": command, "request_timeout_s": 30},
    "weights": {"path": str(weights), "manifest": str(base / "manifest.json")},
}), encoding="utf-8")

import config  # noqa: E402
config.PROJECT_ROOT = fake_root
config.LOCAL_AI_CONFIG_PATH = cfg

from PySide6.QtWidgets import QApplication  # noqa: E402
app = QApplication.instance() or QApplication([])
from statement_challenge import generate_challenge_corpus  # noqa: E402
from statement_corpus import load_corpus  # noqa: E402
from ledger import GeneralLedger  # noqa: E402
import pdf_import  # noqa: E402
from worksheet import default_selected_keys, post_worksheet_rows  # noqa: E402

corpus_root = base / "corpus"
if not (corpus_root / "documents").exists():
    generate_challenge_corpus(corpus_root)
corpus = load_corpus(corpus_root)
doc = next(d for d in corpus.documents if d.id == "challenge_headerless_bank")
pdf = str(corpus.root / doc.file)

gl = GeneralLedger(str(base / "probe.db"), "00" * 32)
assert gl.set_base_currency("CAD")[0]

out = {"finished": [], "errors": [], "progress": []}
timing = {}


def events():
    if not log.exists():
        return []
    result = []
    for line in log.read_text(encoding="utf-8").splitlines():
        try:
            result.append(json.loads(line))
        except ValueError:
            pass
    return result


def pid_alive(pid):
    import ctypes
    from ctypes import wintypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.OpenProcess.restype = wintypes.HANDLE
    k.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    h = k.OpenProcess(0x1000, False, int(pid))
    if not h:
        return False
    try:
        code = wintypes.DWORD()
        k.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
        k.GetExitCodeProcess(h, ctypes.byref(code))
        return code.value == 259
    finally:
        k.CloseHandle(h)


thread = pdf_import.PdfWorksheetThread([pdf], gl)
thread.progress_signal.connect(lambda p, m: out["progress"].append((p, m)))
thread.finished_signal.connect(lambda d: out["finished"].append(d))
thread.error_signal.connect(lambda m: out["errors"].append(m))


def watcher():
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        chats = [e for e in events() if e.get("event") == "chat"]
        if chats:
            serve = [e for e in events() if e.get("event") == "serve"]
            pid = serve[-1]["pid"]
            timing["pid"] = pid
            timing["alive_before"] = pid_alive(pid)
            timing["cancelled_at"] = time.monotonic()
            thread.request_cancel()
            wait_until = time.monotonic() + 10
            while time.monotonic() < wait_until and pid_alive(pid):
                time.sleep(0.02)
            timing["dead_at"] = time.monotonic()
            timing["dead_after"] = not pid_alive(pid)
            return
        time.sleep(0.05)


w = threading.Thread(target=watcher, daemon=True)
w.start()
thread.run()
w.join(timeout=30)
try:
    data = out["finished"][0]
    record = data.files[0]
    print("errors:", out["errors"])
    print("progress:", out["progress"])
    print("data.cancelled:", data.cancelled)
    print("files:", [(r.file_name, r.failure_code, r.rows_parsed, r.producer) for r in data.files])
    print("rows:", len(data.rows))
    print("postable_keys:", default_selected_keys(data))
    print("transactions:", gl.transactions)
    post = post_worksheet_rows(data, default_selected_keys(data), gl)
    print("post result: accepted=%s imported=%s refused=%s" % (post.accepted, post.imported, post.refused))
    print("timing:", {k: (round(v, 3) if isinstance(v, float) else v) for k, v in timing.items()})
    if "cancelled_at" in timing and "dead_at" in timing:
        print("cancel-to-dead seconds:", round(timing["dead_at"] - timing["cancelled_at"], 3))
    print("child alive at end:", pid_alive(timing.get("pid") or 0))
finally:
    gl.close()
