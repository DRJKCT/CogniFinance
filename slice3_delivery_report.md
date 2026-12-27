# Slice 3 — Design Delivery Report

**Design:** `docs/designs/local_model_extraction.md`
**Title:** Local Model Extraction (Local AI Slice 3 — model experiment)
**Review flow:** EGM interactive review, Stages 5–9, 2026-12-26.
**Status:** Finalised after EGM review (Stages 5–9); review closed. Next:
implementation cards 3a → 3b → 3c.

| | |
|---|---|
| Finalised design | `docs/designs/local_model_extraction.md` — 2,317 lines, 177,878 bytes, SHA-256 `ed7b09f3212a2990f2a77ff4018bdb49badcc84b31530e94674e88450d4e6890`, clean UTF-8 |
| Pre-review draft (kept as history) | `design_draft_slice3.md` |
| Review artifacts | `slice3_zoom_out_report.md`, `slice3_comprehension_report.md`, `slice3_critic_report.md`, `slice3_critic_reaudit_report.md`, `slice3_intermediate_zoom_out_report.md`, `slice3_implementation_readiness_report.md`, `slice3_stage7_resolution.md`, `slice3_stage8_resolution.md`, `slice3_stage9_resolution.md` |
| Board / code | no cards created for Slice 3 yet; no code changed; commits are the owner's |

## What was delivered

