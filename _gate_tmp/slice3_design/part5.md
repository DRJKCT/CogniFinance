## Detailed Implementation Plan

### Target Files to Create/Modify

| Action | File | Purpose |
|---|---|---|
| Create | `model_runtime.py` | `LocalModelConfig`, `ModelManifest`, `load_local_model_config`, `verify_manifest_and_weights`, `ModelRuntime` (state machine, spawn, readiness, loopback bind/ownership check, `http.client` chat, JSON-mode fallback, private-commit + working-set sampler, Job Object/POSIX parent-watch, kill switch, close), `ModelFailure`, model codes/messages |
| Create | `model_extract.py` | `PROMPT_VERSION`, `read_document_lines` use, `build_blocks`, prompt builder, block-local letters, `parse_block_reply`, `resolve_selection` (description span, A-run, CR/DR, date order, parse, sign/balance, account/sign/currency, oracle, census, anchors, timing/memory, skipped codes), `extract_with_model`, `build_model_row_source`, messages |
| Create | `statement_challenge.py` | `CHALLENGE_CORPUS_ID`, `CHALLENGE_SPECS` (6 docs / 26 rows / 1 expected abstain), `generate_challenge_corpus` |
| Create | `docs/local_model.md` | Config/manifest schemas, `STATE_DIR`, runtime recipes, manifest/hash how-to, licence gate, enable/disable, kill switch/ceiling/orphan, privacy and runtime trust boundary, kill criterion, harness commands, `generate_challenge_corpus` recipe, limitations |
| Create | `test/test_model_runtime.py` | Config/manifest/weights, loopback bind/ownership, redirecting and `0.0.0.0` fakes, proxy env, child lifecycle, timeout, ceiling, cancel, Job Object orphan, kill tree, state machine/restart, close |
| Create | `test/test_model_extract.py` | Blocks/prompt/reply parsing (digits, malformed, per-entry drops), description span, A-run rule, CR/DR, date order, amount/balance/sign/oracle/census, anchors/ids, timing/memory, `ModelRowSource` |
| Create | `test/test_statement_challenge.py` | Challenge schema/determinism/counts/census rule/description rule; `auto` abstains; fake-runtime model run; criterion pass/fail/inconclusive cases |
| Create | `test/fake_model_runtime.py` | Stdlib OpenAI-compatible child with a deterministic selection policy over the prompt; modes: digit, malformed JSON, sloppy entry, omitted row, wrong amount, slow, memory hog, crash, redirecting, `0.0.0.0` bind |
| Modify | `config.py` | `LOCAL_AI_CONFIG_PATH = STATE_DIR / "local_ai.json"` |
| Modify | `positional_extract.py` | Public wrappers `read_document_lines`, `money_tokens_in_line`, `parse_amount_with_marker`; `AutoRowSource(parser, model_source)` step + `close()`; `extract_statement` and the sign loop untouched |
| Modify | `row_source.py` | Real `ModelRowSource` (runtime/config/cancel/notify, delegate to `model_extract`, `close()`, `RowSourceNotConfigured` when unconfigured), `build_model_row_source` |
| Modify | `pdf_import.py` | `PdfWorksheetThread`: model source + stage messages + close; `_default_row_source()`/`PDFImportThread` untouched |
| Modify | `parser_integration.py` | `identity_anchor` passthrough in `raw_rows_to_import_lines` |
| Modify | `import_rules.py` | Anchor branch in `attach_statement_ids` |
| Modify | `statement_corpus.py` | `generate_corpus` + public spec/truth/render helpers; 16-doc output byte-identical |
| Modify | `statement_eval.py` | `model` and `model_only` producers, one source per producer per run + close, `--synthetic-challenge`, `--local-ai-config`, `--check-census`, `model` block, report MD/JSON; `bar` untouched |
| Modify | `Changelog.md` | `[Unreleased]` "Local model extraction (experiment)" |
| Modify | `docs/statement_corpus.md` | Census formula and vocabulary, description rule for labels; real-run decision record |
| Modify | `test/test_auto_row_source.py` | Chain order, model-only-on-abstention, `NO_TEXT_LAYER`, disabled unchanged, thread wiring/stage messages/cancel/close, runtime restart |
| Modify | `test/test_statement_eval.py` | `model`/`model_only`, challenge flags, `--check-census`, `model` block pass/fail/inconclusive, bar rules, lifetime, CLI errors |
| Modify | `test/test_statement_corpus.py` | Helpers, 16-doc digest unchanged, challenge determinism, census/description rules |
| Modify | `test/test_row_source.py`, `test/test_parser_integration.py` | Configured/unconfigured `ModelRowSource`; anchor passthrough; anchor id formula and two-profile stability |
| Unchanged | `worksheet.py`, `import_worksheet_dialog.py`, `import_manager.py`, `import_run_log.py`, `requirements.txt`, `packaging/*`, `docs/designs/*`, `_default_row_source()`, `PDFImportThread`, templates, `extract_statement` behaviour, ledger schema, OFX/QFX | — |

