"""Lead diagnostic: can Qwen3.5-9B run under the 8192 MB peak_total_mb ceiling
with a compliant config variant? (context >= manifest bound 24096, same weights).

Builds variant configs/manifests OUTSIDE the repo (C:\\Users\\Jeremy\\AI\\local_model\\variants)
and runs the challenge harness for each; reports under _gate_tmp/slice3c/diag/variants.
"""
import copy
import json
import os
import subprocess
import sys

REPO = r"C:\Users\Jeremy\Project\CogniFinance_working"
PY = r"C:\Users\Jeremy\Project\.venv\Scripts\python.exe"
LOCAL = r"C:\Users\Jeremy\AI\local_model"
VDIR = os.path.join(LOCAL, "variants")
OUT = os.path.join(REPO, "_gate_tmp", "slice3c", "diag", "variants")
os.makedirs(VDIR, exist_ok=True)
os.makedirs(OUT, exist_ok=True)

base_cfg = json.load(open(os.path.join(LOCAL, "local_ai_9b.json"), encoding="utf-8"))
base_manifest = json.load(open(os.path.join(LOCAL, "manifest_qwen3.5-9b.json"), encoding="utf-8"))

variants = [
    ("mmap_c32k", "mmap", 32768, None),
    ("none_c24k", "none", 24576, None),
    ("mmap_c24k", "mmap", 24576, None),
    ("mmap_c32k_kvq8", "mmap", 32768, ("q8_0", "q8_0")),
]

env = os.environ.copy()
env["TMP"] = os.path.join(REPO, "_gate_tmp", "s1tmp")
env["TEMP"] = env["TMP"]
env["PYTHONPATH"] = os.path.join(REPO, "_gate_tmp", "compat")
env["QT_QPA_PLATFORM"] = "offscreen"
env["QT_API"] = "pyside6"

for name, mode, ctx, kv in variants:
    cfg = copy.deepcopy(base_cfg)
    manifest = copy.deepcopy(base_manifest)
    cmd = list(cfg["runtime"]["command"])
    cmd[cmd.index("--load-mode") + 1] = mode
    cmd[cmd.index("-c") + 1] = str(ctx)
    if kv:
        cmd += ["-ctk", kv[0], "-ctv", kv[1]]
    cfg["runtime"]["command"] = cmd
    manifest["context_tokens"] = ctx
    man_path = os.path.join(VDIR, f"manifest_9b_{name}.json")
    cfg_path = os.path.join(VDIR, f"local_ai_9b_{name}.json")
    cfg["weights"] = {"path": base_cfg["weights"]["path"], "manifest": man_path}
    json.dump(manifest, open(man_path, "w", encoding="utf-8"), indent=2)
    json.dump(cfg, open(cfg_path, "w", encoding="utf-8"), indent=2)
    rep_json = os.path.join(OUT, f"report_{name}.json")
    rep_md = os.path.join(OUT, f"report_{name}.md")
    log = os.path.join(OUT, f"run_{name}.log")
    args = [PY, "statement_eval.py", "--synthetic-challenge", "--producer", "auto,model,model_only",
            "--local-ai-config", cfg_path, "--md", rep_md, "--json", rep_json]
    with open(log, "w", encoding="utf-8", errors="replace") as lf:
        r = subprocess.run(args, cwd=REPO, env=env, stdout=lf, stderr=subprocess.STDOUT, timeout=420)
    print("=" * 20, name, "| exit", r.returncode, "| log", os.path.basename(log), flush=True)
    if not os.path.exists(rep_json):
        tail = open(log, encoding="utf-8", errors="replace").read()[-800:]
        print("  NO REPORT; log tail:", tail.replace("\n", " | ")[:800], flush=True)
        continue
    d = json.load(open(rep_json, encoding="utf-8"))
    m = d.get("model", {})
    print("  status=", m.get("status"), "pass=", m.get("pass"), "decisive=", m.get("decisive"), "evaluated=", m.get("evaluated"), "reason=", m.get("reason"))
    print("  census=", m.get("census"), "memory=", {k: m.get("memory", {}).get(k) for k in ("peak_total_mb", "peak_commit_mb", "peak_working_set_mb", "memory_kills")})
    print("  latency=", m.get("latency"), "value=", m.get("value"), "reported=", m.get("reported"))
    failed = [(c["check"], c.get("value"), c.get("pass")) for c in m.get("checks", []) if c.get("pass") is not True]
    print("  failed checks:", failed)
    passed = [c["check"] for c in m.get("checks", []) if c.get("pass") is True]
    print("  passed checks:", passed)
    prods = d.get("producers", {})
    for pn in ("model", "model_only", "auto"):
        s = prods.get(pn)
        if isinstance(s, dict):
            print(f"  producer {pn}: attempted={s.get('attempted_docs')} abstained={s.get('abstained_docs')} extracted={s.get('extracted_rows')} label={s.get('label_rows')} correct={s.get('correct_rows')} failures={s.get('failure_counts') or s.get('failure_codes') or s.get('failures')}")