A finalised, review-hardened design for the local-AI brief's **model
experiment** (brief lines 260–261: "One Apache-2.0 model family, child process,
span-selection output, user-supplied weights, off by default, written kill
criterion"):

- **Contract:** the model receives the document's lines as base-26 letter ids
  and returns letters only — `kind` (`row`/`cont`/`opening`/`closing`/`total`),
  per-word roles (`D`/`A`/`B`/`I`/`S`) and optional `date_order`; any digit
  rejects the reply. The app resolves the selection to source words, derives
  the description itself (the contiguous source words between the last date
  word and the first amount/balance word, excluding CR/DR markers, plus
  continuation lines), appends adjacent CR/DR marker words, and parses every
  date/amount/balance with existing code (`parse_date`, `parse_amount_with_
  marker`, `infer_account_type`, `infer_sign_rule`, `infer_currency`; three
  sign rules only). No model output supplies a value; the existing
  `attach_statement_ids` formula is unchanged and profile-stable for the same
  row lines.
- **Chain and seam:** `ModelRowSource` behind the existing `RowSource` seam, the
  **last** step of the automatic chain (deterministic → template → positional →
  model → abstain), tried only when the pre-model chain yields no rows and the
  PDF has text; `NO_TEXT_LAYER` never reaches it; partial geometry reads are out
  of scope and reported; `AutoRowSource`/`PdfWorksheetThread` wiring, stage
  messages and close; no worksheet, dialog, ledger, run-log or fingerprint
  change.
- **Runtime:** user-supplied local command speaking OpenAI-compatible chat
  completions over loopback through `http.client` to `127.0.0.1` (no proxy, no
  redirect), `{host}`/`{port}`/`{weights}` placeholders, one request per
  document under hard caps (150 lines / 60,000 prompt chars; over-cap →
  `MODEL_UNRESOLVED`), single 300 s request timer, cancel poll 0.2 s, lazy
  spawn, Windows Job Object (`KILL_ON_JOB_CLOSE` + job memory limit at
  8192 MB), 0.2 s sampler of the child tree's private commit + working set
  (`peak_total_mb` — the single checked/reported quantity; VRAM out of scope), a
  stdlib bind-scope probe (non-loopback accept → kill + `MODEL_UNAVAILABLE`),
  JSON-mode constrained decoding with fallback, runtime state machine/restart,
  disable after two consecutive start failures; Windows target, non-Windows
  `terminate()`/`atexit` only (limitation); six lettered `MODEL_*` codes, one
  message each, statement-free details; `config.STATE_DIR/local_ai.json` only
  (owner enablement; no UI), in-repo config/weights/manifest refused
  (`config.PROJECT_ROOT = APP_ROOT`, `inside_project(path, root=None)`).
- **Measurement:** `model` (chain with the model step) and `model_only` (the
  model on every document) harness producers; a six-document / 26-row challenge
  corpus (`cognifinance_statements_challenge_v1`: headerless bank with balance
  chain, headerless card, `odd_headers` bank with a `ref` column, wrapped card,
  CR/DR bank, expected-abstain letter) that the pre-model chain abstains on; the
  16-document corpus, its digest and the 2b-2 bar untouched; the bar keeps
  `build_bar`/`BAR_APPLIES_TO` and its four-key output (challenge `pass: null` +
  `reason` from `build_report`; real-corpus bar reported, not gated); the
  pre-registered kill criterion in a `model` block (13 check slugs: silent-wrong
  0, `row_accuracy ≥ 0.95`, abstention checks incl. `failed_expected_abstain`,
  shortfall budget ≤ 2% with 0 on balance-chain docs, `Cannot post` 0, balance
  mismatches 0, forbidden codes, `max_chat_s` 120/300 s, `cold_start_s` ≤ 90 s,
  `peak_total_mb ≤ 8192`, value ≥ 1 geometry-abstained real doc resolved) with
  `evaluated`/`decisive`/`inconclusive` rules and the labelled real corpus
  (Slice 2 hand-off D15) decisive; the real-corpus hand-off composition gains
  "≥ 1 statement from a layout with no shipped template".
- **Plan:** `docs/local_model.md`; three cards — **3a** runtime + contract +
  challenge corpus + harness (items 1–12), **3b** app wiring + CUJ 4–11 +
  16-document app-path regression (items 13–16), **3c** real-model experiment
  (4B then 7B, challenge; real corpus if labelled) + kill-criterion decision
  record (items 17–20); Target Files, focused commands, both test gates, and a
  verification plan with expected fake-runtime numbers (`model` block
  `status: "pass"`, 26/26 correct, `Ready` 12 / `Unverified` 14 / `Cannot post`
  0, census 6/6, value 5/5/5/5/0, `bar.pass: null` with the challenge reason)
  and scripted failing modes.

## Review record

| Stage | Reviewer(s) | Artifact | Outcome |
|---|---|---|---|
| 5 — Initial Zoom Out | zoom-out | `slice3_zoom_out_report.md` | 16 findings (2 Blockers, 8 Majors, 6 Nits); scope justified conditional on fixes/trims |
| 6 — Comprehension Test | comprehension (design only) | `slice3_comprehension_report.md` | no Blockers, 5 Majors, 10 Nits; feature and plan reconstructible |
| 7 — Critic Review | design critic, structural, style | `slice3_critic_report.md` | consolidated 5 Blockers, 19 Majors, 32 Nits |
| 7 — Resolution | Elephant (owner: auto accept) | `slice3_stage7_resolution.md` | all Blockers/Majors + 30 Nits fixed or accepted; shortfall budget confirmed |
| 7 — Re-audit (one allowed) | fresh design critic, structural, style | `slice3_critic_reaudit_report.md` | encoding clean; most fixes verified; 1 Blocker (census), Majors, Nits carried forward |
| 8 — Intermediate Zoom Out | zoom-out | `slice3_intermediate_zoom_out_report.md` | Blocker Z1 (proportion); trims Z2–Z6; gaps Z7–Z8; Nits Z9–Z13 |
| 8 — Resolution | Elephant (owner: apply the trims) | `slice3_stage8_resolution.md` | content anchor cut; one request per document under hard caps; single model-independent census; Windows-only runtime guards (Job Object memory limit, `peak_total_mb`); `auto` in model runs; composition line; local fixes; gaps; Nits |
| 9 — Implementation Readiness | implementation readiness, codebase details, style | `slice3_implementation_readiness_report.md` | 1 Blocker (census predicate vs the 16-document labels), 20 consolidated Majors (seams, bar override, `_corpus_kind`, `inside_project`/`APP_ROOT`, `tmp_path`/thread isolation, `--producer` default, lifetime, import cycle, `odd_headers`, probe direction, log-privacy, over-cap, item 15, in-repo outcomes, derived `expected_abstain_docs`, `--validate-corpus` output, `balance_mismatches`, seam details), Nits |
| 9 — Resolution | Elephant (owner: resolve with agent) | `slice3_stage9_resolution.md` | B1 fixed (title-area clause dropped from the census; 16/16 and 6/6 expected); all Majors + Nits applied |
| Finalisation | owner (gate: conclude review and finalize document) | this record | review concluded; document finalised 2026-12-26 |

No reviewer failed. Stages 5, 7, 8 and 9 used fresh, read-only Goldfish
reviewers; Stage 6 a fresh comprehension reviewer reading the design only; the
one allowed Stage 7 re-audit was used. Raw reviewer reports are preserved in
the conversation record; the consolidated reports and resolutions are the
repo-root artifacts above.

**Key changes the review forced (for the record):** the content anchor was cut
(the existing fingerprint formula is kept; the app-derived description makes it
profile-stable); the block protocol became one request per document under hard
caps (the 500-row stress case is outside the experiment); the census became a
single model-independent predicate (no title-area exclusion — it was swallowing
rows on the real corpus and the challenge card); the runtime guards became
Windows-only with a Job Object memory limit, a bind-scope probe and a single
`peak_total_mb`; the `model` block gained `reason`, check slugs and an
independent all-document census; the bar override lives in `build_report`; the
hand-off composition gained a no-shipped-template requirement; the design was
regenerated as clean UTF-8 after a double-encoding was caught.

## Next steps

1. Owner commit: the design, the draft and the `slice3_*.md` review artifacts
   (no `.git` usable in the workspace; no commits were made by the agent).
2. Create the three Slice 3 cards on `cognifinance-bug-remediation`
   (`impl-slice3a`/`3b`/`3c`, reviewer `rev-slice3`, distinct from each
   implementer): 3a → 3b → 3c, as specified in the design's Detailed
   Implementation Plan.
3. Implement and review 3a (runtime, contract, challenge corpus, harness) →
   3b (app wiring, CUJ 4–11, 16-document app-path regression) → 3c (real-model
   challenge with 4B then 7B, real corpus if labelled, kill-criterion decision
   recorded in `docs/local_model.md`/`docs/statement_corpus.md`).
4. The real-corpus hand-off (Slice 2 decision D15) remains the owner's task;
   3c's decisive run depends on it. The model stays off by default regardless;
   enabling it for users is a later, separate change after the criterion passes
   on real documents.
5. After 3c the Slice 3 decision (pass / fail / deferred) closes the slice.

## Notes

- No code files were changed in this design-and-review arc; the Slice 2
  implementation (2a/2b-1/2b-2) remains complete and approved.
- Hindsight is still out of OpenRouter credits, so the final Slice 3 state was
  not written to the memory bank; this report, the design and the review
  artifacts are the record.

---

## Delivery status update — 2026-12-27 (Slice 3 implementation and experiment outcome)

**Board (`cognifinance-bug-remediation`):** 3a `t_9g1hv787` **done/approved**
(handoff #216); 3b `t_q93ntajp` **done/approved** (handoff #218, comment #117);
3c `t_2cgitpao` **done/approved** (implementer handoff #219, owner comments
#118–#120, review handoff #220). No commits made by the agent (owner commits
from their checkout); no weights or real statement text in the repo.

### What 3a and 3b delivered
- 3a: `model_runtime.py`, `model_extract.py`, `statement_challenge.py`,
  `docs/local_model.md`, fake runtime and tests; additive edits to `config.py`,
  `positional_extract.py`, `row_source.py`, `statement_corpus.py`,
  `statement_eval.py`, docs and tests. Model-focused 632 tests; census 16/16 and
  6/6; fake-runtime challenge pass (26/26, value 5/5/5/5/0, `bar.pass: null` with
  the challenge reason); 16-document regression `bar.pass: true`,
  `model.evaluated: false`.
- 3b: `PdfWorksheetThread` wiring (model source, stage messages, `finally`
  close; `_default_row_source`/`PDFImportThread` untouched) + 25 app-path tests
  (CUJ 4–11, 16-document app-path regression 397 rows / Ready 376 / Unverified
  18 / Cannot post 3, one child, no orphan) + `test/conftest.py` config
  isolation; gates 2173+569 then.

### 3c — real-model challenge experiment (owner amendment: Qwen3.5-4B + Qwen3.5-9B, 2026-12-27)
- **Weights/runtime (owner-supplied, outside the repo, under `C:\Users\Jeremy\AI\local_model\`):**
  `weights\Qwen3.5-4B-Q4_K_M.gguf` (2,740,937,888 bytes, sha256
  `00fe7986…ef11a4`, `unsloth/Qwen3.5-4B-GGUF@e87f1764…`),
  `weights\Qwen3.5-9B-Q4_K_M.gguf` (5,680,522,464 bytes, sha256 `03b74727…52b7e8`,
  `unsloth/Qwen3.5-9B-GGUF@3885219b…`), manifests `manifest_qwen3.5-4b.json` /
  `-9b.json`, configs `local_ai_4b.json` / `local_ai_9b.json` (llama.cpp
  `llama-server` b13732 CUDA 13.5: `-c 32768 --load-mode none -ngl 99
  --chat-template-kwargs {"enable_thinking":false} --reasoning-format deepseek`;
  defaults 150/60000/4096/90/300/8192, `json_mode: true`). Qwen2.5-7B-Instruct
  was dropped as the second target (Sep-2024 model; Qwen3.5-9B is the current
  same-family 7–9B target). In b13732 `--no-mmap` was renamed `--load-mode none`.
- **Prompt defect (v1) and fix (v2):** the first 4B run returned zero rows on all
  six documents because `SYSTEM_PROMPT`'s worked example showed spaced roles
  `"D S S A B"` (4 letters) for a 5-word line and `"I A"` for a 2-word line,
  contradicting the one-letter-per-word rule; the 4B imitated it and every entry
  was dropped (`MODEL_ROW_INVALID` role-length) → `MODEL_UNRESOLVED`. Fixed
  (owner-approved): example → `DSSAB` / `IA` plus "A role string never contains
  spaces.", `PROMPT_VERSION "1"` → `"2"`, regression test (red on v1, green on
  v2), version-pin updates; design amended (Component 2 constant, Review Record
  "Post-finalisation amendment" row, current state). v1 reports kept as
  historical prompt-defect evidence. No other prompt tuning; strict kill
  criterion unchanged.
- **Official v2 challenge runs** (`--synthetic-challenge --producer
  auto,model,model_only`, census 6/6, `decisive: false`, prompt version "2"):
  - **Qwen3.5-4B Q4_K_M — FAIL** (7/13 checks): `silent_wrong_rows` 4,
    `row_accuracy` 0.294, `abstention_unexpected` 2, `shortfall` 17 total / 5
    balance-chain, `forbidden_codes` `["ORACLE_MISMATCH"]`, `value` 3/5 resolved.
    Passing: `abstention_ok` 1, `failed_expected_abstain` 0, `cannot_post` 0,
    `balance_mismatches` 0, `max_chat_s` 2.194 s, `cold_start_s` 8.53 s,
    `memory` 7,168.7 MB (0 kills). Per document: headerless_bank 5/6 rows (1
    correct, 4 sign errors, `ORACLE_MISMATCH`), odd_headers 1/6, cr_dr_bank 3/5,
    both cards 0 rows (`MODEL_UNRESOLVED`), expected-abstain correctly
    `MODEL_UNRESOLVED`. The model repeats a fixed role pattern regardless of a
    line's word count — it cannot reliably align one role letter per word.
  - **Qwen3.5-9B Q4_K_M — FAIL** (7/13 checks): memory check `peak_total_mb`
    **9,135.3 MB** (commit 7,945.7 + working set 1,189.6) > 8,192 with 2 kills;
    it never became ready (`MODEL_MEMORY` ×2 then disabled → `MODEL_UNAVAILABLE`
    ×4 on the remaining documents); `max_chat_s` null (vacuous pass) and
    `cold_start_s` 9.54 s = hash + killed load are noted anomalies. Compliant
    diagnostic variants all exceeded the ceiling: mmap/32k 8,319.1 MB (closest,
    127 MB over), mmap/32k + KV q8 8,529.7, mmap/24k 8,662.6, none/24k 8,840.8.
    A diagnostic-only 12,288 MB ceiling run loaded and chatted but showed the
    same word-count alignment failure as the 4B (cards 0 rows; `mdy` hint on the
    dmy bank) — diagnostic evidence only, not a recorded result. No ceiling
    change is authorised.
- **Real corpus: DEFERRED** — the labelled real corpus is not on the machine
  (Slice 2 hand-off D15); no `decisive: true` run exists; the decisive criterion
  is not evaluable.
- **Verdict recorded** in `docs/local_model.md` (Decision record, lines
  485–796), `docs/statement_corpus.md` (Model decision record, lines 408–481)
  and `Changelog.md`: **challenge-corpus feasibility FAIL for both models;
  real corpus DEFERRED; the model stays off; no app enablement change.**
  Recommended next step: do not enable; if pursued, redesign the prompt/contract
  for word-count alignment (e.g. explicit word counts or a different selection
  encoding) and review the memory ceiling/quantisation for 7–9B, then run the
  labelled real corpus per CUJ 3 before any enablement; a failed real-corpus
  check means keep off/remove.
- **Verification (implementer + independent reviewer `rev-slice3`, handoff #220):**
  `test_model_extract.py` 83 passed; model focused 658 passed; gate 1 **2174
  passed / 35 skipped / 4 subtests**, gate 2 **569 passed** (both re-run
  independently); `--validate-corpus` 6/6; reviewer's independent 4B v2 rerun
  reproduced every deterministic field (only latency and memory vary: max chat
  2.1987 s, peak 7,169.2 MB); 9B memory failure reproduced (peak 8,926.4 MB vs
  recorded 9,135.3 — sampled-peak variance ~2.3%, both over the ceiling, same
  2 kills and `MODEL_MEMORY`/`MODEL_UNAVAILABLE` pattern). Changed files exactly
  8: `model_extract.py`, `test/test_model_extract.py`,
  `test/test_statement_eval.py`, `test/test_statement_challenge.py`,
  `docs/local_model.md`, `docs/statement_corpus.md`, `Changelog.md`,
  `docs/designs/local_model_extraction.md` (lead-owned; 2,337 lines, SHA-256
  `7954596d…be2ee6`); all strict UTF-8; no weights or stray entries in the
  repo. Reviewer report: `_gate_tmp/slice3c/review/review_report.md`; evidence
  and v1/v2 reports: `_gate_tmp/slice3c/`.
- **Reviewer's non-blocking findings:** L1 `docs/local_model.md` diagnostic log
  tag says `diag_prompt_v2.py 9b` — the actual tag was `9b_diag`; L2 the
  clarifying sentence is a two-sentence block (letter-count explanation plus the
  no-spaces sentence) within the worked example; L3 the owner-comment "5/6
  odd_headers" diagnostic came from the separate v2b prompt variant (corrected-
  only v2 showed 1 row; the official record uses 1/6); L4 label
  `memory.memory_kills` is actually `checks[memory].value.memory_kills`.
  None affects a number, a check or the verdict.

### Slice 3 close-out
- All three cards are `done`; the design, review artifacts and code are in the
  owner's working tree for commit (`slice3_*.md` at the repo root; review
  evidence under `_gate_tmp/`). The model stays off by default (`STATE_DIR`
  config and weights are user-supplied and outside the repo; none installed in
  the app's `STATE_DIR`).
- Remaining owner tasks/options: commit; the labelled real-corpus hand-off
  (Slice 2 D15) if the experiment is to be continued; optional follow-ups —
  prompt/contract redesign for word-count alignment, memory ceiling/quantisation
  review for a 7–9B model, the two Low doc nits above, the single-file cancel
  nuance from 3b (worksheet semantic), and the paused packaging card
  `t_m6z884au`.
