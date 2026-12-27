## Decision record (Slice 3c)

**Recorded 2026-12-27.** Owner amendment of 2026-12-27 (card 3c comment #119):
the second target was revised from Qwen2.5-7B-Instruct Q4_K_M to Qwen3.5-9B
Q4_K_M. The experiment runs **Qwen3.5-4B Q4_K_M first, then Qwen3.5-9B
Q4_K_M** (both Apache-2.0, unsloth GGUFs, run in **non-thinking mode** with
`--chat-template-kwargs {"enable_thinking":false}`), using llama.cpp
`llama-server` b13732 (CUDA 13.5) and the configs `local_ai_4b.json` /
`local_ai_9b.json`. All assets (weights, manifests, configs, runtime) live
outside the repository under `C:\Users\Jeremy\AI\local_model\`; no weights are
in the repository. Asset check of 2026-12-27
(`_gate_tmp/slice3c/assets_check.log`): `load_local_model_config` and
`verify_manifest_and_weights` pass for both configs; the on-disk SHA-256 and
size match the manifests; `license_spdx` Apache-2.0, `commercial_ok: true`,
`context_tokens: 32768` (>= 24,096); every config, weights and manifest path is
outside the repo.

| Asset | `qwen3.5-4b-q4_k_m` | `qwen3.5-9b-q4_k_m` |
|---|---|---|
| Weights file (outside the repo) | `weights\Qwen3.5-4B-Q4_K_M.gguf` | `weights\Qwen3.5-9B-Q4_K_M.gguf` |
| Revision | `unsloth/Qwen3.5-4B-GGUF@e87f176479d0855a907a41277aca2f8ee7a09523` | `unsloth/Qwen3.5-9B-GGUF@3885219b6810b007914f3a7950a8d1b469d598a5` |
| Quantisation / size (bytes) | Q4_K_M / 2,740,937,888 | Q4_K_M / 5,680,522,464 |
| Manifest SHA-256 | `00fe7986ff5f6b463e62455821146049db6f9313603938a70800d1fb69ef11a4` | `03b74727a860a56338e042c4420bb3f04b2fec5734175f4cb9fa853daf52b7e8` |

### What ran

- **Census pre-screen:** `python statement_eval.py --synthetic-challenge
  --validate-corpus` -> **exit 0**; `Corpus valid:
  cognifinance_statements_challenge_v1 — 6 documents, digest
  789d633ac00866b1f8e3141d42bbdc271b30dce50a8e3072c7559bd9f954b9b4`, one
  `<id>: app=N expected=M ok` line per document and `census 6/6 ok`
  (`_gate_tmp/slice3c/validate_challenge.log`).
- **Real-model challenge runs** (`--synthetic-challenge --producer
  auto,model,model_only --local-ai-config <cfg>`): 4B first, then 9B, one after
  the other. Both runs completed (harness exit 0). Reports and console logs:
  `_gate_tmp/slice3c/challenge_4b_report.json`, `challenge_4b_report.md`,
  `challenge_4b_run.log`, `challenge_9b_report.json`,
  `challenge_9b_report.md`, `challenge_9b_run.log`. Only the first complete run
  of each model is recorded; nothing was retried or re-run.
- **Real corpus:** the labelled real corpus is **not on the machine**, so no
  real-corpus run was made and no `decisive: true` block exists. The real-corpus
  decision is deferred (see Verdict).

### Challenge-corpus results (feasibility only: `decisive: false`)

| Item | Qwen3.5-4B Q4_K_M | Qwen3.5-9B Q4_K_M |
|---|---|---|
| `model.id` | `qwen3.5-4b-q4_k_m` | `qwen3.5-9b-q4_k_m` |
| `model.manifest_sha256` | `00fe7986ff5f6b463e62455821146049db6f9313603938a70800d1fb69ef11a4` | `03b74727a860a56338e042c4420bb3f04b2fec5734175f4cb9fa853daf52b7e8` |
| `model.prompt_version` | `"1"` | `"1"` |
| `corpus_id` | `cognifinance_statements_challenge_v1` | `cognifinance_statements_challenge_v1` |
| `evaluated` / `decisive` / `reason` | `true` / `false` / `null` | `true` / `false` / `null` |
| `census` (checked / ok / mismatched) | 6 / 6 / 0 | 6 / 6 / 0 |
| `status` / `pass` | **`fail` / `false`** | **`fail` / `false`** |
| `latency.median_chat_s` / `max_chat_s` / `budget_s` | 1.8452 s / 2.4092 s / 120 s | `null` / `null` / 120 s |
| `latency.cold_start_s` | 7.2774 s | 8.9223 s |
| `memory.peak_total_mb` | 7169.9 | **9136.6** (ceiling 8192) |
| `memory.peak_commit_mb` + `peak_working_set_mb` | 5828.6 + 1341.5 | 7945.7 + 1190.9 |
| `memory.memory_kills` | 0 | **2** |
| `memory.interval_s` / `gpu_vram` | 0.2 / "not measured" | 0.2 / "not measured" |
| `value` | expected_rows_docs 5; expected_rows_docs_resolved 0; auto_abstained_expected_rows_docs 5; model_resolved_docs 0; partial_geometry_docs 0 | same: expected_rows_docs 5; expected_rows_docs_resolved 0; auto_abstained_expected_rows_docs 5; model_resolved_docs 0; partial_geometry_docs 0 |
| `reported` | silent_wrong_docs 0; recall `null`; precision `null`; balance_mismatches 0 | same: silent_wrong_docs 0; recall `null`; precision `null`; balance_mismatches 0 |
| `bar` | `pass: null`; reason `"the challenge corpus is the model decision set"`; `producers: {}`; thresholds unchanged (16-document thresholds as reported) | same |

The 13 checks, in the report's order (`pass`/fail as recorded in each report):

| # | Check | Threshold | 4B value | 4B | 9B value | 9B |
|---|---|---|---|---|---|---|
| 1 | `silent_wrong_rows` | `== 0` | 0 | pass | 0 | pass |
| 2 | `row_accuracy` | `>= 0.95` | `null` | **FAIL** | `null` | **FAIL** |
| 3 | `abstention_unexpected` | `== 0` | 5 | **FAIL** | 5 | **FAIL** |
| 4 | `abstention_ok` | `== 1` | 1 | pass | 1 | pass |
| 5 | `failed_expected_abstain` | `== 0` | 0 | pass | 1 | **FAIL** |
| 6 | `shortfall` | total `<= 0`; balance-chain 0 | total 26, balance_chain 6 | **FAIL** | total 26, balance_chain 6 | **FAIL** |
| 7 | `cannot_post` | `== 0` | 0 | pass | 0 | pass |
| 8 | `balance_mismatches` | `== 0` on balance-chain docs | 0 | pass | 0 | pass |
| 9 | `forbidden_codes` | none of `ORACLE_MISMATCH`, `CURRENCY_MISMATCH`, `PARSE_ERROR` | `[]` | pass | `[]` | pass |
| 10 | `max_chat_s` | `<= 120` s (challenge) | 2.4092 | pass | `null` | pass (vacuous: no request completed) |
| 11 | `cold_start_s` | `<= 90` s | 7.2774 | pass | 8.9223 | pass (hash + killed load; never ready) |
| 12 | `memory` | no `MODEL_MEMORY` kill and `peak_total_mb <= 8192` | peak_total_mb 7169.9, memory_kills 0 | pass | peak_total_mb 9136.6, memory_kills 2 | **FAIL** |
| 13 | `value` | 5/5 expected-rows docs resolved | expected_rows_docs_resolved 0, model_resolved_docs 0 | **FAIL** | expected_rows_docs_resolved 0, model_resolved_docs 0 | **FAIL** |

Totals: **4B 9/13 passed, 4 failed; 9B 7/13 passed, 6 failed.** For both models
`reported.balance_mismatches` is 0 and `value.partial_geometry_docs` is 0.

**Per-document outcomes.** `auto` is unchanged for both models: all six
documents abstain `LAYOUT_UNRESOLVED` (0 rows extracted; `abstention_ok` 1,
`abstention_unexpected` 5). `model` and `model_only` produced identical
outcomes to each other within each model run; no document produced any row in
either model run (extracted/paired/correct 0; states Ready 0 / Unverified 0 /
Cannot post 0; no balance mismatches; `lines_skipped` 0).

Qwen3.5-4B — `model` and `model_only` both abstained `MODEL_UNRESOLVED` on
every document:

| Document | Expected | Outcome | Failure | Extracted / labels | States |
|---|---|---|---|---|---|
| `challenge_headerless_bank` | rows | abstained | `MODEL_UNRESOLVED` | 0/6 | none |
| `challenge_headerless_card` | rows | abstained | `MODEL_UNRESOLVED` | 0/5 | none |
| `challenge_odd_headers` | rows | abstained | `MODEL_UNRESOLVED` | 0/6 | none |
| `challenge_wrapped_card` | rows | abstained | `MODEL_UNRESOLVED` | 0/4 | none |
| `challenge_cr_dr_bank` | rows | abstained | `MODEL_UNRESOLVED` | 0/5 | none |
| `challenge_expected_abstain` | abstain | abstained | `MODEL_UNRESOLVED` | 0/0 | none |

The 4B console tracebacks (`challenge_4b_run.log`) show two sources for the
`MODEL_UNRESOLVED` (the report logs no prompts or replies, D15, so the reply
text is not recorded; the codes and exception sites are the evidence). For
`challenge_headerless_bank`, `challenge_odd_headers`, `challenge_cr_dr_bank`
and `challenge_expected_abstain` the selection did not yield a determinable
sign rule (`model_extract.py:654`: `infer_sign_rule` raised `LAYOUT_UNRESOLVED`,
mapped to `MODEL_UNRESOLVED` — no selected row carried a `B` balance role and
no selected amount text carried a CR/DR marker). For
`challenge_headerless_card` and `challenge_wrapped_card` no transaction rows
were resolved (`model_extract.py:715`). No `MODEL_OUTPUT`, `MODEL_TIMEOUT` or
transport failure occurred; the 4B answered within the latency budget.

Qwen3.5-9B — `model` and `model_only` both exceeded the 8192 MB memory ceiling
while loading:

| Document | Expected | Outcome | Failure | Extracted / labels | States |
|---|---|---|---|---|---|
| `challenge_headerless_bank` | rows | abstained | `MODEL_MEMORY` | 0/6 | none |
| `challenge_headerless_card` | rows | abstained | `MODEL_MEMORY` | 0/5 | none |
| `challenge_odd_headers` | rows | abstained | `MODEL_UNAVAILABLE` | 0/6 | none |
| `challenge_wrapped_card` | rows | abstained | `MODEL_UNAVAILABLE` | 0/4 | none |
| `challenge_cr_dr_bank` | rows | abstained | `MODEL_UNAVAILABLE` | 0/5 | none |
| `challenge_expected_abstain` | abstain | abstained | `MODEL_UNAVAILABLE` | 0/0 | none |

`challenge_9b_run.log` shows the first two documents per producer failing
`MODEL_MEMORY` in the start/load phase (`model_runtime.py:1066`,
`row_source.py:308`): `peak_total_mb` 9136.6 > 8192 with 2 memory kills. Under
the two-consecutive-start-failure rule the model is then disabled for the rest
of the run, so the remaining four documents fail `MODEL_UNAVAILABLE` at
`row_source.py:279` without a spawn attempt. The 9B never became ready:
`cold_start_s` 8.9223 s is the hash plus the killed load, and median/max chat
are `null` because no request completed; `max_chat_s` passes only because
`null <= 120`, and the memory check records the failure. `failed_expected_abstain`
is 1 because the expected-abstain document ended `MODEL_UNAVAILABLE` (a
`MODEL_*` code other than `MODEL_UNRESOLVED`) rather than an abstention.

### Verdict

- **Feasibility on the challenge corpus: failed for both models.** Qwen3.5-4B
  `status: "fail"`, `pass: false` (9/13 checks passed; failed `row_accuracy`,
  `abstention_unexpected`, `shortfall`, `value`). Qwen3.5-9B `status: "fail"`,
  `pass: false` (7/13 checks passed; failed `memory`, `row_accuracy`,
  `abstention_unexpected`, `failed_expected_abstain`, `shortfall`, `value`).
  Both reports have `decisive: false`; the challenge pass alone never enables
  the model.
- **Real-corpus (decisive) decision: deferred — real corpus pending (Slice 2
  hand-off D15).** This is **not a pass**: no labelled real corpus exists on
  the machine, no real-corpus run was made, and the decisive criterion cannot
  be evaluated until the corpus is labelled and run. **The model stays off by
  default**; no app enablement change was made in Slice 3.

### What would still be needed

- A labelled real corpus per `docs/statement_corpus.md` ("Real-corpus hand-off
  (D15)"): at least **20 real statements** stored outside the repository
  (labels and reports are sensitive; non-identifying file names), covering
  CIBC credit card, Tangerine bank and Tangerine credit card plus any other
  bank/layout claimed, including a wrapped description, a credit-card
  statement with a printed total and a multi-page statement — and in
  particular **at least one statement from a bank/layout with no shipped
  template (`expected_outcome: "rows"`)** and **at least one scanned
  statement** (`expected_outcome: "abstain"`, `truth_rows: 0`,
  `expected_candidates: 0`). The no-template document is required for the
  `value` check (the `auto` producer must abstain on at least one readable
  expected-rows document); the scanned document exercises the
  expected-abstain path.
- The CUJ 3 run, all outside the repository: `--corpus <dir> --validate-corpus`
  (must exit 0; exit 2 on a census disagreement -> reconcile before the
  decisive run); `--corpus <dir> --producer auto` (pre-screen recording the
  geometry-abstained set and `partial_geometry_docs`); then `--corpus <dir>
  --producer deterministic,template,positional,auto,model,model_only
  --local-ai-config <cfg> --md <outside>\real_report.md --json
  <outside>\real_report.json` (`model` block `decisive: true`; the `bar` block
  is reported as-is with the unchanged 16-document thresholds and is not
  gated for the model decision; `state_counts` is a synthetic-corpus
  expectation).

### Recommended next step

1. **Keep the model off** (the default; no enablement change). Both challenge
   feasibility runs failed, so they are not a green light for enabling or for
   treating the model as production-ready.
2. **Label the real corpus** per `docs/statement_corpus.md` (the D15 hand-off
   above) so the decisive criterion becomes evaluable.
3. **Remediate the feasibility failures before a decisive run** (owner
   decision, in a separate change; no config, code, prompt or assets were
   changed here): Qwen3.5-4B's non-thinking selections yielded no determinable
   sign rule on the bank documents and no resolved rows on the card documents
   (`MODEL_UNRESOLVED` on all six); Qwen3.5-9B exceeded the 8192 MB
   `peak_total_mb` ceiling while loading with `-c 32768 -ngl 99 --load-mode
   none` (`peak_total_mb` 9136.6, two `MODEL_MEMORY` kills), so it cannot load
   under the current ceiling and config (e.g. a smaller context, fewer GPU
   layers or another owner-approved runtime setting would be needed).
4. **Then run the real corpus per CUJ 3** (`--validate-corpus`, the `auto`
   pre-screen, then the full `deterministic,template,positional,auto,model,
   model_only` run). **Only if all 13 checks pass on real statements** may the
   model be enabled, in a later change; a failed check means keep it off or
   remove it. The strict bar is not softened after seeing a run. If the real
   corpus is run as-is with these settings, both models are already shown
   failing the challenge; any failing check on the real corpus means keep off
   or remove.