### Phasing and checkpoints

Three cards, each with a distinct implementer and reviewer actor
(`impl-slice3*` / `rev-slice3`, per the board workflow), gated in order:

- **3a — Model runtime, selection contract, challenge corpus and harness.**
  Everything in Target Files except the `PdfWorksheetThread` wiring and the
  real-run section of `docs/local_model.md`: modules, wrappers, challenge
  corpus, anchor, `AutoRowSource` model step, harness `model`/`model_only`
  producers, `--check-census`, `model` block, fake runtime and tests.
  Checkpoint: model focused command green, 2b-1/2b-2 focused commands and both
  test gates green; `--check-census` on the challenge corpus exits 0; the
  fake-runtime challenge report shows `evaluated: true, decisive: false,
  status: "pass", pass: true, census 6/6, bar.pass: null`; the 16-document
  regression keeps `bar.pass: true` and reports `model.evaluated: false`;
  no app-default change.
- **3b — App wiring and regression.** `PdfWorksheetThread` model source + stage
  messages + close; CUJ 4–11 automated tests (chain, mixed run, unavailable,
  cancel, timeout/memory and the next-file fresh start, re-import,
  profile-stable ids); the 16-document regression with the model enabled
  (geometry-resolved rows identical to `auto`; `headerless_ambiguous`
  reported; `scanned_empty` abstains). Checkpoint: model focused + 2b-1/2b-2
  focused + both test gates green; no child spawned for clean/scanned files;
  kill/cancel/close/restart tests; logs on the card.
- **3c — Real-model experiment and kill-criterion decision.** Owner supplies
  the two Qwen weights + runtime + manifests (outside the repo). Run
  `--check-census` on the challenge corpus and (if available) the real corpus;
  run the challenge corpus with 4B then 7B; run the real corpus if labelled,
  with `--producer deterministic,template,positional,auto,model,model_only`;
  reports outside the repo; record the `model` block results, latency, cold
  start, peak commit, `partial_geometry_docs`, `value`, the `decisive` flag,
  the `status`/`pass` and the kill-criterion verdict in `docs/local_model.md`,
  `docs/statement_corpus.md` and on the card; if the real corpus is not
  available, record the challenge result as feasibility and the decision as
  deferred. A failed real run means the model is not enabled (stays off or is
  removed; follow-up card for the failing layout(s)); the design's default
  remains off-by-default either way — enabling the model for users is a later,
  separate change after the criterion passes.
