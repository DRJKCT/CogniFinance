"""Create the Slice 3 follow-up card (3d: encoding experiment + contract proposal)."""
import json
import re
import subprocess
import sys

KANBAN = r"C:\Users\Jeremy\Project\Kanban\bin\kanban.js"
URL = "http://127.0.0.1:4777"
BOARD = "cognifinance-bug-remediation"

title = "Local AI Slice 3 follow-up (3d): word-position-tag encoding experiment and contract proposal"

description = (
    "Slice 3 follow-up (design/experiment card; NOT implementation of product code yet). "
    "Context: Slice 3 is closed with a recorded result: challenge-corpus feasibility FAIL for Qwen3.5-4B and Qwen3.5-9B (prompt v2, PROMPT_VERSION 2), real corpus DEFERRED (not on the machine), the model stays off. "
    "The binding failure is the per-word role-string reply encoding (models emit a fixed pattern such as DSSAB regardless of a line's word count; 4B v2: silent_wrong_rows 4, row_accuracy 0.294, shortfall 17, ORACLE_MISMATCH, value 3/5; 9B never became ready: peak_total_mb 9135.3 > 8192, best compliant variant 8319.1 MB; diagnostic-ceiling 9B run showed the same alignment failure). "
    "A lead probe (scratch only, _gate_tmp/slice3c/diag/encb/) shows that a word-position-tag encoding (prompt prints [a] word [b] word ...; reply copies the tags of the date/amount/balance words; letters only, no digits; app derives the description span and runs the existing resolver) removes the alignment failure wherever the model copies the right tags: Qwen3.5-9B resolved 5/5 expected-rows documents with 22/22 correct rows and zero silent-wrong rows under an untuned first-pass prompt (bank 5/6, card 5/5, odd-headers 6/6, wrapped 4/4; CR/DR rows mis-tagged: 2/5); Qwen3.5-4B resolved 3/5 documents with 13/13 correct rows (bank 5/6, card 5/5, odd-headers 0/6, wrapped 0/4, CR/DR 3/5). "
    "Plan document (read first): docs/designs/local_model_extraction_encoding_v2.md. "
    "SCOPE OF THIS CARD (3d), all scratch work under _gate_tmp/slice3d/: "
    "(1) author encoding-B prompt v3 with generic worked examples (5-word bank row; 4-word bank row; 3-word card row; wrapped card row + cont line; 6-word odd-headers row; CR/DR rows where the amount tag is the money-shaped word next to the marker, never the CR/DR word; opening/closing/total) and explicit notes (the tag is the word's position within its line, not the line id; count each line's words; role tag lists never contain spaces; letters/JSON only, any digit rejects the reply); "
    "(2) build a scored prompt lab in scratch: run the real llama-server b13732 non-thinking configs (4B under local_ai_4b.json; 9B ONLY under the diagnostic 12288 MB config local_ai_9b_diag.json and labelled non-recorded, unless the owner approves a new ceiling first), map tagged replies with the same structural validation as parse_reply into role entries, feed the real resolve_selection, and score against the challenge truth (silent-wrong rows, row accuracy, abstention checks, shortfall budget, Cannot post, balance mismatches, forbidden codes, value, per-doc outcomes, rows/correct); probe estimates must be clearly marked as not harness-recorded; "
    "(3) iterate at most three prompt rounds after v3, report every variant including failures, no cherry-picking, do not change the kill criterion/thresholds, examples generic and never challenge-corpus lines; "
    "(4) deliver the contract proposal for owner/EGM review: D1/D2/D5 revision (tagged rendering, reply shape with date/amount/balance tags including multi-word dates and empty balance, cont and validation shapes, <=26 words per line limit), mapping to the existing role-based resolver, PROMPT_VERSION 3, parser/validation/test impacts, alternatives A (role string with word-count hints, v2b evidence) / C (line+kind only) / D (two-step), risks (overfitting, CR/DR confusion, multi-word dates, hint reliability, 4B weakness); "
    "(5) memory decision brief with the measured numbers and options (raise memory_ceiling_mb to 12288 MB for 7-9B; smaller quant e.g. Q3_K_M; 4B-class only) and consequences for G3/D9/D13/R11; no change applied; "
    "(6) restate the real-corpus run definition (owner hand-off >=20 labelled real statements outside repo incl. >=1 no-shipped-template expected_outcome rows and >=1 scanned; validate-corpus; auto pre-screen; full CUJ 3 run; bar reported as-is; decisive true; same 13 checks; decision record; enable only if all pass). "
    "NOT in 3d: no product code/test/design merges (model_extract.py, docs/designs/local_model_extraction.md and all product files untouched); no edits to _gate_tmp/slice3c evidence or C:\\Users\\Jeremy\\AI\\local_model\\; no real-corpus run; no commit. Implementation (3e) starts only after the owner accepts the proposal."
)

