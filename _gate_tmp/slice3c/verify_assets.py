"""Read-only Slice 3c asset verification: config load + manifest/weights hash check.

Verifies the owner-supplied assets under C:\\Users\\Jeremy\\AI\\local_model\\
(outside the repo) without modifying them. Prints one line per model.
"""
import hashlib
import json
import os
import sys

sys.path.insert(0, r"C:\Users\Jeremy\Project\CogniFinance_working")
import model_runtime  # noqa: E402

ROOT = r"C:\Users\Jeremy\AI\local_model"
REPO = r"C:\Users\Jeremy\Project\CogniFinance_working"


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    print("repo root:", REPO)
    print("assets root:", ROOT, "inside repo:", os.path.commonpath([os.path.normcase(REPO), os.path.normcase(ROOT)]) == os.path.normcase(REPO))
    ok_all = True
    for tag in ("4b", "9b"):
        cfg_path = os.path.join(ROOT, f"local_ai_{tag}.json")
        cfg = model_runtime.load_local_model_config(cfg_path)
        print(f"--- {tag}: config {cfg_path}")
        print("  load_local_model_config:", "OK" if cfg is not None else "NONE/INVALID")
        if cfg is None:
            ok_all = False
            continue
        print("  config path inside repo:", os.path.commonpath([os.path.normcase(REPO), os.path.normcase(os.path.abspath(cfg_path))]) == os.path.normcase(REPO))
        print("  config summary: id=%s model=%s weights=%s manifest=%s" % (
            getattr(cfg, "model_id", None) or getattr(cfg, "id", None), getattr(cfg, "model", None), cfg.weights_path, cfg.manifest_path))
        print("  weights path inside repo:", os.path.commonpath([os.path.normcase(REPO), os.path.normcase(os.path.abspath(str(cfg.weights_path)))]) == os.path.normcase(REPO))
        print("  manifest path inside repo:", os.path.commonpath([os.path.normcase(REPO), os.path.normcase(os.path.abspath(str(cfg.manifest_path)))]) == os.path.normcase(REPO))
        manifest = model_runtime.verify_manifest_and_weights(cfg)
        raw = json.load(open(cfg.manifest_path, encoding="utf-8"))
        size = os.path.getsize(cfg.weights_path)
        sha = sha256_file(cfg.weights_path)
        print("  verify_manifest_and_weights: OK")
        print("  manifest file:", json.dumps(raw, ensure_ascii=False))
        print("  weights file: %s size=%d sha256=%s" % (cfg.weights_path, size, sha))
        print("  checks: sha_matches=%s size_matches=%s license=%s commercial_ok=%s context_tokens=%s (>=24096: %s)" % (
            sha == raw["sha256"], size == raw["size_bytes"], raw["license_spdx"], raw["commercial_ok"],
            raw["context_tokens"], raw["context_tokens"] >= 24096))
        print("  verify_manifest returned id=%s sha256=%s license=%s commercial_ok=%s context_tokens=%s" % (
            manifest.id, manifest.sha256, manifest.license_spdx, manifest.commercial_ok, manifest.context_tokens))
        if not (sha == raw["sha256"] and size == raw["size_bytes"] and raw["license_spdx"] == "Apache-2.0"
                and raw["commercial_ok"] is True and raw["context_tokens"] >= 24096):
            ok_all = False
    print("ALL ASSET CHECKS OK" if ok_all else "ASSET CHECK FAILED")
    return 0 if ok_all else 1


if __name__ == "__main__":
    sys.exit(main())
