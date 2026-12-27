## Detailed Implementation Plan

### Target Files to Create/Modify

| Action | File | Purpose |
|---|---|---|
| Create | `model_runtime.py` | `LocalModelConfig`, `ModelManifest`, `load_local_model_config`, `verify_manifest_and_weights` (including the `context_tokens` lower bound), `ModelRuntime` (state machine, spawn with `CREATE_NO_WINDOW` from `config._NO_WINDOW` + `CREATE_NEW_PROCESS_GROUP`, Windows Job Object kill-on-close + memory limit, readiness `/v1/models` over `http.client`, bind-scope probe, chat with JSON-mode fallback, 0.2 s private-commit + working-set sampler (`peak_total_mb`), single 300 s request timer, cancel polling, kill tree, close/atexit), `ModelFailure` **and the six `MODEL_*` codes + message constants** |
| Create | `model_extract.py` | `PROMPT_VERSION`, prompt builder over `line["words"]` and base-26 line ids, `parse_reply` (digit/JSON retry, per-entry `MODEL_ROW_INVALID`, document-level validation-line uniqueness), `resolve_selection` (description span, A-run, CR/DR, date order, parse, sign/balance, account/sign/currency, oracle, census, timing/memory, skipped codes), `census_candidates`, `extract_with_model` returning `(rows, diagnostics)`, `MODEL_ROW_INVALID`/`ZERO_AMOUNT`; imports/re-exports `ModelFailure` and the six messages from `model_runtime` |
| Create | `statement_challenge.py` | `CHALLENGE_CORPUS_ID`, `CHALLENGE_SPECS` (6 docs / 26 rows / 1 expected abstain; dated summary lines; `ref` column in the odd-headers doc), `generate_challenge_corpus` |
| Create | `docs/local_model.md` | Config/manifest schemas, `STATE_DIR`, runtime recipes (with `--no-mmap`), manifest/hash how-to, licence gate, enable/disable, kill switch/Job Object/ceiling/orphan, privacy and the owner trust boundary, kill criterion, harness commands (challenge with `auto`, `--validate-corpus` census, real run), `generate_challenge_corpus` recipe, limitations |
| Create | `test/test_model_runtime.py` | Config/manifest/weights + `context_tokens` bound, in-repo refusal, HTTP proxy env, redirecting fake, `0.0.0.0` bind (probe refuses), child lifecycle, Job Object parent-kill, memory limit/sampler, timeout, cancel, crash, state machine/restart, two-start-failure disable, JSON-mode fallback, HTTP 400/413 mapping, unmeasurable tree, close, non-Windows fallback |
| Create | `test/test_model_extract.py` | Prompt/ids/token list, reply parsing (digit, malformed, per-entry drops, duplicate total), description span, A-run rule (`"20.00 980.00"`), CR/DR (marker as `I` and as `A`), date order (`11/05/2025`, dotted `11.05.2025`, contradicted hint), amount/balance/sign/oracle/census, over-cap, timing/memory, `ModelRowSource`, two-profile id stability under the existing formula, sign-loop equivalence with `extract_statement` |
| Create | `test/test_statement_challenge.py` | Challenge schema/determinism/counts/census rule/description rule; `auto` abstains on all six; `--validate-corpus` 6/6 ok; fake-runtime model run; criterion pass/fail/inconclusive cases; long-document over-cap fixture |
| Create | `test/fake_model_runtime.py` | Stdlib OpenAI-compatible child with a deterministic selection policy over the prompt; modes: digit, malformed JSON, sloppy entry, omitted row, wrong amount, slow, memory hog, crash, redirecting, `0.0.0.0` bind |
| Modify | `config.py` | `LOCAL_AI_CONFIG_PATH = STATE_DIR / "local_ai.json"`, `PROJECT_ROOT = Path(__file__).resolve().parent`, `inside_project(path)` helper shared with the harness |
| Modify | `positional_extract.py` | Public wrappers `read_document_lines`, `money_tokens_in_line`, `parse_amount_with_marker`; `AutoRowSource(parser, model_source)` step + `close()`; `extract_statement`, its sign loop and `__all__` behaviour untouched |
| Modify | `row_source.py` | Real `ModelRowSource` (runtime/config/cancel/notify, delegate to `model_extract`, two-start-failure disable, `close()`, `RowSourceNotConfigured` when unconfigured), `build_model_row_source` (the one home) |
| Modify | `pdf_import.py` | `PdfWorksheetThread`: model source + stage messages + close; `_default_row_source()`/`PDFImportThread` untouched |
| Modify | `statement_corpus.py` | `generate_corpus(root, specs, corpus_id)`, `make_spec`/`bank_truth`/`credit_truth`/`render_document`/`write_json` aliases, `_LAYOUTS`/`LAYOUT_COLUMNS` entry for the `ref` column; 16-doc output byte-identical |
| Modify | `statement_eval.py` | `model` and `model_only` producers (built in `main` around `--local-ai-config`; one cached source per producer, producers sequential, closed in `finally`), bar evaluated only on the 16-document and non-synthetic corpora (`pass: null` + reason on the challenge corpus), census comparison in `--validate-corpus`, `--synthetic-challenge`, `model` block, report MD/JSON; `PRODUCERS`/`BAR_APPLIES_TO` semantics kept |
| Modify | `Changelog.md` | `[Unreleased]` "Local model extraction (experiment)" |
| Modify | `docs/statement_corpus.md` | Census formula and vocabulary, description rule for labels, the hand-off composition line, real-run decision record |
| Modify | `test/test_auto_row_source.py` | Chain order, model-only-on-abstention, `NO_TEXT_LAYER`, disabled unchanged, post-disable `MODEL_UNAVAILABLE`, thread wiring/stage messages/cancel/close, restart |
| Modify | `test/test_statement_eval.py` | `model`/`model_only` (with `auto`), challenge flags, `--validate-corpus` census, `model` block pass/fail/inconclusive, bar rules, lifetime/sequentiality, CLI errors |
| Modify | `test/test_statement_corpus.py` | Helpers, 16-doc digest unchanged, challenge determinism, census/description rules, `_LAYOUTS` entry |
| Modify | `test/test_row_source.py` | Configured/unconfigured `ModelRowSource`, close, disable |
| Unchanged | `worksheet.py`, `import_worksheet_dialog.py`, `import_manager.py`, `import_run_log.py`, `parser_integration.py`, `import_rules.py`, `statement_templates.py`, `requirements.txt`, `packaging/*`, `docs/designs/*`, `_default_row_source()`, `PDFImportThread`, templates, `extract_statement` behaviour, `test_p1_import_correctness.py`, `test_import_rules_base_currency.py`, `test_parser_integration.py`, ledger schema, OFX/QFX | — |

