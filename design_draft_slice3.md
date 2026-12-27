# Local Model Extraction

*   **Author:** DRJKCT
*   **Status:** Draft
*   **Date:** 2026-12-26

--------------------------------------------------------------------------------

## Overview

Slice 3 is the local-AI brief's **model experiment** (lines 260–261): "One
Apache-2.0 model family, child process, span-selection output, user-supplied
weights, off by default, written kill criterion." Slices 0–2 already built the
parts a model needs: the injectable `RowSource` seam with its `PageText` /
`SourceSpan` layer and the absent-by-default `ModelRowSource` placeholder
(Slice 0), the pre-write worksheet that stages, validates and reviews every row
before posting (Slice 1), and the measurement substrate — a labelled corpus, an
evaluation harness, a closed failure taxonomy, the positional engine, seven
declarative templates and the automatic chain (Slice 2).

The brief's product correction says the model is the general PDF extraction
path for arbitrary bank and credit-card statements; templates and positional
extraction are an optimisation for formats that repeat. Slice 2 measured the
geometry layer on sixteen synthetic formats and it resolves all of the
expected-rows documents, but it also **abstains by design** on layouts it cannot
resolve (`headerless_ambiguous` → `LAYOUT_UNRESOLVED`, `scanned_empty` →
`NO_TEXT_LAYER`). There is no measured general path yet. Slice 3 asks whether a
local 3–8B Apache-2.0 model, run locally in a child process, can extract
statements the deterministic layer cannot resolve — while selecting source text
only and leaving every digit to the application.

What the experiment does:

- **Selects, never writes.** The model returns row/line selections and role
  labels over source text the application already extracted; the application
  resolves them to characters and parses every date, amount and balance with its
  existing money code. Model output contains no digits (ids and roles are
  letter-coded), which is a testable invariant. Model output never participates
  in the import fingerprint, merchant identity, categories, currency or totals.
- **Sits behind the existing seam, last in the chain.** `ModelRowSource`
  replaces the placeholder for configured runs and is tried only after the bank
  parsers, templates and positional engine have not produced rows; rows still go
  through the Slice 1 worksheet, the single posting path and the run log.
