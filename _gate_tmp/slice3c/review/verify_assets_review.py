"""Reviewer (rev-slice3) independent read-only asset check for c1.

Loads both configs through model_runtime.load_local_model_config, calls
verify_manifest_and_weights, and independently hashes the on-disk weights.
Does not write anything under C:\\Users\\Jeremy\\AI\\local_model.
"""
import hashlib, json, os, sys

sys.stdout.reconfigure(encoding="utf-8")
ROOT = r"C:\Users\Jeremy\Project\CogniFinance_working"
ASSETS = r"C:\Users\Jeremy\AI\local_model"
sys.path.insert(0, ROOT)
import model_runtime  # noqa: E402


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(4 * 1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


ok_all = True
for tag in ("4b", "9b"):
    cfg_path = os.path.join(ASSETS, f"local_ai_{tag}.json")
    cfg = model_runtime.load_local_model_config(cfg_path)
    print(f"--- {tag}: {cfg_path}")
    if cfg is None:
        print("  load_local_model_config: FAILED")
        ok_all = False
        continue
    print("  load_local_model_config: OK")
    manifest = model_runtime.verify_manifest_and_weights(cfg)
    raw = json.load(open(cfg.manifest_path, encoding="utf-8"))
    size = os.path.getsize(cfg.weights_path)
    sha = sha256_file(cfg.weights_path)
    in_repo = lambda p: os.path.commonpath([os.path.normcase(ROOT), os.path.normcase(os.path.abspath(p))]) == os.path.normcase(ROOT)
    print("  weights:", cfg.weights_path, "| size:", size, "| inside repo:", in_repo(cfg.weights_path))
    print("  manifest:", cfg.manifest_path, "| inside repo:", in_repo(cfg.manifest_path), "| config inside repo:", in_repo(cfg_path))
    print("  verify_manifest_and_weights: OK ->", "id=%s sha256=%s license=%s commercial_ok=%s context_tokens=%s" % (
        manifest.id, manifest.sha256, manifest.license_spdx, manifest.commercial_ok, manifest.context_tokens))
    print("  independent sha256:", sha)
    print("  checks: sha_match=%s size_match=%s license_apache2=%s commercial_ok=%s context_ge_24096=%s raw_id=%s" % (
        sha == raw["sha256"], size == raw["size_bytes"], raw["license_spdx"] == "Apache-2.0",
        raw["commercial_ok"] is True, raw["context_tokens"] >= 24096, raw["id"]))
    good = (sha == raw["sha256"] and size == raw["size_bytes"] and raw["license_spdx"] == "Apache-2.0"
            and raw["commercial_ok"] is True and raw["context_tokens"] >= 24096
            and not in_repo(cfg.weights_path) and not in_repo(cfg.manifest_path) and not in_repo(cfg_path))
    print("  =>", "PASS" if good else "FAIL")
    ok_all = ok_all and good
print("REVIEWER ASSET CHECK:", "PASS" if ok_all else "FAIL")
sys.exit(0 if ok_all else 1)
