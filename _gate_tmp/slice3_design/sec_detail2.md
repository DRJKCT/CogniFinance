## Detailed Implementation Plan

### Target Files to Create/Modify

| Action | File | Purpose |
|---|---|---|
| Create | `model_runtime.py` | `LocalModelConfig`, `ModelManifest`, `load_local_model_config` (reads `config.LOCAL_AI_CONFIG_PATH` through the module attribute; in-repo **config** → `None` + log), `verify_manifest_and_weights` (streamed SHA-256; `commercial_ok`; `context_tokens` lower bound; in-repo **weights/manifest** → `MODEL_UNAVAILABLE`), `ModelRuntime` (state machine; spawn with `CREATE_NEW_PROCESS_GROUP \| config._NO_WINDOW`; Windows Job Object kill-on-close + memory limit, non-Windows `terminate()`/`atexit` only; readiness `/v1/models` over `http.client`; bind-scope probe — accepted non-loopback probe → kill + `MODEL_UNAVAILABLE`; chat with JSON-mode fallback; 0.2 s private-commit + working-set sampler (`peak_total_mb`); single 300 s timer; cancel poll; kill tree; close/atexit), `ModelFailure` **and the six `MODEL_*` codes + message constants** |
| Create | `model_extract.py` | `PROMPT_VERSION`; prompt over `line["words"]` and base-26 line ids; `parse_reply` (digit/JSON retry, per-entry `MODEL_ROW_INVALID`, document-level validation-line uniqueness); `resolve_selection` (description span, A-run, CR/DR via `cr_dr_marker`, date order incl. dotted/conflict, parse, sign/balance, account/sign/currency, oracle, census, timing/memory, skipped codes); `census_candidates`; `extract_with_model` returning `(rows, diagnostics)` and raising `ModelFailure` (incl. `NO_TEXT_LAYER`); skipped codes `MODEL_ROW_INVALID`/`ZERO_AMOUNT`; imports/re-exports `ModelFailure` and the six messages from `model_runtime` |
| Create | `statement_challenge.py` | `CHALLENGE_CORPUS_ID`, `CHALLENGE_SPECS` (6 docs / 26 rows / 1 document with `expected_outcome: "abstain"`; title/header counts pinned; dated summary lines in docs 1–2; `odd_headers` layout for doc 3; headerless docs use `header=()` + `row_texts`), `generate_challenge_corpus`; a separate one-document over-cap labelled fixture in the tests, not in the corpus |
| Create | `docs/local_model.md` | Config/manifest schemas, `STATE_DIR`, runtime recipes (with `--no-mmap`), manifest/hash how-to, licence check, enable/disable, kill switch/Job Object/ceiling/orphan, privacy and the owner trust boundary, kill criterion, harness commands (challenge with `auto`, `--validate-corpus` census, real run), `generate_challenge_corpus` recipe, limitations |
| Create | `test/test_model_runtime.py` | Config/manifest/weights + `context_tokens` bound; **in-repo config vs in-repo weights/manifest outcomes**; HTTP proxy env; redirecting fake; `0.0.0.0` bind → probe **accepts** → killed/`MODEL_UNAVAILABLE`; child lifecycle; Job Object parent-kill; memory limit/sampler; timeout; cancel; crash; state machine/restart; two-start-failure disable; JSON-mode fallback; HTTP 400/413 → `MODEL_UNRESOLVED`; unmeasurable tree; close; non-Windows fallback (monkeypatched platform flag: no Job Object/sampler, `terminate()`/`atexit` only); statement-free `ModelFailure.detail` (no HTTP body) |
| Create | `test/test_model_extract.py` | Prompt/ids/token list (`line["words"]` pass-through); reply parsing (digit, malformed, per-entry drops, duplicate total); description span; A-run rule (`"20.00 980.00"`); CR/DR with the marker as `I` and as `A` (same signed amount); date order (`11/05/2025`, dotted `11.05.2025`, contradicted hint ignored, conflicting evidence → `MODEL_OUTPUT`); amount/balance/sign/oracle/census (summary phrases, bare `total`, `TOTAL FITNESS` stays a candidate); over-cap; timing/memory; `ModelFailure` → `UnsupportedStatementError` mapping; two-profile id stability under the existing formula; sign-loop equivalence with `extract_statement`; log-privacy `caplog` test (no statement words in details/skipped/logs); import-order assertion |
| Create | `test/test_statement_challenge.py` | Challenge schema/determinism/counts/`expected_candidates`/census rule/description rule; `auto` abstains on all six; `--validate-corpus` 6/6 ok; fake-runtime model run; criterion pass/fail/inconclusive cases; separate over-cap labelled fixture (expected-rows → `abstention_unexpected`/value fails); `TOTAL FITNESS`/summary-line fixtures |
| Create | `test/fake_model_runtime.py` | Stdlib OpenAI-compatible child with a deterministic selection policy over the prompt; modes: digit, malformed JSON, sloppy entry, omitted row, wrong amount, slow, memory hog, crash, redirecting, `0.0.0.0` bind |
| Modify | `config.py` | `LOCAL_AI_CONFIG_PATH = STATE_DIR / "local_ai.json"`, `PROJECT_ROOT = APP_ROOT`, `inside_project(path, root=None)` (resolves symlinks; the harness calls it with `root=statement_eval.PROJECT_ROOT`) |
| Modify | `positional_extract.py` | Public wrappers `read_document_lines` (plain lines, `words` passed through unchanged), `money_tokens_in_line`, `parse_amount_with_marker -> tuple[Decimal \| None, str \| None]`, `cr_dr_marker(word) -> bool`; add them to `__all__`; `AutoRowSource(parser, model_source)` step + `close()`; `extract_statement` and its sign loop untouched |
| Modify | `row_source.py` | Real `ModelRowSource` (lazy `model_extract` import inside `parse`/`build_model_row_source`; runtime/config/cancel/notify; `ModelFailure` → `UnsupportedStatementError`; `last_diagnostics`; two-start-failure disable; `close()`; unconfigured raise keeps "not configured"), `build_model_row_source` (the one home) |
| Modify | `pdf_import.py` | `PdfWorksheetThread`: model source + `_activity`/`_last_fraction` + close; `request_cancel` unchanged; `_default_row_source()`/`PDFImportThread` untouched |
| Modify | `statement_corpus.py` | `generate_corpus(root, specs, corpus_id)`; `make_spec`/`bank_truth`/`credit_truth`/`render_document`/`write_json` aliases; one `_LAYOUTS` entry `odd_headers` (`when`, `narrative`, `ref`, `money`, `running` at fixed x positions; `column_order`; `LAYOUT_COLUMNS` derived); 16-doc output byte-identical |
| Modify | `statement_eval.py` | `model`/`model_only` producers built in `main` around `--local-ai-config`; `--producer` default = geometry only; one cached source per producer, producers sequential, `try/finally` `getattr(source, "close", None)`; per-document `balance_mismatches` count + `lines_skipped`; `build_report` bar override for the challenge corpus (`reason` only then); census comparison appended to `--validate-corpus` (schema first, exit 0/2; `--synthetic` too); `--synthetic-challenge`; `model` block per D13 (schema, `reason`, check slugs, independent all-document census, `evaluated` via `corpus.id`, `decisive` via `_corpus_kind(corpus.root)`, `failed_expected_abstain` in the block builder); `SYNTHETIC_CORPUS_ID` import; `schema_version`/`evaluator` unchanged; report MD/JSON |
| Modify | `Changelog.md` | `[Unreleased]` "Local model extraction (experiment)" |
| Modify | `docs/statement_corpus.md` | Census formula and vocabulary, description rule for labels, the extended hand-off composition line, and the real-run decision record (section present; written in 3c) |
| Modify | `test/test_auto_row_source.py` | Chain order, model-only-on-abstention, `NO_TEXT_LAYER`, disabled unchanged, post-disable `MODEL_UNAVAILABLE`, `PdfWorksheetThread` wiring/stage messages/cancel/close, runtime restart (thread-wiring tests are 3b work) |
| Modify | `test/test_statement_eval.py` | `model`/`model_only` (with `auto`), `--producer` default and CLI errors, challenge flags, `--validate-corpus` census (appended output, exit 0/2, `--synthetic`), `model` block pass/fail/inconclusive + `reason` + check slugs, per-document fields (`balance_mismatches`, `lines_skipped`), bar rules (challenge override + real-corpus note), lifetime/sequentiality |
| Modify | `test/test_statement_corpus.py` | Helpers, 16-doc digest unchanged, challenge determinism, census/description rules, `odd_headers` entry |
| Modify | `test/test_row_source.py` | Configured/unconfigured `ModelRowSource`, "not configured" message, close, disable |
| Unchanged | `worksheet.py`, `import_worksheet_dialog.py`, `import_manager.py`, `import_run_log.py`, `parser_integration.py`, `import_rules.py`, `statement_templates.py`, `requirements.txt`, `packaging/*`, `docs/designs/*`, `_default_row_source()`, `PDFImportThread`, templates, `extract_statement` behaviour, `test_p1_import_correctness.py`, `test_import_rules_base_currency.py`, `test_parser_integration.py`, `test_worksheet.py`, `test_import_worksheet_dialog.py`, `test_import_manager_pdf_worksheet.py`, ledger schema, OFX/QFX | — |

