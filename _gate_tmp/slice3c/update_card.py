"""Record the owner's 2026-12-27 amendment on card 3c and unblock it."""
import json
import subprocess
import sys

KANBAN = r"C:\Users\Jeremy\Project\Kanban\bin\kanban.js"
URL = "http://127.0.0.1:4777"
CARD = "t_2cgitpao"


def run(args, actor=None):
    argv = ["node", KANBAN, "task"] + args + ["--url", URL]
    if actor:
        argv += ["--actor", actor]
    r = subprocess.run(argv, capture_output=True, text=True, encoding="utf-8")
    return r.returncode, r.stdout, r.stderr


def show():
    rc, out, err = run(["show", CARD, "--json"])
    if rc != 0:
        raise SystemExit(f"show failed rc={rc}: {err[:300]}")
    return json.loads(out)


desc = """Implement Local AI Slice 3c (real-model experiment and kill-criterion decision) per docs/designs/local_model_extraction.md (finalised after EGM review 2026-12-26; owner amendment 2026-12-27: 3c weights = Qwen3.5-4B + Qwen3.5-9B, non-thinking mode). Scope = Detailed Implementation Plan items 17-20 and the 3c Target Files rows.

Owner-supplied inputs are in place under C:\\Users\\Jeremy\\AI\\local_model\\ (outside the repo): weights\\Qwen3.5-4B-Q4_K_M.gguf (unsloth/Qwen3.5-4B-GGUF@e87f1764..., 2,740,937,888 bytes), weights\\Qwen3.5-9B-Q4_K_M.gguf (unsloth/Qwen3.5-9B-GGUF@3885219b..., 5,680,522,464 bytes); manifests manifest_qwen3.5-4b.json / manifest_qwen3.5-9b.json (sha256 00fe7986... / 03b74727..., Apache-2.0, commercial_ok true, context_tokens 32768); configs local_ai_4b.json / local_ai_9b.json (llama-server b13732 cuda135: -c 32768 --load-mode none -ngl 99 --chat-template-kwargs {"enable_thinking":false} --reasoning-format deepseek -a <id>; 150 lines / 60000 chars / 4096 tokens / 90 s / 300 s / 8192 MB / json_mode true); runtime llama\\cuda135\\llama-server.exe (Vulkan backup in llama\\vulkan). Lead smoke test: 4B ready in 5.2 s, 9B ready in 4.7 s, JSON-mode chat returned clean {"status":"ok"} with NO reasoning_content, listening on 127.0.0.1 only (logs _gate_tmp/slice3c/smoke_*.log); model_runtime.load_local_model_config + verify_manifest_and_weights both OK. Do not modify the weights/manifests/configs (outside the workspace); if a config tweak is needed (memory/context), report to the lead.

Steps: (1) --validate-corpus on the challenge corpus (6/6 expected). The labelled real corpus is NOT on the machine: do not run a real corpus; record the real-corpus decision as deferred - real corpus pending (Slice 2 hand-off D15). (2) Challenge run with 4B then 9B: python statement_eval.py --synthetic-challenge --producer auto,model,model_only --local-ai-config C:\\Users\\Jeremy\\AI\\local_model\\local_ai_4b.json --md _gate_tmp/slice3c/challenge_4b_report.md --json _gate_tmp/slice3c/challenge_4b_report.json (then the 9B config and reports). Record for each: model block (evaluated, decisive false, status, pass, reason, census, the 13 checks, latency median/max/cold start, memory peak_total_mb, value, partial_geometry_docs), per-document outcomes (correct rows, states Ready/Unverified/Cannot post, skipped/failure codes), model id / manifest sha / prompt version. (3) Decision record: write the verdict in docs/local_model.md (Decision record (Slice 3c)) and docs/statement_corpus.md (Model decision record (Slice 3c)) and on the card: pass / fail / deferred / inconclusive, the checks that passed or failed for each model, and the recommended next step (the model stays off by default; with no real corpus the decision is deferred, not passed); update the guide only if it contradicts the actual run facts. No app enablement change. No code/test changes (docs only). No commit. If a model run fails a check, record it faithfully - do not retry to cherry-pick; a failed check is a legitimate result."""

acceptance = [
    "assets outside the repo under C:\\Users\\Jeremy\\AI\\local_model\\ (weights + manifests + configs + llama-server b13732); load_local_model_config and verify_manifest_and_weights pass for both Qwen3.5-4B and Qwen3.5-9B; Apache-2.0 commercial_ok true; context_tokens >= 24096; no weights in the repo; recorded on the card.",
    "--validate-corpus on the challenge corpus 6/6 ok; the labelled real corpus is not on the machine -> no real run; recorded as deferred - real corpus pending (Slice 2 hand-off D15) with the missing composition noted (>= 1 no-shipped-template statement, >= 1 scanned).",
    "challenge corpus runs with Qwen3.5-4B then Qwen3.5-9B in non-thinking mode (--producer auto,model,model_only --local-ai-config <cfg>; reports under _gate_tmp/slice3c/): model block (evaluated true, decisive false, census, checks, latency median/max/cold start, peak_total_mb, value, partial_geometry_docs, status, pass, reason) and per-document outcomes recorded for both.",
    "real corpus: not available -> deferred (no real run, no decisive true block); the deferred record states what is needed (labelled corpus per docs/statement_corpus.md incl. >= 1 layout with no shipped template expected_outcome rows and >= 1 scanned statement) and that the model stays off.",
    "decision recorded in docs/local_model.md and docs/statement_corpus.md and on the card: deferred (real corpus pending), per-model challenge results (pass/fail per check for 4B and 9B), recommended next step; model stays off by default; no app enablement change; no code/test changes (docs only).",
    "no weights or real statement text in the repo or reports (challenge reports are synthetic, under _gate_tmp/slice3c/); no commit; the reviewer can re-check every recorded number against the attached reports.",
]

