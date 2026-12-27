"""Slice 3c: build the owner-side model environment outside the repo.

Writes, under C:\\Users\\Jeremy\\AI\\local_model\\:
  manifest_qwen3.5-4b.json, manifest_qwen3.5-9b.json   (sha256/size from the actual files)
  local_ai_4b.json, local_ai_9b.json                   (runtime configs for llama-server b13732)

The weights/runtime/manifests/config are the owner-supplied assets (outside the
repo); the app never downloads or bundles them. Non-thinking mode is selected
with the chat-template kwarg enable_thinking=false (Qwen3.5 thinks by default).
"""

import hashlib
import json
import os
import sys

ROOT = r"C:\Users\Jeremy\AI\local_model"
WEIGHTS = os.path.join(ROOT, "weights")
LLAMA = os.path.join(ROOT, "llama", "cuda135", "llama-server.exe")

MODELS = {
    "4b": {
        "id": "qwen3.5-4b-q4_k_m",
        "family": "qwen3.5",
        "revision": "unsloth/Qwen3.5-4B-GGUF@e87f176479d0855a907a41277aca2f8ee7a09523",
        "quantisation": "Q4_K_M",
        "file": os.path.join(WEIGHTS, "Qwen3.5-4B-Q4_K_M.gguf"),
        "manifest": os.path.join(ROOT, "manifest_qwen3.5-4b.json"),
        "config": os.path.join(ROOT, "local_ai_4b.json"),
    },
    "9b": {
        "id": "qwen3.5-9b-q4_k_m",
        "family": "qwen3.5",
        "revision": "unsloth/Qwen3.5-9B-GGUF@3885219b6810b007914f3a7950a8d1b469d598a5",
        "quantisation": "Q4_K_M",
        "file": os.path.join(WEIGHTS, "Qwen3.5-9B-Q4_K_M.gguf"),
        "manifest": os.path.join(ROOT, "manifest_qwen3.5-9b.json"),
        "config": os.path.join(ROOT, "local_ai_9b.json"),
    },
}


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while True:
            chunk = fh.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    for key, m in MODELS.items():
        if not os.path.isfile(m["file"]):
            print("MISSING weights:", m["file"])
            return 1
        size = os.path.getsize(m["file"])
        sha = sha256_file(m["file"])
        manifest = {
            "id": m["id"],
            "family": m["family"],
            "revision": m["revision"],
            "quantisation": m["quantisation"],
            "sha256": sha,
            "size_bytes": size,
            "license_spdx": "Apache-2.0",
            "commercial_ok": True,
            "context_tokens": 32768,
        }
        with open(m["manifest"], "w", encoding="utf-8", newline="\n") as fh:
            json.dump(manifest, fh, indent=2)
            fh.write("\n")
        config = {
            "enabled": True,
            "runtime": {
                "command": [
                    LLAMA,
                    "-m", "{weights}",
                    "--host", "{host}",
                    "--port", "{port}",
                    "-c", "32768",
                    "--load-mode", "none",
                    "-ngl", "99",
                    "--chat-template-kwargs", "{\"enable_thinking\":false}",
                    "--reasoning-format", "deepseek",
                    "-a", m["id"],
                ],
                "max_lines": 150,
                "max_prompt_chars": 60000,
                "max_output_tokens": 4096,
                "startup_timeout_s": 90,
                "request_timeout_s": 300,
                "memory_ceiling_mb": 8192,
                "json_mode": True,
            },
            "weights": {"path": m["file"], "manifest": m["manifest"]},
        }
        with open(m["config"], "w", encoding="utf-8", newline="\n") as fh:
            json.dump(config, fh, indent=2)
            fh.write("\n")
        print(f"{key}: {m['id']} size={size} sha256={sha}")
        print("  manifest:", m["manifest"])
        print("  config:  ", m["config"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