### Phasing and checkpoints

Three cards, each with an implementer actor and a reviewer actor distinct from it
(`impl-slice3a`/`3b`/`3c`, `rev-slice3`, per the board workflow), gated in
order:

- **3a — Model runtime, selection contract, challenge corpus and harness.**
  Everything in Target Files except the `PdfWorksheetThread` wiring, the 3b
  app-path tests and the real-run section of `docs/local_model.md`: modules,
  wrappers, challenge corpus, `AutoRowSource` model step, harness
  `model`/`model_only` producers (with `auto`), `--validate-corpus` census,
  `model` block, fake runtime and tests. Checkpoint: model focused command
  green, 2b-1/2b-2 focused commands and both test gates green;
  `--synthetic --validate-corpus` 16/16 ok and `--synthetic-challenge
  --validate-corpus` 6/6 ok (census lines appended to the existing `Corpus
  valid:` line); the fake-runtime challenge report shows `evaluated: true,
  decisive: false, status: "pass", pass: true, census 6/6, value 5/5/5/5/0,
  bar.pass: null` with reason `"the challenge corpus is the model decision
  set"`; the 16-document harness regression keeps `bar.pass: true` and reports
  `model.evaluated: false`; no app-default change.
- **3b — App wiring and regression.** `PdfWorksheetThread` model source +
  stage messages + close; `config.LOCAL_AI_CONFIG_PATH` isolation for existing
  suites; CUJ 4–11 automated tests (chain, mixed run, unavailable, cancel,
  timeout/memory and the next-file fresh start, post-disable
  `MODEL_UNAVAILABLE`, over-cap `MODEL_UNRESOLVED`, re-import, profile-stable
  ids); the 16-document app-path regression with the model enabled (all 16
  PDFs through `PdfWorksheetThread`; same per-document states and producers as
  `auto`; `headerless_ambiguous` reported; `scanned_empty` abstains).
  Checkpoint: model focused + 2b-1/2b-2 focused + both test gates green; no
  child spawned for clean/scanned files; kill/cancel/close/restart tests; logs
  on the card.