### Phasing and checkpoints

Three cards, each with a distinct implementer and reviewer actor
(`impl-slice3*` / `rev-slice3`, per the board workflow), gated in order:

- **3a — Model runtime, selection contract, challenge corpus and harness.**
  Everything in Target Files except the `PdfWorksheetThread` wiring and the
  real-run section of `docs/local_model.md`: modules, wrappers, challenge
  corpus, `AutoRowSource` model step, harness `model`/`model_only` producers
  (with `auto`), `--validate-corpus` census, `model` block, fake runtime and
  tests. Checkpoint: model focused command green, 2b-1/2b-2 focused commands
  and both test gates green; `--synthetic-challenge --validate-corpus` exits 0
  with 6/6 census ok; the fake-runtime challenge report shows `evaluated: true,
  decisive: false, status: "pass", pass: true, census 6/6, value 5/5/5/5/0,
  bar.pass: null (challenge reason)`; the 16-document regression keeps
  `bar.pass: true` and reports `model.evaluated: false`; no app-default change.
- **3b — App wiring and regression.** `PdfWorksheetThread` model source + stage
  messages + close; CUJ 4–11 automated tests (chain, mixed run, unavailable,
  cancel, timeout/memory and the next-file fresh start, post-disable
  `MODEL_UNAVAILABLE`, over-cap `MODEL_UNRESOLVED`, re-import, profile-stable
  ids); the 16-document regression with the model enabled (geometry-resolved
  rows identical to `auto`; `headerless_ambiguous` reported; `scanned_empty`
  abstains). Checkpoint: model focused + 2b-1/2b-2 focused + both test gates
  green; no child spawned for clean/scanned files; kill/cancel/close/restart
  tests; logs on the card.
