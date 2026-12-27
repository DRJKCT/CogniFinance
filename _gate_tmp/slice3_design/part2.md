## Decisions

- **D1 — The reply is letter-coded selection, never values.** The model replies
  with JSON: `{"date_order": "dmy"|"mdy"|"ymd", "rows": [{"line": "<id>",
  "kind": "row"|"cont"|"opening"|"closing"|"total", "roles": "<letters>"}]}`.
  Line ids are block-local base-26 letters (`a`..`z`, `aa`..); the app maps them
  back to document lines by the block offset. `roles` has one letter per word of
  the selected line: `D` date, `A` amount, `B` balance, `I` ignore, and `S` for
  description words (`S`/`I` are accepted on a row line; `S` is required on a
  `cont` line). Any digit anywhere in the reply rejects the whole response
  (`MODEL_OUTPUT`, after one retry — D5). The description is app-derived (D2);
  the model selects the row lines, the date/amount/balance words and the
  continuation lines. Rationale: brief line 49 ("no model output contains a
  digit" is testable); a numeric row id, a character offset or a model-chosen
  description extent each break that invariant or let the model steer identity.
  Rejected alternatives: numeric ids; character offsets; model-chosen
  description; free-text or schema-filled values.
- **D2 — The application parses every value, derives the description and owns
  every rule.** Roles are resolved to source words. On a row line the date is
  the `D` words (one contiguous run), the amount is the single money-shaped `A`
  word, the balance is the single money-shaped `B` word if present, and the
  **description is the contiguous source words strictly between the last `D`
  word and the first `A`/`B` word**, excluding CR/DR marker words; the model's
  role letters inside that span do not change the description. Every word of
  each `cont` line joins the previous row's description in source order. Any
  CR/DR-shaped word immediately before or after the amount token is part of the
  amount text regardless of its role letter. Dates go through `parse_date` with
  the per-order tuple and the order-free formats (D3); amounts and balances go
  through the public `parse_amount_with_marker` / `parse_amount` wrappers
  (CR/DR markers, locale auto style); account type through
  `infer_account_type(statement_type, title_text, detected)` where `title_text`
  is the first three non-empty lines' text and `detected` is `{"balance"}` when
  any row has a `B` role, else the empty set; sign through
  `infer_sign_rule(account_type, detected, amount_texts)` where `amount_texts`
  are the row amount texts (CR/DR markers included) — the three rules only:
  `balance_chain`, `cr_dr`, `credit_card_charges`; currency through
  `infer_currency(title_text)`. The balance chain and statement-total checks
  are the existing ones; the sign/balance loop is re-implemented in
  `model_extract` for the experiment (the positional engine is not edited).
  Every helper abstention (`UnsupportedStatementError` with `LAYOUT_UNRESOLVED`)
  raised inside `resolve_selection` is mapped to `MODEL_UNRESOLVED`. There is no
  `default_outflow`, no `debit_credit` rule and no model-chosen currency.
- **D3 — Date order is app-inferred and pinned; the hint is advisory.** Per
  order, the numeric formats tried **first** are: `dmy` = `%d/%m/%Y`,
  `%d.%m.%Y`, `%d-%m-%Y`; `mdy` = `%m/%d/%Y`, `%m.%d.%Y`, `%m-%d-%Y`; `ymd` =
  `%Y-%m-%d`, `%Y/%m/%d`. The order-free formats tried afterwards are `%d %b
  %Y`, `%b %d %Y`, `%d %b %y`, `%d-%b-%Y`, `%b %d`; the slashed and dotted
  defaults are not in the fallback list. Evidence: month-name and ISO dates are
  order-free; a slashed date is ambiguous unless a component is greater than 12;
  a dotted date counts as `dmy` evidence. If the selected dates carry
  unambiguous evidence the evidence decides and a disagreeing `date_order` is
  ignored; if the document is ambiguous the hint is required (missing hint →
  `MODEL_OUTPUT`) and used; a date that parses under no format is a skipped row
  (`DATE_UNPARSEABLE`). Tests cover `11/05/2025` under `dmy`/`mdy`/`ymd`, a
  dotted US-style date, and a contradicted hint.
- **D4 — The model is the last step of the automatic chain, tried only on
  geometry abstention with text.** Order: deterministic → matching template →
  positional → model → abstain. Steps 1–3 are unchanged; a row set from any
  earlier step is never overridden; `NO_TEXT_LAYER` is raised before the model
  is considered (image-only PDFs never reach it); a partial read (rows > 0 with
  shortfall or skipped lines) is *not* retried by the model — that is out of
  scope for this experiment and is reported as `partial_geometry_docs` (D13).
  With no model source the chain raises `LAYOUT_UNRESOLVED` exactly as today.
  The model step raises `MODEL_UNRESOLVED` when it cannot produce a safe row
  set; other `MODEL_*` failures propagate to the worksheet as the file's failure
  code and message, not as `LAYOUT_UNRESOLVED`. The harness's `model_only`
  producer runs the model on every document independently of the chain to give
  the head-to-head measurement against the pre-model chain (D12).
- **D5 — Reply validation is block-wise; entries are all-or-nothing, the reply
  is not.** The document's line model is split into request blocks by
  `lines_per_request` (default 40) and `max_block_chars` (default 8000); each
  block is lettered locally and sent as one request. For each block:
  - a reply containing any digit, or JSON that cannot be parsed / has the wrong
    top-level shape, is retried once with a no-statement-text correction hint;
    if it fails again the **file** raises `MODEL_OUTPUT` (zero rows);
  - a structurally invalid entry — unknown or duplicate line id within the
    block, a role letter outside the alphabet, a role length different from the
    line's word count, a `row` with no `D`, no contiguous `D` run, or no `A`, a
    `row` whose `A` run does not contain exactly one money-shaped token or whose
    `B` run contains more than one, a `cont` with `D`/`A`/`B` or no `S` or
    before any row, an `opening`/`closing`/`total` with anything other than
    exactly one money-shaped `A` and `I`'s, a second `opening`/`closing`/`total`
    — is dropped with a skipped-line code `MODEL_ROW_INVALID`; the rest of the
    block is kept;
  - content resolution: a selected row whose date does not parse is skipped
    (`DATE_UNPARSEABLE`); whose amount does not parse or is not money-shaped is
    skipped (`AMOUNT_UNPARSEABLE`); whose amount is 0.00 is skipped
    (`ZERO_AMOUNT`); a credit/payment row on a card layout is skipped
    (`UNSUPPORTED_CREDIT_ROW`); an unparseable balance leaves `balance=None`
    (`balance_check="unverified"`), as positional does; an empty description
    span is skipped (`UNMATCHED_LINE`, reason "no description words between the
    date and the amount"); opening/closing/total lines with an unparseable
    amount are ignored (no oracle claimed);
  - after resolution, zero rows, an undeterminable account type, an
    undeterminable sign rule, or an over-limit prompt raise `MODEL_UNRESOLVED`.
  The 16 error codes and messages are in Component 2; the digit invariant is
  absolute and never dropped per entry.
- **D6 — Census is app-derived and pre-registered; a census disagreement is
  inconclusive, not a failure.** `rows_on_document` for the model path is the
  number of **non-boilerplate** document lines that contain at least one
  date-shaped token and at least one money-shaped token. Boilerplate is: the
  title area (the first three non-empty lines); footer lines matching `page X
  of Y` or `card number`; lines whose normalised text contains the summary
  vocabulary `opening balance`, `closing balance`, `previous balance`, `balance
  brought forward`, `balance carried forward`, `new balance`, `total`,
  `payment due`, `minimum payment`, `statement period`, `amount due`; and the
  model's `opening`/`closing`/`total` lines. The same formula and vocabulary are
  written into `docs/statement_corpus.md`, so `expected_candidates` is the
  transaction-row count under it. The harness `--check-census` mode reports the
  app census against `expected_candidates` for every document and exits non-zero
  on a disagreement; CUJ 2/3 run it **before** the model run. A census
  disagreement (`app count != label count`) makes the `model` block
  `inconclusive` (pass `null`), not failed; `CENSUS_MISMATCH` is therefore not
  in the model block's forbidden-code gate. The shortfall (`max(0,
  rows_on_document − rows)`) flows to the worksheet exactly as it does for
  positional rows.
- **D7 — Model rows carry an app-derived content anchor into the fingerprint;
  the Slice 0 span layer is the source-location representation.** The line
  model resolves each line to a `SourceSpan` over its `PageText` (the Slice 0
  `PageText`/`SourceSpan` pair is reused as the in-memory source representation;
  `read_document_lines` returns each line with its span). The anchor is
  **not** the span offset — offsets shift with clustering — but a content hash:
  `identity_anchor = f"p{page}h{sha256(normalise(row_line_text))[:12]}"`, where
  `normalise` upper-cases and collapses whitespace over the row line's source
  words. It is model-independent (source text only), stable under line
  renumbering and clustering drift, and identical lines are disambiguated by the
  occurrence counter. In `attach_statement_ids`, a row with a non-empty
  `identity_anchor` uses the anchor where other rows use `desc[:40]`:
  `id = f"{file_key}::{date_part}::{anchor}::{amount_part}::{occurrence}"`; the
  occurrence key uses the anchor too. Non-model rows are byte-for-byte unchanged
  (pinned tests). Test: the same file under two model profiles that select the
  same row lines yields the same id set; a fixture re-reads a file under a
  changed `LINE_TOLERANCE` and asserts the id set is unchanged. The same-row-
  lines condition is stated in G1, the Overview and here: a profile that selects
  a different row line can change an id (R4). R4 records the matcher's actual
  reach: only unreconciled non-mobile rows, equal amounts, a date within 14
  days and merchant similarity ≥ 0.6; a reconciled-row duplicate is a residual
  risk and a follow-up if the real corpus shows it.
- **D8 — The runtime is a user-supplied local command speaking OpenAI-compatible
  chat completions over loopback, with no proxy and no redirect.** The app
  allocates a free `127.0.0.1` port, substitutes `{host}` (`127.0.0.1`),
  `{port}` and `{weights}` into the configured argv list (no shell; the config
  must contain `{host}`, `{port}` and `{weights}` — a command without them is
  invalid), spawns the child, polls `GET /v1/models` until ready, then sends
  `POST /v1/chat/completions` with `model` = the manifest id, `messages`,
  `temperature: 0`, `max_tokens` = `max_output_tokens`, `stream: false` and,
  when `runtime.json_mode` is true (default), `response_format: {"type":
  "json_object"}`; a runtime that rejects `response_format` with HTTP 400 is
  retried once without it and the fallback is recorded (`constrained: false`).
  The transport is `http.client.HTTPConnection("127.0.0.1", port)` — stdlib
  `http.client` has no proxy lookup and no redirect following; `urllib`
  (whose default opener installs a proxy handler and follows redirects) is not
  used. After readiness the parent verifies that the allocated port is bound to
  `127.0.0.1`/`::1` and owned by a PID in the child's process tree (Windows
  `GetExtendedTcpTable` via ctypes; POSIX `/proc/net/tcp` + `/proc/<pid>/fd`);
  on failure it kills the tree and raises `MODEL_UNAVAILABLE`. The config holds
  a command, not an endpoint URL, so the app has nothing to point elsewhere; a
  user-supplied runtime can still reach the network itself (R10). Verified
  recipes (documented, not shipped): llama.cpp `llama-server`, Basalt `serve`,
  Ollama's OpenAI-compatible endpoint. HTTP 400/413 from the runtime is
  `MODEL_UNRESOLVED` (limit or unusable request, status logged); any other
  non-200 or a connect/transport failure is `MODEL_UNAVAILABLE`.
- **D9 — Child lifecycle, kill switch, sampled hard ceiling and orphan guard.**
  The runtime is a small state machine `stopped → starting → ready → failed`.
  The child is spawned lazily on the first block that reaches the model step
  (never at app startup, never for a clean statement or a scanned PDF), reused
  across files and blocks in one worksheet run, and terminated when the run ends
  (`close()` in the thread's `finally`), on app exit (`atexit`), on user cancel,
  on request timeout and on a ceiling breach. Any kill or transport failure
  marks the runtime `failed`; the next file starts a fresh child on a fresh port;
  two consecutive start failures disable the model for the remainder of the run
  with `MODEL_UNAVAILABLE`. The **primary orphan guard** is a Windows Job Object
  with `JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE` (the child tree is assigned at
  spawn) and, on POSIX, a process group plus `PR_SET_PDEATHSIG`/parent-watch; the
  `finally` close, `atexit`, `taskkill /PID <pid> /T /F` (Windows) / process-group
  kill (POSIX) are secondary. Cancel is polled every 0.2 s; the memory metric is
  the **private commit plus working set of the child process tree**
  (`PagefileUsage`/`PrivateUsage` and working set via `GetProcessMemoryInfo` on
  Windows; `/proc` on POSIX), sampled every 0.2 s and enforced during startup
  and load as well as during requests; GPU/VRAM is out of scope and not counted
  (NFR, R11). Defaults: `lines_per_request=40`, `max_block_chars=8000`,
  `startup_timeout_s=90`, `request_timeout_s=180` (per block),
  `memory_ceiling_mb=8192`, `max_output_tokens=2048`, `temperature=0` (a code
  constant, not a config key), `rss_interval_s=0.2`, `cancel_poll_s=0.2`. No
  child is spawned when the config is absent or invalid.
- **D10 — Weights are user-supplied, hash-verified and outside the repo;
  manifests gate commercial use.** The manifest (JSON) has `id`, `family`,
  `revision`, `quantisation`, `sha256`, `size_bytes`, `license_spdx`,
  `commercial_ok`, `context_tokens` (no prompt version — `PROMPT_VERSION` is a
  code constant recorded in diagnostics and the `model` block). Before the
  first spawn in a process the app hashes the weights file (streamed SHA-256; a
  one-off multi-second read on a ~4.5 GB file, cached by path+size+mtime) and
  checks `commercial_ok is True`, a valid 64-hex `sha256` matching the file, a
  matching `size_bytes` when given, and readable manifest/weights paths; any
  failure → `MODEL_UNAVAILABLE` at the first block that reaches the model. The
  app never downloads weights or a runtime and never bundles them. The config,
  weights and manifest must resolve outside the app/repo root (`APP_ROOT`,
  `PROJECT_ROOT`); a path inside is refused as invalid config / harness exit 2.
  `commercial_ok: false` models (LFM2 without the revenue threshold, Llama/Gemma
  pending review) can be run in the experiment only if the owner edits the
  manifest and owns the licence decision (R17); the recommended set is
  Apache-2.0 (Qwen 3–4B and 7–8B, Granite 4.0 and Mistral 7B fallbacks).
- **D11 — Enablement is configuration-file only for this slice.** A single
  optional file `config.LOCAL_AI_CONFIG_PATH = config.STATE_DIR / "local_ai.json"`
  (`config.STATE_DIR = BASE_DIR / "SystemState"`; `BASE_DIR` is
  `COGNIFINANCE_BASE_DIR` or `~/CogniSuite` by default — outside the repository).
  Absent, `"enabled": false`, unparseable or malformed config → the model is
  disabled, the reason is logged, and the app behaves as today (no message; the
  file takes the `LAYOUT_UNRESOLVED` path if nothing else reads it). A config
  that is present inside the repo root is refused (treated as invalid). There is
  no UI toggle and no environment override in the app; the harness takes
  `--local-ai-config PATH`, and tests pass explicit paths. A settings UI waits
  for the kill criterion (Future Improvements).
- **D12 — A separate challenge corpus is the model's test set; the 16-document
  corpus and the 2b-2 bar are untouched.** `statement_challenge.py` builds
  `cognifinance_statements_challenge_v1`: six synthetic documents, 26 truth
  rows, one expected-abstain account-summary letter, all layouts the pre-model
  chain abstains on (the harness `auto` producer abstains on all six): a
  headerless bank with a balance chain and a dated opening-balance summary line;
  a headerless credit card with a dated "Payment due … Minimum payment …"
  summary line; a bank with unusual headers `When | Narrative | Ref | Money |
  Running` and a reference column; a headerless credit card with wrapped
  descriptions; a headerless CR/DR bank with no balance; and the
  expected-abstain letter. Same schema/generator helpers; the 16-document
  corpus bytes, digest and counts do not change. The `model` producer is the
  automatic chain with the model step enabled; the `model_only` producer calls
  `ModelRowSource` directly on every document. The challenge run uses
  `--producer model,model_only`; because no bar-subject producer is registered,
  the existing `bar` block reports `pass: null` with no `build_bar` change. The
  `BAR_APPLIES_TO` list stays `["template","positional","auto"]`; on the
  16-document corpus and on a real `--corpus` the bar is computed as today (the
  Slice 2 design D15 real-corpus bar check). There is no `--write-challenge-fixtures`
  flag; `docs/local_model.md` gives the one-line `generate_challenge_corpus(<dir>)`
  recipe for inspecting fixtures. This supersedes the Slice 2 hand-off note
  (`measurement_and_positional_extraction.md:891`) that the model producer
  would be measured on the 16-document corpus and bar: the model has its own
  corpus and criterion; the 16-document bar is unchanged.
- **D13 — The kill criterion is a table evaluated by the harness; the real
  corpus is decisive.** New report block `model`:
  `{"evaluated": bool, "decisive": bool, "corpus_id": str, "model": {id,
  manifest_sha256, prompt_version}, "census": {checked, ok, mismatched},
  "checks": [{check, value, threshold, pass}], "latency": {median_chat_s,
  max_chat_s, budget_s, cold_start_s}, "memory": {peak_commit_mb,
  peak_working_set_mb, ceiling_mb, interval_s, gpu_vram: "not measured"},
  "value": {auto_abstained_expected_rows_docs, model_resolved_docs,
  partial_geometry_docs}, "status": "pass"|"fail"|"inconclusive"|"not_evaluated",
  "pass": true|false|null}`. `evaluated` is true only when the `model` producer
  ran and the corpus is not the 16-document bar corpus (`evaluated: false`
  there; the producer table still reports the regression). `decisive` is
  derived as "no document in the corpus is synthetic": true only on the labelled
  real corpus; false on the challenge corpus (a feasibility result, never the
  kill decision). If `census.mismatched > 0` the run is `inconclusive` with
  `pass: null`; the pre-screen (D6) must reconcile first. Checks, all required:
  - `silent_wrong_rows == 0`, `silent_wrong_docs == 0`;
  - `row_accuracy >= 0.95`, `recall >= 0.95`;
  - `abstention_unexpected == 0` (every expected-rows document yields rows) and
    `abstention_ok == expected_abstain_docs` (the duplicate `abstention_missing`
    count is reported, not a separate check); `MODEL_UNRESOLVED` on a document
    whose expected outcome is abstain counts as `abstention_ok`; any other
    `MODEL_*` code is a failed document and is neither abstention nor attempted;
  - shortfall budget: the total shortfall over expected-rows documents is
    `<= floor(0.02 × label rows)` (over the same documents) **and** 0 on every
    balance-chain document (a missed balance-chain row breaks the chain and
    surfaces as `Cannot post`); a missed row on a no-oracle document inside the
    budget still lowers `recall`/`row_accuracy`, outside it fails the check;
  - `Cannot post` rows == 0; `CENSUS_MISMATCH` is not in this list (D6);
  - no `ORACLE_MISMATCH`, `CURRENCY_MISMATCH`, `PARSE_ERROR`;
  - latency (chat time, excluding the one-off cold start): `max_chat_s <= 120`
    on the challenge corpus; on the real corpus `<= 300` for a statement of up
    to 100 rows / 3 pages and `<= 900` for larger (the 15-page / 500-row stress
    document); cold start recorded separately and bounded by
    `startup_timeout_s = 90`; median reported; measured on the dev machine
    (RTX 5060 Laptop 4 GB + 31 GB RAM; the 16 GB iGPU floor is recorded as a
    support limit, not tested here);
  - memory: no `MODEL_MEMORY` kill and `peak_commit_mb <= 8192` where the peak
    is the maximum sampled value including any breach sample;
  - value: on the challenge corpus every expected-rows document is resolved
    (5/5); on the real corpus at least one document the `auto` producer abstains
    on is resolved by `model`, where
    `auto_abstained_expected_rows_docs = {d : expected_outcome == "rows" and
    auto outcome == "abstained"}`; the real-corpus run includes `auto` and is
    pre-screened with `--producer auto`; if that set is empty the run is
    `inconclusive (corpus has no geometry-abstained readable document)` —
    deferred, not failed; `partial_geometry_docs` (`auto` produced rows with
    shortfall > 0 or skipped lines non-empty) is reported, not gated;
  - the challenge state counts `Ready 12 / Unverified 14 / Cannot post 0` are a
    challenge-corpus expectation only, not a real-corpus check;
  - `decisive` is report metadata, not a check; `pass = all(checks)` when
    evaluated and not inconclusive; `pass: null` otherwise.
  If the real corpus is not available when the experiment runs, the challenge
  run proves feasibility (`decisive: false`, `status` of the feasibility run),
  the model stays off, and the decision is recorded as deferred, not passed. If
  the real run fails any check, the model is not enabled: it stays off or is
  removed, and the report records the failing check. A failure is a legitimate
  outcome; the strict bar is not softened after seeing the run.
- **D14 — No worksheet, dialog, ledger or run-log change.** Model rows are
  ordinary raw rows converted through `raw_rows_to_import_lines` and staged by
  the unchanged `prepare_worksheet`; their diagnostics use the existing keys
  (`producer`, `statement_type`, `skipped_lines`, `balance_mismatches`,
  `opening_balance`, `closing_balance`, `declared_total`, `rows_on_document`,
  `oracle`) plus model-only extras (`model_id`, `prompt_version`,
  `model_timing`, `model_memory`). File errors surface through the existing
  per-file error path (one message, zero rows, nothing posted). No new
  dependency, no packaging change, no UI change, no schema change, no OFX/QFX
  change. The only additive edits to existing modules are the anchor branch in
  `attach_statement_ids`, the `identity_anchor` passthrough in
  `raw_rows_to_import_lines`, the model step in `AutoRowSource`, the model
  wiring/activity/close in `PdfWorksheetThread`, `config.LOCAL_AI_CONFIG_PATH`,
  public wrappers in `positional_extract`, the `generate_corpus` helper in
  `statement_corpus`, and the harness.
- **D15 — Privacy and locality, within what the app controls.** Statement text
  is sent only to the loopback child the app spawned; there is no endpoint URL
  in the config, no download, no telemetry, and the app's own code makes no
  other network request (the transport is `http.client` to `127.0.0.1`, with no
  proxy lookup and no redirect). What the user-supplied runtime does with the
  prompt — including any log file it writes or any socket it opens itself — is a
  user trust decision documented in `docs/local_model.md` (R10). The prompt and
  reply are not logged or persisted; failure detail strings contain ids, codes,
  counts and HTTP statuses only — never prompt text, reply text, statement words
  or HTTP bodies; child stdout/stderr go to `DEVNULL`; the harness privacy rules
  are unchanged (real corpus and its reports outside the repository; a
  `synthetic: false` document inside the repo is refused). The `model` block
  records the model id, manifest SHA-256, prompt version, timings, memory and
  counts — never statement text. The corpus, weights and runtime stay on the
  machine.
- **D16 — Model-eligible documents: text-layer bank and credit-card statements
  only.** OFX/QFX never enter this path; invoices, receipts and projections are
  out of scope; image-only PDFs stay `NO_TEXT_LAYER`; one model per run from the
  config; no per-file model selection; `ModelRowSource` is the only model entry
  point in the app and the harness uses the same class.
- **D17 — Progress and cancel are the existing surfaces.** When the model step
  is reached the thread emits stage messages on the existing progress signal:
  `Checking local model…`, `Loading local model…` (only when the runtime is not
  ready), and `Reading <file> with the local model (block N of M)…` per request
  block; the percentage is the thread's current per-file fraction (frozen during
  a model read). Cancel (the existing button) is polled every 0.2 s, kills the
  child within ~0.3 s (0.2 s poll plus the kill), and raises `MODEL_CANCELLED`
  for the in-flight file; the worksheet marks the run cancelled and stops.
  Closing the dialog or app after a run kills any remaining child via
  `close()`/`atexit`; a parent crash is covered by the Job Object (D9). The
  dialog stays the existing window-modal one — an accepted experiment limitation
  (R21) bounded by the latency budget and the kill switch. No new dialog, no new
  screen.

## Critical User Journeys

- **CUJ 1 — Enable the model (owner, config file).** The owner writes
  `STATE_DIR/local_ai.json` (`~/CogniSuite/SystemState/local_ai.json` by
  default, outside the repo), places the user-supplied runtime, weights and
  manifest outside the repo, and starts the app. Nothing is spawned at startup;
  a clean CIBC/Tangerine import still takes the deterministic path and the model
  child is never started. Success: a headerless statement is read by the model
  and staged.
- **CUJ 2 — Harness on the challenge corpus (fake and real runtime).**
  `python statement_eval.py --synthetic-challenge --check-census` (pre-screen:
  app census equals the labels, exit 0), then `python statement_eval.py
  --synthetic-challenge --producer model,model_only --local-ai-config <cfg>
  --md <tmp>/report.md --json <tmp>/report.json`. Fake runtime: `model` block
  `evaluated: true`, `decisive: false`, `status: "pass"`, `pass: true`,
  `census: {checked: 6, ok: 6, mismatched: 0}`, `bar.pass: null`; the
  `model_only` row appears beside `model`. Real runtime: the same report with
  the real model id, latency, cold start and peak commit; `pass` is the
  feasibility result.
- **CUJ 3 — Real corpus (decisive).** Owner labels ≥20 real statements per
  `docs/statement_corpus.md` (outside the repo; at least one statement from a
  bank/layout with no shipped template, and at least one scanned statement),
  then runs: `--check-census --corpus <dir>`; `--corpus <dir> --producer auto`
  (pre-screen: confirms the set of geometry-abstained readable documents and
  records `partial_geometry_docs`); then `--corpus <dir> --producer
  deterministic,template,positional,auto,model,model_only --local-ai-config
  <cfg> --md/--json <outside paths>`. The `bar` block reports the geometry
  producers as the Slice 2 design D15 requires; the `model` block has
  `decisive: true` and the kill-criterion result; the decision is recorded in
  `docs/local_model.md` and `docs/statement_corpus.md`.
- **CUJ 4 — Import a headerless/odd-layout statement with the model enabled.**
  Auto Detect (or the chosen bank) → deterministic, template and positional
  yield nothing → model step → rows staged with the producer `model`; `Ready`
  only where a balance chain verifies, `Unverified` otherwise; census and
  coverage messages as today; review → post → run log.
- **CUJ 5 — Clean statement with the model enabled.** Clean CIBC / clean
  Tangerine / template-covered generic: the model child is never spawned; rows,
  states, coverage and ids are identical to the `auto` producer without a model.
- **CUJ 6 — Model configured but unavailable.** Runtime command missing, child
  fails to start, weights missing, SHA-256 mismatch, manifest `commercial_ok`
  not true, in-repo weights/manifest, or a runtime that binds off-loopback → at
  the first file that reaches the model: one `MODEL_UNAVAILABLE` file error,
  zero rows, nothing posted; other files in the same run still import through
  their normal producers.
- **CUJ 7 — Cancel / kill switch.** During `Reading <file> with the local model
  (block N of M)…` the user clicks Cancel: the child process tree is killed
  within ~0.3 s (0.2 s poll plus the kill), the in-flight file gets
  `MODEL_CANCELLED`, the run stops, no rows from that file are staged or posted,
  and no child survives. App close with a live child: killed; app crash: the Job
  Object kills the child.
- **CUJ 8 — Timeout, memory ceiling, and the next file.** A runtime that hangs
  past `request_timeout_s` is killed → `MODEL_TIMEOUT`; a runtime whose process
  tree private commit passes `memory_ceiling_mb` is killed → `MODEL_MEMORY`; one
  message, zero rows; the app stays usable and the **next file** starts a fresh
  child on a fresh port (the runtime state machine, D9); two consecutive start
  failures disable the model for the rest of the run with `MODEL_UNAVAILABLE`.
- **CUJ 9 — Scanned PDF with the model enabled.** `NO_TEXT_LAYER`; the model is
  never called (no child, no request).
- **CUJ 10 — Mixed run.** Headerless bank (model), clean CIBC (deterministic),
  scanned (NO_TEXT_LAYER), headerless card (model), template generic (template):
  one worksheet, per-file producers, one posting path, per-file states and
  messages.
- **CUJ 11 — Re-import with the model.** The same PDF again: same ids →
  `Already imported`, nothing re-posted. The same file under a different model
  profile that selects the same row lines: identical id set (content anchor,
  D7); a profile that selects a different row line can change an id (R4).
- **CUJ 12 — Regression on the 16-document corpus.** `--synthetic --producer
  deterministic,template,positional,auto,model --local-ai-config <cfg>`: every
  document `auto` resolves yields identical rows under `model`; `scanned_empty`
  abstains; `headerless_ambiguous` is reported (abstain or model rows; not
  gated); the `bar` block for template/positional/auto is unchanged and
  `pass: true`; `model` block `evaluated: false`; the deterministic baseline
  unchanged.