- **3c — Real-model experiment and kill-criterion decision.** Owner supplies
  the two Qwen weights + runtime + manifests (outside the repo; `--no-mmap`
  recipe). Run `--validate-corpus` on the challenge corpus and (if available)
  the real corpus; run the challenge corpus with 4B then 7B
  (`--producer auto,model,model_only`); run the real corpus if labelled, with
  `--corpus <dir> --producer auto` first (pre-screen) and then `--corpus <dir>
  --producer deterministic,template,positional,auto,model,model_only`; reports
  outside the repo; record the `model` block results (census, checks, latency,
  cold start, `peak_total_mb`, value, `partial_geometry_docs`, `decisive`,
  `status`/`pass`/`reason`) and the kill-criterion verdict in
  `docs/local_model.md`, `docs/statement_corpus.md` and on the card; the real
  corpus `bar` block is reported as-is (unchanged 16-document thresholds,
  not gated for the model decision; `state_counts` is a synthetic expectation);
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
   `write_json` aliases and the `odd_headers` `_LAYOUTS` entry (columns `when`,
   `narrative`, `ref`, `money`, `running` at fixed x positions; `column_order`;
   `LAYOUT_COLUMNS` derives from `_LAYOUTS` — only `_LAYOUTS` is edited);
   `generate_synthetic_corpus` delegates. Acceptance: 16-doc corpus digest,
   counts and bytes unchanged (pinned test); no other corpus behaviour changed.
2. **`statement_challenge.py`** — six specs per D12/Component 5 (26 rows; one
   document with `expected_outcome: "abstain"`; dated summary lines in docs 1–2;
   `odd_headers` layout for doc 3; title/header line counts pinned; headerless
   docs `header=()` + `row_texts`); `generate_challenge_corpus`; two generations
   byte-identical. Acceptance: `load_corpus` validates; `validate_corpus`
   returns `[]`; `auto` (no model) abstains on all six; the harness derives
   `expected_abstain_docs == 1` (no manifest key); labels match truth;
   `--synthetic-challenge --validate-corpus` exits 0 with 6/6 app-census ok
   (and `--synthetic --validate-corpus` 16/16 ok); `docs/statement_corpus.md`
   gains the census formula/vocabulary, the description rule, the composition
   line and the real-run decision-record section.
3. **`positional_extract` wrappers and `AutoRowSource` step** — public
   `read_document_lines` (plain lines; `words` passed through unchanged),
   `money_tokens_in_line`, `parse_amount_with_marker` (tuple return),
   `cr_dr_marker`; add the four to `__all__`; `AutoRowSource(parser,
   model_source)` + `close()`; no change to `extract_statement` or the sign
   loop. Acceptance: existing positional/template/auto behaviour identical
   (2b-1 focused and gates green); wrapper unit tests; import order
   (`positional_extract, row_source, model_extract`) works; model step covered
   in item 10.
4. **`config.py` + `model_runtime.py` config/manifest/weights** —
   `LOCAL_AI_CONFIG_PATH`, `PROJECT_ROOT = APP_ROOT`, `inside_project(path,
   root=None)`; `load_local_model_config` (reads `config.LOCAL_AI_CONFIG_PATH`
   through the module attribute; absent/disabled/unparseable/malformed/in-repo
   **config** → `None` + log; enabled → typed config whose command carries
   `{host}`, `{port}`, `{weights}`); manifest validation (fields,
   `commercial_ok`, `size_bytes`, `context_tokens >= max_output_tokens +
   ceil(max_prompt_chars / 3)` ≈ 24,096); streamed SHA-256; in-repo
   **weights/manifest** → `MODEL_UNAVAILABLE`; `ModelFailure` and the six
   codes/messages defined here. Acceptance: unit tests for every rejection path
   (missing, disabled, bad JSON, missing placeholder, bad schema, in-repo
   config → `None`; `commercial_ok` false, hash mismatch, size mismatch, missing
   weights, bad manifest, in-repo weights/manifest, `context_tokens` below the
   bound → `MODEL_UNAVAILABLE`) and the valid path with a temp file.
5. **`model_runtime.py` child runtime** — state machine; spawn with
   `CREATE_NEW_PROCESS_GROUP | config._NO_WINDOW`; Job Object with
   `KILL_ON_JOB_CLOSE` + `JOB_OBJECT_LIMIT_JOB_MEMORY`; readiness `/v1/models`
   over `http.client`; bind-scope probe (accepted non-loopback probe → kill +
   `MODEL_UNAVAILABLE`; refused probe = pass); chat with JSON-mode fallback;
   single 300 s request timer; cancel poll; 0.2 s private-commit + working-set
   sampler (`peak_total_mb`, kill at ceiling); kill tree; close/atexit;
   non-Windows fallback. Acceptance: fake child tests: start + chat; not ready
   → `MODEL_UNAVAILABLE`; `0.0.0.0` bind → probe accepts → `MODEL_UNAVAILABLE`;
   redirecting fake never followed; `HTTP_PROXY`/`http_proxy` does not reach a
   proxy; slow → `MODEL_TIMEOUT`; memory limit/hog → `MODEL_MEMORY`; cancel →
   `MODEL_CANCELLED`; crash mid-request → `MODEL_UNAVAILABLE`; HTTP 400/413 →
   `MODEL_UNRESOLVED`; JSON-mode 400 → retried without and `constrained:
   false`; restart after kill works; two consecutive start failures disable;
   no orphan; close kills; unmeasurable RSS → unavailable; parent killed
   abruptly → Job Object kills the child; non-Windows platform flag: no Job
   Object/sampler, `terminate()`/`atexit`; `ModelFailure.detail` contains no
   HTTP body.
