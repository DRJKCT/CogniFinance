import hashlib
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(r"C:\Users\Jeremy\Project\CogniFinance_working")
sys.path.insert(0, str(ROOT))
import config
import statement_eval
from statement_challenge import generate_challenge_corpus

tmp = Path(r"C:\Users\Jeremy\Project\CogniFinance_working\_gate_tmp\slice3a\_dbg\hogrun")
if tmp.exists():
    import shutil
    shutil.rmtree(tmp, ignore_errors=True)
tmp.mkdir(parents=True)
fake_root = tmp / "fake_project"
fake_root.mkdir()
config.PROJECT_ROOT = fake_root
statement_eval.PROJECT_ROOT = fake_root
weights = tmp / "weights.gguf"
weights.write_bytes(b"fake model weights " * 64)
sha = hashlib.sha256(weights.read_bytes()).hexdigest()
manifest = {
    "id": "fake-model", "family": "fake", "revision": "fake/model@1",
    "quantisation": "Q4_K_M", "sha256": sha,
    "size_bytes": weights.stat().st_size, "license_spdx": "Apache-2.0",
    "commercial_ok": True, "context_tokens": 24096,
}
manifest_path = tmp / "manifest.json"
manifest_path.write_text(json.dumps(manifest))
log = tmp / "fake.log"
fake = ROOT / "test" / "fake_model_runtime.py"
command = [
    sys.executable, str(fake), "--host", "{host}", "--port", "{port}",
    "--weights", "{weights}", "--mode", "hog", "--log", str(log),
    "--hog-mb", "700", "--hog-chunk-mb", "20",
]
data = {
    "enabled": True,
    "runtime": {"command": command, "memory_ceiling_mb": 300},
    "weights": {"path": str(weights), "manifest": str(manifest_path)},
}
cfg = tmp / "local_ai.json"
cfg.write_text(json.dumps(data))
full = tmp / "full"
generate_challenge_corpus(full)
# subset doc 1
target = tmp / "subset"
(target / "documents").mkdir(parents=True)
(target / "labels").mkdir(parents=True)
m = json.loads((full / "manifest.json").read_text())
doc = [d for d in m["documents"] if d["id"] == "challenge_headerless_bank"][0]
(target / doc["file"]).write_bytes((full / doc["file"]).read_bytes())
(target / doc["labels"]).write_bytes((full / doc["labels"]).read_bytes())
m["documents"] = [doc]
(target / "manifest.json").write_text(json.dumps(m))
code = statement_eval.main([
    "--corpus", str(target), "--producer", "model",
    "--local-ai-config", str(cfg), "--json", str(tmp / "report.json"),
])
print("exit", code)
report = json.loads((tmp / "report.json").read_text())
print("doc", json.dumps(report["producers"]["model"]["documents"]["challenge_headerless_bank"], indent=1))
print("block memory", report["model"]["memory"])
print("checks", [(c["check"], c["value"], c["pass"]) for c in report["model"]["checks"]])
print("log", [json.loads(l) for l in log.read_text().splitlines()] if log.exists() else [])
