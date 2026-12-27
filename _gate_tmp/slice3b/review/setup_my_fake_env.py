"""Reviewer scratch helper: write a fake local-model environment outside the
repository for the independent harness CLI verification runs.

Run with TMP/TEMP pointing at the inherited DSH sandbox temp (outside the
repo); prints the config path on stdout. Writes to <temp>/rev_slice3b_fake.
"""
import hashlib
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(r"C:\Users\Jeremy\Project\CogniFinance_working")
fake_root = Path(tempfile.gettempdir()) / "rev_slice3b_fake"
fake_root.mkdir(parents=True, exist_ok=True)
weights = fake_root / "weights.gguf"
weights.write_bytes(b"reviewer fake model weights " * 64)
sha = hashlib.sha256(weights.read_bytes()).hexdigest()
manifest = {
    "id": "fake-model", "family": "fake", "revision": "fake/model@0000000",
    "quantisation": "Q4_K_M", "sha256": sha,
    "size_bytes": weights.stat().st_size, "license_spdx": "Apache-2.0",
    "commercial_ok": True, "context_tokens": 24096,
}
manifest_path = fake_root / "manifest.json"
manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
log_path = fake_root / "fake_runtime.log"
command = [
    sys.executable, str(ROOT / "test" / "fake_model_runtime.py"),
    "--host", "{host}", "--port", "{port}", "--weights", "{weights}",
    "--mode", "normal", "--log", str(log_path),
]
data = {
    "enabled": True,
    "runtime": {
        "command": command,
        "max_lines": 150, "max_prompt_chars": 60000,
        "max_output_tokens": 4096, "startup_timeout_s": 90,
        "request_timeout_s": 300, "memory_ceiling_mb": 8192,
        "json_mode": True,
    },
    "weights": {"path": str(weights), "manifest": str(manifest_path)},
}
cfg_path = fake_root / "local_ai.json"
cfg_path.write_text(json.dumps(data), encoding="utf-8")
print(cfg_path)