6. **`model_extract.py` prompt and `parse_reply`** — one request per document;
   caps `max_lines` 150 / `max_prompt_chars` 60,000 measured on the rendered
   `DOCUMENT LINES:` payload; over-cap → `MODEL_UNRESOLVED` before sending;
   base-26 line ids over the document; prompt rendered from `line["words"]`
   with the role contract and a worked example (no digits); whole-reply retry
   for digit/unparseable JSON; per-entry `MODEL_ROW_INVALID`; document-level
   first-wins validation lines; token list = `line["words"]`; `Reading <file>
   with the local model…` emitted before the request. Acceptance:
   table-driven tests for every rejection and valid shape; a reply with a digit
   fails after one retry; one sloppy entry costs that entry only; a second
   `total` is dropped; a 151-line document and a > 60,000-char payload abstain
   before any request.
7. **`model_extract.py` `resolve_selection`** — description span (between last
   `D` and first `A`/`B`, excluding CR/DR markers; empty span →
   `UNMATCHED_LINE`); continuation words; amount text = one money-shaped `A` +
   adjacent CR/DR words (via `cr_dr_marker`); `B` ≤ one money token; A-run rule
   → `MODEL_ROW_INVALID` (structural), `AMOUNT_UNPARSEABLE` only when the
   money-shaped token's parsed `Decimal` is `None`; date order evidence/hint
   (D3 tuples; dotted evidence; conflicting evidence → `MODEL_OUTPUT`);
   date/amount/balance parsing; `ZERO_AMOUNT`; `UNSUPPORTED_CREDIT_ROW`;
   opening/closing/total; account type, sign rule, currency (helper abstentions
   → `ModelFailure("MODEL_UNRESOLVED")`); balance chain; sign-loop equivalence
   test against `extract_statement`; oracle; census `census_candidates(
   document_lines)` (no title-area clause); timing/memory diagnostics;
   `producer: "model"`; no fingerprint or identity fields. Acceptance: unit
   tests per path including `"20.00 980.00"` as two `A` words (not a value),
   DR/CR marker as `I` and as `A` (same signed amount), `11/05/2025` under each
   order, dotted `11.05.2025` → 11 May, contradicted hint ignored, conflicting
   evidence → `MODEL_OUTPUT`, description span with a reference column, wrapped
   continuation, balance-chain Ready/mismatch, statement_total
   Unverified/mismatch, no-oracle Unverified, shortfall, zero rows →
   `MODEL_UNRESOLVED`; census excludes dated summary lines and `TOTAL FITNESS
   05/11/2025 20.00` stays a candidate; sign-loop equivalence test.
8. **`row_source.ModelRowSource` + `build_model_row_source`** — lazy
   `model_extract` import inside `parse`/`build_model_row_source`; unconfigured
   → `RowSourceNotConfigured` (message keeps "not configured"); configured →
   `extract_with_model`; `ModelFailure` → `UnsupportedStatementError(message,
   code=code)`; `last_diagnostics` set; two consecutive start failures set
   `disabled` and later `parse()` raises `MODEL_UNAVAILABLE` without spawning;
   `close()`; lazy start; `build_model_row_source` lives **only** in
   `row_source.py`. Acceptance: `test_row_source.py` keeps the placeholder
   contract (including the "not configured" match); configured/unconfigured/
   close/disable tests; `build_row_source("model")` unchanged.
9. **Fingerprint profile test (no fingerprint-module edit)** — host
   `test/test_model_extract.py`; no edit to `parser_integration.py` or
   `import_rules.py`. Acceptance: two scripted model profiles that select the
   same row lines and the same `D`/`A` words with different role letters inside
   the description span produce identical id sets under the existing formula;
   a profile selecting different `D`/`A` words gives a different id (R4);
   non-model ids unchanged (existing pinned tests stay green).