- **Runs only when the user sets it up.** User-supplied weights and a
  user-supplied local runtime; no weights, downloads or inference runtime in the
  base install; no new required dependency; off by default (absent configuration
  means today's behaviour byte for byte).
- **Has a written kill criterion.** Pre-registered before the experiment runs,
  measured on a new synthetic *challenge corpus* of layouts the geometry layer
  abstains on or misparses, and — decisively — on the labelled private real
  corpus from the Slice 2 hand-off (D15). The model ships only if it meets the
  bar on real documents; otherwise it stays off or is removed, and the result is
  recorded.
- **Stays local.** The runtime is a child process on this machine (loopback or
  stdio); no statement text leaves the machine; the child is started on demand,
  never at app startup, with a request timeout, a kill switch and a hard RSS
  ceiling; failure is one user-visible message, zero rows and an abstention.

Out of scope: the model in the base install; model-authored money, identity or
categories; model confidence percentages; auto-apply; new top-level screens;
scanned/image-only PDFs (no OCR; `NO_TEXT_LAYER` remains an abstention); SMB
invoices and receipts; projections; the phone route (brief open question; the
desktop experiment comes first, the phone path is weighed in Alternatives).

### What the challenge corpus can and cannot prove

Like the Slice 2 synthetic corpus, a synthetic challenge set proves plumbing,
metric definitions, the digit-free output invariant, abstention and the kill
criterion's arithmetic on layouts the geometry layer is known to miss. It cannot
prove accuracy on real statements: the model, the prompts and the fixtures are
written by the same team. The decisive run of the kill criterion is on the
labelled private real corpus (D15), which is the owner's hand-off and not in the
repository. If that corpus is not available when the experiment runs, the
synthetic run is a regression and feasibility gate only, the model stays off,
and the decision is recorded as deferred rather than passed.

## The Problem

- **The geometry layer is not the general path.** The brief's owner correction
  (lines 121–138) says a product cannot carry one parser per bank, and the
  positional engine plus templates are an optimisation on top of a substrate,
  not a commercial answer for arbitrary layouts. Slice 2's chain is correct for
  the formats it knows; on layouts it does not recognise it abstains. Nothing
  yet extracts a statement the geometry layer cannot read.
- **Model-produced money is unsafe.** A model that emits `"1,234.56"` is
  producing a figure; every later check then verifies a number the model typed.
  Row identity is pinned to file key, date, the description's first 40
  characters, amount and occurrence; model-authored or model-cleaned
  descriptions would make the same PDF fingerprint differently after a model
  change and post twice. The safe contract is selection of source spans, with
  the app reading the characters and parsing the digits.
- **The runtime, packaging and licences are unproven.** The requirements file is
  hash-pinned for Python 3.14 on Windows and contains no inference runtime; no
  cp314 wheel is verified; the supply-chain audit covers packages only, so a
  sidecar and weights are invisible to it. The base install must stay model-free
  and fully functional, and a 7–8B Q4 model on the 16 GB iGPU floor is minutes
  per 15-page statement, so the import modal's seconds-scale assumption cannot
  carry it.
- **The kill criterion does not exist yet.** The brief says the desktop model is
  "revisit[ed] only with measurements and a kill criterion"; without a number
  chosen in advance an experiment cannot say whether it succeeded or failed.
- **The real corpus is not yet available.** The brief requires a failure
  taxonomy on real documents before a model benchmark; the Slice 2 hand-off
  (D15) is pending, so this design must separate what the synthetic challenge
  set proves from what only the real corpus can decide.
- **Absent-first is a hard requirement.** Every degraded state has exactly one
  user-visible message; a missing runtime, missing weights, a failed hash check,
  an out-of-memory kill or a timeout all end in one message and zero rows, and
  the app without a model behaves exactly as it does today.

## Behaviour Deltas

| Surface | Without a local model (default: no `local_ai.json`) | With a valid local model enabled |
|---|---|---|
| App startup / idle | Unchanged; no runtime spawned, no weights read, no config required | Unchanged; the config is read when a worksheet parse starts and the child is spawned only when a file reaches the model step |
| Automatic chain | deterministic → template → positional → abstain (`LAYOUT_UNRESOLVED`) | deterministic → template → positional → **model** → abstain; the model runs only when the three earlier steps yield no rows and the PDF has text; rows from an earlier step are never overridden; `NO_TEXT_LAYER` never reaches the model |
| Rows, states, coverage, totals, posting | Unchanged | Model rows are staged exactly like positional rows: `Ready` only with a verified `balance_chain`; `statement_total` rows `Unverified` (mismatch → every postable row `Cannot post`); `cr_dr`/`credit_card_charges`/no-oracle rows `Unverified`; census shortfall and incomplete coverage as today; currency guard as today; the same single writer, dialog, run log and states — no worksheet behaviour change |
| Import fingerprint | `file_key::date::desc[:40]::amount::occurrence` | For rows carrying an app-derived `identity_anchor`: `file_key::date::anchor::amount::occurrence` (description not in the id); non-model rows unchanged |
| File errors / messages | `Unrecognised statement layout. The PDF was not imported.` (model disabled), `This PDF has no readable text; it may be a scanned image. Nothing was imported.` | Model codes `MODEL_UNAVAILABLE`, `MODEL_TIMEOUT`, `MODEL_MEMORY`, `MODEL_OUTPUT`, `MODEL_UNRESOLVED`, `MODEL_CANCELLED`, each with exactly one message, zero rows, nothing posted; `NO_TEXT_LAYER` unchanged |
| Import progress / cancel | `Parsing <file>...`; Cancel stops between files | When the model step runs: one extra activity message `Reading <file> with the local model...`; Cancel kills the child and stops the run; the existing dialog is the only surface |
| Harness | producers deterministic, template, positional, auto; 16-document corpus; 2b-2 bar | Adds the `model` producer (auto chain with the model step), the challenge corpus (`--synthetic-challenge`), `--local-ai-config`, the `model` decision block in report JSON/MD; the 2b-2 `bar` block and `BAR_APPLIES_TO` are unchanged |
| Config / artifacts | No `local_ai.json`, no manifest, no weights | Optional `STATE_DIR/local_ai.json` + user-supplied `model_manifest.json`, weights and runtime command; absent/invalid config = disabled (today's behaviour) |
| Packaging / dependencies | Unchanged | Unchanged: no new requirement, no bundled runtime/weights, no spec/bundle change; the runtime and weights are user-supplied |
| Ledger / schema / run log / OFX/QFX / templates / positional engine | Unchanged | Unchanged |

## Goals

- **G1 — Span selection with no model-authored digits.** The model receives the
  document as lettered source lines/words and returns only letter ids and role
  letters (row line, continuation line, date words, description words, amount
  words, balance words). The application resolves the selection to source
  characters and parses every date/amount/balance with the existing code
  (`parse_date`, `parse_amount`, balance-chain/total validation). A reply
  containing any digit is rejected; a test asserts the digit-free invariant and
  that the same file produces the same id set across model profiles.
- **G2 — A real `ModelRowSource` behind the existing seam.** The Slice 0
  placeholder becomes a working row source when a local model is configured;
  absent or disabled it still raises `RowSourceNotConfigured`, and the
  automatic chain ends as today. The model is the last step of the chain
  (deterministic → template → positional → model → abstain) and only runs when
  local AI is enabled. Rows go through `prepare_worksheet`, the worksheet
  dialog and `post_worksheet_rows`; the single writer, states, census, coverage
  and run log are unchanged.
- **G3 — Child-process runtime with a kill switch and a hard memory ceiling.**
  The runtime is a user-supplied local executable started on demand (never at
  app startup); the parent enforces a request timeout, cancellation, a kill
  switch (user cancel, app exit, timeout, ceiling breach) and a hard RSS
  ceiling; a killed or failed request posts nothing and yields one user-visible
  message; no network egress from the app (loopback/stdio only); no partial
  row set is ever returned.
- **G4 — User-supplied weights and a manifest.** No weights or inference runtime
  are bundled or downloaded by the app. A model artifact is a manifest with id,
  family, revision, quantisation, SHA-256, licence and `commercial_ok`; only a
  `commercial_ok: true` artifact whose bytes match the hash may be enabled. One
  Apache-2.0 family for the experiment (Qwen: a 3–4B speed floor and a 7–8B
  target; Granite 4.0 or Mistral 7B as fallbacks if the family fails); LFM2 is
  manifest-only unless the revenue threshold is accepted; Llama/Gemma are out
  until licence review.
- **G5 — Measured, not assumed.** A `model` producer registered in
  `statement_eval.py`, measured with the same harness and metrics on a new
  synthetic **challenge corpus** (layouts where positional/template abstain or
  misparse) alongside the unchanged 16-document corpus and its bar. The model is
  reported in its own `model` decision block; the 2b-2 `bar` (template,
  positional, auto) is unchanged. Latency and peak memory are reported per
  document and for the large document; the 16 GB floor class is recorded as a
  limit where the dev machine differs.
- **G6 — A written kill criterion, pre-registered.** Proposed numbers for the
  owner to confirm: on the challenge corpus the model must resolve layouts the
  geometry layer abstains on with `silent_wrong_rows == 0`,
  `row_accuracy >= 0.95`, `recall >= 0.95`, safe abstention on the expected-
  abstain documents, no `CENSUS_MISMATCH`/`ORACLE_MISMATCH`/`CURRENCY_MISMATCH`/
  `PARSE_ERROR`, and latency within the agreed budget (proposed: ≤ 3 minutes
  and ≤ 8 GB RSS for a 15-page / 500-row statement at the floor; measured on
  the dev machine); and — decisively — the same `silent_wrong_rows == 0` and
  `row_accuracy >= 0.95` on the labelled real corpus, with at least one real
  layout the deterministic producers cannot resolve. If the criterion is not
  met on the real corpus, the model is not enabled: it stays behind the
  off-by-default configuration or is removed, and the report records why. The
  criterion is written into the design before implementation starts and
  recorded in the harness report.
- **G7 — Local only.** The prompt contains statement text, so the runtime must
  be local: the app refuses a non-loopback endpoint and never uploads, fetches
  or phones home; weights and runtime stay on the machine; nothing new is
  persisted beyond the existing run log and worksheet; the private corpus stays
  outside the repository.
- **G8 — Scope kept.** No new required dependency in `requirements.txt`; no
  weights or runtime in the repo or the app bundle; no ledger schema change; no
  OFX/QFX path change; no model output in fingerprint, merchant identity,
  categories or currency; no auto-apply; no new top-level screen; Slice 1/2
  behaviour unchanged when the model is absent or disabled; both gates green;
  no commit by the agent.

## Non-Goals

- **No model in the base install.** No weights, downloads, runtime or inference
  library in `requirements.txt` or the packaged app; no automatic download of
  anything. The user supplies the runtime and the weights.
- **No model-authored values.** No model tokens for amounts, dates, balances,
  descriptions used for identity, merchant identity, categories, currency,
  totals or projections; no "fill a schema" output; no model confidence
  percentages; no second meaning for green; no auto-apply.
- **No OCR for scanned PDFs.** Image-only pages remain `NO_TEXT_LAYER`; the
  model reads text-layer PDFs only.
- **No new screens.** Enablement for this slice is configuration-file only
  (`STATE_DIR/local_ai.json`, absent by default); a settings UI waits for the
  kill criterion. No new top-level navigation, no new sidebar entry.
- **No replacement of the deterministic path.** The bank parsers, templates and
  positional engine keep priority; the model is tried only when they produce no
  rows, and a clean statement never reaches it.
- **No real-corpus collection here.** Labelling the private corpus is the
  owner's Slice 2 hand-off (D15); this slice defines the criterion that the
  real run will decide and runs the synthetic challenge set in the meantime.
- **No phone route, no SMB invoices, no receipts, no projections, no schema
  change.** The phone path is weighed in Alternatives; invoices and receipts
  are a separate product; the ledger's arithmetic stays in the engine.

## Decisions

- **D1 — The reply is letter-coded selection, never values.** The model replies
  with JSON containing only letters: line ids (`a`..`z`, `aa`..), kinds
  (`row`, `cont`, `opening`, `closing`, `total`) and a role string per selected
  line (`D` date, `S` description, `A` amount, `B` balance, `I` ignore), one
  role letter per source word, plus an optional `date_order` (`dmy`/`mdy`/`ymd`).
  Any digit anywhere in the reply is rejected (`MODEL_OUTPUT`). Rationale:
  brief line 49 ("no model output contains a digit" is testable); a numeric row
  id or a character offset is a digit, so letters make the invariant literal.
  Rejected alternatives: numeric row ids; character offsets; fields with
  values.
- **D2 — The application parses every value and owns every rule.** Roles are
  resolved to source words; dates go through `parse_date` with the default
  formats plus the order-specific numeric formats; amounts and balances go
  through `parse_amount` / `_parse_amount_with_marker` (CR/DR markers, locale
  auto style); account type through `infer_account_type` (explicit
  `statement_type`, then a `balance` role, then title words `bank` / `chequing`
  / `savings` / `credit card`); sign through `infer_sign_rule` (three rules
  only: `balance_chain`, `cr_dr`, `credit_card_charges`); currency through
  `infer_currency` on the title lines; the balance chain and statement-total
  validation are the existing ones. Rationale: brief lines 46–49, 264–268.
  No `default_outflow`, no `debit_credit` rule, no model-chosen currency.
- **D3 — Date order is app-inferred and validated, not trusted.** The app
  infers the order from the selected date words: any date with a day > 12 or a
  month name is unambiguous evidence; `date_order` from the model is used only
  when the document's dates are ambiguous, and is rejected (`MODEL_OUTPUT`) if
  it contradicts unambiguous evidence or is missing while the dates are
  ambiguous. A date that parses under no format is a skipped row
  (`DATE_UNPARSEABLE`), exactly like the positional engine.
- **D4 — The model is the last step of the automatic chain, tried only on
  geometry abstention with text.** Order: deterministic → matching template →
  positional → model → abstain. Steps 1–3 are unchanged; a row set from any
  earlier step is never overridden. `NO_TEXT_LAYER` is raised before the model
  is considered (image-only PDFs never reach it). With no model source the
  chain raises `LAYOUT_UNRESOLVED` exactly as today. A model step that cannot
  produce a safe row set raises `MODEL_UNRESOLVED`; model failures
  (`MODEL_*`) propagate to the worksheet as the file's failure code and
  message, not as `LAYOUT_UNRESOLVED`.
- **D5 — Reply validation is strict and all-or-nothing; row resolution is
  per-row.** A reply is rejected (`MODEL_OUTPUT`, zero rows) when it contains
  a digit, is not valid JSON, has an unknown/malformed kind or role letter, an
  unknown or duplicate line id, a role length different from the line's word
  count, a `row` without D and A, a `cont` with D/A/B or no S, a
  `cont` before any row, an `opening`/`closing`/`total` with anything other
  than exactly one A and I's, more than one `opening`/`closing`/`total`, or a
  `date_order` contradiction. Once the reply is valid structure, a selected
  row whose date or amount does not parse is dropped with a skipped-line code
  (`DATE_UNPARSEABLE`, `AMOUNT_UNPARSEABLE`), and a credit/payment row on a
  card layout is dropped with `UNSUPPORTED_CREDIT_ROW` — the positional
  engine's codes and semantics. A balance cell that does not parse leaves the
  row's `balance=None` (`balance_check="unverified"`), as positional does.
  After resolution, zero rows, an undeterminable account type, an
  undeterminable sign rule, a document over the prompt/line limit, or a
  non-statement letter raise `MODEL_UNRESOLVED`.
- **D6 — Census is app-derived, never model-reported.** `rows_on_document` for
  the model path is the count of document lines that contain at least one
  date-shaped token and at least one money-shaped token (excluding the model's
  `opening`/`closing`/`total` lines). It uses the positional engine's date and
  money shape helpers; the shortfall (`max(0, rows_on_document − rows)`) flows
  to the worksheet exactly as it does for positional rows, so a model that
  misses rows is visible as incomplete coverage, not as a clean read.
- **D7 — Model rows carry an app-derived source anchor into the fingerprint.**
  `ModelRowSource` stamps `identity_anchor = "p{page}l{line_index}"` on each
  row: page index and index of the selected row line in the clustered line
  list — deterministic from the PDF layout, containing no model text. In
  `attach_statement_ids`, a row with a non-empty `identity_anchor` uses the
  anchor where other rows use `desc[:40]`:
  `id = f"{file_key}::{date_part}::{anchor}::{amount_part}::{occurrence}"`;
  the occurrence key uses the anchor too. Non-model rows are byte-for-byte
  unchanged (pinned tests). Test: the same file under two model profiles that
  select the same row lines but different description extents yields the same
  id set. Rationale: brief lines 36–42 ("file hash, date, amount, occurrence,
  and source span"); a model change must not change identity. Cross-producer
  note: a file previously imported under a non-model producer and later under
  the model has different ids; the existing `Possible match` matcher remains
  the safety net (Risk R4).
- **D8 — The runtime is a user-supplied local command speaking OpenAI-compatible
  chat completions over loopback.** The app allocates a free `127.0.0.1` port,
  substitutes `{host}`, `{port}` and `{weights}` into the configured command
  list (no shell), spawns the child, polls `GET /v1/models` until ready, then
  sends `POST /v1/chat/completions` with `temperature: 0`, `stream: false`, the
  manifest's model id and `max_output_tokens`. There is no endpoint URL in the
  config, so the app cannot be pointed off the machine. Verified-compatible
  families (documented recipes, not shipped): llama.cpp `llama-server`,
  Basalt `serve`, Ollama's OpenAI-compatible endpoint. Rationale: brief lens 9
  (optional sidecar; no cp314 inference dependency; user-supplied runtime and
  weights); the machine already runs such local servers, so the experiment
  needs no new Python package.
- **D9 — Child lifecycle, kill switch and hard memory ceiling.** The child is
  spawned lazily on the first file that reaches the model step (never at app
  startup, never for a clean statement or a scanned PDF), reused across files
  in one worksheet run, and terminated when the run ends (`close()` in the
  thread's `finally`), on app exit (`atexit`), on user cancel, on request
  timeout, and on an RSS ceiling breach. Cancel is polled every 0.2 s; RSS of
  the child process tree is sampled every 0.5 s (Windows: `CreateToolhelp32Snapshot`
  + `GetProcessMemoryInfo` via ctypes; POSIX: `/proc`; if the tree cannot be
  measured the model is unavailable, fail-safe). Killing uses the process tree
  (`taskkill /PID <pid> /T /F` on Windows with `proc.kill()` fallback; process
  group on POSIX). Defaults: `startup_timeout_s=90`, `request_timeout_s=300`,
  `memory_ceiling_mb=8192`, `max_output_tokens=4096`, `max_prompt_chars=60000`,
  `temperature=0`. No child is spawned when the model config is absent or
  invalid. Rationale: brief lens 8 and lines 274 ("child process with a kill
  switch and a hard memory ceiling").
- **D10 — Weights are user-supplied and hash-verified; manifests gate
  commercial use.** The manifest (JSON) has `id`, `family`, `revision`,
  `quantisation`, `sha256`, `size_bytes`, `license_spdx`, `commercial_ok`,
  `context_tokens`, `prompt_version`. Before the first spawn in a session the
  app hashes the weights file (streamed SHA-256) and checks `commercial_ok is
  True`, a valid 64-hex `sha256` matching the file, the manifest's
  `prompt_version` equal to the code's `PROMPT_VERSION`, and a readable
  manifest/weights path; any failure → `MODEL_UNAVAILABLE` at the first file
  that reaches the model. The app never downloads weights or a runtime and
  never bundles them. `commercial_ok: false` models (e.g. LFM2 without the
  threshold, Llama/Gemma pending review) can be run in the experiment only by
  the owner editing the manifest — the design records that as a licence
  decision the owner owns; the shipped default set is Apache-2.0.
- **D11 — Enablement is configuration-file only for this slice.** A single
  optional file `STATE_DIR/local_ai.json`; absent or `"enabled": false` or
  unparseable → the app behaves exactly as today (no message, warning logged).
  There is no UI toggle and no environment override in the app; the harness
  takes `--local-ai-config PATH`, and tests pass explicit paths. A settings UI
  waits for the kill criterion (Future Improvements). Rationale: no new
  screens; absent-first; keeps the experiment out of the shipped surface.
- **D12 — A separate challenge corpus is the model's test set; the 16-document
  corpus and the 2b-2 bar are untouched.** `statement_challenge.py` builds
  `cognifinance_statements_challenge_v1`: six synthetic documents (26 truth
  rows, one expected-abstain letter) that the geometry layer abstains on
  (headerless bank with a balance chain, headerless credit card, unusual
  header words/order, wrapped credit-card descriptions, CR/DR bank with no
  balance, an account-summary letter). Same schema/generator helpers; the
  16-document corpus bytes, digest and counts do not change. The `model`
  producer is the automatic chain with the model step enabled; it runs on the
  challenge corpus for the criterion and on the 16-document corpus for
  regression (geometry-resolved rows must be identical to `auto`; the
  `headerless_ambiguous` outcome is reported, not gated). `BAR_APPLIES_TO`
  stays `["template","positional","auto"]`; on the challenge corpus the `bar`
  block reports `pass: null` with a reason (the challenge corpus is the model
  decision set); on the 16-document corpus and on a real `--corpus` the bar is
  computed as today (D15's real-corpus bar check).
- **D13 — The kill criterion is a table evaluated by the harness; the real
  corpus is decisive.** New report block `model`:
  `{"evaluated": bool, "decisive": bool, "corpus_id": ..., "model": {id,
  manifest_sha256, prompt_version}, "checks": [{check, value, threshold,
  pass}], "latency": {median_s, max_s, budget_s}, "memory": {peak_rss_mb,
  ceiling_mb}, "value": {auto_abstained_docs, model_resolved_docs}, "pass":
  true|false|null}`. Evaluated only when the `model` producer ran and the
  corpus is not the 16-document bar corpus (`evaluated: false` there; the
  producer table still reports the regression). `decisive: true` only when the
  corpus has `synthetic: false` documents (the labelled real corpus);
  `decisive: false` on the challenge corpus (a feasibility pass, never the
  kill decision). Checks, all required:
  - `silent_wrong_rows == 0`, `silent_wrong_docs == 0`;
  - `row_accuracy >= 0.95`, `recall >= 0.95`;
  - `abstention_unexpected == 0`, `abstention_missing == 0`,
    `abstention_ok == expected_abstain_docs`;
  - census: the sum of `shortfall` over expected-rows documents is 0 (a missed
    row fails even when recall stays above 0.95), and no `CENSUS_MISMATCH`;
  - states: `Cannot post` rows == 0 (challenge corpus expected:
    `Ready` 12 / `Unverified` 14 / `Cannot post` 0);
  - no `CENSUS_MISMATCH`, `ORACLE_MISMATCH`, `CURRENCY_MISMATCH`, `PARSE_ERROR`;
  - latency: `max_seconds <= 120` on the challenge corpus; on the real corpus
    `<= 300` for a statement of up to 100 rows / 3 pages and `<= 900` for
    larger (the 15-page/500-row stress document), measured on the dev machine
    (RTX 5060 Laptop 4 GB + 31 GB RAM; the 16 GB iGPU floor is recorded as a
    support limit, not tested here); median reported;
  - memory: `peak_rss_mb <= 8192` and no `MODEL_MEMORY` kill;
  - value: on the real corpus at least one document the `auto` producer
    abstains on is resolved by `model`; on the challenge corpus every
    expected-rows document is resolved.
  - **Latency refinement vs the approved Overview:** G6 proposed "≤ 3 minutes
    and ≤ 8 GB for a 15-page / 500-row statement at the floor". A 7–8B model
    decoding ~10K output tokens is minutes-scale (brief lens 8), so the
    Technical Plan budgets ≤ 3 min for typical statements (≤ 100 rows) and
    ≤ 10–15 min for the 15-page/500-row stress document, with peak RSS ≤ 8 GB
    unchanged. The owner confirms or changes these numbers before the
    experiment card starts; the numbers above are what the code and design
    will pin.
  If the real corpus is not available when the experiment runs, the challenge
  run proves feasibility (`decisive: false`), the model stays off, and the
  decision is recorded as deferred, not passed. If the real run fails any
  check, the model is not enabled: it stays behind the off-by-default config or
  is removed, and the report records the failing check. Rationale: brief line
  247 and open question 4.
- **D14 — No worksheet, dialog, ledger or run-log change.** Model rows are
  ordinary raw rows converted through `raw_rows_to_import_lines` and staged by
  the unchanged `prepare_worksheet`; their diagnostics use the existing keys
  (`producer`, `statement_type`, `skipped_lines`, `balance_mismatches`,
  `opening_balance`, `closing_balance`, `declared_total`, `rows_on_document`,
  `oracle`) plus model-only extras. File errors surface through the existing
  per-file error path (one message, zero rows, nothing posted). No new
  dependency, no packaging change, no UI change, no schema change, no OFX/QFX
  change. The only additive edits to existing modules are the anchor branch in
  `attach_statement_ids`, the `identity_anchor` passthrough in
  `raw_rows_to_import_lines`, the model step in `AutoRowSource`, the model
  wiring/activity/close in `PdfWorksheetThread`, `config.LOCAL_AI_CONFIG_PATH`,
  public helpers in `positional_extract`/`statement_corpus`, and the harness.
- **D15 — Privacy and locality.** Statement text is sent only to the
  loopback child the app spawned; there is no endpoint URL in the config, no
  download, no telemetry. The prompt and reply are not logged or persisted;
  child stdout/stderr go to `DEVNULL` (or a debug log with no statement text);
  the harness privacy rules are unchanged (real corpus and its reports outside
  the repository; `synthetic: false` documents refused inside the repo). The
  `model` block records the model id, manifest SHA-256, prompt version, timings
  and RSS — never statement text. The corpus, weights and runtime stay on the
  machine.
- **D16 — Model-eligible documents: text-layer bank and credit-card statements
  only.** OFX/QFX never enter this path; invoices, receipts and projections are
  out of scope; image-only PDFs stay `NO_TEXT_LAYER`; one model per run from
  the config; no per-file model selection; `ModelRowSource` is the only model
  entry point in the app and the harness uses the same class.
- **D17 — Progress and cancel are the existing surfaces.** When the model step
  is reached, the thread emits one activity message `Reading <file> with the
  local model...` on the existing progress signal (the current percentage is
  kept). Cancel (the existing button) kills the child and raises
  `MODEL_CANCELLED` for the in-flight file; the worksheet marks the run
  `cancelled` and stops. Closing the dialog or app after a run kills any
  remaining child via `close()`/`atexit`. No new dialog, no new screen.

## CUJs

- **CUJ 1 — Enable the model (owner, config file).** The owner writes
  `STATE_DIR/local_ai.json`, places the user-supplied runtime, weights and
  manifest anywhere outside the repo, and starts the app. Nothing is spawned at
  startup; a clean CIBC/Tangerine import still takes the deterministic path and
  the model child is never started. Success: a headerless statement is read by
  the model and staged.
- **CUJ 2 — Harness on the challenge corpus (fake and real runtime).**
  `python statement_eval.py --synthetic-challenge --producer model
  --local-ai-config <cfg> --md <tmp>/report.md --json <tmp>/report.json`.
  Fake runtime: `model` block `evaluated: true`, `decisive: false`,
  `pass: true`, `bar.pass: null`. Real runtime: the same report with the real
  model id, latency and peak RSS; `pass` is the feasibility result.
- **CUJ 3 — Real corpus (decisive).** Owner labels ≥20 real statements per
  `docs/statement_corpus.md` (outside the repo), then runs `--corpus <dir>
  --producer deterministic,template,positional,auto,model --local-ai-config
  <cfg> --md/--json <outside paths>`. The `bar` block reports the geometry
  producers as D15 requires; the `model` block has `decisive: true` and the
  kill criterion result; the decision is recorded in `docs/statement_corpus.md`
  and/or `docs/local_model.md`.
- **CUJ 4 — Import a headerless/odd-layout statement with the model enabled.**
  Auto Detect (or the chosen bank) → deterministic, template and positional
  yield nothing → model step → rows staged with the producer `model`; `Ready`
  only where a balance chain verifies, `Unverified` otherwise; census and
  coverage messages as today; review → post → run log.
- **CUJ 5 — Clean statement with the model enabled.** Clean CIBC / clean
  Tangerine / template-covered generic: the model child is never spawned; rows,
  states, coverage and ids are identical to the `auto` producer without a
  model.
- **CUJ 6 — Model configured but unavailable.** Runtime command missing, child
  fails to start, weights missing, SHA-256 mismatch, manifest `commercial_ok`
  not true, or `prompt_version` mismatch → at the first file that reaches the
  model: one `MODEL_UNAVAILABLE` file error, zero rows, nothing posted; other
  files in the same run still import through their normal producers.
- **CUJ 7 — Cancel / kill switch.** During `Reading <file> with the local
  model...` the user clicks Cancel: the child process tree is killed within
  ~0.2 s, the in-flight file gets `MODEL_CANCELLED`, the run stops, no rows
  from that file are staged or posted, and no child survives. App close with a
  live child: the child is killed by `atexit`.
- **CUJ 8 — Timeout and memory ceiling.** A runtime that hangs past
  `request_timeout_s` is killed → `MODEL_TIMEOUT`; a runtime whose process tree
  RSS passes `memory_ceiling_mb` is killed → `MODEL_MEMORY`; one message, zero
  rows; the app stays usable and the next file can still run.
- **CUJ 9 — Scanned PDF with the model enabled.** `NO_TEXT_LAYER`; the model
  is never called (no child, no request).
- **CUJ 10 — Mixed run.** Headerless bank (model), clean CIBC (deterministic),
  scanned (NO_TEXT_LAYER), headerless card (model), template generic
  (template): one worksheet, per-file producers, one posting path, per-file
  states and messages.
- **CUJ 11 — Re-import with the model.** The same PDF again: same ids →
  `Already imported`, nothing re-posted. The same file under a different model
  profile that selects the same row lines: identical id set.
- **CUJ 12 — Regression on the 16-document corpus.** `--synthetic --producer
  deterministic,template,positional,auto,model --local-ai-config <cfg>`: every
  document `auto` resolves yields identical rows under `model`; `scanned_empty`
  abstains; `headerless_ambiguous` is reported (abstain or model rows; not
  gated); the `bar` block for template/positional/auto is unchanged and
  `pass: true`; `model` block `evaluated: false`.

## Technical Plan

### Architecture and flow

```
PDF file
  -> prepare_worksheet (unchanged)
       -> row_source.parse(path, ledger, bank, statement_type)
            AutoRowSource
              1 deterministic parser (complete-result rule)  -> producer "deterministic"
              2 matching template                           -> producer "template:<id>"
              3 positional engine                           -> producer "positional"
              4 model step (only if model_source is not None and steps 1-3 gave no rows;
                 NO_TEXT_LAYER is raised before this step)
                    ModelRowSource.parse -> extract_with_model
                       read_document_lines (positional helpers, 2.0 pt clustering)
                       letter ids -> prompt -> ModelRuntime.chat (loopback child)
                       reply (letters only) -> parse_reply -> resolve_selection
                       app parses dates/amounts/balances; infer account/sign/currency;
                       balance chain / total; census; skipped rows; anchors
                       raw_rows_to_import_lines -> (rows, diagnostics)  producer "model"
              5 abstain: LAYOUT_UNRESOLVED (no model source) | MODEL_UNRESOLVED (model gave none)
       -> row validation, attach_statement_ids (anchor branch), matcher, coverage, states
  -> dialog review -> post_worksheet_rows (unchanged) -> run log (v1, unchanged)
```

`ModelRowSource` is the only model entry point; the app
(`PdfWorksheetThread.__init__`) and the harness (`model` producer) both build
it through `model_extract.build_model_row_source(...)`.

### Component 1 — `model_runtime.py` (config, manifest, weights, child runtime)

- **Config** `local_ai.json` (path `config.LOCAL_AI_CONFIG_PATH =
  STATE_DIR / "local_ai.json"`):

  ```json
  {
    "enabled": true,
    "runtime": {
      "command": ["C:\\...\\llama-server.exe", "-m", "{weights}",
                  "--host", "{host}", "--port", "{port}", "-c", "32768"],
      "startup_timeout_s": 90,
      "request_timeout_s": 300,
      "memory_ceiling_mb": 8192,
      "max_output_tokens": 4096,
      "temperature": 0
    },
    "weights": {"path": "C:\\...\\qwen2.5-7b-instruct-q4_k_m.gguf",
                "manifest": "C:\\...\\model_manifest.json"},
    "max_prompt_chars": 60000
  }
  ```

  `load_local_model_config(path=None)`: absent file, unparseable JSON, or
  `enabled` not `true` → `None` (disabled; nothing changes); a malformed
  enabled file is logged and treated as `None`. Field types are validated
  (`command` non-empty list of strings; timeouts/limits positive integers;
  `weights.path`/`weights.manifest` non-empty strings). `{host}` = `127.0.0.1`,
  `{port}` = free loopback port, `{weights}` = the weights path; no shell
  expansion, no URL field.
- **Manifest** (`weights.manifest`):

  ```json
  {"id": "qwen2.5-7b-instruct-q4_k_m", "family": "qwen",
   "revision": "Qwen/Qwen2.5-7B-Instruct@<commit>", "quantisation": "Q4_K_M",
   "sha256": "<64 hex>", "size_bytes": 4683072672,
   "license_spdx": "Apache-2.0", "commercial_ok": true,
   "context_tokens": 32768, "prompt_version": "1"}
  ```

  `verify_manifest_and_weights(config)` (first use per process, cached by
  path+size+mtime): manifest readable/valid, `commercial_ok is True`,
  `prompt_version == PROMPT_VERSION`, `sha256` is 64 hex, weights file exists
  with `size_bytes` matching (if given), streamed SHA-256 equals `sha256`.
  Any failure → `ModelFailure("MODEL_UNAVAILABLE", ...)` with a detail string
  for the log; the user sees the single message.
- **`ModelRuntime`** (class): owns the child. `start()` spawns
  `subprocess.Popen(argv, stdin=DEVNULL, stdout=DEVNULL, stderr=DEVNULL,
  creationflags=CREATE_NEW_PROCESS_GROUP on Windows / start_new_session on
  POSIX)`, polls `GET http://127.0.0.1:<port>/v1/models` every 0.5 s until 200
  or `startup_timeout_s`; on failure kills and raises `MODEL_UNAVAILABLE`.
  `chat(system, user, max_tokens)`: a daemon helper thread performs
  `POST /v1/chat/completions` with `{"model": manifest.id, "messages": [...],
  "temperature": 0, "max_tokens": max_tokens, "stream": false}` via
  `urllib.request`; the waiting loop (0.2 s) polls `cancel()`, the RSS monitor
  (0.5 s) and the request deadline; on any breach the process tree is killed
  and the matching `ModelFailure` is raised (`MODEL_CANCELLED`,
  `MODEL_MEMORY`, `MODEL_TIMEOUT`); otherwise `choices[0].message.content` is
  returned. A connect/transport failure or a non-200 response from the runtime
  is `MODEL_UNAVAILABLE`, with the HTTP status recorded in the log — a runtime
  failure is not a reply-format failure. `close()`/`kill()` kills the
  process tree; `__del__` best-effort; an `atexit` handler kills any live
  child. `rss_mb` sums the working set of the child and its descendants
  (ctypes `CreateToolhelp32Snapshot` + `GetProcessMemoryInfo` on Windows;
  `/proc` on POSIX); if the tree cannot be measured the runtime raises
  `MODEL_UNAVAILABLE` rather than running unmonitored.
- **Test seams:** `ModelRuntime` accepts injected `process_factory` and
  `rss_reader` (default real); `ModelRowSource` accepts an injected `runtime`
  object with the same small interface (`start`, `chat`, `close`, `rss_mb`)
  for pure unit tests; the integration tests use a real child
  (`test/fake_model_runtime.py`, a stdlib HTTP server child) so spawn,
  readiness, HTTP, kill and RSS are exercised end-to-end without weights.

### Component 2 — `model_extract.py` (selection contract, prompt, resolution, ModelRowSource)

- **Constants and messages** (all in `model_extract.py`, re-exported where
  needed): `PROMPT_VERSION = "1"`; `MODEL_UNAVAILABLE_MESSAGE = "The local
  model is not available. The PDF was not imported."`; `MODEL_TIMEOUT_MESSAGE =
  "The local model did not finish in time. The PDF was not imported."`;
  `MODEL_MEMORY_MESSAGE = "The local model used too much memory and was
  stopped. The PDF was not imported."`; `MODEL_OUTPUT_MESSAGE = "The local
  model's answer could not be used. The PDF was not imported."`;
  `MODEL_UNRESOLVED_MESSAGE = "The local model could not read this statement.
  The PDF was not imported."`; `MODEL_CANCELLED_MESSAGE = "The local model was
  stopped. The PDF was not imported."`. One code ↔ one message; codes are
  `MODEL_UNAVAILABLE`, `MODEL_TIMEOUT`, `MODEL_MEMORY`, `MODEL_OUTPUT`,
  `MODEL_UNRESOLVED`, `MODEL_CANCELLED`.
- **Line model.** `read_document_lines(pdf_path)` (new public helper in
  `positional_extract`, thin over `_read_pages`) returns the document's
  clustered lines in reading order: `[{"page": 0, "text": "...", "words":
  [{"text": "...", ...}]}]`. Line ids are base-26 letters assigned in order:
  `a`..`z`, `aa`..`zz` (702 lines; more → `MODEL_UNRESOLVED`). Empty document →
  `NO_TEXT_LAYER` (the chain raises it before the model anyway).
- **Prompt.** System prompt (fixed text, versioned by `PROMPT_VERSION`):
  explains that the message lists statement lines as `<id>: word word ...`;
  the task is to select which lines are transaction rows and which words are
  date/description/amount/balance, plus opening/closing/total lines; the reply
  must be JSON only (`{"date_order": "dmy"|"mdy"|"ymd", "rows": [{"line": "<id>",
  "kind": "row"|"cont"|"opening"|"closing"|"total", "roles": "<letters>"}]}`),
  roles `D`/`S`/`A`/`B`/`I` one per word, `row` needs a D and an A, `cont`
  carries only S/I of the previous row's description, `opening`/`closing`/
  `total` carry exactly one A on the amount word, and **no digit may appear
  anywhere in the reply**; a short worked example with letters only. User
  prompt: `DOCUMENT LINES:` followed by `<id>: <words joined by spaces>` for
  every line. `max_prompt_chars` guards the total; over it → `MODEL_UNRESOLVED`
  (logged detail `prompt too large`).
- **Reply parsing.** `parse_reply(reply_text)` → `ModelSelection` or
  `ModelFailure("MODEL_OUTPUT", detail)`: reject any `[0-9]`; parse JSON; check
  shape and every invariant in D5 (kinds, ids, duplicates, role alphabet,
  role length == line word count, `row` D+A, `cont` S-only after a row,
  opening/closing/total exactly one A and I's, at most one of each, optional
  `date_order` in {dmy, mdy, ymd}).
- **Resolution.** `resolve_selection(selection, lines, statement_type)`:
  - words by role per line; description = S words of the row + S words of its
    continuation lines, in order, joined by single spaces (source words only,
    no model text); date text = D words; amount text = A words; balance text =
    B words;
  - date order: derive evidence from the selected date texts (a date parseable
    only as dmy/mdy/ymd; month names and ISO are order-free); contradicting
    `date_order` → `MODEL_OUTPUT`; ambiguous and no `date_order` →
    `MODEL_OUTPUT`; use the evidence order, else `date_order`; parse each date
    with `parse_date` over the order's numeric formats plus the default
    formats; failure → skipped `DATE_UNPARSEABLE` (line text, reason);
  - amount: `_parse_amount_with_marker(amount_text, None)` (auto locale style,
    CR/DR marker); failure → skipped `AMOUNT_UNPARSEABLE`; balance:
    `parse_amount(balance_text, None)` if B words, else `None`; unparseable
    balance stays `None`;
  - opening/closing/total: parse the single A word run with `parse_amount`;
    unparseable → `None` (no oracle claimed);
  - account type: `infer_account_type(statement_type, title_text, {"balance"}
    if any row has B else set())` where `title_text` = first three non-empty
    lines' text; failure → `MODEL_UNRESOLVED`;
  - sign rule: `infer_sign_rule(account_type, detected, amount_texts)`; failure
    → `MODEL_UNRESOLVED`; apply: `credit_card_charges` drops
    credit/payment rows (`parsed < 0` or CR marker) as `UNSUPPORTED_CREDIT_ROW`
    and uses `abs(amount)`; `cr_dr` keeps the printed marker sign; the
    balance chain resolves signs from deltas with tolerance, exactly as the
    positional engine — factored into a shared public
    `apply_sign_rule(rows, sign_rule, opening_balance)` used by both engines
    (pure refactor, positional behaviour unchanged);
  - currency: `infer_currency(title_text)`; rows carry `statement_currency`;
  - oracle: `balance_chain` if the sign rule is `balance_chain` and
    `opening_balance is not None`; else `statement_total` if the total line
    parsed; else `none`;
  - census: `rows_on_document` = lines with ≥1 date-shaped token and ≥1
    money-shaped token, excluding the selected opening/closing/total lines;
    `skipped_lines`; `balance_mismatches`; `opening_balance`, `closing_balance`,
    `declared_total`;
  - anchors: each row gets `identity_anchor = f"p{page}l{line_index}"` of its
    row line (its index in `read_document_lines`, not the continuation lines;
    the page index as returned by the line model); the anchor rides through
    `raw_rows_to_import_lines` into `attach_statement_ids`.
- **`extract_with_model(pdf_path, ledger, runtime, bank=None,
  statement_type="auto", cancel=None, notify=None)`** returns
  `(lines, diagnostics)`; diagnostics: the existing keys plus `model_id` and
  `prompt_version`, `producer: "model"`; raises `UnsupportedStatementError`
  for `MODEL_*` codes (and `NO_TEXT_LAYER`).
- **`ModelRowSource`** (class in `row_source.py`, replacing the placeholder's
  body; `producer_name = "model"`): `__init__(runtime=None, config=None,
  cancel=None, notify=None)`; `parse(path, ledger, bank=None,
  statement_type="auto")`: unconfigured (no runtime and no config) → raises
  `RowSourceNotConfigured` (Slice 0 contract preserved); configured → builds
  the runtime lazily (`start()` on first use, verified manifest/weights),
  calls `extract_with_model`, maps `ModelFailure` to
  `UnsupportedStatementError(message, code=code)`; `close()` kills the child.
  `build_model_row_source(config_path=None, cancel=None, notify=None) ->
  ModelRowSource | None` (None when the config is absent/invalid/disabled).
  `build_row_source("model")` keeps returning the unconfigured placeholder.

### Component 3 — chain and thread wiring

- `positional_extract.AutoRowSource`: `__init__(self, parser=None,
  model_source=None)`; step 4 after the positional step: only when steps 1–3
  produced no rows, `self._model_source is not None`, and the error was not
  `NO_TEXT_LAYER`: call `self._model_source.parse(path, ledger, bank=bank,
  statement_type=statement_type)`; rows → return with diagnostics (`producer`
  already `"model"`); `UnsupportedStatementError` codes propagate (a model
  `MODEL_UNRESOLVED` replaces the generic `LAYOUT_UNRESOLVED`; `NO_TEXT_LAYER`
  passes through); when `model_source is None` the chain raises
  `LAYOUT_UNRESOLVED` exactly as today. `close()` forwards to the model
  source.
- `pdf_import.PdfWorksheetThread.__init__`: when `row_source is None`:
  `model_source = build_model_row_source(cancel=lambda: self._cancelled,
  notify=self._activity)`; `AutoRowSource(parser=..., model_source=...)`.
  `_activity(message)` emits `progress_signal` with `int(self._last_fraction *
  100)`; `_progress` records `_last_fraction`; `run()` gets a `finally` that
  calls `close()` on the row source when present. `request_cancel()` is
  unchanged; the model source sees `self._cancelled` through its `cancel`
  callable. `_default_row_source()` and `PDFImportThread` are untouched.
- `config.py`: `LOCAL_AI_CONFIG_PATH = STATE_DIR / "local_ai.json"`.
- No change to `worksheet.py`, `import_worksheet_dialog.py`, `import_manager.py`,
  `import_run_log.py`, `pdf_import.PDFImportThread`, `_default_row_source()`.

### Component 4 — fingerprint anchor

- `parser_integration.raw_rows_to_import_lines`: the returned dict gains
  `"identity_anchor": r.get("identity_anchor")` (None for every existing
  producer; ignored downstream).
- `import_rules.attach_statement_ids`: `anchor = tx.get("identity_anchor")`;
  if `isinstance(anchor, str) and anchor` then `desc_part = anchor`, else
  `desc_part = desc[:40]`; `base_key = (file_key, date_part, desc_part,
  amount_part)`; id = `f"{file_key}::{date_part}::{desc_part}::{amount_part}::
  {occurrence}"`. Existing ids are unchanged (the pinned tests in
  `test_p1_import_correctness.py` / `test_import_rules_*` stay green).
- Tests: same file, two scripted model profiles selecting the same row lines
  with different description extents (e.g. `COFFEE SHOP` vs `COFFEE SHOP
  1234`, and a profile that includes the continuation words vs not) → the id
  sets are identical; an id for a model row is `file_key::date::p0l12::amount::0`;
  an unanchored row keeps the existing formula.

### Component 5 — challenge corpus (`statement_challenge.py` + helpers)

- `statement_corpus.py` small additive refactor: `generate_corpus(root, specs,
  corpus_id)` (the loop currently inside `generate_synthetic_corpus`);
  `generate_synthetic_corpus(root)` delegates with `SYNTHETIC_SPECS` /
  `SYNTHETIC_CORPUS_ID`; public aliases `make_spec = _spec`,
  `bank_truth = _bank_truth`, `credit_truth = _credit_truth`,
  `render_document = _draw_document`, `write_json = _write_json`. The
  16-document output stays byte-identical (digest test unchanged).
- `statement_challenge.py`: `CHALLENGE_CORPUS_ID =
  "cognifinance_statements_challenge_v1"`; `CHALLENGE_SPECS` = six documents
  built through the same spec/render path (`header=()` + `row_texts`, titles
  with explicit bank/credit-card words and currency markers, footer as needed),
  total 26 truth rows, `expected_abstain_docs = 1`:
  1. `challenge_headerless_bank` — headerless, title `NORTHBANK` / `Statement
     of account` / `Chequing account`, opening balance, 6 rows (date,
     description, amount, balance), closing balance; `oracle="balance_chain"`;
     6 rows; tags challenge/headerless/balance_chain.
  2. `challenge_headerless_card` — headerless, title `CIBC Credit Card` /
     `Statement`, 5 rows (date, description, amount), no balance; `oracle=
     "none"`; 5 rows; tags challenge/headerless/credit_card.
  3. `challenge_odd_headers` — headers `When | Narrative | Amount | Running`
     (bank), opening/closing balance, 6 rows; positional cannot bind the
     header; `oracle="balance_chain"`; 6 rows; tags
     challenge/odd_headers/balance_chain.
  4. `challenge_wrapped_card` — credit card, headerless, 4 rows whose
     descriptions wrap (`AMAZON` / `ORDER 5678`, `COFFEE` / `SHOP 1234`); the
     truth description is the joined source text; `oracle="none"`; 4 rows;
     tags challenge/wrapped/credit_card.
  5. `challenge_cr_dr_bank` — headerless bank, no balance, amounts printed
     with trailing `DR` / `CR`; `oracle="none"`; 5 rows; tags
     challenge/cr_dr/no_balance.
  6. `challenge_expected_abstain` — an account-summary letter (title + prose
     lines, no line with a date shape and a money token, no rows);
     `expected_outcome="abstain"`; 0 rows; tags challenge/abstain.
  `expected_outcome`: `rows` for 1–5, `abstain` for 6; `expected_candidates` =
  row count; `generate_challenge_corpus(root)` uses `generate_corpus`;
  `load_corpus`/`validate_corpus` unchanged (same schema v1, `synthetic:
  true`); two generations byte-identical. `auto` (no model) abstains on all
  six; `model` is expected to resolve 1–5 and abstain on 6.
- The 16-document corpus is not modified (rows/docs/digest/labels unchanged).

### Component 6 — harness (`statement_eval.py`)

- Producers: `model` = `ModelRowSource` behind the same automatic chain
  (`AutoRowSource` with `model_source`), i.e. exactly the app's behaviour with
  a model configured. `evaluate_corpus(..., model_config_path=None)` and
  `_producer_row_source(name, model_config_path)`; `PRODUCERS` keeps the four
  geometry producers; a `model` producer factory is registered/validated
  through `model_extract.build_model_row_source`. `--producer model` without
  `--local-ai-config` → exit 3 with `"producer 'model' requires
  --local-ai-config PATH"`. The same `ModelRowSource` (and fake runtime) is
  used as in the app.
- CLI: add `--synthetic-challenge` (mutually exclusive with `--synthetic` and
  `--corpus`; generates the challenge corpus into the auto temp dir, same
  in-repo exemption as `--synthetic`), `--write-challenge-fixtures DIR`
  (refused inside the repo like `--write-fixtures`), `--local-ai-config PATH`.
  Existing flags and exit codes unchanged.
- Report: per-producer table gains the `model` row; new `model` block (D13)
  built from the `model` summary, the `auto` summary of the same run, and the
  corpus id/synthetic flag: `evaluated` false on the 16-document corpus
  (`SYNTHETIC_CORPUS_ID`), true otherwise; `decisive = not corpus.synthetic`;
  checks as D13; `pass = all(checks)` when evaluated, else `null`. Markdown
  gains a `## Model decision` section (checks table, latency, memory, value,
  decisive/pass, model id/manifest sha/prompt version) and lists the
  per-document outcomes for `model` and `auto`. `bar`: unchanged computation
  for `BAR_APPLIES_TO`; on the challenge corpus the `bar` block reports
  `applies_to` unchanged and `pass: null` with a reason (challenge is the
  model decision set); on the 16-document corpus and on a real `--corpus` the
  bar is computed as today (D15). `templates_digest`/`corpus_digest` unchanged.
- Privacy: real corpus (`synthetic: false`) reports and corpus stay outside
  the repo as today; the `model` block contains no statement text; the model
  config path may be printed only in the markdown header if outside the repo
  (no weights content).

### Component 7 — public helpers and small edits

- `positional_extract.py`: add `read_document_lines(pdf_path)` (flattened
  `_read_pages` lines with `page` index), `money_tokens_in_line(line)` (public
  wrapper over `_money_tokens`), `find_date_shapes` is already public;
  factor `apply_sign_rule(rows, sign_rule, opening_balance)` out of
  `extract_statement` and call it there (no behaviour change); `AutoRowSource`
  model step/`close`.
- `parser_integration.py`: `identity_anchor` passthrough (one key).
- `import_rules.py`: anchor branch in `attach_statement_ids`.
- `row_source.py`: real `ModelRowSource` (delegating to `model_extract`),
  `close()`; `build_row_source` unchanged.
- `pdf_import.py`: `PdfWorksheetThread` model wiring, activity, close.
- `config.py`: `LOCAL_AI_CONFIG_PATH`.
- `statement_corpus.py`: helpers/generalised generation (D12).
- `Changelog.md`: `[Unreleased]` subsection `Local model extraction
  (experiment)`; no `APP_VERSION` bump.
- New docs: `docs/local_model.md` — config and manifest schemas, runtime
  recipes (llama.cpp `llama-server`, Basalt `serve`, Ollama OpenAI endpoint),
  how to build the manifest/hash, licence gate, enable/disable, kill switch
  and ceiling, privacy, the kill criterion and how to run the harness,
  limitations (text-layer only; three sign rules; continuation lines carry
  description only; date-order rules; currency markers; one model per run).
- New tests: `test/test_model_extract.py`, `test/test_model_runtime.py`,
  `test/test_statement_challenge.py`, helper `test/fake_model_runtime.py`
  (a stdlib OpenAI-compatible HTTP child with a deterministic selection
  policy over the prompt plus scripted failure modes: malformed/digit reply,
  omitted row, slow reply, memory hog, exit on chat). Modified tests:
  `test/test_auto_row_source.py` (chain order, model-only-on-abstention,
  disabled/absent unchanged, `PdfWorksheetThread` wiring, activity, cancel,
  close), `test/test_statement_eval.py` (`model` producer, challenge flags,
  `model` block pass/fail cases, bar unchanged/challenge null, regression
  identity, CLI errors), `test/test_statement_corpus.py` (helpers,
  16-document digest unchanged, challenge generation determinism),
  `test/test_row_source.py` (configured/unconfigured `ModelRowSource`),
  `test/test_parser_integration.py` (anchor passthrough).
- Focused commands (both gates stay the gate):
  - model: `python -m pytest test/test_model_extract.py
    test/test_model_runtime.py test/test_statement_challenge.py
    test/test_auto_row_source.py test/test_statement_eval.py
    test/test_statement_corpus.py test/test_row_source.py
    test/test_parser_integration.py test/test_worksheet.py
    test/test_import_worksheet_dialog.py -q`
  - 2b-1 focused and 2b-2 focused commands unchanged and still green.
  - Harness (fake runtime): `python statement_eval.py
    --synthetic-challenge --producer model --local-ai-config <cfg>
    --md <tmp>/report.md --json <tmp>/report.json`; regression:
    `--synthetic --producer deterministic,template,positional,auto,model
    --local-ai-config <cfg>`.
  - Real run (owner-supplied weights/runtime): challenge then real corpus as
    in CUJ 2/3; reports outside the repo; results recorded on the card.

### Risk to the experiment's meaning, stated in the plan

The fake runtime proves the contract, the child lifecycle, the kill switch,
the ceiling, the criterion arithmetic and the report; it says nothing about
model accuracy. Only the real run with real weights measures that, and only
the real corpus makes the decision. All three are separate evidence lines on
the card (fake-runtime tests; challenge run; real-corpus run).

## Alternatives Weighed

| Alternative | Verdict |
|---|---|
| **A. Model fills a closed schema with values** (dates, amounts, descriptions as text) | Rejected. Model-emitted `"1,234.56"` is model-produced money; every later check verifies a number the model typed; descriptions would enter identity (brief lens 3). Selection of source words is the safe shape. |
| **B. Numeric row ids or character offsets in the reply** | Rejected. A digit anywhere in the reply contradicts the testable "no digit" invariant; character offsets are also brittle to whitespace/jitter. Base-26 letter line ids plus a per-word role string avoid both. |
| **C. Model writes or cleans the description** | Rejected. Identity, merchant identity and the 40-character fingerprint would depend on model text; descriptions are selected source words only, joined by the app. |
| **D. Model as the first producer, ahead of the deterministic parsers/templates** | Rejected for this slice. Clean layouts stay deterministic and fast (seconds, no child); the model is the fallback for layouts the geometry layer cannot resolve (D4). The experiment measures the marginal value; the chain can be revisited if the data says otherwise. |
| **E. Harness-only model, no app wiring** | Rejected. The experiment must measure the path that would ship: the same `ModelRowSource`, `AutoRowSource` step, `PdfWorksheetThread`, `prepare_worksheet` and posting path. The fake runtime makes that testable without weights. |
| **F. Endpoint URL to a user-started daemon (Ollama service, LM Studio, a hand-started server)** | Rejected. The app would not own the process, so it could not enforce the kill switch, hard RSS ceiling, lazy start or no-startup cost (brief lines 88–89, 274). The config holds a command, not a URL, so the app cannot be pointed off the machine. |
| **G. Bundle an inference runtime in the app** (`llama-cpp-python` wheel, sidecar exe in the installer) | Rejected for this slice. No cp314 wheel is verified; packaging and licences are unproven; the base install must stay model-free. The runtime is user-supplied; a sidecar/optional requirements file is Future Improvements after the kill criterion. |
| **H. In-app weight download** (pinned URL + SHA, the CogniCapture pattern) | Rejected for this slice. No downloads or egress; user-supplied weights and a manifest; the app verifies the hash and `commercial_ok`. A downloader is a later, separate change. |
| **I. Model chooses account type, currency, sign or category** | Rejected. Account type, sign rule and currency are inferred by the app's deterministic rules from roles and title text; categories stay with the ledger rules (which only see source description text). The model selects; it does not classify money. |
| **J. Two-amount-column layouts (debit / credit columns)** | Out of scope for the experiment. The role string cannot distinguish a debit column from a credit column without extra roles the app would have to trust for sign; the brief's three sign rules stay. Future Improvement. |
| **K. OCR for scanned statements in the same slice** | Rejected. OCR is another runtime/dependency and a different failure mode; `NO_TEXT_LAYER` stays the honest answer for image-only PDFs. |
| **L. Phone extraction, desktop validation** (CogniCapture pattern) | Deferred, not rejected. The brief calls it the likely smart path; it avoids the desktop runtime, installer growth and hardware support contract. The desktop experiment comes first so the two can be compared with the same corpus and bar. Future Improvements. |
| **M. Benchmark the model on the 16-document corpus only** | Rejected. The geometry layer already resolves that corpus (397/397); the model has almost nothing to add and the 2b-2 bar would be re-litigated. The challenge corpus is the model's set; the real corpus decides. |
| **N. Real corpus only, no synthetic challenge set** | Rejected for the plumbing stage. The real corpus is pending (D15); the challenge corpus gives deterministic regression, the fake-runtime pass and the criterion arithmetic while real statements are unavailable. It never decides the kill criterion. |
| **O. Put the model in the 2b-2 bar's `applies_to`** | Rejected. The bar is the geometry corpus' contract; the model has its own criterion and corpus. Keeping `BAR_APPLIES_TO` unchanged protects the 2b-2 evidence; `bar.pass` is `null` on the challenge corpus and remains computed on the 16-document and real corpora. |
| **P. Model reports row counts / a census of its own** | Rejected. A model-reported census would verify the model against itself. The census is app-derived from the document (date+money predicate, D6); the model's misses show as shortfall. |
| **Q. Reuse the description-based fingerprint for model rows** | Rejected. The same PDF would fingerprint differently when the model (or its prompt) changes which description words it selects; the app-derived source anchor keeps identity profile-independent (D7). |
| **R. Default date order DMY without an inference or hint** | Rejected. `05/11/2025` would silently misparse; the app infers order from unambiguous dates and only falls back to the model's `date_order` when the document is ambiguous, rejecting contradictions (D3). |
| **S. One prompt that asks the model for values, then validates** | Rejected — same as A; validation cannot make model-authored digits safe for identity or for "the app parses every digit". |
| **T. Monitor only the direct child's RSS** | Rejected. A runtime that spawns workers (or a wrapper that re-execs) would hide memory; the tree is summed, and an unmeasurable tree makes the model unavailable (D9). |
| **U. Extend the 16-document `--synthetic` corpus with challenge docs** | Rejected. It would change the 16-document counts, digest and bar evidence; a separate corpus id (`--synthetic-challenge`) keeps both stable. |
| **V. Let the model choose the `total`/opening/closing amounts as digits** | Rejected — same digit invariant; those lines are selected with `A` roles on source words and parsed by the app. |

## NFR

- **Startup and idle cost.** No child process, no weights read and no model
  call at app startup or while idle; with no model config the only extra cost
  is one small config-file stat/read when a worksheet thread starts.
- **Latency.** Model step only for files the geometry layer cannot resolve;
  background thread; existing progress message and Cancel; budgets per D13
  (≤ 120 s challenge, ≤ 300 s typical real statement, ≤ 900 s for the
  15-page/500-row stress document on the dev machine; the 16 GB iGPU floor is
  recorded, not tested).
- **Memory.** Hard ceiling 8192 MB default, enforced on the child process
  tree; breach kills and yields `MODEL_MEMORY`, zero rows, nothing posted;
  peak recorded in the report.
- **Reliability.** No partial row set from a failed/killed model request; one
  message per degraded state; failures are per-file (other files continue); no
  orphan child (close + atexit + tree kill); app fully functional with the
  model absent, disabled, broken or killed.
- **Security and privacy.** Loopback only (no endpoint in config, no egress);
  weights hash-verified; manifest `commercial_ok` required; prompt/reply not
  logged or persisted; child output discarded; reports/corpus privacy rules
  unchanged; statement text is untrusted input — the reply is validated to
  letters/ids/roles only and the app never executes or interprets model text
  as a value, instruction or command.
- **Dependencies and packaging.** No new Python dependency; no weights or
  runtime in the repo or bundle; stdlib only in the model modules (`subprocess`,
  `urllib`, `socket`, `threading`, `hashlib`, `json`, `ctypes`, `atexit`);
  Qt-free (the harness and model modules import no PySide6); no packaging/spec
  change; `verify_dist` not affected.
- **Compatibility.** Windows primary (ctypes RSS/tree kill); POSIX best-effort
  (`/proc`, process groups); Python 3.14 production venv; the runtime binary is
  the user's, not the app's.
- **Determinism.** Fake-runtime tests are deterministic; `temperature: 0` and
  `stream: false`, but a real runtime can still be non-deterministic across
  threads/offload; identity survives via the anchor; the experiment records one
  real run per model and notes repeatability.
- **Observability.** `producer: "model"`, `model_id`, `prompt_version` in
  diagnostics; debug logs without statement text; `model` block in report
  JSON/MD.
- **Maintainability.** One contract module (`model_extract.py`), one runtime
  module (`model_runtime.py`), a versioned prompt (`PROMPT_VERSION`), a
  deterministic challenge corpus, a scripted fake runtime, and additive edits
  to existing modules only.
- **No UI regression.** No new screen; existing messages, states, coverage
  strings and the single posting path are unchanged; the only new visible
  string is the model activity message and the model failure messages.

## Risks

- **R1 — Real model accuracy is unknown until measured.** A 3–8B model may
  mis-select words, dates or signs on real statements. Mitigation: selection
  only; app parses; balance/total oracle flags mismatches; `silent_wrong_rows
  == 0` is part of the kill criterion; the model stays off if it fails.
- **R2 — The real corpus is not available yet (D15).** Without it the decisive
  run cannot happen. Mitigation: challenge run is feasibility only
  (`decisive: false`); model stays off; decision recorded as deferred; the
  design and harness are ready for the real run.
- **R3 — Latency on the 16 GB iGPU floor.** A 7–8B model on an iGPU can exceed
  the budget; the dev machine (RTX 5060 4 GB + 31 GB RAM) is not the floor.
  Mitigation: background thread + Cancel; budgets per D13; 3–4B speed floor
  measured first; floor recorded as a support limit; a failed latency budget is
  a legitimate kill result.
- **R4 — Cross-producer id difference.** A file previously imported under a
  non-model producer and later under the model has different ids; a model
  profile that selects different row lines can also change ids. Mitigation:
  anchor-based ids are stable for the same row line across profiles; the
  existing `Possible match` matcher is the safety net; tested; if the real
  corpus shows duplicates, a follow-up card aligns the id scheme.
- **R5 — Model mis-signs a row** (credit-card charges vs payments, CR/DR,
  balance chain). Mitigation: app-side sign rules only; credit/payment rows on
  cards are never posted (`UNSUPPORTED_CREDIT_ROW`); balance chain mismatch
  flags; `silent_wrong_rows == 0`; `Cannot post == 0`.
- **R6 — Ambiguous numeric dates** (`05/11/2025`). Mitigation: order inferred
  from unambiguous dates; hint used only when the document is ambiguous;
  contradiction rejected; wrong dates are silent-wrong and fail the criterion.
- **R7 — Currency inference from title text** (a USD statement with only `$`
  infers CAD, same as positional). Mitigation: explicit markers in the
  challenge docs; the real corpus must carry markers or a template; a mismatch
  is flagged (`CURRENCY_MISMATCH`) and fails the criterion; documented
  limitation.
- **R8 — Multi-line rows where the amount is on a separate line.** The contract
  lets continuation lines carry description words only. Mitigation: scope
  stated; such rows surface as shortfall/skipped rows (recall drop), not as
  silent-wrong; Future Improvement.
- **R9 — Two-amount-column (debit/credit) layouts.** Not supported (Alternative
  J). Mitigation: excluded from challenge; real-corpus misses are safe
  (shortfall/skip); Future Improvement.
- **R10 — Supply chain for runtime and weights.** Both are user-supplied and
  outside the package audit; the manifest hash covers the weights, not the
  runtime binary. Mitigation: no download, no bundling; user trust documented;
  `commercial_ok` gate; no network egress; kill switch/ceiling limit the
  runtime's footprint.
- **R11 — RSS under-measurement.** Transient worker processes or a runtime
  that re-execs could be missed between samples. Mitigation: tree sum every
  0.5 s; unmeasurable tree → unavailable; ceiling is a hard kill, not a
  warning; the peak is reported.
- **R12 — Orphan child or port leak after a crash/kill.** Mitigation: tree
  kill, `finally` close, `atexit`, readiness timeout, fake-runtime tests that
  assert no surviving process and a reusable port; a crashed child yields
  `MODEL_UNAVAILABLE`.
- **R13 — Prompt injection from statement text.** A malicious PDF could try to
  instruct the model. Mitigation: the reply is validated to letters/ids/roles
  only (any digit or unknown structure rejected); the app never interprets
  model text as a value/command; worst case is a bad selection, which is
  flagged or abstained; no tool channel exists.
- **R14 — Context/output limits on large statements.** 500 rows is ~10K output
  tokens; prefill and decode can exceed budgets or the model's context.
  Mitigation: `max_prompt_chars`, `max_output_tokens`, `context_tokens` in the
  manifest; `MODEL_UNRESOLVED` when too large; stress document reported, not
  gated on the challenge corpus; typical statements bounded.
- **R15 — Fake-runtime confidence.** Passing fake tests proves plumbing, not
  accuracy. Mitigation: three separate evidence lines on the card; no
  enablement claim without the real run; `decisive` flag; `pass: null` when
  the model was not run.
- **R16 — Challenge corpus overfits to the prompt/layouts we designed.**
  Mitigation: the real corpus is decisive; challenge is regression + criterion
  arithmetic; a challenge pass alone never enables the model.
- **R17 — `commercial_ok` is self-asserted.** The owner edits the manifest and
  owns the licence decision; the app cannot verify licences. Mitigation: the
  default set is Apache-2.0; the field is required and checked; documented in
  `docs/local_model.md`; LFM2/Llama/Gemma are recorded as requiring owner
  decision.
- **R18 — Real-model non-determinism.** Even at temperature 0, output can vary
  across runs; a second run may pick different rows. Mitigation: ids anchored;
  the experiment records one run per model and notes the variability;
  repeat-runs are a Future Improvement; the criterion is applied to the
  recorded run.
- **R19 — Fingerprint path regression.** The anchor branch touches the pinned
  `attach_statement_ids` path. Mitigation: additive branch (default None);
  pinned tests stay green; new anchor tests; reviewer verifies the id strings
  literally.
- **R20 — Config drift on a developer machine.** A forgotten `local_ai.json`
  in `STATE_DIR` would silently enable the model for every import. Mitigation:
  config-only enablement is explicit; the file is outside the repo; the
  activity message and `producer: "model"` make it visible; tests isolate
  config paths; the model stays the last step, so clean statements never reach
  it.

## Additional Resources

- **Brief:** `concepts_brief_local_ai.md` — Slice 3 at lines 260–261;
  non-negotiables at 264–274; lens 3 (model-produced money, 44–49), lens 5
  (geometry/failure taxonomy, 60–66), lens 8 (16 GB floor, 83–89), lens 9
  (runtime/packaging/licence, 91–99), lens 10 (phone, 101–107), hardware and
  candidates (201–217), staging (252–275), open questions (276–285).
- **Prior slices:** Slice 0 seam (`row_source.py`: `RowSource`, `PageText`,
  `SourceSpan`, `DeterministicRowSource`, `ModelRowSource`,
  `build_row_source`); Slice 1 worksheet (`docs/designs/prewrite_import_worksheet.md`);
  Slice 2 design (`docs/designs/measurement_and_positional_extraction.md`) and
  corpus guide (`docs/statement_corpus.md`).
- **Existing code the plan reuses:** `positional_extract.py` (`read_text_sample`,
  `cluster_lines`, `parse_date`, `parse_amount`, `_parse_amount_with_marker`,
  `infer_account_type`, `infer_sign_rule`, `infer_currency`, `find_date_shapes`,
  `_MONEY_TOKEN_RE`, `AutoRowSource`, `LAYOUT_UNRESOLVED_MESSAGE`,
  `NO_TEXT_LAYER_MESSAGE`); `parser_integration.raw_rows_to_import_lines`,
  `UnsupportedStatementError`; `worksheet.prepare_worksheet`, `_coverage_state`,
  `post_worksheet_rows`; `import_rules.attach_statement_ids`; `pdf_import` threads;
  `statement_corpus` schema/generator; `statement_eval` metrics, bar and report.
- **Reference (architectural lessons only, not reuse):**
  `C:\Users\Jeremy\Project\CogniCapture` — `eval_receipts.py` (row-selection
  benchmark, roles, ranked candidates), `ModelManifest.kt` (id, revision,
  quantisation, SHA-256, licence, `commercial_ok`), `LlmRuntime.kt` (tiny
  runtime seam), `ModelManager.kt` (pinned downloads — not adopted here).
- **Runtimes available on the dev machine (for the experiment):**
  `llama.cpp` `llama-server` (recommended; OpenAI-compatible `/v1/models`,
  `/v1/chat/completions`, `--host`, `--port`, `-m`, `-c`);
  Basalt `serve` (`C:\Users\Jeremy\AI\Basalt\bin\basalt.exe`, OpenAI/Anthropic
  HTTP); Ollama 0.40 (OpenAI-compatible endpoint; not app-spawned here).
- **Weights for the real run (owner decision, 2026-12-26):** both Qwen sizes,
  Apache-2.0 — Qwen3.5-4B Q4_K_M first (speed floor; fits the 4 GB GPU), then
  Qwen2.5-7B-Instruct Q4_K_M (7–8B target); same prompt and criterion; manifest
  per artifact; weights and runtime supplied by the owner, outside the repo.
- **Hardware:** dev machine — RTX 5060 Laptop GPU 4 GB VRAM, Intel iGPU, 31.4 GB
  RAM; supported floor per brief — 16 GB RAM with integrated graphics (recorded
  as a limit, not tested here).

## Future Improvements

- Settings UI for the local model (enable toggle, weights/runtime picker,
  memory/timeout fields, status) after the real-corpus pass.
- In-app weight download with pinned URL + SHA-256 and progress, like
  CogniCapture; a model manager.
- Packaging: optional sidecar / separate requirements file, installer
  integration, supply-chain audit coverage for runtime and weights.
- Phone extraction path: measure the same corpus with the shipped mobile model
  and compare with the desktop experiment before committing to either.
- Two-amount-column layouts (debit/credit roles or header verification),
  multi-line rows with the amount on a separate line, headerless statements
  with no title at all, OCR for scanned documents.
- Tune prompts / try Granite-4.0-H-Tiny and Mistral 7B once the Qwen run gives
  a baseline; a 7–8B target vs 3–4B floor comparison on real documents.
- Repeat-run stability measurement (N runs per model) and per-model latency
  distribution; prompt caching / chunked extraction for very large statements.
- Model-assisted account-type or currency classification, verified by
  deterministic evidence; model-assisted description cleanup only if identity
  stays anchored and tested.
- More challenge documents and adversarial PDFs (prompt-injection fixtures,
  very wide/narrow columns, rotated text, two-column pages).
- Re-evaluate the chain order if the model turns out stronger than the
  geometry layer on some layouts (e.g. model before positional for unknown
  banks) — evidence first.

## Detailed Implementation Plan

### Target Files

| Action | File | Purpose |
|---|---|---|
| Create | `model_runtime.py` | `LocalModelConfig`, `ModelManifest`, `load_local_model_config`, `verify_manifest_and_weights`, `ModelRuntime` (spawn, readiness, chat, RSS tree, kill switch, close), `ModelFailure`, model codes/messages |
| Create | `model_extract.py` | `PROMPT_VERSION`, prompt builder, letter ids, `parse_reply`, `resolve_selection`, `extract_with_model`, `ModelRowSource` wiring helpers, `build_model_row_source`, messages |
| Create | `statement_challenge.py` | `CHALLENGE_CORPUS_ID`, `CHALLENGE_SPECS` (6 docs / 26 rows), `generate_challenge_corpus` |
| Create | `docs/local_model.md` | Config/manifest schemas, runtime recipes, manifest/hash how-to, licence gate, enable/disable, kill switch/ceiling, privacy, kill criterion, harness commands, limitations |
| Create | `test/test_model_runtime.py` | Config/manifest/weights, child lifecycle, timeout, RSS ceiling, cancel, kill tree, orphan/port checks |
| Create | `test/test_model_extract.py` | Prompt/line ids/reply validation, resolution, dates/amounts/signs/oracle/census, anchors/ids, `ModelRowSource` |
| Create | `test/test_statement_challenge.py` | Challenge corpus schema/determinism/counts/outcomes; `auto` abstains; fake-runtime model run; criterion pass/fail cases |
| Create | `test/fake_model_runtime.py` | Stdlib OpenAI-compatible child: deterministic selection policy + failure modes (digit/malformed reply, omitted row, wrong amount, slow, memory hog, crash) |
| Modify | `config.py` | `LOCAL_AI_CONFIG_PATH = STATE_DIR / "local_ai.json"` |
| Modify | `positional_extract.py` | `read_document_lines`, `money_tokens_in_line`, `apply_sign_rule` refactor, `AutoRowSource(parser, model_source)` step + `close()` |
| Modify | `row_source.py` | Real `ModelRowSource` (runtime/config/cancel/notify, delegate to `model_extract`, `close()`, `RowSourceNotConfigured` when unconfigured) |
| Modify | `pdf_import.py` | `PdfWorksheetThread`: model source + activity + close; `_default_row_source()`/`PDFImportThread` untouched |
| Modify | `parser_integration.py` | `identity_anchor` passthrough in `raw_rows_to_import_lines` |
| Modify | `import_rules.py` | Anchor branch in `attach_statement_ids` |
| Modify | `statement_corpus.py` | `generate_corpus` + public spec/truth/render helpers; 16-doc output byte-identical |
| Modify | `statement_eval.py` | `model` producer, `--synthetic-challenge`, `--write-challenge-fixtures`, `--local-ai-config`, `model` block, challenge `bar.pass: null`, report MD/JSON |
| Modify | `Changelog.md` | `[Unreleased]` "Local model extraction (experiment)" |
| Modify | `test/test_auto_row_source.py` | Chain order, model-only-on-abstention, `NO_TEXT_LAYER`, disabled unchanged, thread wiring/activity/cancel/close |
| Modify | `test/test_statement_eval.py` | Model producer, challenge flags, model block, bar rules, regression identity, CLI errors |
| Modify | `test/test_statement_corpus.py` | Helpers, 16-doc digest unchanged, challenge determinism |
| Modify | `test/test_row_source.py`, `test/test_parser_integration.py` | Configured/unconfigured `ModelRowSource`; anchor passthrough |
| Unchanged | `worksheet.py`, `import_worksheet_dialog.py`, `import_manager.py`, `import_run_log.py`, `requirements.txt`, `packaging/*`, `docs/designs/*`, `_default_row_source()`, `PDFImportThread`, templates, `docs/statement_corpus.md` (add the real-run decision record only) |

### Phasing and checkpoints

Three cards, each with a distinct implementer and reviewer actor
(`impl-slice3*` / `rev-slice3`, per the board workflow), gated in order:

- **3a — Model runtime, selection contract, challenge corpus and harness.**
  Everything in the Target Files except the `PdfWorksheetThread` wiring and
  `docs/local_model.md` final real-run section: modules, helpers, challenge
  corpus, anchor, `AutoRowSource` model step, harness `model` producer/CLI/
  `model` block, fake runtime and tests. Checkpoint: model focused command
  green, 2b-1/2b-2 focused commands and both gates green; fake-runtime challenge
  report shows the expected `model` block (`evaluated: true, decisive: false,
  pass: true`); 16-doc `bar` unchanged (`pass: true`) with `model` producer in
  the run. No app thread wiring yet (app default unchanged).
- **3b — App wiring and regression.** `PdfWorksheetThread` model source +
  activity + close; CUJ 4–11 automated tests (chain, mixed run, unavailable,
  cancel, timeout/memory via fake runtime, re-import, profile-stable ids);
  16-document regression with the model enabled (geometry-resolved rows
  identical to `auto`; `headerless_ambiguous` reported; `scanned_empty`
  abstains). Checkpoint: model focused + 2b-1/2b-2 focused + both gates green;
  no child spawned for clean/scanned files; kill/cancel/close tests; logs on
  the card.
- **3c — Real-model experiment and kill-criterion decision.** Owner supplies
  the two Qwen weights + runtime + manifests (outside the repo). Run the
  challenge corpus with 4B then 7B; run the real corpus if labelled (D15),
  with `--producer deterministic,template,positional,auto,model`; reports
  outside the repo; record the `model` block results, latency, peak RSS, the
  per-document outcomes, the `decisive` flag and the kill-criterion verdict in
  `docs/local_model.md` and on the card; if the real corpus is not available,
  record the challenge result as feasibility and the decision as deferred. A
  failed real run means the model is not enabled (stays off; follow-up card
  for the failing layout(s) or removal); the design's default remains
  off-by-default either way — enabling the model for users is a later,
  separate change after the criterion passes.
- After 3c: owner commits (no `.git` in the workspace; commits from the owner's
  checkout); the real-corpus hand-off (D15) is a separate owner task; Slice 3
  closes with the decision record.

### Implementation items

1. **`statement_corpus` helpers** — add `generate_corpus(root, specs,
   corpus_id)` and public spec/truth/render/json helpers; `generate_synthetic_corpus`
   delegates. Acceptance: 16-doc corpus digest, counts and bytes unchanged
   (pinned test); no other corpus behaviour changed.
2. **`statement_challenge.py`** — six specs per D12 / Component 5 (26 rows;
   one expected abstain); `generate_challenge_corpus`; two generations
   byte-identical. Acceptance: `load_corpus` validates; `validate_corpus`
   returns `[]`; `auto` (no model) abstains on all six; manifest
   `expected_abstain_docs == 1`; labels match truth.
3. **`positional_extract` helpers and refactor** — `read_document_lines`,
   `money_tokens_in_line`, `apply_sign_rule` extracted and reused by
   `extract_statement`; `AutoRowSource(parser, model_source)` + `close()`.
   Acceptance: existing positional/template/auto behaviour identical (2b-1
   focused and gates green); new unit tests for the helpers; model step
   covered in item 10.
4. **`model_runtime.py` config/manifest/weights** — schema, `load_local_model_config`
   (absent/invalid → disabled; enabled → typed config), manifest validation,
   streamed SHA-256, `commercial_ok`, `prompt_version`, `size_bytes`; failure
   → `MODEL_UNAVAILABLE`. Acceptance: unit tests for every rejection path
   (missing/absent, bad JSON, `commercial_ok` false, prompt mismatch, hash
   mismatch, size mismatch, missing weights, bad manifest) and the valid path
   with a temp file.
5. **`model_runtime.py` child runtime** — spawn with `{host}`/`{port}`/`{weights}`,
   readiness `/v1/models`, chat request, cancel poll, timeout, tree RSS, kill
   tree, close/atexit; injectable seams. Acceptance: fake child tests: start +
   chat; not ready → `MODEL_UNAVAILABLE`; slow → `MODEL_TIMEOUT`; hog → 
   `MODEL_MEMORY`; cancel → `MODEL_CANCELLED`; crash mid-request →
   `MODEL_UNAVAILABLE`; no orphan; close kills; unmeasurable RSS → unavailable.
6. **`model_extract.py` prompt + `parse_reply`** — line ids (base-26), prompt
   builder with `PROMPT_VERSION`, reply validation (digit, JSON, schema, ids,
   duplicates, role alphabet/length, kinds, opening/closing/total, date order,
   cont ordering). Acceptance: table-driven unit tests for every rejection and
   the valid shapes; no reply with a digit accepted.
7. **`model_extract.py` `resolve_selection`** — roles → source words;
   description + continuation; date order inference/evidence/hint; date/amount/
   balance parsing; opening/closing/total; account/sign/currency; balance
   chain; oracle; skipped lines (`DATE_UNPARSEABLE`, `AMOUNT_UNPARSEABLE`,
   `UNSUPPORTED_CREDIT_ROW`); census predicate + shortfall; anchors; `producer:
   "model"`; diagnostics keys. Acceptance: unit tests per path, including
   balance-chain Ready/mismatch, statement_total (Unverified/mismatch),
   no-oracle Unverified, credit-card credit skip, CR/DR, ambiguous dates,
   currency inference, shortfall, zero rows → `MODEL_UNRESOLVED`.
8. **`row_source.ModelRowSource` + `build_model_row_source`** — unconfigured →
   `RowSourceNotConfigured`; configured → `extract_with_model`; `ModelFailure`
   → `UnsupportedStatementError(code, message)`; `close()`; lazy start.
   Acceptance: `test_row_source.py` keeps the placeholder contract; new tests
   for configured/unconfigured/close; `build_row_source("model")` unchanged.
9. **Fingerprint anchor** — passthrough + `attach_statement_ids` branch per
   Component 4. Acceptance: pinned non-model ids unchanged (existing suites);
   new tests: two profiles selecting the same row lines with different
   description extents → identical id sets; id format includes the anchor;
   anchor independent of description words.
10. **`AutoRowSource` model step** — order, only-on-abstention, `NO_TEXT_LAYER`
    not reaching the model, propagation of `MODEL_*`, disabled unchanged,
    `close()`. Acceptance: tests with fake model sources for each case; the
    2b-2 focused command stays green (default chain identical when no model).
11. **Harness `model` producer + CLI + report** — `--synthetic-challenge`,
    `--write-challenge-fixtures`, `--local-ai-config`, `model` producer
    (chain with model), `model` block (checks, latency, memory, value,
    decisive, pass), challenge `bar.pass: null`, 16-doc regression identity,
    CLI errors (model without config; conflicting corpus flags; in-repo
    refusals). Acceptance: fake-runtime challenge run produces `pass: true`
    with 26/26 correct, `Ready` 12 / `Unverified` 14, abstention 1/0/0,
    latency/memory within budget, `decisive: false`; scripted failing runs
    (digit reply → `MODEL_OUTPUT`/abstention_unexpected → fail; omitted row →
    shortfall → fail; slow → timeout → fail; hog → memory → fail; wrong amount
    on a card doc → silent-wrong → fail) each produce `pass: false`; 16-doc
    run `bar.pass: true` and `model.evaluated: false`.
12. **3a verification and submit** — model focused command + 2b-1/2b-2 focused
    commands + both gates; logs under `_gate_tmp/slice3a/`; harness reports
    under `_gate_tmp/slice3a/` (JSON/MD); card report; submit with tests and
    artifacts.
13. **`config.LOCAL_AI_CONFIG_PATH` and `PdfWorksheetThread` wiring** — build
    the model source when the default row source is built; `_activity`
    message on the existing signal; `_last_fraction`; `finally: close()`;
    `request_cancel` → cancel/close path; `_default_row_source()` and
    `PDFImportThread` untouched. Acceptance: no config → identical to 2b-2
    (existing tests unchanged); enabled → `AutoRowSource` carries the model
    source; clean/scanned never spawn the child; cancel kills within ~0.3 s;
    activity message observed; close kills; no orphan.
14. **App-path tests (CUJ 4–11)** — with fake runtime config in a temp path
    (monkeypatched `config.LOCAL_AI_CONFIG_PATH`): headerless bank → model rows
    `Ready` with balance chain; odd headers → model rows; wrapped card → joined
    descriptions `Unverified`; cr_dr → `Unverified`; expected-abstain letter →
    `MODEL_UNRESOLVED` file error, zero rows; mixed run (model + deterministic +
    `NO_TEXT_LAYER` + template); unavailable/timeout/memory/cancel → one
    message, zero rows, nothing posted; re-import → `Already imported`;
    profile-stable ids. Acceptance: assertions on rows, states, coverage strings,
    file errors, posted lines; post guard exercised where relevant.
15. **16-document regression with the model enabled** — run the harness
    (`--synthetic --producer deterministic,template,positional,auto,model`)
    and app-path regression: for every doc `auto` resolves, model rows equal
    `auto` rows; `scanned_empty` → `NO_TEXT_LAYER`; `headerless_ambiguous`
    reported; `bar.pass: true` unchanged; deterministic baseline unchanged.
    Acceptance: test + run evidence.
16. **3b verification and submit** — model focused + 2b-1/2b-2 focused + both
    gates; logs on the card; CUJ mapping; submit.
17. **Real model setup (owner-assisted, 3c)** — place the two Qwen GGUF weights
    and the runtime (`llama-server` or compatible) outside the repo; create
    manifests (`id`, `family`, `revision`, `quantisation`, `sha256`,
    `size_bytes`, `license_spdx: Apache-2.0`, `commercial_ok: true`,
    `context_tokens`, `prompt_version: "1"`); `local_ai.json` per Component 1;
    verify the manifests/hashes. Acceptance: `verify_manifest_and_weights`
    passes; the config is outside the repo; recorded in the card report (no
    weights in the repo).
18. **Real-model challenge run (3c)** — 4B first, then 7B: `--synthetic-challenge
    --producer model --local-ai-config <cfg>` with reports outside the repo;
    record `model` block (checks, latency median/max, peak RSS, pass) and per-
    document outcomes for both. Acceptance: reports attached; both `decisive:
    false`; any check failure recorded as a failed feasibility run.
19. **Real-corpus run (3c, decisive, if corpus available)** — `--corpus <dir>
    --producer deterministic,template,positional,auto,model --local-ai-config
    <cfg>`; bar for the geometry producers; `model` block `decisive: true`;
    record per-document outcomes, value check, latency/RSS, pass/fail.
    Acceptance: report attached; decision recorded in `docs/local_model.md`
    and `docs/statement_corpus.md` (and on the card). If unavailable: record
    `deferred — real corpus pending (D15)`; model not enabled.
20. **Decision record and close-out (3c)** — write the verdict in
    `docs/local_model.md` (pass/ fail/ deferred; what the criterion showed; the
    recommended next step: enable in a later change / keep off / remove);
    update `Changelog.md` if needed; card report; reviewer verifies the
    recorded numbers against the attached reports. No app enablement change in
    Slice 3: the model stays off by default regardless; enabling it is a
    follow-up after the real-corpus pass.

## Verification Plan

### The kill criterion (evaluated by the harness `model` block)

| # | Check | Threshold | Challenge corpus | Real corpus (decisive) |
|---|---|---|---|---|
| 1 | `silent_wrong_rows` | 0 | required | required |
| 2 | `silent_wrong_docs` | 0 | required | required |
| 3 | `row_accuracy` | ≥ 0.95 | required | required |
| 4 | `recall` | ≥ 0.95 | required | required |
| 5 | `abstention_unexpected` | 0 | required | required |
| 6 | `abstention_missing` | 0 | required | required |
| 7 | `abstention_ok == expected_abstain_docs` | equal | required | required |
| 8 | census shortfall over expected-rows docs | 0 | required | required |
| 9 | `Cannot post` rows | 0 | required (`Ready` 12 / `Unverified` 14 / `Cannot post` 0) | required |
| 10 | forbidden codes (`CENSUS_MISMATCH`, `ORACLE_MISMATCH`, `CURRENCY_MISMATCH`, `PARSE_ERROR`) | none | required | required |
| 11 | latency: `max_seconds` | ≤ 120 s challenge; real ≤ 300 s (≤ 100 rows / 3 pages), ≤ 900 s larger; median reported | required | required |
| 12 | peak RSS | ≤ 8192 MB, no `MODEL_MEMORY` kill | required | required |
| 13 | value: `auto`-abstained docs resolved by `model` / expected-rows docs resolved | challenge: 5/5; real: ≥ 1 | required | required |
| 14 | `decisive` | `false` on challenge, `true` on the real corpus | n/a | required for the kill decision |

`pass = all(checks)` when evaluated; `pass: null` when not evaluated. Real
corpus failing any check → model not enabled; challenge pass alone = feasibility
only, model stays off; real corpus unavailable → deferred, model stays off.

### Commands and expected evidence

- **Fake-runtime challenge run** (3a, no weights):
  `python statement_eval.py --synthetic-challenge --producer model
  --local-ai-config <fake cfg> --md <tmp>/report.md --json <tmp>/report.json`
  Expected: exit 0; `model` block `evaluated: true`, `decisive: false`,
  `pass: true`; per-doc: `challenge_headerless_bank` 6/6 correct, `Ready` 6,
  `balance_chain`; `challenge_odd_headers` 6/6, `Ready` 6, `balance_chain`;
  `challenge_headerless_card` 5/5, `Unverified` 5; `challenge_wrapped_card`
  4/4 with joined descriptions, `Unverified` 4; `challenge_cr_dr_bank` 5/5,
  `Unverified` 5; `challenge_expected_abstain` abstained (`MODEL_UNRESOLVED`,
  zero rows); totals: 26 label rows, 26 extracted/paired/correct,
  `row_accuracy`/`recall`/`precision` 1.0, `silent_wrong_rows` 0,
  `abstention_ok` 1, `abstention_unexpected` 0, `abstention_missing` 0, census
  shortfall 0, `bar.pass: null` with the challenge reason.
- **Fake-runtime failing modes** (3a tests): each scripted failure yields the
  expected `MODEL_*` code and `pass: false` (digit/malformed reply →
  `MODEL_OUTPUT`; omitted row → shortfall → fail; wrong amount on a card doc →
  silent-wrong → fail; slow → `MODEL_TIMEOUT`; memory hog → `MODEL_MEMORY`;
  crash → `MODEL_UNAVAILABLE`; cancel → `MODEL_CANCELLED`).
- **16-document regression** (3a/3b):
  `python statement_eval.py --synthetic --producer deterministic,template,positional,auto,model
  --local-ai-config <fake cfg> --md/--json <tmp>`
  Expected: `bar.pass: true` unchanged for template/positional/auto; `model`
  block `evaluated: false`; `model` rows identical to `auto` where `auto`
  resolves; `scanned_empty` → `NO_TEXT_LAYER`; `headerless_ambiguous` outcome
  reported (not gated); deterministic baseline unchanged (6 attempted, 18 label
  rows, 15 extracted/paired, 13 correct, 2 silent-wrong, `ORACLE_MISMATCH` 1,
  census 2 ok/4 unknown, `Ready` 6 / `Unverified` 9).
- **Real-model challenge + real-corpus runs** (3c): as in items 18–19,
  reports outside the repo; the `model` block values and per-document outcomes
  recorded on the card; the decision written in `docs/local_model.md`; the real
  corpus decision also in `docs/statement_corpus.md` (D15 record).
- **Tests:** model focused command (Component 7), 2b-1 focused (11 files) and
  2b-2 focused (5 files) unchanged and green, both gates:
  `pytest test -q --ignore=test/ui` and `pytest test/ui -q`; sandbox workaround
  as in Slice 2 (`TMP/TEMP=_gate_tmp/s1tmp`, `PYTHONPATH=_gate_tmp/compat`,
  `QT_QPA_PLATFORM=offscreen`, `QT_API=pyside6`); harness CLI runs with
  TMP/TEMP unset (OS temp outside the repo) where the auto temp dir is used.
- **Reviewer checks (independent):** re-run the focused commands and both
  gates; inspect the digit-free invariant (`grep` the reply validation and
  tests); run the fake-runtime challenge and regression runs; verify the
  `model` block numbers and `bar` rules; verify the anchor ids literally
  (two-profile test); verify no app-default change when disabled (2b-2 tests);
  verify the process-tree kill/RSS tests; verify no weights/statement text in
  the repo or report; for 3c, re-check the recorded real-run numbers against
  the attached reports and the decision record.
- **Board workflow:** cards 3a → 3b → 3c; implementer and reviewer are distinct
  actors; the implementer claims, implements, runs, submits with `--test` and
  `--artifact`; the reviewer claims the review, re-runs, approves or requests
  changes; the owner commits from their checkout. No commit by the agent.

## Review Record

To be completed during the EGM review of this design (Stages 5–9), as for
Slice 2: the review report, comprehension check, critic reports, stage
resolutions and the re-audit record will be listed here and in the repo-root
`slice3_*` artifacts.
