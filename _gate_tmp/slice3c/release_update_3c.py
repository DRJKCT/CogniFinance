"""Owner-authorised 3c scope update (2026-12-27): add the prompt worked-example
fix (PROMPT_VERSION 2) to card 3c, then post the owner decision comment."""
import json
import subprocess
import sys
import urllib.error
import urllib.request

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
print("before: status=", t.get("status"), "rev=", t.get("rev"), "claim=", bool(t.get("claim")))
if t.get("status") == "in_progress" or t.get("claim"):
    rc, out, err = run(["release", CARD, "--reason", "Owner-authorised scope update: prompt worked-example fix (PROMPT_VERSION 2) added to 3c; implementer to re-claim."], actor="impl-slice3c")
    print("RELEASE rc=", rc, out.strip()[:120], err.strip()[:200])
    t = show(); t = t.get("task", t)
    print("after release: status=", t.get("status"), "rev=", t.get("rev"))

old_desc = t.get("description") or ""
add = (
    "\n\nOWNER-AUTHORISED REMEDIATION (2026-12-27, after the first real-model runs). "
    "The first 4B run exposed a defect in SYSTEM_PROMPT's worked example: it showed roles as spaced 4-letter 'D S S A B' for the 5-word line 'day COFFEE SHOP amount running' and 'I A' for the 2-word 'total amount', while the rule and validator require exactly one letter per word with no spaces. "
    "The 4B imitated the example, so every entry was dropped as MODEL_ROW_INVALID (role length != word count) -> MODEL_UNRESOLVED on all six documents. That run is an instrument defect, not a model verdict. "
    "Owner approved: (a) fix the worked example in model_extract.py SYSTEM_PROMPT (line a -> DSSAB (5 letters), line b -> IA (2 letters)) and add one clarifying sentence that a role string has no spaces and exactly one letter per word; bump PROMPT_VERSION '1' -> '2'; "
    "(b) update the three version assertions in test/test_model_extract.py (lines ~307, ~1052, ~1545) and add a test that the worked example in SYSTEM_PROMPT obeys the one-letter-per-word rule; "
    "(c) amend the design line pinning PROMPT_VERSION = '1' (Component 2) and note the amendment in the Review Record; "
    "(d) re-run the official 4B and 9B challenge runs with the corrected prompt (v2) and record the verdict; keep the v1 reports as historical evidence of the prompt-defect run. "
    "No further prompt tuning (only the example fix + the clarifying sentence); the strict kill criterion is unchanged. "
    "9B: the recorded run exceeded the 8192 MB ceiling (peak_total_mb 9136.6 with --load-mode none -c 32768; best compliant diagnostic variant mmap/32k measured 8319.1 MB, still over; no-mmap/24k 8840.8, mmap/24k 8662.6, mmap/32k+KV q8 8529.7) -> 9B fails the memory check under the design; no ceiling change is authorised. A diagnostic-only run with the ceiling raised to 12288 MB loaded and chatted but showed the same word-count alignment failure as the 4B (not a recorded result; note it in the record as diagnostic evidence only). "
    "Verdict to record: challenge-corpus feasibility FAIL (decisive false), real corpus DEFERRED (not on the machine), model stays off; recommended next step: do not enable; prompt/contract redesign (word-count alignment) and a memory/quant review are follow-ups; real-corpus run only after remediation and with a labelled corpus. No real statement text in the repo; no commit."
)
new_desc = old_desc + add

acc = t.get("acceptance") or []
new_acc = []
for a in acc:
    if a["id"] == "c5":
        new_acc.append(
            "decision recorded in docs/local_model.md and docs/statement_corpus.md and on the card: challenge feasibility FAIL, real corpus DEFERRED, per-model results for 4B/9B with the v2 corrected prompt, recommended next step; model stays off; no app enablement change; the only code/test change is the owner-authorised prompt worked-example fix (model_extract.py, PROMPT_VERSION 2) + tests; no other code/tests changed; no commit."
        )
    else:
        new_acc.append(a["text"])
for i, a in enumerate(new_acc, 1):
    assert len(a) <= 500, (i, len(a), a)
    print(f"c{i} len={len(a)}")

st, res = http_post(f"/api/tasks/{CARD}/update", {"actor": "human", "description": new_desc, "acceptance": new_acc})
print("UPDATE HTTP", st, str(res)[:160])

comment = (
    "OWNER DECISION 2026-12-27 (after the first real-model 3c runs). "
    "DIAGNOSIS: (1) The 4B run (v1, PROMPT_VERSION 1) returned zero rows on all six documents because SYSTEM_PROMPT's worked example contradicted the rule: it showed roles as spaced 'D S S A B' (4 letters) for a 5-word line and 'I A' for a 2-word line, so the 4B imitated it and every entry was dropped as MODEL_ROW_INVALID (role length != word count). That is a defect in our prompt, not a model verdict. The 4B answered in ~2.4 s with no other failure; peak_total_mb 7169.9 <= 8192. "
    "Lead diagnostic (in-process corrected example only, _gate_tmp/slice3c/diag/): with the example obeying the rule the 4B produces valid selections on some docs (headerless_bank 5/6 rows, odd_headers 5/6 with the REF column in the description, cr_dr_bank 3/5, expected_abstain abstains) but still resolves 0 rows on the two card documents and repeats a fixed role pattern regardless of each line's word count -> it still fails row_accuracy/shortfall/value. So the corrected-prompt result is a genuine model failure. "
    "(2) The 9B recorded run never chatted: peak_total_mb 9136.6 (commit 7945.7 + WS 1190.9) > 8192 during loading under --load-mode none -c 32768 -> MODEL_MEMORY x2 then MODEL_UNAVAILABLE x4. Lead diagnostic variants (same weights, manifest context >= 24096): mmap/32k 8319.1 MB (closest, 127 MB over), mmap/32k+KV q8 8529.7, mmap/24k 8662.6, none/24k 8840.8 -> Qwen3.5-9B Q4_K_M does not fit the 8192 MB ceiling on this stack; no ceiling change is authorised. With a diagnostic-only ceiling of 12288 MB it loads and chats but shows the same word-count alignment failure as the 4B (cards 0 rows; shortfalls) and hints date_order mdy on the dmy bank -> 9B fails accuracy too. "
    "AUTHORISED: fix the worked example in model_extract.py SYSTEM_PROMPT (a -> DSSAB, b -> IA) plus a clarifying no-spaces/one-letter-per-word sentence; bump PROMPT_VERSION 1 -> 2; update the three version assertions in test/test_model_extract.py and add a test that the worked example obeys the rule; amend the design's PROMPT_VERSION line and Review Record; re-run the official 4B and 9B challenge runs with prompt v2 (keep the v1 reports as historical prompt-defect evidence); record verdict: challenge feasibility FAIL, real corpus DEFERRED (not on the machine), model stays off; recommended next step: do not enable, prompt/contract redesign and memory/quant review as follow-ups, real-corpus run only after remediation and with a labelled corpus. No further prompt tuning; strict bar unchanged; no commit."
)
st, res = http_post(f"/api/tasks/{CARD}/comment", {"actor": "human", "body": comment})
print("COMMENT HTTP", st, str(res)[:100])

t = show(); t = t.get("task", t)
print("FINAL status=", t.get("status"), "rev=", t.get("rev"), "comments=", [c.get("id") for c in (t.get("comments") or [])])
print("acceptance c5:", [a["text"][:110] for a in (t.get("acceptance") or []) if a["id"] == "c5"])