acceptance = [
    "scope: 3d is scratch only - no product code/test/doc/design merges; all lab scripts, prompts, replies, logs and scored reports under _gate_tmp/slice3d/; _gate_tmp/slice3c evidence and C:\\Users\\Jeremy\\AI\\local_model\\ untouched; no real-corpus run; no commit.",
    "encoding-B prompt v3 authored with generic worked examples covering: 5-word bank row; 4-word bank row; 3-word card row without balance; wrapped card row + cont line; 6-word odd-headers row; CR/DR rows (amount tag = money-shaped word next to the marker, never the CR/DR word); opening/closing/total; plus explicit notes that tags are positions within the line (not line ids), to count each line's words, no spaces, letters/JSON only and any digit rejects the reply.",
    "scored prompt lab: real llama-server b13732 non-thinking configs (4B under local_ai_4b.json; 9B only under the diagnostic 12288 MB config, labelled non-recorded, unless the owner approves a new ceiling), tagged replies validated like parse_reply and fed to the real resolve_selection, scored against challenge truth; per-variant/model report of rows/correct/shortfall/silent-wrong/oracle/states, the 13-check equivalents and per-document outcomes; probe numbers marked not harness-recorded.",
    "at most three prompt rounds after v3, every variant reported including failures, no cherry-picking, examples generic and never challenge-corpus lines; kill criterion/thresholds unchanged; real corpus remains the decisive test and is not available (deferred).",
    "contract proposal for owner/EGM review: D1/D2/D5 revision (tagged rendering [a] word..., reply with date/amount/balance tags incl. multi-word dates and empty balance, cont and validation shapes, <=26 words/line limit), mapping to the existing role-based resolver, PROMPT_VERSION 3, parser/validation/test impacts, alternatives A/C/D with evidence, risks (overfitting, CR/DR confusion, multi-word dates, hint reliability, 4B weakness).",
    "memory decision brief: measured 4B 7168.7 MB; 9B recorded 9135.3 MB (reviewer rerun 8926.4); compliant variants mmap/32k 8319.1 (best, still 127 MB over), mmap/32k+KV q8 8529.7, mmap/24k 8662.6, none/24k 8840.8; options (ceiling 12288 MB for 7-9B; smaller quant e.g. Q3_K_M; 4B-class only) with recommendation and consequences for G3/D9/D13/R11; no change applied.",
    "real-corpus run definition restated: owner hand-off (>=20 labelled real statements outside repo incl. >=1 no-shipped-template expected_outcome rows and >=1 scanned); validate-corpus; auto pre-screen; full CUJ 3 run commands; bar reported as-is; decisive true; same 13 checks; decision record; enable only if all pass; no real run attempted.",
    "deliverable: plan/design proposal (draft for owner/EGM gate) + scored prompt-lab report + card summary; reviewer can re-run the lab scripts; implementation (3e) not started; no commit.",
]

for i, a in enumerate(acceptance, 1):
    assert len(a) <= 500, (i, len(a), a)
    assert '"' not in a, (i, "double quote in acceptance")
    assert not a.startswith("-"), i
    print(f"c{i} len={len(a)}")
assert len(description) <= 20000, len(description)
assert '"' not in description, "double quote in description"


def run(args):
    argv = ["node", KANBAN] + args + ["--url", URL, "--board", BOARD, "--json"]
    r = subprocess.run(argv, capture_output=True, text=True, encoding="utf-8")
    return r


# avoid duplicate creation if rerun
lst = run(["task", "list"])
if lst.returncode == 0:
    for t in json.loads(lst.stdout):
        if "follow-up (3d)" in t.get("title", ""):
            print("ALREADY EXISTS:", t["id"], t["status"])
            sys.exit(0)

args = ["task", "add", "--title", title, "--assignee", "impl-slice3d", "--reviewer", "rev-slice3", "--priority", "1", "--description", description]
for tag in ("local-ai", "import", "slice-3d", "experiment"):
    args += ["--tag", tag]
for a in acceptance:
    args += ["--acceptance", a]
r = run(args)
print("ADD rc=", r.returncode)
if r.stderr.strip():
    print("stderr:", r.stderr.strip()[:400])
if r.returncode != 0:
    print(r.stdout[-600:])
    sys.exit(1)
m = re.search(r"t_[a-z0-9]{6,}", r.stdout)
print("CREATED:", m.group(0) if m else "NO ID")
out = r.stdout
try:
    data = json.loads(out)
    print("id=", data.get("id"), "status=", data.get("status"), "assignee=", data.get("assignee"), "reviewer=", data.get("reviewer"), "ac=", len(data.get("acceptance") or []))
except Exception as e:
    print("parse note:", e, out[:300])
