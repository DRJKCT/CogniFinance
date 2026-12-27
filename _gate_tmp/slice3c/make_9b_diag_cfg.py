"""Lead diagnostic config for the 9B: same model/argv as local_ai_9b.json but a
diagnostic-only memory ceiling (12288 MB) so the harness/runtime guards do not
kill it while loading; used only to observe what Qwen3.5-9B selects (quality
diagnostic, NOT the recorded run). Written outside the repo."""
import copy
import json
import os

LOCAL = r"C:\Users\Jeremy\AI\local_model"
cfg = json.load(open(os.path.join(LOCAL, "local_ai_9b.json"), encoding="utf-8"))
cfg["runtime"]["memory_ceiling_mb"] = 12288
out = os.path.join(LOCAL, "local_ai_9b_diag.json")
json.dump(cfg, open(out, "w", encoding="utf-8"), indent=2)
print("wrote", out, "| memory_ceiling_mb =", cfg["runtime"]["memory_ceiling_mb"])