for i, a in enumerate(acceptance, 1):
    assert len(a) <= 500, (i, len(a), a)
    print(f"c{i} len={len(a)}")
assert len(desc) <= 20000, len(desc)

import urllib.request


def http_post(path, body):
    req = urllib.request.Request(f"{URL}{path}", data=json.dumps(body).encode("utf-8"), method="POST")
    req.add_header("Content-Type", "application/json")
    req.add_header("x-kanban-actor", "human")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=20) as r:
            return r.status, json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")


t = show()
t = t.get("task", t)
if t.get("status") == "blocked":
    rc, out, err = run(["unblock", CARD, "--note", "Owner supplied the revised assets (Qwen3.5-4B + Qwen3.5-9B GGUFs + llama-server b13732 under C:\\Users\\Jeremy\\AI\\local_model\\); owner decision 2026-12-27: second target revised to Qwen3.5-9B, non-thinking mode; real corpus not on the machine -> deferred. Resuming 3c."], actor="impl-slice3c")
    print("UNBLOCK rc=", rc, err.strip()[:200])

# HTTP JSON update (avoids Windows argv quoting issues with multi-line text/quotes)
st, res = http_post(f"/api/tasks/{CARD}/update", {"actor": "human", "description": desc, "acceptance": acceptance})
print("UPDATE HTTP", st, str(res)[:200])

comment = (
    "Owner decision 2026-12-27 (before resuming 3c): the second model is revised from Qwen2.5-7B-Instruct Q4_K_M to Qwen3.5-9B Q4_K_M. "
    "Reason: Qwen3.5-9B is the current (Feb 2026) Apache-2.0 family member and pairs cleanly with the 4B floor for a 4B-vs-9B comparison; "
    "Qwen2.5-7B-Instruct (Sep 2024) is two generations older. Qwen3.5 thinks by default, so both models run in non-thinking mode "
    "(--chat-template-kwargs {\"enable_thinking\":false}); text-only GGUF, no mmproj. Design amended (header status, Additional Resources weights bullet, "
    "Review Record post-finalisation row) and docs/local_model.md updated. "
    "ASSETS prepared outside the repo under C:\\Users\\Jeremy\\AI\\local_model\\: weights\\Qwen3.5-4B-Q4_K_M.gguf (2,740,937,888 bytes, sha256 00fe7986ff5f6b463e62455821146049db6f9313603938a70800d1fb69ef11a4, unsloth/Qwen3.5-4B-GGUF@e87f176479d0855a907a41277aca2f8ee7a09523); "
    "weights\\Qwen3.5-9B-Q4_K_M.gguf (5,680,522,464 bytes, sha256 03b74727a860a56338e042c4420bb3f04b2fec5734175f4cb9fa853daf52b7e8, unsloth/Qwen3.5-9B-GGUF@3885219b6810b007914f3a7950a8d1b469d598a5); "
    "manifests manifest_qwen3.5-4b.json / manifest_qwen3.5-9b.json; configs local_ai_4b.json / local_ai_9b.json; runtime llama\\cuda135\\llama-server.exe (llama.cpp b13732, CUDA 13.5; Vulkan backup in llama\\vulkan). "
    "B13732 note: --no-mmap was renamed --load-mode none (equivalent no-mmap recipe; weights in private commit). "
    "LEAD SMOKE TEST: 4B ready 5.2 s / 9B ready 4.7 s; JSON-mode chat returned {\"status\":\"ok\"} in 0.2 s with no reasoning_content; listening 127.0.0.1 only; load_local_model_config + verify_manifest_and_weights OK. "
    "REAL CORPUS: not on the machine -> no real run; the real-corpus decision will be recorded deferred (real corpus pending - Slice 2 hand-off D15). Model stays off by default."
)
st, res = http_post(f"/api/tasks/{CARD}/comment", {"actor": "human", "body": comment})
print("COMMENT HTTP", st, str(res)[:120])

t = show()
t = t.get("task", t)
print("FINAL status=", t.get("status"), "rev=", t.get("rev"), "assignee=", t.get("assignee"), "reviewer=", t.get("reviewer"))
print("description starts:", (t.get("description") or "")[:90].replace("\n", " "))
print("acceptance:", [(a["id"], a["text"][:70]) for a in (t.get("acceptance") or [])])
print("comments:", [c.get("id") for c in (t.get("comments") or [])])