- After 3c: the owner commits (no `.git` in the workspace; commits from the
  owner's checkout); the real-corpus hand-off is the owner's Slice 2 task;
  Slice 3 closes with the decision record.

### Implementation Items

#### Card 3a

1. **`statement_corpus` helpers** — add `generate_corpus(root, specs,
   corpus_id)` and public spec/truth/render/json helpers;
   `generate_synthetic_corpus` delegates. Acceptance: 16-doc corpus digest,
   counts and bytes unchanged (pinned test); no other corpus behaviour changed.
2. **`statement_challenge.py`** — six specs per D12/Component 5 (26 rows, one
   expected abstain, dated summary lines in docs 1–2, reference column in doc
   3); `generate_challenge_corpus`; two generations byte-identical. Acceptance:
   `load_corpus` validates; `validate_corpus` returns `[]`; `auto` (no model)
   abstains on all six; manifest `expected_abstain_docs == 1`; labels match
   truth; `--check-census` exits 0 on the challenge corpus (6/6 ok).
3. **`positional_extract` wrappers and `AutoRowSource` step** — public
   `read_document_lines`, `money_tokens_in_line`, `parse_amount_with_marker`;
   `AutoRowSource(parser, model_source)` + `close()`; no change to
   `extract_statement` or the sign loop. Acceptance: existing
   positional/template/auto behaviour identical (2b-1 focused and gates
   green); wrapper unit tests; model step covered in item 10.
4. **`model_runtime.py` config/manifest/weights** — schema per Component 1;
   `load_local_model_config` (absent/disabled/unparseable/malformed/in-repo →
   `None` + log; enabled → typed config with the three placeholders);
   manifest validation; streamed SHA-256; `commercial_ok`; `size_bytes`;
   `context_tokens`. Acceptance: unit tests for every rejection path (missing,
   disabled, bad JSON, missing placeholder, bad schema, in-repo path,
   `commercial_ok` false, hash mismatch, size mismatch, missing weights, bad
   manifest) and the valid path with a temp file.
5. **`model_runtime.py` child runtime** — state machine, spawn with
   `CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP`, Job Object, readiness
   `/v1/models` over `http.client`, loopback bind + owning-PID check, chat
   request with JSON-mode fallback, cancel poll, block timeout, private-commit
   + working-set sampler from spawn, kill tree, close/atexit. Acceptance: fake
   child tests: start + chat; not ready → `MODEL_UNAVAILABLE`; bind `0.0.0.0`
   → refused; redirecting fake never followed; `HTTP_PROXY`/`http_proxy` set
   does not reach a proxy; slow → `MODEL_TIMEOUT`; hog → `MODEL_MEMORY`; cancel
   → `MODEL_CANCELLED`; crash mid-request → `MODEL_UNAVAILABLE`; HTTP 400/413 →
   `MODEL_UNRESOLVED`; JSON-mode 400 → retried without and `constrained:
   false`; restart after kill works; no orphan; close kills; unmeasurable RSS →
   unavailable; parent killed abruptly → Job Object kills the child.
6. **`model_extract.py` blocks, prompt, `parse_block_reply`** — blocks of
   ≤ 40 lines / ≤ 8,000 chars, block-local letters; prompt with the role
   contract and worked example (no digits); whole-block retry for
   digit/unparseable JSON; per-entry structural drops (`MODEL_ROW_INVALID`);
   duplicate opening/closing/total dropped. Acceptance: table-driven tests for
   every rejection and valid shape; a block reply with a digit fails after one
   retry; one sloppy entry costs that entry only.
7. **`model_extract.py` `resolve_selection`** — description span (between last
   `D` and first `A`/`B`, excluding CR/DR markers; empty span →
   `UNMATCHED_LINE`); continuation words; amount text = one money-shaped `A` +
   adjacent CR/DR words; `B` ≤ one money token; A-run rule → `AMOUNT_UNPARSEABLE`
   on violation; date order evidence/hint; date/amount/balance parsing;
   `ZERO_AMOUNT`; `UNSUPPORTED_CREDIT_ROW`; opening/closing/total; account type,
   sign rule, currency (helper abstentions → `MODEL_UNRESOLVED`); balance
   chain; oracle; census predicate; anchors; timing/memory diagnostics;
   `producer: "model"`. Acceptance: unit tests per path including `"20.00
   980.00"` as two `A` words (not a value), DR/CR marker as `I` and as `A`
   (same signed amount), `11/05/2025` under each order, dotted US date,
   contradicted hint, description span with a reference column, wrapped
   continuation, balance-chain Ready/mismatch, statement_total
   Unverified/mismatch, no-oracle Unverified, shortfall, zero rows →
   `MODEL_UNRESOLVED`; a fixture re-reading under a changed `LINE_TOLERANCE`
   keeps the anchors.
8. **`row_source.ModelRowSource` + `build_model_row_source`** — unconfigured →
   `RowSourceNotConfigured`; configured → `extract_with_model`; `ModelFailure`
   → `UnsupportedStatementError(message, code=code)`; `close()`; lazy start;
   timing/memory carried into diagnostics. Acceptance: `test_row_source.py`
   keeps the placeholder contract; configured/unconfigured/close tests;
   `build_row_source("model")` unchanged.
9. **Fingerprint anchor** — passthrough + `attach_statement_ids` branch per
   Component 4. Acceptance: pinned non-model ids unchanged; two profiles
   selecting the same row lines with different role letters inside the
   description span → identical id sets; id contains `p{page}h{hash12}`;
   unanchored rows keep the existing formula.
10. **`AutoRowSource` model step + harness** — `AutoRowSource` step/`close`;
    harness `model` and `model_only` producers, one source per producer per
    run + close in `finally`, timing/memory collection, `--synthetic-challenge`,
    `--local-ai-config`, `--check-census`, `model` block (evaluated, decisive,
    census, checks, latency, memory, value, status, pass), challenge
    `bar.pass: null` (existing rule), 16-doc regression identity, CLI errors.
    Acceptance: `--check-census` challenge run exits 0 with 6/6 ok; fake-runtime
    challenge run is `status: "pass"`, 26/26 correct, `Ready` 12 / `Unverified`
    14 / `Cannot post` 0, shortfall 0, census 6/6, value 5/5, `bar.pass: null`;
    scripted failing runs: digit reply → `MODEL_OUTPUT`/abstention_unexpected →
    fail; unparseable JSON after retry → fail; omitting a row → shortfall >
    budget → fail; sloppy entry → `MODEL_ROW_INVALID`/shortfall → fail; wrong
    amount on a card doc → silent-wrong → fail; wrong amount on a balance-chain
    doc → `Cannot post` → fail; slow → timeout → fail; hog → memory → fail;
    crash → unavailable → fail; census disagreement (a fixture with a wrong
    `expected_candidates`) → `inconclusive`, `pass: null`; empty
    `auto_abstained_expected_rows_docs` → `inconclusive`; 16-doc run
    `bar.pass: true`, `model.evaluated: false`; one child for N documents,
    closed after the run.
11. **Fake runtime helper** — `test/fake_model_runtime.py` per the Target Files.
    Acceptance: used by the tests above; deterministic; modes selectable.
12. **3a verification and submit** — model focused command + 2b-1/2b-2 focused
    commands + both test gates; logs under `_gate_tmp/slice3a/`; harness reports
    under `_gate_tmp/slice3a/` (JSON/MD); card report; submit with tests and
    artifacts.

#### Card 3b

13. **`config.LOCAL_AI_CONFIG_PATH` and `PdfWorksheetThread` wiring** — build
    the model source when the default row source is built; stage messages
    (`Checking local model…`, `Loading local model…`, `Reading <file> with the
    local model (block N of M)…`); `_last_fraction`; `finally: close()`;
    `request_cancel` → cancel/close path; `_default_row_source()` and
    `PDFImportThread` untouched. Acceptance: no config → identical to 2b-2
    (existing tests unchanged); enabled → `AutoRowSource` carries the model
    source; clean/scanned never spawn the child; cancel kills within ~0.3 s;
    stage messages observed; close kills; no orphan.
14. **App-path tests (CUJ 4–11)** — with fake runtime config in a temp path
    (monkeypatched `config.LOCAL_AI_CONFIG_PATH`): headerless bank → model rows
    `Ready` with balance chain; odd headers → model rows; wrapped card → joined
    descriptions `Unverified`; cr_dr → `Unverified`; expected-abstain letter →
    `MODEL_UNRESOLVED` file error, zero rows; mixed run (model + deterministic +
    `NO_TEXT_LAYER` + template); unavailable/timeout/memory/cancel → one
    message, zero rows, nothing posted; next file after a timeout gets a fresh
    child; two consecutive start failures disable the model for the run;
    re-import → `Already imported`; profile-stable ids. Acceptance: assertions
    on rows, states, coverage strings, file errors, posted lines; post guard
    exercised where relevant.
15. **16-document regression with the model enabled** — run the harness
    (`--synthetic --producer deterministic,template,positional,auto,model
    --local-ai-config <fake cfg>`) and app-path regression: for every doc
    `auto` resolves, model rows equal `auto` rows; `scanned_empty` →
    `NO_TEXT_LAYER`; `headerless_ambiguous` reported; `bar.pass: true`
    unchanged; deterministic baseline unchanged. Acceptance: test + run
    evidence.
16. **3b verification and submit** — model focused + 2b-1/2b-2 focused + both
    test gates; logs on the card; CUJ mapping; submit.

#### Card 3c

17. **Real model setup (owner-assisted)** — place the two Qwen GGUF weights
    and the runtime (`llama-server` or compatible) outside the repo; create
    manifests (`id`, `family`, `revision`, `quantisation`, `sha256`,
    `size_bytes`, `license_spdx: Apache-2.0`, `commercial_ok: true`,
    `context_tokens`); `local_ai.json` per Component 1; verify the
    manifests/hashes (`--check-census` is model-independent; the first model
    run verifies the weights). Acceptance: `verify_manifest_and_weights`
    passes; the config is outside the repo; recorded in the card report (no
    weights in the repo).
18. **Real-model challenge run** — 4B first, then 7B: `--synthetic-challenge
    --check-census`, then `--synthetic-challenge --producer model,model_only
    --local-ai-config <cfg>`; reports outside the repo; record the `model`
    block (census, checks, latency median/max, cold start, peak commit, value,
    status, pass, decisive) and per-document outcomes for both. Acceptance:
    reports attached; both `decisive: false`; any check failure recorded as a
    failed feasibility run.
19. **Real-corpus run (decisive, if corpus available)** — `--corpus <dir>
    --check-census`; `--corpus <dir> --producer auto`; then `--corpus <dir>
    --producer deterministic,template,positional,auto,model,model_only
    --local-ai-config <cfg>`; bar for the geometry producers; `model` block
    `decisive: true`; record per-document outcomes, `value` set,
    `partial_geometry_docs`, latency/RSS, status and pass/fail. Acceptance:
    report attached; decision recorded in `docs/local_model.md`,
    `docs/statement_corpus.md` and on the card; if unavailable: record
    `deferred — real corpus pending (Slice 2 hand-off)`; the model is not
    enabled.
20. **Decision record and close-out** — write the verdict in `docs/local_model.md`
    (pass / fail / deferred / inconclusive; what the criterion showed; the
    recommended next step: enable in a later change / keep off / remove);
    update `Changelog.md` if needed; card report; reviewer verifies the
    recorded numbers against the attached reports. No app enablement change in
    Slice 3: the model stays off by default regardless; enabling it is a
    follow-up after the real-corpus pass.

### Verification Plan

#### The kill criterion (evaluated by the harness `model` block)

The `model` block is evaluated only when the `model` producer ran and the
corpus is not the 16-document bar corpus (`evaluated: false` there). `decisive`
is metadata ("no synthetic document in the corpus"): true only on the labelled
real corpus; false on the challenge corpus. A census disagreement
(`census.mismatched > 0`) makes the run `inconclusive` with `pass: null`, not
failed; `--check-census` must reconcile first. `pass = all(checks)` when
evaluated and not inconclusive; `pass: null` otherwise.

| # | Check | Threshold | Challenge | Real (decisive) |
|---|---|---|---|---|
| 1 | `silent_wrong_rows` | 0 | required | required |
| 2 | `silent_wrong_docs` | 0 | required | required |
| 3 | `row_accuracy` | ≥ 0.95 | required | required |
| 4 | `recall` | ≥ 0.95 | required | required |
| 5 | `abstention_unexpected` | 0 | required | required |
| 6 | `abstention_ok == expected_abstain_docs` | equal | required | required |
| 7 | shortfall: total over expected-rows docs ≤ `floor(0.02 × label rows)` and 0 on balance-chain docs | budget | budget 0 (26 rows) | budget `floor(0.02 × L)` |
| 8 | `Cannot post` rows | 0 | required (challenge: `Ready` 12 / `Unverified` 14 / `Cannot post` 0) | required |
| 9 | forbidden codes: `ORACLE_MISMATCH`, `CURRENCY_MISMATCH`, `PARSE_ERROR` (not `CENSUS_MISMATCH` — D6) | none | required | required |
| 10 | latency: `max_chat_s` | challenge ≤ 120 s; real ≤ 300 s (≤ 100 rows / 3 pages), ≤ 900 s larger; median reported; `cold_start_s` ≤ 90 s separately | required | required |
| 11 | memory: no `MODEL_MEMORY` kill and `peak_commit_mb <= 8192` | required | required | required |
| 12 | value: expected-rows docs resolved (`challenge`: 5/5); real: `auto_abstained_expected_rows_docs` ≥ 1 and resolved ≥ 1; `inconclusive` if the set is empty | required | required | required |
| — | census (`census.mismatched == 0`), `decisive`, `status`, `partial_geometry_docs` | metadata / pre-screen | — | — |

A failed check on the real corpus is a legitimate result: the model is not
enabled (stays off or is removed), and the report records the failing check.
The challenge pass alone never enables the model; a missing real corpus leaves
the decision deferred, not passed.

#### Commands and expected evidence

- **Census pre-screen** (3a/3c): `python statement_eval.py --synthetic-challenge
  --check-census` → exit 0, six lines `id: app=N expected=M ok`; `python
  statement_eval.py --corpus <real> --check-census` → exit 0 when every real
  document's app census equals its label; a mismatch exits 1 and is reconciled
  (label rule or predicate) before the decisive run.
- **Fake-runtime challenge run** (3a, no weights):
  `python statement_eval.py --synthetic-challenge --producer model,model_only
  --local-ai-config <fake cfg> --md <tmp>/report.md --json <tmp>/report.json`
  Expected: exit 0; `model` block `evaluated: true`, `decisive: false`,
  `status: "pass"`, `pass: true`, `census: {checked: 6, ok: 6, mismatched: 0}`,
  `bar.pass: null`; per-doc: `challenge_headerless_bank` 6/6 correct, `Ready`
  6, `balance_chain`; `challenge_odd_headers` 6/6, `Ready` 6, `balance_chain`;
  `challenge_headerless_card` 5/5, `Unverified` 5; `challenge_wrapped_card`
  4/4 with joined descriptions, `Unverified` 4; `challenge_cr_dr_bank` 5/5,
  `Unverified` 5; `challenge_expected_abstain` abstained (`MODEL_UNRESOLVED`,
  zero rows); totals: 26 label rows, 26 extracted/paired/correct,
  `row_accuracy`/`recall`/`precision` 1.0, `silent_wrong_rows` 0, shortfall 0,
  `abstention_ok` 1, `abstention_unexpected` 0, value 5/5; `model_only` row:
  26/26 correct.
- **Fake-runtime failing modes** (3a tests): digit reply → retry then
  `MODEL_OUTPUT` → `abstention_unexpected` → fail; malformed JSON → same;
  sloppy entry → `MODEL_ROW_INVALID` + shortfall > budget → fail; omitted row →
  shortfall > budget → fail; wrong amount on a card doc → silent-wrong → fail;
  wrong amount on a balance-chain doc → `Cannot post` → fail; slow →
  `MODEL_TIMEOUT` → fail; memory hog → `MODEL_MEMORY` → fail; crash →
  `MODEL_UNAVAILABLE` → fail; redirecting/`0.0.0.0`/proxy settings → never
  followed/reached, bind refused; census fixture with a wrong
  `expected_candidates` → `inconclusive`, `pass: null`; corpus with no
  geometry-abstained readable document → `inconclusive`.
- **16-document regression** (3a/3b): `python statement_eval.py --synthetic
  --producer deterministic,template,positional,auto,model --local-ai-config
  <fake cfg> --md/--json <tmp>` → `bar.pass: true` unchanged for
  template/positional/auto; `model` block `evaluated: false`; model rows
  identical to `auto` where `auto` resolves; `scanned_empty` → `NO_TEXT_LAYER`;
  `headerless_ambiguous` reported (not gated); deterministic baseline unchanged
  (6 attempted, 18 label rows, 15 extracted/paired, 13 correct, 2 silent-wrong,
  `ORACLE_MISMATCH` 1, census 2 ok / 4 unknown, `Ready` 6 / `Unverified` 9).
- **Real-model challenge + real-corpus runs** (3c): as items 18–19, reports
  outside the repo; the `model` block values and per-document outcomes recorded
  on the card; the decision written in `docs/local_model.md`; the real-corpus
  decision also in `docs/statement_corpus.md`.
- **Tests:** model focused command (Component 7), 2b-1 focused (11 files) and
  2b-2 focused (5 files) unchanged and green, both test gates: `pytest test -q
  --ignore=test/ui` and `pytest test/ui -q`; the sandbox workaround is the
  Slice 2 one (`TMP/TEMP=_gate_tmp/s1tmp`, `PYTHONPATH=_gate_tmp/compat`,
  `QT_QPA_PLATFORM=offscreen`, `QT_API=pyside6`; see the Slice 2 handoff
  summary); harness CLI runs with TMP/TEMP unset where the auto temp dir is
  used.
- **Reviewer checks (independent):** re-run the focused commands and both test
  gates; run `--check-census` and the fake-runtime challenge and regression
  runs; verify the `model` block numbers, `status`/`pass`/`inconclusive` rules
  and the bar rules; verify the digit-free invariant and the per-entry drop
  behaviour; verify the A-run rule (`"20.00 980.00"`), the description span
  with a reference column, the CR/DR marker with the marker marked `I` and `A`,
  the date-order tuples, and the anchor ids literally (two profiles, changed
  `LINE_TOLERANCE`); verify the transport tests (`HTTP_PROXY`, redirecting fake,
  `0.0.0.0` bind, owning-PID check); verify the Job Object parent-kill test,
  the memory sampler and the state machine restart; verify no child for
  clean/scanned files and none left after a run; verify no app-default change
  when disabled (2b-2 tests); verify no weights/statement text in the repo or
  reports; for 3c, re-check the recorded real-run numbers against the attached
  reports and the decision record.
- **Board workflow:** cards 3a → 3b → 3c; implementer and reviewer are distinct
  actors; the implementer claims, implements, runs, submits with `--test` and
  `--artifact`; the reviewer claims the review, re-runs, approves or requests
  changes; the owner commits from their checkout. No commit by the agent.

## Review Record

EGM interactive review of `docs/designs/local_model_extraction.md`
(2026-12-26), Stages 5–9:

| Stage | Reviewer(s) | Artifact | Status |
|---|---|---|---|
| 5 — Initial Zoom Out | zoom-out Goldfish | `slice3_zoom_out_report.md` | complete; 16 findings (2 Blockers, 8 Majors, 6 Nits) |
| 6 — Comprehension Test | comprehension Goldfish (design-only) | `slice3_comprehension_report.md` | complete; no Blockers, 5 Majors, 10 Nits |
| 7 — Critic Review | design critic, structural, style | `slice3_critic_report.md` | complete; consolidated 5 Blockers, 19 Majors, 32 Nits |
| 7 — Resolution | Elephant (owner: auto accept) | `slice3_stage7_resolution.md` | complete: all Blockers/Majors + 30 Nits → PROPOSE FIX; 2 Nits partly declined; shortfall budget confirmed |
| 7 — Re-audit | fresh design critic, structural, style | `slice3_critic_reaudit_report.md` | pending |
| 8 — Intermediate Zoom Out | zoom-out Goldfish | `slice3_intermediate_zoom_out_report.md` | pending |
| 9 — Implementation Readiness | implementation-readiness, codebase-details, style | `slice3_implementation_readiness_report.md` | pending |

This revision (2026-12-26) regenerates the document as clean UTF-8 from the
reviewed draft and applies the accepted Stage 7 resolutions: transport and
loopback verification (B2), the pre-registered census and label rule (B3), the
A-run rule (B4), the app-derived description span (B5), block-wise reply
handling with per-entry drops (M1), the `model_only` producer and value
definition (M2), the pinned block/latency/memory arithmetic (M3, M5, M13), the
harness lifetime and timing split (M4), the Job Object orphan guard (M6), stage
messages and the modal limitation (M7), the content anchor and span layer
(M8), the pinned date-order tuples (M9), the shortfall budget and effective bar
(M10), the runtime state machine (M11), the CR/DR rule (M12), the manifest
without `prompt_version` (M14), no positional-engine refactor (M15), qualified
`D15` references (M16), house-pattern structure and `(rows, diagnostics)`
(M17), actors/terminology (M18), the feature-half contradictions (M19), and the
Nits. Stage 5/6 findings are absorbed in the same revision.