10. **`AutoRowSource` model step + harness** — `AutoRowSource` step/`close`;
    `--producer` omitted = geometry producers only; registry built in `main`
    as `{**PRODUCERS, "model": ..., "model_only": ...}`; `--producer`
    validation checks the union; `model`/`model_only` without
    `--local-ai-config` → exit 3 (message lists the union); config loading to
    `None`/invalid → exit 2 with a clear message; one cached source per
    producer, producers sequential, `try/finally` `getattr(source, "close",
    None)`; per-document `balance_mismatches` count and `lines_skipped`; bar
    override in `build_report` for the challenge corpus (`reason` only then);
    `--synthetic-challenge`; census comparison appended to `--validate-corpus`
    (schema first, exit 0/2; `--synthetic` branch too); `model` block per D13
    (schema incl. `reason`/`corpus_id`/`model`; check slugs;
    `failed_expected_abstain` in the block builder; census independent of
    outcome; `evaluated` via `corpus.id != SYNTHETIC_CORPUS_ID`; `decisive` via
    `_corpus_kind(corpus.root)`; `value` rules; `SYNTHETIC_CORPUS_ID` import;
    `schema_version`/`evaluator` unchanged). Acceptance: `--validate-corpus`
    16/16 and 6/6 ok; fake-runtime challenge run is `status: "pass"`, 26/26
    correct, `Ready` 12 / `Unverified` 14 / `Cannot post` 0, shortfall 0,
    census 6/6, `value` 5/5/5/5/0, `bar.pass: null` with the challenge reason;
    scripted failing runs: digit reply → `MODEL_OUTPUT`/abstention_unexpected →
    fail; malformed JSON after retry → fail; sloppy entry →
    `MODEL_ROW_INVALID`/shortfall → fail; omitted row → shortfall > budget →
    fail; wrong amount on a card doc → silent-wrong → fail; wrong amount on a
    balance-chain doc → balance mismatch → `balance_mismatches == 0` fails (the
    row is `Needs a check`); slow → `MODEL_TIMEOUT` → fail; hog → `MODEL_MEMORY`
    → fail; crash → `MODEL_UNAVAILABLE` → fail; over-cap document → a separate
    one-document labelled fixture → `MODEL_UNRESOLVED` → `abstention_unexpected`
    → fail; census fixture with a wrong `expected_candidates` → exit 2 and
    `inconclusive` with the census reason; empty `auto_abstained_expected_rows_docs`
    → `inconclusive`; non-synthetic run without `auto` → `inconclusive` ("auto
    producer not run"); challenge run without `auto` → auto value fields
    `null`; 16-doc run `bar.pass: true`, `model.evaluated: false`; one child
    for N documents, closed after the run; producers run one at a time.
11. **Fake runtime helper** — `test/fake_model_runtime.py` per the Target Files.
    Acceptance: used by the tests above; deterministic; modes selectable.
12. **3a verification and submit** — model focused command + 2b-1/2b-2 focused
    commands + both test gates; logs and reports under `_gate_tmp/slice3a/`;
    card report; submit with tests and artifacts.

#### Card 3b

13. **`PdfWorksheetThread` wiring** — build the model source when the default
    row source is built; stage messages (`Checking local model…` in
    `ModelRowSource.parse`, `Loading local model…` in `ModelRuntime.start()`,
    `Reading <file> with the local model…` in `extract_with_model`) on the
    existing signal; `_activity(message)` and `_last_fraction`; `finally:
    close()`; `request_cancel` unchanged (the model source reads
    `self._cancelled` through its `cancel` callable); `_default_row_source()`
    and `PDFImportThread` untouched; existing suites isolate the default config
    path (conftest autouse fixture → non-existent temp path, or explicit
    `model_source`). Acceptance: no config → identical to 2b-2 (existing tests
    unchanged); enabled → `AutoRowSource` carries the model source;
    clean/scanned never spawn the child; cancel kills within ~0.3 s; stage
    messages observed; close kills; no orphan.
14. **App-path tests (CUJ 4–11)** — with a fake runtime config in a temp path
    (monkeypatched `config.PROJECT_ROOT`/`config.LOCAL_AI_CONFIG_PATH`):
    headerless bank → model rows `Ready` with balance chain; odd headers →
    model rows; wrapped card → joined descriptions `Unverified`; cr_dr →
    `Unverified`; expected-abstain letter → `MODEL_UNRESOLVED` file error, zero
    rows; over-cap document → `MODEL_UNRESOLVED` file error, zero rows, no
    request sent; mixed run (model + deterministic + `NO_TEXT_LAYER` +
    template); unavailable/timeout/memory/cancel → one message, zero rows,
    nothing posted; next file after a timeout gets a fresh child; two
    consecutive start failures → later model-needing files get
    `MODEL_UNAVAILABLE`; re-import → `Already imported`; profile-stable ids.
    Acceptance: assertions on rows, states, coverage strings, file errors,
    posted lines; post guard exercised where relevant.
15. **16-document regression with the model enabled** — 3a: harness run
    (`--synthetic --producer deterministic,template,positional,auto,model
    --local-ai-config <fake cfg> --md <tmp>/report.md --json <tmp>/report.json`)
    → `bar.pass: true`, `model.evaluated: false`, model rows identical to `auto`
    where `auto` resolves, `scanned_empty` → `NO_TEXT_LAYER`,
    `headerless_ambiguous` reported, deterministic baseline unchanged. 3b: the
    existing 2b-2 app-path regression re-run with the fake runtime configured
    (all 16 PDFs through `PdfWorksheetThread`), asserting the same
    per-document states and producers as `auto`. Acceptance: test + run
    evidence.
16. **3b verification and submit** — model focused + 2b-1/2b-2 focused + both
    test gates; logs under `_gate_tmp/slice3b/`; CUJ mapping; submit.

#### Card 3c

17. **Real model setup (owner-assisted)** — place the two Qwen GGUF weights
    and the runtime (`llama-server --no-mmap` or compatible) outside the repo;
    create manifests (`id`, `family`, `revision`, `quantisation`, `sha256`,
    `size_bytes`, `license_spdx: Apache-2.0`, `commercial_ok: true`,
    `context_tokens` ≥ the bound); `local_ai.json` per Component 1; verify the
    manifests/hashes (the first model run verifies the weights). Acceptance:
    `verify_manifest_and_weights` passes; the config is outside the repo;
    recorded in the card report (no weights in the repo).
18. **Real-model challenge run** — 4B first, then 7B:
    `--synthetic-challenge --validate-corpus`, then `--synthetic-challenge
    --producer auto,model,model_only --local-ai-config <cfg>`; reports outside
    the repo; record the `model` block (census, checks, latency median/max,
    cold start, `peak_total_mb`, value, `partial_geometry_docs`, status, pass,
    decisive, reason) and per-document outcomes for both. Acceptance: reports
    attached; both `decisive: false`; any check failure recorded as a failed
    feasibility run.
19. **Real-corpus run (decisive, if corpus available)** — `--corpus <dir>
    --validate-corpus`; `--corpus <dir> --producer auto`; then `--corpus <dir>
    --producer deterministic,template,positional,auto,model,model_only
    --local-ai-config <cfg>`; record the bar block as reported (unchanged
    16-document thresholds; not gated for the model decision; `state_counts` is
    a synthetic-corpus expectation); `model` block `decisive: true`; record
    per-document outcomes, `value` set, `partial_geometry_docs`, latency/RSS,
    status and pass/fail; confirm the labelled corpus includes ≥ 1 statement
    from a layout with no shipped template (`expected_outcome: "rows"`).
    Acceptance: report attached; decision recorded in `docs/local_model.md`,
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
corpus is not the 16-document bar corpus
(`evaluated = ("model" in producers and corpus.id != SYNTHETIC_CORPUS_ID)`).
`decisive = _corpus_kind(corpus.root) == "non_synthetic"`: true only on the
labelled real corpus; false on the challenge corpus. The block's census is an
independent all-document comparison (`census_candidates(read_document_lines(
pdf))` against `labels.expected_candidates`; `checked` = number of documents);
`census.mismatched > 0` makes the run `inconclusive` with `pass: null` and a
census reason, not failed; `--validate-corpus` must reconcile first. A
non-synthetic run without `auto` → `inconclusive`, reason "auto producer not
run"; a challenge run without `auto` leaves the `auto`-based value fields
`null`. `reason` is set on `inconclusive`/`not_evaluated` only. `pass =
all(checks)` when evaluated and not inconclusive; `pass: null` otherwise.
`schema_version` stays 1 and `evaluator` stays `"statement_eval/1"`.

| # | Check (slug) | Threshold | Challenge | Real (decisive) |
|---|---|---|---|---|
| 1 | `silent_wrong_rows` | 0 | required | required |
| 2 | `row_accuracy` | ≥ 0.95 | required | required |
| 3 | `abstention_unexpected` | 0 | required | required |
| 4 | `abstention_ok` | == `expected_abstain_docs` | required | required |
| 5 | `failed_expected_abstain` | 0 | required | required |
| 6 | `shortfall` | ≤ `floor(0.02 × L)` (L = label rows over expected-rows docs) and 0 on balance-chain docs | required (budget 0; 26 rows) | required (budget `floor(0.02 × L)`) |
| 7 | `cannot_post` | 0 | required (challenge: `Ready` 12 / `Unverified` 14 / `Cannot post` 0 — challenge-only) | required |
| 8 | `balance_mismatches` | 0 on balance-chain docs (label `oracle == "balance_chain"`) | required | required |
| 9 | `forbidden_codes` | none of `ORACLE_MISMATCH`, `CURRENCY_MISMATCH`, `PARSE_ERROR` (not `CENSUS_MISMATCH` — D6) | required | required |
| 10 | `max_chat_s` | ≤ 120 s challenge; ≤ 300 s real (≤ 100 rows / 3 pages) | required | required |
| 11 | `cold_start_s` | ≤ 90 s (first model document's `hash_s + startup_s`) | required | required |
| 12 | `memory` | `peak_total_mb` ≤ 8192 and no `MODEL_MEMORY` kill | required | required |
| 13 | `value` | challenge 5/5 expected-rows docs resolved; real `auto_abstained_expected_rows_docs` ≥ 1 and `model_resolved_docs` ≥ 1; `inconclusive` if the set is empty | required | required |

Reported metrics, not checks: `silent_wrong_docs`, `recall`, `precision`,
`median_chat_s`, `partial_geometry_docs`, `balance_mismatches` over all
documents. Metadata: `census`, `decisive`, `status`, `reason`, `corpus_id`,
`model`. The challenge state counts are a challenge-corpus expectation only.
Documents over the 150-line / 60,000-char cap raise `MODEL_UNRESOLVED` before
any request, are excluded from the latency expectation only, and where such a
document is labelled `expected_outcome: "rows"` it counts as an unexpected
abstention and fails (`abstention_unexpected`, `value`); the fail case is a
separate one-document labelled fixture in `test_statement_challenge.py`. On a
non-synthetic corpus the `bar` block keeps the unchanged 16-document thresholds
and is reported, not gated, for the model decision (`state_counts` is a
synthetic-corpus expectation). A failed check on the real corpus is a
legitimate result: the model is not enabled (stays off or is removed), and the
report records the failing check. The challenge pass alone never enables the
model; a missing real corpus leaves the decision deferred, not passed.

#### Commands and expected evidence

- **Census pre-screen** (3a/3c): `python statement_eval.py --synthetic
  --validate-corpus` → exit 0; the output keeps the existing `Corpus valid:
  <corpus_id> — N documents, digest <digest>` line and appends per document
  `id: app=N expected=M ok|MISMATCH` and a summary `census 16/16 ok` (16/16
  expected; `headerless_ambiguous` label 3; `scanned_empty` 0/0). `python
  statement_eval.py --synthetic-challenge --validate-corpus` → exit 0, `census
  6/6 ok`. `python statement_eval.py --corpus <real> --validate-corpus` → exit
  0 when every real document's app census equals its label, exit 2 with the
  mismatching documents otherwise (schema validation still runs first; reconcile
  the label or the vocabulary before the decisive run). A text-less PDF reports
  `0/0 ok` without error.
- **Fake-runtime challenge run** (3a, no weights):
  `python statement_eval.py --synthetic-challenge --producer
  auto,model,model_only --local-ai-config <fake cfg> --md <tmp>/report.md
  --json <tmp>/report.json`
  Expected: exit 0; `model` block `evaluated: true`, `decisive: false`,
  `status: "pass"`, `pass: true`, `reason: null`, `census: {checked: 6, ok: 6,
  mismatched: 0}`, `value: {expected_rows_docs: 5, expected_rows_docs_resolved:
  5, auto_abstained_expected_rows_docs: 5, model_resolved_docs: 5,
  partial_geometry_docs: 0}`, `bar.pass: null` with reason `"the challenge
  corpus is the model decision set"`; `auto` abstains on all six (its own
  producer row); per-doc for `model`: `challenge_headerless_bank` 6/6 correct,
  `Ready` 6, `balance_chain`; `challenge_odd_headers` 6/6, `Ready` 6,
  `balance_chain`; `challenge_headerless_card` 5/5, `Unverified` 5;
  `challenge_wrapped_card` 4/4 with joined descriptions, `Unverified` 4;
  `challenge_cr_dr_bank` 5/5, `Unverified` 5; `challenge_expected_abstain`
  abstained (`MODEL_UNRESOLVED`, zero rows); totals: 26 label rows, 26
  extracted/paired/correct, `row_accuracy`/`recall`/`precision` 1.0,
  `silent_wrong_rows` 0, shortfall 0, `abstention_ok` 1,
  `abstention_unexpected` 0, `failed_expected_abstain` 0, value 5/5/5/5/0;
  `model_only` row: 26/26 correct (doc 6 abstains).
- **Fake-runtime failing modes** (3a tests): digit reply → retry then
  `MODEL_OUTPUT` → `abstention_unexpected` → fail; malformed JSON → same;
  sloppy entry → `MODEL_ROW_INVALID` + shortfall > budget → fail; omitted row →
  shortfall > budget → fail; wrong amount on a card doc → silent-wrong → fail;
  wrong amount on a balance-chain doc → balance mismatch → `balance_mismatches
  == 0` fails (the row is `Needs a check`); slow → `MODEL_TIMEOUT` → fail; hog
  → `MODEL_MEMORY` → fail; crash → `MODEL_UNAVAILABLE` → fail; over-cap
  document (separate one-document labelled fixture) → `MODEL_UNRESOLVED` →
  `abstention_unexpected`/`value` fail; redirecting/`0.0.0.0`/proxy settings →
  never followed/reached, bind probe accepts a `0.0.0.0` bind and the parent
  kills it; census fixture with a wrong `expected_candidates` →
  `--validate-corpus` exits 2 and the block is `inconclusive`; empty
  `auto_abstained_expected_rows_docs` → `inconclusive`; real run without `auto`
  → `inconclusive` ("auto producer not run"); challenge run without `auto` →
  auto value fields `null`.
- **16-document regression** (3a harness, 3b app path): `python statement_eval.py
  --synthetic --producer deterministic,template,positional,auto,model
  --local-ai-config <fake cfg> --md <tmp>/report.md --json <tmp>/report.json`
  → `bar.pass: true` unchanged for template/positional/auto; `model` block
  `evaluated: false`; model rows identical to `auto` where `auto` resolves;
  `scanned_empty` → `NO_TEXT_LAYER`; `headerless_ambiguous` reported (not
  gated); deterministic baseline unchanged (6 attempted, 18 label rows, 15
  extracted/paired, 13 correct, 2 silent-wrong, `ORACLE_MISMATCH` 1, census 2
  ok / 4 unknown, `Ready` 6 / `Unverified` 9). The 3b app-path regression runs
  the same 16 PDFs through `PdfWorksheetThread` with the fake runtime
  configured and asserts the same per-document states and producers as `auto`.
- **Real-model challenge + real-corpus runs** (3c): as items 18–19, reports
  outside the repo; the `model` block values and per-document outcomes recorded
  on the card; the decision written in `docs/local_model.md`; the real-corpus
  decision also in `docs/statement_corpus.md`; the real-corpus `bar` block
  recorded as reported (unchanged thresholds; not gated for the model
  decision).
- **Tests:** model focused command (Component 7), 2b-1 focused (11 files) and
  2b-2 focused (5 files) unchanged and green (see the Slice 2 design
  Verification Plan and `slice2_handoff_summary.md`), both test gates with
  `python -m pytest`: `python -m pytest test -q --ignore=test/ui` and `python
  -m pytest test/ui -q`; the sandbox workaround is the Slice 2 one
  (`TMP/TEMP=_gate_tmp/s1tmp`, `PYTHONPATH=_gate_tmp/compat`,
  `QT_QPA_PLATFORM=offscreen`, `QT_API=pyside6`; see
  `slice2_handoff_summary.md`); harness CLI runs with TMP/TEMP unset — both
  `--synthetic` and `--synthetic-challenge` use the auto temp dir; test logs
  and reports live under `_gate_tmp/slice3a/` or `_gate_tmp/slice3b/`.
- **Reviewer checks (independent):** re-run the focused commands and both test
  gates; run `--validate-corpus` (16-document 16/16, challenge 6/6, and real)
  and the fake-runtime challenge and regression runs; verify the `model` block
  numbers, the check slugs, `status`/`pass`/`reason`/`inconclusive` rules and
  the bar rules (challenge override; real-corpus reported-not-gated note);
  verify the digit-free invariant, the one-request caps and the per-entry drop
  behaviour; verify the A-run rule (`"20.00 980.00"`), the description span
  with a reference column, the CR/DR marker with its role letter `I` and `A`
  (same signed amount), the date-order tuples, the dotted date and conflicting
  evidence, the census predicate (summary phrases, bare `total`, `TOTAL
  FITNESS` stays a candidate), and the two-profile id stability under the
  unchanged fingerprint formula; verify the transport tests (`HTTP_PROXY`,
  redirecting fake, `0.0.0.0` bind probe accepts and the parent kills, refused
  probe passes), the Job Object parent-kill and memory-limit tests, the
  sampler/`peak_total_mb`, the state machine restart and the two-start-failure
  disable; verify no child for clean/scanned files and none left after a run;
  verify no app-default change when disabled (2b-2 tests); verify no
  weights/statement text in the repo or reports; verify the sign-loop
  equivalence test and the log-privacy `caplog` test; verify the test-isolation
  convention (existing suites unaffected by a real `STATE_DIR` config); for
  3c, re-check the recorded real-run numbers against the attached reports and
  the decision record.
- **Board workflow:** cards 3a → 3b → 3c; each card has an implementer actor
  (`impl-slice3a`/`3b`/`3c`) and a reviewer actor (`rev-slice3`) distinct from
  it; the implementer claims, implements, runs, submits with `--test` and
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
| 7 — Re-audit (one allowed) | fresh design critic, structural, style | `slice3_critic_reaudit_report.md` | complete; encoding and most fixes verified; 1 Blocker (census), Majors, Nits — carried to Stage 8 |
| 8 — Intermediate Zoom Out | zoom-out Goldfish | `slice3_intermediate_zoom_out_report.md` | complete; Blocker Z1 (proportion); Z2–Z8 trims/gaps; Z9–Z13 Nits |
| 8 — Resolution | Elephant (owner: apply the trims) | `slice3_stage8_resolution.md` | complete: anchor cut, one request per document under hard caps, single model-independent census, Windows-only runtime guards with Job Object memory limit and `peak_total_mb`, `auto` in model runs, hand-off composition line, local fixes, plan gaps, Nits |
| 9 — Implementation Readiness | implementation readiness, codebase details, style | `slice3_implementation_readiness_report.md` | complete; 1 Blocker (census predicate vs the 16-document corpus), 20 consolidated Majors (seams, bar override, `_corpus_kind`, `inside_project`/`APP_ROOT`, in-repo under `tmp_path`, test isolation, `--producer` default, lifetime, import cycle, `odd_headers` layout, probe direction, log-privacy test, over-cap, item 15, in-repo outcomes, derived `expected_abstain_docs`, `--validate-corpus` output, `balance_mismatches` gating, seam details), Nits |
| 9 — Resolution | Elephant (owner: resolve with agent) | `slice3_stage9_resolution.md` | complete: D6 title-area clause dropped (census agrees with the 16-document labels and the challenge corpus; 16/16 and 6/6 expected); block schema/`reason`/check slugs; independent all-document census; per-document `balance_mismatches` count + `lines_skipped`; `build_report` bar override and real-corpus reported-not-gated note; `decisive`/`evaluated` via `_corpus_kind(corpus.root)` and `SYNTHETIC_CORPUS_ID`; `PROJECT_ROOT = APP_ROOT` + `inside_project(path, root=None)`; in-repo config vs weights/manifest outcomes; `tmp_path` test isolation + `PdfWorksheetThread` config isolation; `--producer` default; factory-cached source + `try/finally` `getattr(close)`; lazy `model_extract` import; `odd_headers` layout spec; probe direction; log-privacy test; over-cap fixture and rule; item 15 split; `--validate-corpus` appended output; derived `expected_abstain_docs`; reported-vs-checked `balance_mismatches`; seam details; Nits |

**Reviewer identities and process.** Stages 5, 7, 8 and 9 used fresh, read-only
Goldfish reviewers (the one allowed Stage 7 re-audit used a fresh design critic,
structural and style reviewer); Stage 6 used a fresh comprehension reviewer
reading the design only. The review reports are consolidated by the Elephant in
the current thread; the raw reviewer reports are preserved in the conversation
record. The Stage 7 re-audit cap is used; Stage 9 findings were resolved by the
Elephant (see `slice3_stage9_resolution.md`) and the document is presented for
the finalisation gate.

**Accepted conventions.** The Alternatives section is a two-column table
(26 rows A–Z) rather than one H3 per alternative (the Slice 2 form) — accepted
as a convention for this document; the Verification Plan uses H4 subsections
where Slice 2 uses a flat list — accepted as a refinement. The Stage 8 trims
supersede the earlier anchor, block-protocol and `--check-census` designs: D7
is now "fingerprint unchanged", D5 is one request per document under hard
caps, and the census comparison lives in the existing `--validate-corpus`.

**Current state (2026-12-26).** The document is clean UTF-8 and carries the
Stage 5–9 resolutions; the finalisation gate is pending.
