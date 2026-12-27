"""Reviewer scratch: write a real-looking local_ai.json into a temp
COGNIFINANCE_BASE_DIR/SystemState (outside the repo) to prove the autouse
isolation fixture neutralises a real STATE_DIR config."""
import hashlib
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(r"C:\Users\Jeremy\Project\CogniFinance_working")
base = Path(tempfile.gettempdir()) / "rev_slice3b_state"
state = base / "SystemState"
state.mkdir(parents=True, exist_ok=True)
weights = base / "weights.gguf"
weights.write_bytes(b"reviewer state weights " * 64)
sha = hashlib.sha256(weights.read_bytes()).hexdigest()
manifest = {
    "id": "fake-model", "family": "fake", "revision": "fake/model@0000000",
    "quantisation": "Q4_K_M", "sha256": sha,
    "size_bytes": weights.stat().st_size, "license_spdx": "Apache-2.0",
    "commercial_ok": True, "context_tokens": 24096,
}
manifest_path = base / "manifest.json"
manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
log_path = base / "fake_runtime.log"
command = [
    sys.executable, str(ROOT / "test" / "fake_model_runtime.py"),
    "--host", "{host}", "--port", "{port}", "--weights", "{weights}",
    "--mode", "normal", "--log", str(log_path),
]
data = {
    "enabled": True,
    "runtime": {"command": command},
    "weights": {"path": str(weights), "manifest": str(manifest_path)},
}
cfg = state / "local_ai.json"
cfg.write_text(json.dumps(data), encoding="utf-8")
print(base)