- **3c — Real-model experiment and kill-criterion decision.** Owner supplies
  the two Qwen weights + runtime + manifests (outside the repo; `--no-mmap`
  recipe). Run `--validate-corpus` on the challenge corpus and (if available)
  the real corpus; run the challenge corpus with 4B then 7B; run the real
  corpus if labelled, with `--producer deterministic,template,positional,auto,
  model,model_only`; reports outside the repo; record the `model` block results
  (census, checks, latency, cold start, `peak_total_mb`, value,
  `partial_geometry_docs`, `decisive`, `status`/`pass`) and the kill-criterion
  verdict in `docs/local_model.md`, `docs/statement_corpus.md` and on the card;
  if the real corpus is not available, record the challenge result as
  feasibility and the decision as deferred. A failed real run means the model
  is not enabled (stays off or is removed; follow-up card for the failing
  layout(s)); the design's default remains off-by-default either way — enabling
  the model for users is a later, separate change after the criterion passes.
- After 3c: the owner commits (no `.git` in the workspace; commits from the
  owner's checkout); the real-corpus hand-off is the owner's Slice 2 task;
  Slice 3 closes with the decision record.

### Implementation Items

#### Card 3a

1. **`statement_corpus` helpers** — add `generate_corpus(root, specs,
   corpus_id)`, the `make_spec`/`bank_truth`/`credit_truth`/`render_document`/
   `write_json` aliases and the `_LAYOUTS`/`LAYOUT_COLUMNS` entry for the `ref`
   column; `generate_synthetic_corpus` delegates. Acceptance: 16-doc corpus
   digest, counts and bytes unchanged (pinned test); no other corpus behaviour
   changed.
2. **`statement_challenge.py`** — six specs per D12/Component 5 (26 rows, one
   expected abstain, dated summary lines in docs 1–2, `ref` column in doc 3);
   `generate_challenge_corpus`; two generations byte-identical. Acceptance:
   `load_corpus` validates; `validate_corpus` returns `[]`; `auto` (no model)
   abstains on all six; manifest `expected_abstain_docs == 1`; labels match
   truth; `--validate-corpus` exits 0 with 6/6 app-census ok; `docs/
   statement_corpus.md` gains the census formula/vocabulary, the description
   rule, the composition line and the decision-record placeholder.
3. **`positional_extract` wrappers and `AutoRowSource` step** — public
   `read_document_lines` (plain lines: `page`, `text`, `words`), `money_tokens_
   in_line`, `parse_amount_with_marker`; `AutoRowSource(parser, model_source)`
   + `close()`; no change to `extract_statement` or the sign loop. Acceptance:
   existing positional/template/auto behaviour identical (2b-1 focused and
   gates green); wrapper unit tests; model step covered in item 10.
4. **`config.py` + `model_runtime.py` config/manifest/weights** —
   `LOCAL_AI_CONFIG_PATH`, `PROJECT_ROOT`, `inside_project`;
   `load_local_model_config` (absent/disabled/unparseable/malformed/in-repo →
   `None` + log; enabled → typed config with the three placeholders);
   manifest validation (fields, `commercial_ok`, `size_bytes`, `context_tokens
   >= max_output_tokens + ceil(max_prompt_chars / 3)` ≈ 24,096); streamed
   SHA-256; `ModelFailure` and the six codes/messages defined here. Acceptance:
   unit tests for every rejection path (missing, disabled, bad JSON, missing
   placeholder, bad schema, in-repo path, `commercial_ok` false, hash mismatch,
   size mismatch, missing weights, bad manifest, `context_tokens` below the
   bound) and the valid path with a temp file.
5. **`model_runtime.py` child runtime** — state machine; spawn with
   `CREATE_NEW_PROCESS_GROUP | config._NO_WINDOW`; Job Object with
   `KILL_ON_JOB_CLOSE` + `JOB_OBJECT_LIMIT_JOB_MEMORY`; readiness
   `/v1/models` over `http.client`; bind-scope probe; chat with JSON-mode
   fallback; single 300 s request timer; cancel poll; 0.2 s private-commit +
   working-set sampler (`peak_total_mb`, kill at ceiling); kill tree; close/
   atexit; non-Windows fallback. Acceptance: fake child tests: start + chat;
   not ready → `MODEL_UNAVAILABLE`; `0.0.0.0` bind → probe refuses →
   `MODEL_UNAVAILABLE`; redirecting fake never followed; `HTTP_PROXY`/
   `http_proxy` set does not reach a proxy; slow → `MODEL_TIMEOUT`; memory
   limit/hog → `MODEL_MEMORY`; cancel → `MODEL_CANCELLED`; crash mid-request →
   `MODEL_UNAVAILABLE`; HTTP 400/413 → `MODEL_UNRESOLVED`; JSON-mode 400 →
   retried without and `constrained: false`; restart after kill works; two
   consecutive start failures disable; no orphan; close kills; unmeasurable
   RSS → unavailable; parent killed abruptly → Job Object kills the child.
6. **`model_extract.py` prompt and `parse_reply`** — one request per document;
   caps `max_lines` 150 / `max_prompt_chars` 60,000; over-cap →
   `MODEL_UNRESOLVED` before sending; base-26 line ids over the document;
   prompt rendered from `line["words"]` with the role contract and a worked
   example (no digits); whole-reply retry for digit/unparseable JSON; per-entry
   `MODEL_ROW_INVALID`; document-level first-wins validation lines; token list
   = `line["words"]`. Acceptance: table-driven tests for every rejection and
   valid shape; a reply with a digit fails after one retry; one sloppy entry
   costs that entry only; a second `total` is dropped; a 151-line document
   abstains before any request.
7. **`model_extract.py` `resolve_selection`** — description span (between last
   `D` and first `A`/`B`, excluding CR/DR markers; empty span →
   `UNMATCHED_LINE`); continuation words; amount text = one money-shaped `A` +
   adjacent CR/DR words; `B` ≤ one money token; A-run rule → `MODEL_ROW_INVALID`
   (structural), `AMOUNT_UNPARSEABLE` only when a money-shaped token fails
   `parse_amount_with_marker`; date order evidence/hint (D3 tuples); dotted
   date evidence; date/amount/balance parsing; `ZERO_AMOUNT`;
   `UNSUPPORTED_CREDIT_ROW`; opening/closing/total; account type, sign rule,
   currency (helper abstentions → `MODEL_UNRESOLVED`); balance chain;
   sign-loop equivalence test against `extract_statement`; oracle; census
   `census_candidates(document_lines)`; timing/memory diagnostics; `producer:
   "model"`; no anchors. Acceptance: unit tests per path including
   `"20.00 980.00"` as two `A` words (not a value), DR/CR marker as `I` and as
   `A` (same signed amount), `11/05/2025` under each order, dotted `11.05.2025`
   → 11 May, contradicted hint ignored, description span with a reference
   column, wrapped continuation, balance-chain Ready/mismatch, statement_total
   Unverified/mismatch, no-oracle Unverified, shortfall, zero rows →
   `MODEL_UNRESOLVED`; census excludes dated summary lines and `TOTAL FITNESS
   05/11/2025 20.00` stays a candidate; sign-loop equivalence test.
8. **`row_source.ModelRowSource` + `build_model_row_source`** — unconfigured →
   `RowSourceNotConfigured`; configured → `extract_with_model`; `ModelFailure`
   → `UnsupportedStatementError(message, code=code)`; two consecutive start
   failures set `disabled` and later `parse()` raises `MODEL_UNAVAILABLE`
   without spawning; `close()`; lazy start; timing/memory carried into
   diagnostics; `build_model_row_source` lives **only** in `row_source.py`.
   Acceptance: `test_row_source.py` keeps the placeholder contract;
   configured/unconfigured/close/disable tests; `build_row_source("model")`
   unchanged.
9. **Fingerprint profile test — no edit** — no edit to `parser_integration.py`
   or `import_rules.py`. Acceptance: a test drives two scripted model profiles
   that select the same row lines with different role letters inside the
   description span (and the same `D`/`A` words) and asserts identical id sets
   under the existing formula; non-model ids unchanged (existing pinned tests
   stay green); the same test shows a profile selecting different `D`/`A`
   words changes the id (R4).
10. **`AutoRowSource` model step + harness** — `AutoRowSource` step/`close`;
    harness `model` and `model_only` producers (built in `main` around
    `--local-ai-config`; one cached source per producer, closed in `finally`;
    producers run sequentially), `--synthetic-challenge`, model runs include
    `auto`, bar evaluated only on the 16-document and non-synthetic corpora
    (`bar.pass: null` + reason on the challenge corpus), census comparison in
    `--validate-corpus` (exit 2 on disagreement), `model` block (evaluated,
    decisive, census, checks, latency, memory `peak_total_mb`, value,
    `failed_expected_abstain`, `reported`, status, pass), CLI errors.
    Acceptance: `--validate-corpus` challenge exits 0 with 6/6 census ok;
    fake-runtime challenge run is `status: "pass"`, 26/26 correct, `Ready` 12 /
    `Unverified` 14 / `Cannot post` 0, shortfall 0, census 6/6, value 5/5/5/5/0,
    `bar.pass: null` with the challenge reason; scripted failing runs: digit
    reply → `MODEL_OUTPUT`/abstention_unexpected → fail; malformed JSON after
    retry → fail; sloppy entry → `MODEL_ROW_INVALID`/shortfall → fail; omitted
    row → shortfall > budget → fail; wrong amount on a card doc → silent-wrong
    → fail; wrong amount on a balance-chain doc → balance mismatch →
    `balance_mismatches == 0` fails (and the row is `Needs a check`); slow →
    `MODEL_TIMEOUT` → fail; hog → `MODEL_MEMORY` → fail; crash →
    `MODEL_UNAVAILABLE` → fail; over-cap document → `MODEL_UNRESOLVED` → fail;
    a fixture with a wrong `expected_candidates` → `--validate-corpus` exits 2
    and, if run anyway, the `model` block is `inconclusive`; empty
    `auto_abstained_expected_rows_docs` → `inconclusive`; a non-synthetic run
    without `auto` → `inconclusive` ("auto producer not run"); 16-doc run
    `bar.pass: true`, `model.evaluated: false`; one child for N documents,
    closed after the run; producers run one at a time.
11. **Fake runtime helper** — `test/fake_model_runtime.py` per the Target Files.
    Acceptance: used by the tests above; deterministic; modes selectable.
12. **3a verification and submit** — model focused command + 2b-1/2b-2 focused
    commands + both test gates; logs under `_gate_tmp/slice3a/`; harness reports
    under `_gate_tmp/slice3a/` (JSON/MD); card report; submit with tests and
    artifacts.

#### Card 3b

13. **`PdfWorksheetThread` wiring** — build the model source when the default
    row source is built; stage messages (`Checking local model…`, `Loading
    local model…`, `Reading <file> with the local model…`); `_last_fraction`;
    `finally: close()`; `request_cancel` unchanged (the model source reads
    `self._cancelled` through its `cancel` callable); `_default_row_source()`
    and `PDFImportThread` untouched. Acceptance: no config → identical to 2b-2
    (existing tests unchanged); enabled → `AutoRowSource` carries the model
    source; clean/scanned never spawn the child; cancel kills within ~0.3 s;
    stage messages observed; close kills; no orphan.
14. **App-path tests (CUJ 4–11)** — with fake runtime config in a temp path
    (monkeypatched `config.LOCAL_AI_CONFIG_PATH`): headerless bank → model rows
    `Ready` with balance chain; odd headers → model rows; wrapped card → joined
    descriptions `Unverified`; cr_dr → `Unverified`; expected-abstain letter →
    `MODEL_UNRESOLVED` file error, zero rows; over-cap document →
    `MODEL_UNRESOLVED` file error, zero rows, no request sent; mixed run (model
    + deterministic + `NO_TEXT_LAYER` + template); unavailable/timeout/memory/
    cancel → one message, zero rows, nothing posted; next file after a timeout
    gets a fresh child; two consecutive start failures → later model-needing
    files get `MODEL_UNAVAILABLE`; re-import → `Already imported`;
    profile-stable ids. Acceptance: assertions on rows, states, coverage
    strings, file errors, posted lines; post guard exercised where relevant.
15. **16-document regression with the model enabled** — run the harness
    (`--synthetic --producer deterministic,template,positional,auto,model
    --local-ai-config <fake cfg>`) and app-path regression: for every doc
    `auto` resolves, model rows equal `auto` rows; `scanned_empty` →
    `NO_TEXT_LAYER`; `headerless_ambiguous` reported; `bar.pass: true`
    unchanged; `model` block `evaluated: false`; deterministic baseline
    unchanged. Acceptance: test + run evidence.
16. **3b verification and submit** — model focused + 2b-1/2b-2 focused + both
    test gates; logs on the card; CUJ mapping; submit.

#### Card 3c

17. **Real model setup (owner-assisted)** — place the two Qwen GGUF weights
    and the runtime (`llama-server --no-mmap` or compatible) outside the repo;
    create manifests (`id`, `family`, `revision`, `quantisation`, `sha256`,
    `size_bytes`, `license_spdx: Apache-2.0`, `commercial_ok: true`,
    `context_tokens` ≥ the bound); `local_ai.json` per Component 1; verify the
    manifests/hashes (the first model run verifies the weights). Acceptance:
    `verify_manifest_and_weights` passes; the config is outside the repo;
    recorded in the card report (no weights in the repo).
18. **Real-model challenge run** — 4B first, then 7B: `--synthetic-challenge
    --validate-corpus`, then `--synthetic-challenge --producer
    auto,model,model_only --local-ai-config <cfg>`; reports outside the repo;
    record the `model` block (census, checks, latency median/max, cold start,
    `peak_total_mb`, value, `partial_geometry_docs`, status, pass, decisive)
    and per-document outcomes for both. Acceptance: reports attached; both
    `decisive: false`; any check failure recorded as a failed feasibility run.
19. **Real-corpus run (decisive, if corpus available)** — `--corpus <dir>
    --validate-corpus`; `--corpus <dir> --producer auto`; then `--corpus <dir>
    --producer deterministic,template,positional,auto,model,model_only
    --local-ai-config <cfg>`; bar for the geometry producers; `model` block
    `decisive: true`; record per-document outcomes, `value` set,
    `partial_geometry_docs`, latency/RSS, status and pass/fail; confirm the
    labelled corpus includes ≥1 statement from a layout with no shipped
    template (`expected_outcome: "rows"`). Acceptance: report attached; decision
    recorded in `docs/local_model.md`, `docs/statement_corpus.md` and on the
    card; if unavailable: record `deferred — real corpus pending (Slice 2
    hand-off)`; the model is not enabled.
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
is `_corpus_kind(corpus) == "non_synthetic"`: true only on the labelled real
corpus; false on the challenge corpus. A census disagreement
(`census.mismatched > 0`) makes the run `inconclusive` with `pass: null`, not
failed; `--validate-corpus` must reconcile first. On a non-synthetic run
without `auto` the block is `inconclusive` ("auto producer not run").
`pass = all(checks)` when evaluated and not inconclusive; `pass: null`
otherwise.

| # | Check | Threshold | Challenge | Real (decisive) |
|---|---|---|---|---|
| 1 | `silent_wrong_rows` | 0 | required | required |
| 2 | `row_accuracy` | ≥ 0.95 | required | required |
| 3 | `abstention_unexpected` | 0 | required | required |
| 4 | `abstention_ok == expected_abstain_docs` | equal | required | required |
| 5 | `failed_expected_abstain` | 0 | required | required |
| 6 | shortfall: total over expected-rows docs ≤ `floor(0.02 × label rows)` and 0 on balance-chain docs | budget | budget 0 (26 rows) | budget `floor(0.02 × L)` |
| 7 | `Cannot post` rows | 0 | required (challenge: `Ready` 12 / `Unverified` 14 / `Cannot post` 0 — challenge-only) | required |
| 8 | `balance_mismatches` on balance-chain docs | 0 | required | required |
| 9 | forbidden codes: `ORACLE_MISMATCH`, `CURRENCY_MISMATCH`, `PARSE_ERROR` (not `CENSUS_MISMATCH` — D6) | none | required | required |
| 10 | latency: `max_chat_s` | challenge ≤ 120 s; real ≤ 300 s (≤ 100 rows / 3 pages); `cold_start_s` ≤ 90 s separately; median reported | required | required |
| 11 | memory: no `MODEL_MEMORY` kill and `peak_total_mb <= 8192` | required | required | required |
| 12 | value: expected-rows docs resolved (challenge 5/5); real: `auto_abstained_expected_rows_docs` ≥ 1 and `model_resolved_docs` ≥ 1; `inconclusive` if the set is empty | required | required | required |

Reported metrics, not separate checks: `silent_wrong_docs`, `recall`,
`precision`, `balance_mismatches`, `median_chat_s`, `partial_geometry_docs`,
`census`, `decisive`, `status`. The challenge state counts are a
challenge-corpus expectation only. Documents over the 150-line / 60,000-char
cap abstain (`MODEL_UNRESOLVED`) and are outside the experiment. A failed check
on the real corpus is a legitimate result: the model is not enabled (stays off
or is removed), and the report records the failing check. The challenge pass
alone never enables the model; a missing real corpus leaves the decision
deferred, not passed.

#### Commands and expected evidence

- **Census pre-screen** (3a/3c): `python statement_eval.py --synthetic-challenge
  --validate-corpus` → exit 0; the existing validation output includes per
  document `id: app=N expected=M ok` and a summary `census 6/6 ok`; `python
  statement_eval.py --corpus <real> --validate-corpus` → exit 0 when every
  real document's app census equals its label, exit 2 with the mismatching
  documents otherwise (reconcile the label or the vocabulary before the
  decisive run). `--synthetic --validate-corpus` on the 16-document corpus →
  expected 16/16 ok (verified in 3a).
- **Fake-runtime challenge run** (3a, no weights):
  `python statement_eval.py --synthetic-challenge --producer
  auto,model,model_only --local-ai-config <fake cfg> --md <tmp>/report.md
  --json <tmp>/report.json`
  Expected: exit 0; `model` block `evaluated: true`, `decisive: false`,
  `status: "pass"`, `pass: true`, `census: {checked: 6, ok: 6, mismatched: 0}`,
  `value: {expected_rows_docs: 5, expected_rows_docs_resolved: 5,
  auto_abstained_expected_rows_docs: 5, model_resolved_docs: 5,
  partial_geometry_docs: 0}`, `bar.pass: null` with the challenge reason; `auto`
  abstains on all six (its own producer row); per-doc for `model`:
  `challenge_headerless_bank` 6/6 correct, `Ready` 6, `balance_chain`;
  `challenge_odd_headers` 6/6, `Ready` 6, `balance_chain`;
  `challenge_headerless_card` 5/5, `Unverified` 5; `challenge_wrapped_card`
  4/4 with joined descriptions, `Unverified` 4; `challenge_cr_dr_bank` 5/5,
  `Unverified` 5; `challenge_expected_abstain` abstained (`MODEL_UNRESOLVED`,
  zero rows); totals: 26 label rows, 26 extracted/paired/correct,
  `row_accuracy`/`recall`/`precision` 1.0, `silent_wrong_rows` 0, shortfall 0,
  `abstention_ok` 1, `abstention_unexpected` 0, `failed_expected_abstain` 0,
  value 5/5; `model_only` row: 26/26 correct.
- **Fake-runtime failing modes** (3a tests): digit reply → retry then
  `MODEL_OUTPUT` → `abstention_unexpected` → fail; malformed JSON → same;
  sloppy entry → `MODEL_ROW_INVALID` + shortfall > budget → fail; omitted row →
  shortfall > budget → fail; wrong amount on a card doc → silent-wrong → fail;
  wrong amount on a balance-chain doc → balance mismatch → `balance_mismatches
  == 0` fails; slow → `MODEL_TIMEOUT` → fail; memory hog → `MODEL_MEMORY` →
  fail; crash → `MODEL_UNAVAILABLE` → fail; over-cap document →
  `MODEL_UNRESOLVED` → fail; redirecting/`0.0.0.0`/proxy settings → never
  followed/reached, bind probe refuses; census fixture with a wrong
  `expected_candidates` → `--validate-corpus` exits 2 and the block is
  `inconclusive`; empty `auto_abstained_expected_rows_docs` → `inconclusive`;
  real run without `auto` → `inconclusive`.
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
  gates; run `--validate-corpus` (challenge and real) and the fake-runtime
  challenge and regression runs; verify the `model` block numbers,
  `status`/`pass`/`inconclusive` rules and the bar rules; verify the digit-free
  invariant, the one-request cap (150 lines / 60,000 chars) and the per-entry
  drop behaviour; verify the A-run rule (`"20.00 980.00"`), the description
  span with a reference column, the CR/DR marker with the marker marked `I` and
  `A`, the date-order tuples and the dotted date, the census predicate
  (summary phrases, bare `total`, `TOTAL FITNESS` stays a candidate), and the
  two-profile id stability under the unchanged fingerprint formula; verify the
  transport tests (`HTTP_PROXY`, redirecting fake, `0.0.0.0` bind probe,
  non-loopback probe), the Job Object parent-kill and memory-limit tests, the
  sampler/`peak_total_mb`, the state machine restart and the two-start-failure
  disable; verify no child for clean/scanned files and none left after a run;
  verify no app-default change when disabled (2b-2 tests); verify no
  weights/statement text in the repo or reports; verify the sign-loop
  equivalence test; verify the log-privacy test; for 3c, re-check the recorded
  real-run numbers against the attached reports and the decision record.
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
| 7 — Resolution | Elephant (owner: auto accept) | `slice3_stage7_resolution.md` | complete: all Blockers/Majors + 30 Nits → PROPOSE FIX; shortfall budget confirmed |
| 7 — Re-audit (one allowed) | fresh design critic, structural, style | `slice3_critic_reaudit_report.md` | complete; encoding and most fixes verified resolved; 1 Blocker (census), 7+5+3 Majors, Nits — carried to Stage 8 |
| 8 — Intermediate Zoom Out | zoom-out Goldfish | `slice3_intermediate_zoom_out_report.md` | complete; Blocker Z1 (proportion); Z2–Z8 trims/gaps; Z9–Z13 Nits |
| 8 — Resolution | Elephant (owner: apply the trims) | `slice3_stage8_resolution.md` | complete: anchor cut, one request per document under hard caps, single model-independent census, Windows-only runtime guards with Job Object memory limit and `peak_total_mb`, `auto` in model runs, hand-off composition line, local fixes, plan gaps, Nits |
| 9 — Implementation Readiness | implementation-readiness, codebase-details, style | `slice3_implementation_readiness_report.md` | pending |

**Reviewer identities and process.** Stages 5, 7 and 8 used fresh, read-only
Goldfish reviewers (the one allowed Stage 7 re-audit used a fresh design
critic, structural and style reviewer); Stage 6 used a fresh comprehension
reviewer reading the design only. The Stage 7 and Stage 8 review reports are
consolidated by the Elephant in the current thread; the raw reviewer reports
are preserved in the conversation record. The Stage 7 re-audit cap is used;
Stage 8 findings were resolved by the Elephant and verified in Stage 9 rather
than re-audited.

**Accepted conventions and declines.** The Alternatives section is a two-column
table (26 rows A–Z) rather than one H3 per alternative, as in Slice 2 — recorded
as an accepted convention for this document; the Verification Plan uses H4
subsections where Slice 2 uses a flat list — accepted as a refinement. The
Stage 8 trims supersede the earlier anchor, block-protocol and
`--check-census` designs: D7 is now "fingerprint unchanged", D5 is one request
per document under hard caps, and the census comparison lives in the existing
`--validate-corpus`.

**Current state (2026-12-26).** The document is clean UTF-8 and carries the
Stage 5–8 resolutions; Stage 9 (implementation readiness) is pending.
