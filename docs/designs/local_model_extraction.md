# Local Model Extraction

*   **Author:** DRJKCT
*   **Status:** Finalised after EGM review (Stages 5–9); owner amendment 2026-12-27 (3c weights: Qwen3.5-4B + Qwen3.5-9B)
*   **Date:** 2026-12-26

--------------------------------------------------------------------------------

## Overview

Slice 3 is the local-AI brief's **model experiment** (`concepts_brief_local_ai.md`
lines 260–261): "One Apache-2.0 model family, child process, span-selection
output, user-supplied weights, off by default, written kill criterion." Slices
0–2 already built the parts a model needs: the injectable `RowSource` seam with
its `PageText` / `SourceSpan` layer and the absent-by-default `ModelRowSource`
placeholder (Slice 0), the pre-write worksheet that stages, validates and
reviews every row before posting (Slice 1), and the measurement substrate — a
labelled corpus, an evaluation harness, a closed failure taxonomy, the
positional engine, seven declarative templates and the automatic chain (Slice
2).

The brief's product correction says the model is the general PDF extraction
path for arbitrary bank and credit-card statements; templates and positional
extraction are an optimisation for formats that repeat (brief lines 121–137).
Slice 2 measured the geometry layer — the deterministic bank parsers, the
matching templates and the positional engine — on sixteen synthetic formats.
All fourteen expected-rows documents were read correctly (397 of 397 label
rows), but the layer **abstains by design** on layouts it cannot resolve
(`headerless_ambiguous` → `LAYOUT_UNRESOLVED`, `scanned_empty` →
`NO_TEXT_LAYER`). There is no measured general path yet. Slice 3 asks whether a
local 3–8B Apache-2.0 model, run locally in a child process, can extract
statements the deterministic layer cannot resolve — while selecting source text
only and leaving every digit to the application.

What the experiment does:

- **Selects, never writes.** The application extracts the document's lines and
  words, letters them, and asks the model to select which lines are transaction
  rows and which words are the date, amount and balance. The application then
  resolves that selection to source characters, derives the description itself
  from the selected span, and parses every date, amount and balance with its
  existing money code. Model output contains no digits (line ids, role letters,
  `kind` and the optional `date_order` are all letter-coded), which is a
  testable invariant. Model output never supplies a value: identity, merchant
  identity, categories, currency and totals are computed by the app from source
  text, and the import fingerprint uses the existing formula over the
  app-derived date, description and amount (D7).
- **Sits behind the existing seam, last in the chain.** `ModelRowSource`
  replaces the placeholder for configured runs and is tried only after the
  pre-model chain has produced no rows; rows still go through the Slice 1
  worksheet, the single posting path and the run log. A clean statement never
  reaches the model.
- **Runs only when the owner (see Actors) sets it up.** User-supplied weights and a
  user-supplied local runtime; no weights, downloads or inference runtime in the
  base install; no new required dependency; off by default (absent configuration
  means no behaviour change: one config-file read when the worksheet thread is
  constructed).
- **Has a written kill criterion.** Pre-registered before implementation and
  evaluated by the harness on a new synthetic *challenge corpus* of layouts the
  pre-model chain abstains on, and on the labelled private real corpus from the
  Slice 2 hand-off. The model is kept for a follow-up enablement
  change only if it meets the kill criterion on real documents; if it does not,
  it stays off or is removed, and the result is recorded. Either way it remains
  disabled by default after Slice 3.
- **Stays local, to the limit of what the app controls.** The prompt is sent
  only to a child process on this machine over loopback; the config holds a
  command and no endpoint URL, and the app's own code makes no other network
  request (no download, no telemetry) and uses a transport with no proxy lookup
  and no redirects. The child is a user-supplied executable: if it wrote its own
  logs or made its own network calls the app could not detect or prevent that
  (R10). The child is started on demand, never at app startup, with a request
  timeout, a kill switch, a Windows Job Object memory limit and a 0.2 s sampler
  of the child tree's memory; a failure is one user-visible message and zero
  rows.

**Actors.** The **owner** runs the experiment: writes `local_ai.json`, supplies
the runtime, weights and manifest, labels the real corpus, confirms the
criterion numbers and owns the licence decision. The **user** imports a
statement in the app; in this slice the user has no enablement path (no UI
toggle, no settings screen), and enabling the model for users is a later change
after the real-corpus pass.

**Terms used in this document.**

- The **pre-model chain** is the deterministic bank parsers, the matching
  templates and the positional engine (`AutoRowSource` steps 1–3).
- The harness **geometry producers** are `deterministic`, `template`,
  `positional` and `auto`. The **2b-2 bar** is the harness `bar` block that
  covers `template`, `positional` and `auto` on the 16-document corpus; it is
  the acceptance block of Slice 2's two geometry cards — **2b-1** (templates,
  positional engine, row sources, worksheet total and currency checks) and
  **2b-2** (the automatic chain as the app default).
- The **kill criterion** is the model's own decision table (D13), evaluated in
  the report's `model` block. It is not the 2b-2 bar.
- The **challenge corpus** is the six-document synthetic set of D12; the **Slice
  2 hand-off** is decision D15 of the Slice 2 design
  (`docs/designs/measurement_and_positional_extraction.md`), the owner's
  labelling of real statements.

Out of scope: the model in the base install; model-authored money, identity or
categories; model confidence percentages; auto-apply; new top-level screens;
scanned/image-only PDFs (no OCR; `NO_TEXT_LAYER` stays the answer); SMB
invoices and receipts; projections; the phone route (brief open question; the
desktop experiment comes first, the phone path is weighed in Alternatives).
The full list is in Non-Goals.

### What the challenge corpus can and cannot prove

Like the Slice 2 synthetic corpus, the synthetic challenge corpus proves plumbing,
metric definitions, the digit-free output invariant, abstention and the kill
criterion's arithmetic on layouts the pre-model chain is known to miss. It
cannot prove accuracy on real statements: the model, the prompts and the
fixtures are written by the same team. The decisive run of the kill criterion
is on the labelled private real corpus (the Slice 2 hand-off, measurement design
D15), which is the owner's hand-off and not in the repository. If that corpus is
not available when the experiment runs, the synthetic run is a regression and
feasibility check only, the model stays off, and the decision is recorded as
deferred rather than passed.

## The Problem

- **The pre-model chain is not the general path.** The brief's owner correction
  (lines 121–138) says a product cannot carry one parser per bank, and the
  positional engine plus templates are an optimisation on top of a substrate,
  not a commercial answer for arbitrary layouts. Slice 2's chain is correct for
  the formats it knows; on layouts it does not recognise it abstains. Nothing
  yet extracts a statement the pre-model chain cannot read.
- **The model is only reached when the pre-model chain yields no rows.**
  `AutoRowSource` returns any non-empty row set from the templates or the
  positional engine, with any shortfall carried. A layout that the geometry
  layer reads only partially therefore never reaches the model in the app, and
  the experiment does not measure that case; partial geometry reads are outside
  this experiment (D4, Non-Goals) and are reported as `partial_geometry_docs`.
  The harness's separate `model_only` producer (D12) measures the model on every
  document, including the ones the pre-model chain resolves, so the brief's
  "is the model a workable general path" question is answered head-to-head.
- **Model-produced money is unsafe.** A model that emits `"1,234.56"` is
  producing a figure; every later check then verifies a number the model typed.
  Row identity is pinned to file key, date, the description's first 40
  characters, amount and occurrence; model-authored or model-cleaned
  descriptions would make the same PDF fingerprint differently after a model
  change and post twice. The safe contract is selection of source spans, with
  the app reading the characters, deriving the description and parsing the
  digits.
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
  (measurement design D15) is pending, so this design must separate what the
  synthetic challenge corpus proves from what only the real corpus can decide.
- **Absent-first is a hard requirement.** Every degraded state reached at
  import time ends in exactly one user-visible `MODEL_*` message and zero rows.
  A config that is missing, disabled, unparseable or malformed is not a message:
  the model is disabled, the reason is logged (D11), and the file takes today's
  `Unrecognised statement layout. The PDF was not imported.` path.

## Behaviour Deltas

| Surface | Without a local model (default: no `local_ai.json`) | With a valid local model enabled |
|---|---|---|
| App startup / idle | Unchanged; no runtime spawned, no weights read, no config required | Unchanged; the config is read once when the worksheet thread is constructed and the child is spawned only when a file reaches the model step |
| Automatic chain | deterministic → template → positional → abstain (`LAYOUT_UNRESOLVED`) | deterministic → template → positional → **model** → abstain; the model runs only when the three earlier steps yield no rows and the PDF has text; rows from an earlier step are never overridden; `NO_TEXT_LAYER` never reaches the model; partial geometry reads are not retried by the model (D4) |
| Rows, states, coverage, totals, posting | Unchanged | Model rows are staged exactly like positional rows: `Ready` only with a verified `balance_chain`; `statement_total` rows `Unverified` (mismatch → every postable row `Cannot post`); `cr_dr`/`credit_card_charges`/no-oracle rows `Unverified`; census shortfall and incomplete coverage as today; currency guard as today; the same single writer, dialog, run log and states — no worksheet behaviour change |
| Import fingerprint | `file_key::date::desc[:40]::amount::occurrence` | Unchanged: the same existing formula over the app-derived date, description and amount; two profiles that select the same row lines produce the same id set, and no fingerprint module is edited (D7) |
| File errors / messages | `Unrecognised statement layout. The PDF was not imported.` (model disabled), `This PDF has no readable text; it may be a scanned image. Nothing was imported.` | Model codes `MODEL_UNAVAILABLE`, `MODEL_TIMEOUT`, `MODEL_MEMORY`, `MODEL_OUTPUT`, `MODEL_UNRESOLVED`, `MODEL_CANCELLED`, each with exactly one message, zero rows, nothing posted; a `MODEL_*` failure is a failed file, not a layout abstention; an expected-abstain document that ends as an abstention (including `MODEL_UNRESOLVED`) counts toward `abstention_ok`; a `MODEL_*` failure other than `MODEL_UNRESOLVED` on such a document is counted as `failed_expected_abstain` (must be 0) (D13); `NO_TEXT_LAYER` unchanged |
| Import progress / cancel | `Parsing <file>...`; Cancel stops between files | When the model step runs: `Checking local model…`, `Loading local model…` (only when startup is needed) and `Reading <file> with the local model…` on the existing progress signal; Cancel kills the child within ~0.3 s and stops the run; the existing window-modal dialog is the only surface (R20) |
| Harness | producers deterministic, template, positional, auto; 16-document corpus; 2b-2 bar | Adds the `model` producer (the chain with the model step) and the `model_only` producer (the model on every document), the challenge corpus (`--synthetic-challenge`), `--local-ai-config`, a census comparison inside `--validate-corpus`, and the `model` decision block. The 2b-2 `bar` block and `BAR_APPLIES_TO` are unchanged; the bar is evaluated only on the 16-document corpus and on a non-synthetic (real) corpus — on the challenge corpus it reports `pass: null` with the reason that the challenge corpus is the model decision set; the geometry producers' own `CENSUS_MISMATCH` behaviour is unchanged. The model runs include `auto` so `value` and `partial_geometry_docs` have one shape on both corpora |
| Config / artifacts | No `local_ai.json`, no manifest, no weights | Optional `STATE_DIR/local_ai.json` (`config.STATE_DIR = BASE_DIR / "SystemState"`; `BASE_DIR` is `COGNIFINANCE_BASE_DIR` or `~/CogniSuite` by default — outside the repository) plus user-supplied `model_manifest.json`, weights and runtime command; absent/disabled/unparseable/malformed config = disabled (today's behaviour, logged); config, weights and manifest inside the repo are refused |
| Packaging / dependencies | Unchanged | Unchanged: no new requirement, no bundled runtime/weights, no spec/bundle change; the runtime and weights are user-supplied |
| Ledger / schema / run log / OFX/QFX / templates / pre-model chain | Unchanged | Unchanged |

## Goals

- **G1 — Span selection with no model-authored digits, and an app-derived
  description.** The model receives the document as lettered source lines and
  returns only letter ids, role letters and letter enums:
  `kind` (`row`/`cont`/`opening`/`closing`/`total`), a role string per selected
  line (`D` date, `A` amount, `B` balance, `I` ignore, `S` description word;
  `S`/`I` are accepted on a row line and ignored for the app-derived
  description extent; `S` is required on a `cont` line, where `D`/`A`/`B` are
  invalid) and an optional `date_order` (`dmy`/`mdy`/`ymd`). The application
  resolves the selection to source characters, derives the description itself
  (the contiguous source words strictly between the last `D` word and the
  first `A`/`B` word, excluding CR/DR marker words, plus all words of
  continuation lines), and parses every date, amount and balance with the
  existing code. A reply containing any digit is rejected; a test asserts the
  digit-free invariant, and two model profiles that select the same row lines
  produce the same id set (D7).
- **G2 — A real `ModelRowSource` behind the existing seam.** The Slice 0
  placeholder becomes a working row source when a local model is configured;
  absent or disabled it still raises `RowSourceNotConfigured`, and the
  automatic chain ends as today. The model is the last step of the chain
  (deterministic → template → positional → model → abstain) and only runs when
  local AI is enabled. Rows go through `prepare_worksheet`, the worksheet
  dialog and `post_worksheet_rows`; the single writer, states, census, coverage
  and run log are unchanged.
- **G3 — Child-process runtime with a kill switch, a hard memory ceiling and
  no orphan on parent death.** The runtime is a user-supplied local executable
  started on demand (never at app startup) and reused across the files of one
  run; the parent enforces a startup timeout, a single request timeout (300 s),
  cancel polling (0.2 s), a Windows Job Object memory limit at 8192 MB with a
  0.2 s sampler of the child tree's `peak_total_mb` (private commit plus
  working set) and a kill switch (user cancel, app exit, timeout, ceiling
  breach); the Job Object's kill-on-close kills the child if the app itself
  dies; a killed or failed request
  posts nothing and yields one user-visible message; no partial row set is ever
  returned as a clean read; the app's own code makes no network request except
  to the loopback child it spawned (D8, D15).
- **G4 — User-supplied weights and a manifest.** No weights or inference runtime
  are bundled or downloaded by the app. A model artifact is a manifest with id,
  family, revision, quantisation, SHA-256, size, licence SPDX, `commercial_ok`
  and context tokens; only a `commercial_ok: true` artifact whose bytes match
  the hash may be enabled. The recommended set is Apache-2.0: Qwen (the owner's
  decision: a 3–4B speed floor and a 7–8B target; Granite 4.0 or Mistral 7B are
  fallbacks if the family fails). LFM2, Llama and Gemma are excluded from the
  recommended set: an artifact with `commercial_ok: false` is refused by the
  manifest gate and can be run only if the owner edits the manifest and owns
  the licence decision (D10, R17).
- **G5 — Measured, not assumed.** A `model` producer (the chain with the model
  step) and a `model_only` producer (the model on every document) are registered
  in `statement_eval.py` and measured with the same harness and metrics on a
  new synthetic **challenge corpus** (layouts where the pre-model chain
  abstains — D12) alongside the unchanged 16-document corpus and its bar. The
  model is reported in its own `model` decision block; the 2b-2 `bar`
  (template, positional, auto) is unchanged. Latency and peak memory are
  reported per document; the 16 GB iGPU floor is
  recorded as a limit where the dev machine differs.
- **G6 — A written kill criterion, pre-registered.** The normative check list
  is D13 (Verification Plan); the numbers below are short form. On the
  challenge corpus and on the labelled real corpus: no silent-wrong rows,
  `row_accuracy >= 0.95`, safe abstention, total shortfall within budget (≤ 2%
  of label rows over expected-rows documents, 0 on every balance-chain
  document), no `Cannot post` rows, no balance mismatches on balance-chain
  documents, no `ORACLE_MISMATCH`/`CURRENCY_MISMATCH`/`PARSE_ERROR` codes,
  latency within the D13 budget (chat time per statement: ≤ 120 s challenge,
  ≤ 300 s real for a statement up to 100 rows / 3 pages; cold start ≤ 90 s
  separately; measured on the dev machine, the 16 GB iGPU floor recorded as a
  support limit), `peak_total_mb <= 8192` with no `MODEL_MEMORY` kill, and on
  the real corpus at least one document the `auto` producer abstains on is
  resolved by `model`. Documents over the line cap abstain (`MODEL_UNRESOLVED`)
  and are outside this experiment. A failed real run means the model is kept
  off or removed and the result is recorded. The criterion is strict; a likely
  outcome for a 3–8B model over ≥ 20 real statements is that a check fails and
  the model is not enabled — that is a legitimate, recorded result, not a
  reason to soften the criterion after the fact.
- **G7 — Local only, within what the app controls.** The prompt is sent only to
  the loopback child the app spawned; the config carries no endpoint URL; the
  app's own code makes no other network request (no download, no telemetry) and
  uses `http.client` to `127.0.0.1` so there is no proxy lookup and no
  redirect; the parent verifies after readiness that the port is bound to
  loopback (bind-scope probe — D8); weights are hash-verified;
  prompt and reply are not logged or persisted; failure details contain no
  statement text. The runtime binary's own logging or network behaviour is the
  owner's trust decision, as the party who supplies the runtime (R10). The
  private corpus stays outside the repository.
- **G8 — Scope kept.** No new required dependency in `requirements.txt`; no
  weights or runtime in the repo or the app bundle; no ledger schema change; no
  OFX/QFX path change; no model-authored value, description or role letter in
  fingerprint, merchant identity, categories or currency (the app-derived
  description keeps the existing formula profile-stable for the same row
  lines — D7); no auto-apply; no new top-level screen; no refactor
  of the positional engine; Slice 1/2 behaviour unchanged when the model is
  absent or disabled; both test gates green; no commit by the agent.

## Non-Goals

- **No model in the base install.** No weights, downloads, runtime or inference
  library in `requirements.txt` or the packaged app; no automatic download of
  anything. The owner supplies the runtime and the weights.
- **No model-authored values.** No model tokens for amounts, dates, balances,
  descriptions used for identity, merchant identity, categories, currency,
  totals or projections; no "fill a schema" output; no model confidence
  percentages; no second meaning for green; no auto-apply.
- **No model-chosen description extent.** The description is the source span
  the application derives from the selected date/amount words (D2); the model's
  role letters inside that span are ignored for the description.
- **No OCR for scanned PDFs.** Image-only pages remain `NO_TEXT_LAYER`; the
  model reads text-layer PDFs only.
- **No new screens.** Enablement for this slice is configuration-file only
  (`STATE_DIR/local_ai.json`, absent by default); a settings UI waits for the
  kill criterion. No new top-level navigation, no new sidebar entry.
- **No replacement of the pre-model chain.** The bank parsers, templates and
  positional engine keep priority; the model is tried only when they produce no
  rows, and a clean statement never reaches it. **Partial geometry reads are
  out of scope for this experiment** (the chain does not retry a partially read
  file with the model); they are reported as `partial_geometry_docs`.
- **No refactor of the positional engine.** The three sign rules are
  re-implemented in the model module for the experiment; unifying the helper is
  a follow-up change if the model is enabled (Future Improvements).
- **No fingerprint change.** The existing `attach_statement_ids` formula and
  its inputs stay unchanged; the app-derived date, description and amount keep
  model rows profile-stable for the same row lines (D7).
- **No chunking of large documents.** A document over the line cap (150 lines)
  or character cap (60,000 chars) abstains (`MODEL_UNRESOLVED`); splitting large
  statements into several requests is a Future Improvement. The 500-row /
  15-page stress case is outside this experiment.
- **No real-corpus collection here.** Labelling the private corpus is the
  owner's Slice 2 hand-off (measurement design D15); this slice defines the
  criterion that the real run will decide and runs the synthetic challenge
  corpus in the meantime.
- **No phone route, no SMB invoices, no receipts, no projections, no schema
  change.** The phone path is weighed in Alternatives; invoices and receipts
  are a separate product; the ledger's arithmetic stays in the engine.

## Decisions

- **D1 — The reply is letter-coded selection, never values.** The model replies
  with JSON: `{"date_order": "dmy"|"mdy"|"ymd", "rows": [{"line": "<id>",
  "kind": "row"|"cont"|"opening"|"closing"|"total", "roles": "<letters>"}]}`.
  Line ids are base-26 letters (`a`..`z`, `aa`..) over the document's clustered
  lines in reading order; the document is capped at 150 lines (D5). `roles` has
  one letter per word of the selected line, where the line's words are
  `line["words"]` (the same list the prompt renders and the parser reads; not
  re-tokenised): `D` date, `A` amount, `B` balance, `I` ignore, `S` description
  word. `S`/`I` are accepted on a row line and are ignored for the app-derived
  description extent (D2); `S` is required on a `cont` line, where `D`/`A`/`B`
  are invalid. Any digit anywhere in the reply rejects the whole response
  (`MODEL_OUTPUT`, after one retry — D5). The model selects the row lines, the
  date/amount/balance words, the continuation lines and the validation lines;
  the description is app-derived (D2). Rationale: brief line 49 ("no model
  output contains a digit" is testable); a numeric row id, a character offset
  or a model-chosen description extent each break that invariant or let the
  model steer identity. Rejected alternatives: numeric ids; character offsets;
  model-chosen description; free-text or schema-filled values.
- **D2 — The application parses every value, derives the description and owns
  every rule.** Roles are resolved to source words (the line's word list is the
  single token list for prompt, role length and parsing). On a row line the
  date is the `D` words (one contiguous run), the amount is the single
  money-shaped `A` word, the balance is the single money-shaped `B` word if
  present, and the **description is the contiguous source words strictly
  between the last `D` word and the first `A`/`B` word**, excluding CR/DR
  marker words; the model's role letters inside that span do not change the
  description. Every word of each `cont` line joins the previous row's
  description in source order. Any CR/DR-shaped word immediately before or
  after the amount token is part of the amount text regardless of its role
  letter; the CR/DR marker predicate is the engine's
  (`positional_extract.cr_dr_marker(word)`, a thin public wrapper over
  `_has_cr_dr` / `_CR_DR_SUFFIX_RE` / `_CR_DR_PREFIX_RE`). Dates go through
  `parse_date` with the per-order tuple and the order-free formats (D3);
  amounts and balances go through the public wrappers
  `parse_amount_with_marker(text, style=None) -> tuple[Decimal | None,
  str | None]` and `parse_amount` (CR/DR markers, locale auto style) — a
  money-shaped token fails only when its parsed `Decimal` is `None`; account
  type through `infer_account_type(statement_type, title_text, detected)` where
  `title_text` is the first three non-empty lines' text and `detected` is
  `{"balance"}` when any row has a `B` role, else the empty set; sign through
  `infer_sign_rule(account_type, detected, amount_texts)` where `amount_texts`
  are the row amount texts (CR/DR markers included) — the three rules only:
  `balance_chain`, `cr_dr`, `credit_card_charges`; currency through
  `infer_currency(title_text)`. The balance chain and statement-total checks
  are the existing ones; the sign/balance loop is re-implemented in
  `model_extract` for the experiment (the positional engine is not edited) and
  a test feeds the same raw rows through both implementations and asserts the
  same `balance_check`/state outcomes. Every helper abstention
  (`UnsupportedStatementError` with `LAYOUT_UNRESOLVED`) raised inside
  `resolve_selection` is mapped to `MODEL_UNRESOLVED`. There is no
  `default_outflow`, no `debit_credit` rule and no model-chosen currency.
- **D3 — Date order is app-inferred and pinned; the hint is advisory.** Per
  order, the numeric formats tried **first** are: `dmy` = `%d/%m/%Y`,
  `%d.%m.%Y`, `%d-%m-%Y`; `mdy` = `%m/%d/%Y`, `%m-%d-%Y`; `ymd` = `%Y-%m-%d`,
  `%Y/%m/%d`. The order-free formats tried afterwards are `%d %b %Y`, `%b %d
  %Y`, `%d %b %y`, `%d-%b-%Y`, `%b %d`; the slashed and dotted defaults are not
  in the fallback list. Evidence: month-name and ISO dates are order-free; a
  slashed date is ambiguous unless a component is greater than 12; a dotted
  date (`11.05.2025`) counts as `dmy` evidence and parses as 11 May. If the
  selected dates carry unambiguous evidence the evidence decides and a
  disagreeing `date_order` is ignored; if the evidence itself conflicts across
  selected dates (one date only `dmy`, another only `mdy`) the reply is
  rejected as `MODEL_OUTPUT`; if the document is ambiguous the hint is required
  (missing hint → `MODEL_OUTPUT`) and used; a date that parses under no format
  is a skipped row (`DATE_UNPARSEABLE`). Tests cover `11/05/2025` under
  `dmy`/`mdy`/`ymd`, the dotted date (`11.05.2025` → 11 May), a contradicted
  hint (ignored) and conflicting evidence (`MODEL_OUTPUT`).
- **D4 — The model is the last step of the automatic chain, tried only on
  geometry abstention with text.** Order: deterministic → matching template →
  positional → model → abstain. Steps 1–3 are unchanged; a row set from any
  earlier step is never overridden; `NO_TEXT_LAYER` is raised before the model
  is considered (image-only PDFs never reach it); a partial read (rows > 0 with
  shortfall or skipped lines) is *not* retried by the model — that is out of
  scope for this experiment and is reported as `partial_geometry_docs` (D13).
  With no model source (`model_source is None`) the chain raises
  `LAYOUT_UNRESOLVED` exactly as today. `extract_with_model` raises
  `ModelFailure` (code + statement-free detail) for the `MODEL_*` codes;
  `ModelRowSource.parse` maps a `ModelFailure` to
  `UnsupportedStatementError(message, code=code)` and the chain propagates it
  as the file's failure code and message, not as `LAYOUT_UNRESOLVED`; a model
  `MODEL_UNRESOLVED` replaces the generic layout abstention. After two
  consecutive start failures the model is disabled for the remainder of the
  run: a later file that needs the model raises `MODEL_UNAVAILABLE` (no spawn
  attempted), while files the pre-model chain resolves import normally (D9).
  The harness's `model_only` producer runs the model on every document
  independently of the chain to give the head-to-head measurement against the
  pre-model chain (D12).
- **D5 — One request per document; whole-reply rejection only for a digit or
  unparseable JSON; per-entry drops otherwise.** The document's line model is
  sent as **one request**; `max_lines` (default 150) and `max_prompt_chars`
  (default 60,000, measured on the rendered `DOCUMENT LINES:` payload, not the
  system prompt) are hard caps — a document over either raises
  `MODEL_UNRESOLVED` before anything is sent. A reply containing any digit, or
  JSON that cannot be parsed / has the wrong top-level shape (`rows` not a
  list), is retried once with a no-statement-text correction hint; if it fails
  again the **file** raises `MODEL_OUTPUT` (zero rows). Per entry, a structural
  problem is dropped as a skipped line `MODEL_ROW_INVALID` (reason names the
  rule) and the rest of the reply is kept: unknown or duplicate line id, a role
  letter outside `{D,S,A,B,I}`, a role length different from the line's word
  count, a `row` with no `D`, no contiguous `D` run or no `A`, a `row` whose `A`
  run does not contain exactly one money-shaped token or whose `B` run contains
  more than one money-shaped token, a `cont` with `D`/`A`/`B` or no `S` or
  before any row, an `opening`/`closing`/`total` with anything other than
  exactly one money-shaped `A` and `I`'s, or a second `opening`/`closing`/
  `total` (document-level: the first valid one wins, later ones are dropped).
  Content rules: a selected row whose date does not parse is skipped
  (`DATE_UNPARSEABLE`); whose amount does not parse is skipped
  (`AMOUNT_UNPARSEABLE`); whose amount is 0.00 is skipped (`ZERO_AMOUNT`); a
  credit/payment row on a card layout is skipped (`UNSUPPORTED_CREDIT_ROW`); an
  unparseable balance leaves `balance=None` (`balance_check="unverified"`); an
  empty description span is skipped (`UNMATCHED_LINE`, reason "no description
  words between the date and the amount"); opening/closing/total lines with an
  unparseable amount are ignored (no oracle claimed). After resolution, zero
  rows, an undeterminable account type, an undeterminable sign rule or an
  over-cap document raise `MODEL_UNRESOLVED`. The six `MODEL_*` messages
  (Component 1, re-exported in Component 2) and the six skipped-line codes
  (Component 2) are listed there; the digit invariant is absolute and never
  dropped per entry.
- **D6 — Census is app-derived, model-independent and pre-registered; a census
  disagreement is inconclusive, not a failure.** `census_candidates(
  document_lines)` counts lines that contain at least one date-shaped token and
  at least one money-shaped token, excluding only: footer lines matching `page
  X of Y` or `card number`; and lines whose normalised text contains one of the
  summary phrases `opening balance`, `closing balance`, `previous balance`,
  `balance brought forward`, `balance carried forward`, `new balance`,
  `payment due`, `minimum payment`, `statement period`, `amount due`, `total
  purchases`, `total payments`, `total amount`, `total due`, `total for`; a
  bare `total` matches only when `total` is the line's first word and no other
  alphabetic word appears before the first money token (so `Total 1,234.56`
  matches and `TOTAL FITNESS 05/11/2025 20.00` does not). There is **no
  title-area exclusion in the census**: the first three non-empty lines are
  used only as `title_text` for the account/type and currency inference (D2),
  and a title/header line simply is not a candidate unless it carries both a
  date shape and a money token — dropping the title-area clause is what makes
  the predicate agree with the labels (a CIBC title+header line, a Tangerine
  title/header, and `challenge_headerless_card`'s two-line title do not
  swallow their first row). The model's `opening`/`closing`/`total` lines are
  **not** excluded either: a candidate line the model marks as a validation
  line still counts in the census, so the model cannot shrink its own
  denominator and a mis-marked row shows as shortfall. The census is a pure
  function of the document lines (model output is never an input).
  `rows_on_document` for the model path is this count; the shortfall (`max(0,
  rows_on_document − rows)`) flows to the worksheet exactly as it does for
  positional rows. `expected_candidates` keeps its existing meaning (the
  transaction-row count per `docs/statement_corpus.md`; `headerless_ambiguous`
  is 3 — its three row lines — `scanned_empty` is 0), so the geometry
  producers' census and `CENSUS_MISMATCH` are unchanged; the guide gains the
  formula, the vocabulary and the D2 description rule. The existing
  `--validate-corpus` mode gains the census comparison, **appended** to the
  existing `Corpus valid: <corpus_id> — N documents, digest <digest>` line:
  per document `id: app=N expected=M ok|MISMATCH` and a summary `census K/N
  ok`; schema validation still runs first; exit 0 when all match and 2 (the
  existing corpus-error code) otherwise; the `--synthetic` branch gains the
  same comparison. CUJ 2/3 run `--validate-corpus` **before** the model run;
  expected: the 16-document corpus 16/16 ok (labels unchanged — no digest or
  pinned test changes), the challenge corpus 6/6 ok, a text-less PDF `0/0 ok`
  (`read_document_lines` returns `[]`, no error). A disagreement between the
  app census and `expected_candidates` makes the `model` block `inconclusive`
  (pass `null`), not failed; `CENSUS_MISMATCH` is therefore not in the model
  block's forbidden-code gate.
- **D7 — The fingerprint is unchanged; the app-derived description makes it
  profile-stable.** `attach_statement_ids` and its formula
  (`file_key::date::desc[:40]::amount::occurrence`) are **not edited**. Under
  D2 the app derives date, amount and description from the selected source
  words, so two model profiles that select the same row lines and the same
  `D`/`A` words produce the same description and therefore the same id set
  under the existing formula; a profile that selects different `D`/`A` words
  changes `date_part`/`amount_part` and the id (R4), as does a reader change
  that alters a row line's words. There is no `identity_anchor`, no
  `raw_rows_to_import_lines` key and no fingerprint-module edit. The Slice 0
  `PageText`/`SourceSpan` layer is not consumed by this slice: the line model
  returns plain lines (`page`, `text`, `words`); a follow-up may move span
  resolution into the seam. Test: two scripted profiles that select the same
  row lines with different role letters inside the description span yield the
  same id set under the existing formula; non-model ids are byte-for-byte
  unchanged. The matcher's actual reach (unreconciled non-mobile rows only,
  equal amounts, a date within 14 days, merchant similarity ≥ 0.6) is recorded
  in R4; a reconciled-row duplicate is a residual risk and a follow-up if the
  real corpus shows it.
- **D8 — The runtime is a user-supplied local command speaking OpenAI-compatible
  chat completions over loopback, with no proxy, no redirect and a bind-scope
  probe.** The app allocates a free `127.0.0.1` port, substitutes `{host}`
  (`127.0.0.1`), `{port}` and `{weights}` into the configured argv list (no
  shell; the config must contain `{host}`, `{port}` and `{weights}` — a command
  without them is invalid), spawns the child, polls `GET /v1/models` until
  ready, then sends `POST /v1/chat/completions` with `model` = the manifest id,
  `messages`, `temperature: 0`, `max_tokens` = `max_output_tokens`, `stream:
  false` and, when `runtime.json_mode` is true (default), `response_format:
  {"type": "json_object"}`; a runtime that rejects `response_format` with HTTP
  400 is retried once without it and the fallback is recorded (`constrained:
  false`). The transport is `http.client.HTTPConnection("127.0.0.1", port)` —
  stdlib `http.client` has no proxy lookup and no redirect following; `urllib`
  (whose default opener installs a proxy handler and follows redirects) is not
  used. After readiness the parent runs a **bind-scope probe**: it attempts a
  TCP connection to the machine's non-loopback IPv4 address on the allocated
  port; if the connection is **accepted** the runtime is bound beyond loopback
  and is killed with `MODEL_UNAVAILABLE`; a **refused** probe is the pass case.
  The allocation race (another local process taking the port between allocation
  and bind) is accepted and documented: it is in the same trust domain as the
  user-supplied runtime, and no TCP-table/PID/`/proc` walk is built for an
  experiment. The config holds a command, not an endpoint URL, so the app has
  nothing to point elsewhere; a user-supplied runtime can still reach the
  network itself (R10). Verified recipes (documented, not shipped): llama.cpp
  `llama-server` (recommended recipe passes `--no-mmap` — D9), Basalt `serve`,
  Ollama's OpenAI-compatible endpoint. HTTP 400/413 from the runtime is
  `MODEL_UNRESOLVED` (limit or unusable request, status logged); any other
  non-200 or a connect/transport failure is `MODEL_UNAVAILABLE`.
- **D9 — Child lifecycle, kill switch, hard memory ceiling and orphan guard
  (Windows).** The runtime is a small state machine `stopped → starting → ready
  → failed`. The child is spawned lazily on the first file that reaches the
  model step (never at app startup, never for a clean statement or a scanned
  PDF), reused across the files of one worksheet run, and terminated when the
  run ends (`close()` in the thread's `finally`), on app exit (`atexit`), on
  user cancel, on the single request timeout and on a ceiling breach. Any kill
  or transport failure marks the runtime `failed`; the next file starts a fresh
  child on a fresh port; two consecutive start failures disable the model for
  the remainder of the run (D4: later model-needing files raise
  `MODEL_UNAVAILABLE`, no spawn attempted). The **primary orphan guard** is a
  Windows Job Object with `JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE`, and the same
  Job Object carries `JOB_OBJECT_LIMIT_JOB_MEMORY` (`ProcessMemoryLimit =
  memory_ceiling_mb`) as the **hard ceiling** — with the recommended
  `--no-mmap` recipe the weights are private commit and the job limit covers
  them. A 0.2 s sampler of the child tree's **private commit plus working set**
  records `peak_total_mb`; it is the reported/checked quantity and also kills
  at `memory_ceiling_mb` when the total exceeds it (a secondary guard for
  file-mapped weights that a job commit limit does not count; `peak_commit_mb`
  and `peak_working_set_mb` are reported as components; GPU/VRAM is out of
  scope and not measured). Cancel is polled every 0.2 s; `request_timeout_s =
  300` is the single request timer (no separate document deadline). This
  experiment targets Windows (the product platform); on non-Windows the Job
  Object and the sampler are not available and only `terminate()`/`atexit`
  apply — recorded as a limitation, not a branch suite. Defaults:
  `max_lines=150`, `max_prompt_chars=60000`, `max_output_tokens=4096`,
  `startup_timeout_s=90`, `request_timeout_s=300`, `memory_ceiling_mb=8192`,
  `json_mode=true`; code constants (not config keys): `temperature=0`,
  `rss_interval_s=0.2`, `cancel_poll_s=0.2`. No child is spawned when the
  config is absent or invalid. `CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW` is
  OR'd from `config._NO_WINDOW`; failure detail strings are statement-free.
- **D10 — Weights are user-supplied, hash-verified and outside the repo;
  manifests gate commercial use.** The manifest (JSON) has `id`, `family`,
  `revision`, `quantisation`, `sha256`, `size_bytes`, `license_spdx`,
  `commercial_ok`, `context_tokens` (no prompt version — `PROMPT_VERSION` is a
  code constant recorded in diagnostics and the `model` block).
  `context_tokens` must be at least `max_output_tokens + ceil(max_prompt_chars /
  3)` (≈ 24,096 with the defaults), so a document that passes the line/char
  caps fits the context. Before the first spawn in a process the app hashes the
  weights file (streamed SHA-256; a one-off multi-second read on a ~4.5 GB
  file, cached by path+size+mtime) and checks `commercial_ok is True`, a valid
  64-hex `sha256` matching the file, a matching `size_bytes` when given, and
  readable manifest/weights paths; any failure → `MODEL_UNAVAILABLE` at the
  first file that reaches the model. The app never downloads weights or a
  runtime and never bundles them. The app/repo root is `config.PROJECT_ROOT`,
  defined as `config.APP_ROOT` (one value — the existing frozen-aware root, no
  second `__file__` root); `config.inside_project(path, root=None)` defaults to
  it. An in-repo **config** path disables the model (`load_local_model_config`
  → `None` + log; harness exit 2); an in-repo **weights or manifest** path is a
  verification failure (`MODEL_UNAVAILABLE` at the first model-reaching file;
  harness exit 2). `commercial_ok: false` models (LFM2 below its US$10M
  annual-revenue threshold, Llama/Gemma pending review) can be run in the
  experiment only if the owner edits the manifest and owns the licence decision
  (R17); the recommended set is Apache-2.0 (Qwen 3–4B and 7–8B, Granite 4.0 and
  Mistral 7B fallbacks).
- **D11 — Enablement is configuration-file only for this slice.** A single
  optional file `config.LOCAL_AI_CONFIG_PATH = config.STATE_DIR / "local_ai.json"`
  (`config.STATE_DIR = BASE_DIR / "SystemState"`; `BASE_DIR` is
  `COGNIFINANCE_BASE_DIR` or `~/CogniSuite` by default — outside the repository).
  Absent, `"enabled": false`, unparseable or malformed config → the model is
  disabled, the reason is logged, and the app behaves as today (no message; the
  file takes the `LAYOUT_UNRESOLVED` path if nothing else reads it). A config
  resolving inside `config.PROJECT_ROOT` is refused (treated as invalid). The
  code reads `config.LOCAL_AI_CONFIG_PATH` through the module attribute at call
  time (so tests and the harness can monkeypatch it). There is no UI toggle and
  no environment override in the app; the harness takes `--local-ai-config
  PATH`, and tests pass explicit paths. A settings UI waits for the kill
  criterion (Future Improvements).
- **D12 — A separate challenge corpus is the model's test set; the 16-document
  corpus and the 2b-2 bar are untouched.** `statement_challenge.py` builds
  `cognifinance_statements_challenge_v1`: six synthetic documents, 26 truth
  rows, one document with `expected_outcome: "abstain"` (so the harness derives
  `expected_abstain_docs == 1`; it is not a manifest field), all layouts the
  pre-model chain abstains on (the harness `auto` producer abstains on all
  six): a headerless bank with a balance chain and a dated opening-balance
  summary line; a headerless credit card with a dated "Payment due … Minimum
  payment …" summary line; a bank with unusual headers `When | Narrative | Ref
  | Money | Running` and a reference column; a headerless credit card with
  wrapped descriptions; a headerless CR/DR bank with no balance; and the
  expected-abstain letter. Specs are built through the existing spec/render
  path: the three headerless documents use `header=()` + `row_texts`;
  `challenge_odd_headers` uses a new `_LAYOUTS` entry `odd_headers` with
  columns `when`, `narrative`, `ref`, `money`, `running` at fixed x positions
  and a `column_order` (`LAYOUT_COLUMNS` is derived from `_LAYOUTS`; only
  `_LAYOUTS` is edited), and its header is drawn through that layout. Each
  document's title/header line counts are pinned in the spec: doc 1 three title
  lines plus the dated opening-balance line (excluded by the `opening balance`
  phrase); doc 2 two title lines plus the dated payment-due line (excluded by
  the phrases); doc 3 two title lines, the header, and an opening balance; doc
  4 two title lines; doc 5 two title lines; doc 6 three title lines plus prose.
  `statement_corpus.py` gains the `make_spec`/`bank_truth`/`credit_truth`/
  `render_document`/`write_json` aliases and a `generate_corpus(root, specs,
  corpus_id)` helper; the 16-document corpus bytes, digest and counts do not
  change. The `model` producer is the automatic chain with the model step
  enabled; the `model_only` producer calls `ModelRowSource` directly on every
  document. The challenge run uses `--producer auto,model,model_only` (so
  `value` and `partial_geometry_docs` have one shape on both corpora). The bar
  keeps `build_bar` and `BAR_APPLIES_TO` unchanged and its four-key output for
  the 16-document corpus and a non-synthetic `--corpus`; on the challenge
  corpus `build_report` overrides it to `{applies_to, thresholds, producers: {},
  pass: null, reason: "the challenge corpus is the model decision set"}` (the
  `reason` key is present only when the bar is not applicable; markdown renders
  it). The real-corpus hand-off composition is extended (item 2/19 and
  `docs/statement_corpus.md`): at least one statement from a bank/layout with
  no shipped template (`expected_outcome: "rows"`) and at least one scanned
  statement. `docs/statement_corpus.md` gains the D6 census formula and
  vocabulary, the D2 description rule, the composition line and the real-run
  decision record. There is no `--write-challenge-fixtures` flag;
  `docs/local_model.md` gives the one-line `generate_challenge_corpus(<dir>)`
  recipe. This supersedes the Slice 2 hand-off note
  (`measurement_and_positional_extraction.md:891`) that the model producer
  would be measured on the 16-document corpus and bar: the model has its own
  corpus and criterion; the 16-document bar is unchanged.
- **D13 — The kill criterion is a table evaluated by the harness; the real
  corpus is decisive.** New report block `model`:
  `{"evaluated": bool, "decisive": bool, "corpus_id": str, "model": {id,
  manifest_sha256, prompt_version}, "census": {checked, ok, mismatched},
  "checks": [{check, value, threshold, pass}], "latency": {median_chat_s,
  max_chat_s, budget_s, cold_start_s}, "memory": {peak_total_mb,
  peak_commit_mb, peak_working_set_mb, ceiling_mb, interval_s, gpu_vram: "not
  measured"}, "value": {expected_rows_docs, expected_rows_docs_resolved,
  auto_abstained_expected_rows_docs, model_resolved_docs,
  partial_geometry_docs}, "reported": {silent_wrong_docs, recall, precision,
  balance_mismatches}, "status": "pass"|"fail"|"inconclusive"|
  "not_evaluated", "reason": str|null, "pass": true|false|null}`.
  `evaluated = ("model" in producers and corpus.id != SYNTHETIC_CORPUS_ID)`
  (`evaluated: false` on the 16-document corpus; the producer table still
  reports the regression); `decisive = (_corpus_kind(corpus.root) ==
  "non_synthetic")`; `corpus_id = corpus.id`; `reason` is set on
  `inconclusive`/`not_evaluated` only. The block's census is computed
  independently of outcome over **every** corpus document
  (`census_candidates(read_document_lines(pdf))` against
  `labels.expected_candidates`; `checked` = number of documents); a mismatch →
  `status: "inconclusive"`, `pass: null`, reason "census disagreement —
  reconcile the label or the predicate before the decisive run". A
  non-synthetic run without `auto` → `inconclusive`, reason "auto producer not
  run". A challenge run without `auto` leaves `auto_abstained_expected_rows_docs`,
  `model_resolved_docs` and `partial_geometry_docs` `null` (the expected-rows
  values are still computed). Checks (slugs in `checks[].check`), all required:
  - `silent_wrong_rows` == 0;
  - `row_accuracy` >= 0.95;
  - `abstention_unexpected` == 0; `abstention_ok` == expected_abstain_docs;
    `failed_expected_abstain` == 0 (expected-abstain documents whose failure
    code is a `MODEL_*` other than `MODEL_UNRESOLVED`; computed in the block
    builder from the per-document outcomes — no `summarize_documents` edit);
  - `shortfall`: total over expected-rows documents `<= floor(0.02 × L)` (L =
    label rows over those documents) **and** 0 on every balance-chain document
    (balance-chain documents are identified by the label `oracle ==
    "balance_chain"`; a missed balance-chain row surfaces as a `Needs a check`
    row and a balance mismatch, not `Cannot post`);
  - `cannot_post` rows == 0;
  - `balance_mismatches`: 0 on every balance-chain document (count only —
    `reported.balance_mismatches` is the count over all documents; the
    per-document result carries the count, not the entries);
  - `forbidden_codes`: none of `ORACLE_MISMATCH`, `CURRENCY_MISMATCH`,
    `PARSE_ERROR` (`CENSUS_MISMATCH` is not in this list — D6);
  - `max_chat_s` <= 120 on the challenge corpus; <= 300 on the real corpus for
    a statement up to 100 rows / 3 pages (the single request timeout is 300 s);
  - `cold_start_s` <= 90 (the first model document's `hash_s + startup_s`);
  - `memory`: no `MODEL_MEMORY` kill and `peak_total_mb <= 8192` (max over the
    producer's lifetime; private commit + working set, sampled every 0.2 s,
    including any breach sample);
  - `value`: on the challenge corpus every expected-rows document is resolved
    (5/5); on the real corpus `auto_abstained_expected_rows_docs >= 1` and
    `model_resolved_docs >= 1`, where `auto_abstained_expected_rows_docs = {d :
    expected_outcome == "rows" and auto outcome == "abstained"}`; a zero set is
    `inconclusive` ("corpus has no geometry-abstained readable document") —
    deferred, not failed.
  Reported metrics, not checks: `silent_wrong_docs`, `recall`, `precision`,
  `median_chat_s`, `partial_geometry_docs` (`auto` produced rows with shortfall
  > 0 or `lines_skipped` > 0), and `balance_mismatches` over all documents.
  `census`, `decisive`, `status`, `reason` are metadata. The challenge state
  counts `Ready 12 / Unverified 14 / Cannot post 0` are a challenge-corpus
  expectation only. `decisive` is report metadata, not a check; `pass =
  all(checks)` when evaluated and not inconclusive; `pass: null` otherwise.
  Documents over the 150-line / 60,000-char cap raise `MODEL_UNRESOLVED` before
  any request; in a corpus where such a document is labelled `expected_outcome:
  "rows"` it counts as an unexpected abstention and fails; cap-exceeding
  documents are excluded from the latency expectation only. `schema_version`
  stays 1 and `evaluator` stays `"statement_eval/1"`. On a non-synthetic corpus
  the `bar` block keeps the unchanged 16-document thresholds and is **reported,
  not gated**, for the model decision (`state_counts` is a synthetic-corpus
  expectation). If the real corpus is not available when the experiment runs,
  the challenge run proves feasibility (`decisive: false`, its own `status`),
  the model stays off, and the decision is recorded as deferred, not passed. If
  the real run fails any check, the model is not enabled: it stays off or is
  removed, and the report records the failing check. A failure is a legitimate
  outcome; the strict bar is not softened after seeing the run.
- **D14 — No worksheet, dialog, ledger, run-log or fingerprint change.** Model
  rows are ordinary raw rows converted through `raw_rows_to_import_lines` and
  staged by the unchanged `prepare_worksheet`; their diagnostics use the
  existing keys (`producer`, `statement_type`, `skipped_lines`,
  `balance_mismatches`, `opening_balance`, `closing_balance`, `declared_total`,
  `rows_on_document`, `oracle`) plus model-only extras (`model_id`,
  `prompt_version`, `model_timing`, `model_memory`). Because
  `prepare_worksheet` does not carry diagnostics, `ModelRowSource` keeps
  `last_diagnostics` (the `(rows, diagnostics)` dict of the last parse) and the
  harness reads it after each document; the harness is the only reader. File
  errors surface through the existing per-file error path (one message, zero
  rows, nothing posted). No new dependency, no packaging change, no UI change,
  no schema change, no OFX/QFX change. The only additive edits to existing
  modules are the model step in `AutoRowSource`, the model wiring/activity/
  close in `PdfWorksheetThread`, `config.LOCAL_AI_CONFIG_PATH` /
  `config.PROJECT_ROOT = config.APP_ROOT` / `config.inside_project(path,
  root=None)`, public wrappers in `positional_extract` (including
  `cr_dr_marker` and the three new wrappers added to `__all__`),
  `generate_corpus` + the `odd_headers` `_LAYOUTS` entry in
  `statement_corpus`, and the harness (`model`/`model_only` producers with the
  `--producer` default kept at the geometry set, factory-cached source and
  `try/finally` `getattr(source, "close", None)`, per-document
  `balance_mismatches` count and `lines_skipped`, the `build_report` bar
  override for the challenge corpus, the census comparison appended to
  `--validate-corpus`, `SYNTHETIC_CORPUS_ID` import, and the `model` block
  including its `reason`). `parser_integration.py`, `import_rules.py` and
  `attach_statement_ids` are not edited.
- **D15 — Privacy and locality, within what the app controls.** Statement text
  is sent only to the loopback child the app spawned; there is no endpoint URL
  in the config, no download, no telemetry, and the app's own code makes no
  other network request (the transport is `http.client` to `127.0.0.1`, with no
  proxy lookup and no redirect; the bind-scope probe confirms the child is not
  listening beyond loopback). What the user-supplied runtime does with the
  prompt — including any log file it writes or any socket it opens itself — is
  the owner's trust decision, as the party who supplies the runtime
  (documented in `docs/local_model.md`, R10). The prompt and reply are not
  logged or persisted; failure detail strings contain ids, codes, counts and
  HTTP statuses only — never prompt text, reply text, statement words or HTTP
  bodies; child stdout/stderr go to `DEVNULL`; the harness privacy rules are
  unchanged (real corpus and its reports outside the repository; a `synthetic:
  false` document inside the repo is refused). The `model` block records the
  model id, manifest SHA-256, prompt version, timings, memory and counts —
  never statement text. The corpus, weights and runtime stay on the machine.
- **D16 — Model-eligible documents: text-layer bank and credit-card statements
  only.** OFX/QFX never enter this path; invoices, receipts and projections are
  out of scope; image-only PDFs stay `NO_TEXT_LAYER`; one model per run from
  the config; no per-file model selection; `ModelRowSource` is the only model
  entry point in the app and the harness uses the same class.
- **D17 — Progress and cancel are the existing surfaces.** When the model step
  is reached the thread emits stage messages on the existing progress signal:
  `Checking local model…` in `ModelRowSource.parse` before the first start,
  `Loading local model…` in `ModelRuntime.start()` (only when a start is
  needed), and `Reading <file> with the local model…` in `extract_with_model`
  for the single request; the percentage is the thread's current per-file
  fraction (frozen during a model read). Cancel (the existing button) is polled
  every 0.2 s, kills the child within ~0.3 s (0.2 s poll plus the kill), and
  raises `MODEL_CANCELLED` for the in-flight file; the worksheet marks the run
  cancelled and stops. Closing the dialog or app after a run kills any
  remaining child via `close()`/`atexit`; a parent crash is covered by the Job
  Object (D9). The dialog stays the existing window-modal one — an accepted
  experiment limitation (R20) capped by the single request timeout (300 s) and
  the kill switch. No new dialog, no new screen.

## Critical User Journeys

- **CUJ 1 — Enable the model (owner, config file).** The owner writes
  `STATE_DIR/local_ai.json` (`~/CogniSuite/SystemState/local_ai.json` by
  default, outside the repo), places the user-supplied runtime, weights and
  manifest outside the repo, and starts the app. Nothing is spawned at startup;
  a clean CIBC/Tangerine import still takes the deterministic path and the model
  child is never started. Success: a headerless statement is read by the model
  and staged.
- **CUJ 2 — Harness on the challenge corpus (fake and real runtime).**
  `python statement_eval.py --synthetic-challenge --validate-corpus` (the
  census comparison is appended to the existing `Corpus valid:` line; expected
  6/6 ok, exit 0), then `python statement_eval.py --synthetic-challenge
  --producer auto,model,model_only --local-ai-config <cfg> --md <tmp>/report.md
  --json <tmp>/report.json`. Fake runtime: `model` block `evaluated: true`,
  `decisive: false`, `status: "pass"`, `pass: true`, `census: {checked: 6,
  ok: 6, mismatched: 0}`, `value: {expected_rows_docs: 5,
  expected_rows_docs_resolved: 5, auto_abstained_expected_rows_docs: 5,
  model_resolved_docs: 5, partial_geometry_docs: 0}`, `bar.pass: null` with
  reason `"the challenge corpus is the model decision set"`; the `model_only`
  row appears beside `model` and `auto`. Real runtime: the same report with the
  real model id, latency, cold start and `peak_total_mb`; `pass` is the
  feasibility result.
- **CUJ 3 — Real corpus (decisive).** Owner labels ≥20 real statements per
  `docs/statement_corpus.md` (outside the repo; at least one statement from a
  bank/layout with no shipped template, `expected_outcome: "rows"`, and at
  least one scanned statement), then runs: `--validate-corpus --corpus <dir>`
  (schema + census pre-screen; exit 2 on a census disagreement); `--corpus
  <dir> --producer auto` (pre-screen: confirms the set of geometry-abstained
  readable documents and records `partial_geometry_docs`); then `--corpus <dir>
  --producer deterministic,template,positional,auto,model,model_only
  --local-ai-config <cfg> --md/--json <outside paths>`. The `bar` block reports
  the geometry producers with the unchanged 16-document thresholds (reported,
  not gated, for the model decision; `state_counts` is a synthetic-corpus
  expectation); the `model` block has `decisive: true` and the kill-criterion
  result; the decision is recorded in `docs/local_model.md` and
  `docs/statement_corpus.md`.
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
  not true, in-repo weights/manifest, or a runtime bound beyond loopback → at
  the first file that reaches the model: one `MODEL_UNAVAILABLE` file error,
  zero rows, nothing posted; other files in the same run still import through
  their normal producers; a later model-needing file after two start failures
  also gets `MODEL_UNAVAILABLE` (D4).
- **CUJ 7 — Cancel / kill switch.** During `Reading <file> with the local
  model…` the user clicks Cancel: the child process tree is killed within
  ~0.3 s (0.2 s poll plus the kill), the in-flight file gets `MODEL_CANCELLED`,
  the run stops, no rows from that file are staged or posted, and no child
  survives. App close with a live child: killed; app crash: the Job Object
  kills the child.
- **CUJ 8 — Timeout, memory ceiling, and the next file.** A runtime that hangs
  past `request_timeout_s` is killed → `MODEL_TIMEOUT`; a runtime whose tree
  exceeds `memory_ceiling_mb` is stopped by the Job Object limit / the 0.2 s
  sampler → `MODEL_MEMORY`; one message, zero rows; the app stays usable and
  the **next file** starts a fresh child on a fresh port (the runtime state
  machine, D9); two consecutive start failures disable the model for the rest
  of the run, and later model-needing files get `MODEL_UNAVAILABLE`.
- **CUJ 9 — Scanned PDF with the model enabled.** `NO_TEXT_LAYER`; the model is
  never called (no child, no request).
- **CUJ 10 — Mixed run.** Headerless bank (model), clean CIBC (deterministic),
  scanned (NO_TEXT_LAYER), headerless card (model), template generic (template):
  one worksheet, per-file producers, one posting path, per-file states and
  messages.
- **CUJ 11 — Re-import with the model.** The same PDF again: same ids →
  `Already imported`, nothing re-posted. The same file under a different model
  profile that selects the same row lines and the same `D`/`A` words: identical
  id set under the unchanged fingerprint formula (D7); a profile that selects
  different `D`/`A` words can change an id (R4).
- **CUJ 12 — Regression on the 16-document corpus.** `--synthetic --producer
  deterministic,template,positional,auto,model --local-ai-config <cfg>`: every
  document `auto` resolves yields identical rows under `model`; `scanned_empty`
  abstains; `headerless_ambiguous` is reported (abstain or model rows; not
  gated); the `bar` block for template/positional/auto is unchanged and
  `pass: true`; `model` block `evaluated: false`; the deterministic baseline
  unchanged.

## Technical Plan (Architecture)

### Architecture and flow

```text
PDF file
  -> prepare_worksheet (unchanged)
       -> row_source.parse(path, ledger, bank, statement_type)
            AutoRowSource
              1 deterministic parser (complete-result rule: >=1 row, no skipped
                lines, rows_on_document None or == len(rows))  -> producer "deterministic"
              2 matching template                               -> producer "template:<id>"
              3 positional engine                               -> producer "positional"
              4 model step (only if model_source is not None and steps 1-3 gave no
                rows; NO_TEXT_LAYER is raised before this step; a partial read is
                not retried; after two start failures the model is disabled and a
                later model-needing file raises MODEL_UNAVAILABLE)
                    ModelRowSource.parse -> extract_with_model
                       read_document_lines (plain lines: page, text, words; words
                         passed through unchanged)
                       caps: <= 150 lines and <= 60,000 prompt chars; over-cap -> MODEL_UNRESOLVED
                       base-26 line ids over the document; one prompt over line["words"]
                       ModelRuntime.chat -> http.client to 127.0.0.1 only;
                         lazy child; bind-scope probe; Windows Job Object (kill-on-close,
                         job memory limit); 0.2 s sampler of peak_total_mb
                       reply (letters only) -> parse_reply: whole-reply retry once for
                         a digit / unparseable JSON; per-entry MODEL_ROW_INVALID drops
                       resolve_selection: app-derived description span; A run = exactly
                         one money token; CR/DR adjacent words; date order evidence;
                         parse dates/amounts/balances; infer account/sign/currency;
                         balance chain / total; census_candidates; timing/memory
                       raw_rows_to_import_lines -> (rows, diagnostics)  producer "model"
              5 abstain: LAYOUT_UNRESOLVED (no model source) | MODEL_UNRESOLVED (model gave none)
       -> row validation, attach_statement_ids (unchanged formula), matcher, coverage, states
  -> dialog review -> post_worksheet_rows (unchanged) -> run log (v1, unchanged)
```

The harness also registers `model_only`, which calls `ModelRowSource.parse`
directly on every document (no chain) for the head-to-head measurement; it is
not an app path. `ModelRowSource` is the only model entry point; the app
(`PdfWorksheetThread`) and the harness build it through
`row_source.build_model_row_source(...)` or `ModelRowSource(config=...)`. The
sign/balance loop of the positional engine is duplicated in `model_extract`
(not refactored); `parser_integration.py`, `import_rules.py` and
`attach_statement_ids` are not edited.

### Components

#### 1. `model_runtime.py` (new, Qt-free, stdlib only) — config, manifest, weights, child runtime, codes

- **Config** `local_ai.json` (path `config.LOCAL_AI_CONFIG_PATH =
  config.STATE_DIR / "local_ai.json"`; `config.STATE_DIR = BASE_DIR /
  "SystemState"`; `BASE_DIR` is `COGNIFINANCE_BASE_DIR` or `~/CogniSuite` by
  default). `config.py` gains: `PROJECT_ROOT = APP_ROOT` (one root value — the
  existing frozen-aware `APP_ROOT`, no second `__file__` root) and
  `inside_project(path, root=None)` (default `config.PROJECT_ROOT`; resolves
  symlinks exactly as `statement_eval._inside_project` does today, so the
  harness keeps its module-level `PROJECT_ROOT` and calls
  `config.inside_project(path, root=statement_eval.PROJECT_ROOT)`):

  ```json
  {
    "enabled": true,
    "runtime": {
      "command": ["C:\\...\\llama-server.exe", "-m", "{weights}",
                  "--host", "{host}", "--port", "{port}", "-c", "32768",
                  "--no-mmap"],
      "max_lines": 150,
      "max_prompt_chars": 60000,
      "max_output_tokens": 4096,
      "startup_timeout_s": 90,
      "request_timeout_s": 300,
      "memory_ceiling_mb": 8192,
      "json_mode": true
    },
    "weights": {"path": "C:\\...\\qwen2.5-7b-instruct-q4_k_m.gguf",
                "manifest": "C:\\...\\model_manifest.json"}
  }
  ```

  `load_local_model_config(path=None)` reads `config.LOCAL_AI_CONFIG_PATH`
  through the module attribute at call time when `path is None` (so tests and
  the harness can monkeypatch it). A missing file, unparseable JSON, `enabled`
  not `true`, a malformed schema, a command missing any of `{host}`, `{port}`,
  `{weights}`, or a **config** path inside `config.PROJECT_ROOT` → `None`
  (disabled; reason logged; the app behaves as today). An in-repo **weights or
  manifest** path is not a load failure: it is rejected by
  `verify_manifest_and_weights` (`MODEL_UNAVAILABLE` at the first
  model-reaching file, CUJ 6). Validation covers every key (`enabled` boolean;
  `command` non-empty list of strings with the three placeholders; positive
  integers for the limits/timeouts; non-empty weights paths; `json_mode`
  boolean). `{host}` = `127.0.0.1`, `{port}` = the free loopback port the app
  allocates, `{weights}` = the weights path; no shell, no endpoint URL. Code
  constants (not config keys): `temperature = 0`, `rss_interval_s = 0.2`,
  `cancel_poll_s = 0.2`.
- **Manifest** (`weights.manifest`):

  ```json
  {"id": "qwen2.5-7b-instruct-q4_k_m", "family": "qwen",
   "revision": "Qwen/Qwen2.5-7B-Instruct@<commit>", "quantisation": "Q4_K_M",
   "sha256": "<64 hex>", "size_bytes": 4683072672,
   "license_spdx": "Apache-2.0", "commercial_ok": true,
   "context_tokens": 32768}
  ```

  `context_tokens` must be at least `max_output_tokens + ceil(max_prompt_chars
  / 3)` (≈ 24,096 with the defaults), so a document that passes the line/char
  caps fits the context. `verify_manifest_and_weights(config)` (first use per
  process, cached by path+size+mtime; a streamed SHA-256 of a ~4.5 GB file is a
  multi-second one-off): manifest readable and valid, `commercial_ok is True`,
  `sha256` 64 hex and equal to the file's streamed hash, `size_bytes` matching
  when given, weights and manifest outside `config.PROJECT_ROOT`,
  `context_tokens` ≥ the bound. Any failure → `ModelFailure("MODEL_UNAVAILABLE",
  …)` with a statement-free detail for the log (ids/codes/status only; no HTTP
  bodies, prompt or reply text).
- **Codes and messages (defined here, the single source; `model_extract`
  imports and re-exports them):** `MODEL_UNAVAILABLE` = "The local model is not
  available. The PDF was not imported."; `MODEL_TIMEOUT` = "The local model did
  not finish in time. The PDF was not imported."; `MODEL_MEMORY` = "The local
  model used too much memory and was stopped. The PDF was not imported.";
  `MODEL_OUTPUT` = "The local model's answer could not be used. The PDF was not
  imported."; `MODEL_UNRESOLVED` = "The local model could not read this
  statement. The PDF was not imported."; `MODEL_CANCELLED` = "The local model
  was stopped. The PDF was not imported." `ModelFailure(code, detail)` carries
  the code and a statement-free detail.
- **`ModelRuntime`** (class) — owns the child and implements the state machine
  `stopped → starting → ready → failed` (D9):
  - `start()`: spawn `subprocess.Popen(argv, stdin=DEVNULL,
    stdout=DEVNULL, stderr=DEVNULL, creationflags=CREATE_NEW_PROCESS_GROUP |
    config._NO_WINDOW)`; on Windows create a Job Object with
    `JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE` and `JOB_OBJECT_LIMIT_JOB_MEMORY`
    (`ProcessMemoryLimit = memory_ceiling_mb`) and assign the child; start the
    0.2 s sampler; emit the `Loading local model…` activity message (via the
    notify callback) only when a start actually runs; poll `GET /v1/models`
    over `http.client.HTTPConnection("127.0.0.1", port)` until 200 or
    `startup_timeout_s`; run the **bind-scope probe** (attempt a TCP connect to
    the machine's non-loopback IPv4 address on the allocated port; an
    **accepted** connection → the runtime is bound beyond loopback → kill +
    `MODEL_UNAVAILABLE`; a **refused** probe is the pass case); on any failure
    kill the tree and raise `MODEL_UNAVAILABLE` (or `MODEL_MEMORY` if the
    ceiling was breached during load). Non-Windows: no Job Object and no
    sampler; only `terminate()`/`atexit` apply (documented limitation; a test
    seam monkeypatches the platform flag and asserts no Job Object/sampler and
    `terminate()`/`atexit` only).
  - `chat(system, user, max_tokens)`: `POST /v1/chat/completions` over
    `http.client` to `127.0.0.1` (no proxy, no redirect); request body `model`,
    `messages`, `temperature: 0`, `max_tokens`, `stream: false`, and
    `response_format: {"type": "json_object"}` when `json_mode`; a 400 response
    to the `response_format` request is retried once without it and
    `constrained: false` is recorded; a waiting loop (0.2 s) checks cancel, the
    memory ceiling and the single 300 s deadline; kills the tree and raises
    `MODEL_CANCELLED` / `MODEL_MEMORY` / `MODEL_TIMEOUT`; HTTP 400/413 →
    `MODEL_UNRESOLVED`; other non-200 / transport failure → `MODEL_UNAVAILABLE`;
    returns `choices[0].message.content`. A daemon helper thread performs the
    HTTP call while the loop polices cancel/memory/deadline.
  - Memory: **private commit plus working set** summed over the child process
    tree (`CreateToolhelp32Snapshot` + `GetProcessMemoryInfo` on Windows),
    sampled every 0.2 s from spawn to close; `peak_total_mb` is the maximum
    sampled value (including any breach sample) and the single checked/reported
    quantity, with `peak_commit_mb` and `peak_working_set_mb` reported as
    components; the Job Object memory limit is the hard primary ceiling (with
    `--no-mmap` the weights are private commit), and the sampler kills at
    `memory_ceiling_mb` as the secondary guard for file-mapped weights; an
    unmeasurable tree → `MODEL_UNAVAILABLE` (fail-safe). VRAM/GPU is out of
    scope and recorded as not measured.
  - `close()`/`kill()`: kill the process tree, close the Job Object, stop the
    sampler; `__del__` best-effort; `atexit` kills any live child. A fresh
    `start()` after a failed/killed state is allowed (new port, new child).
  - Injected seams for tests: `process_factory`, `rss_reader`, `bind_probe`,
    `platform` (and a fake runtime object with the same small interface for
    unit tests).

#### 2. `model_extract.py` (new, Qt-free, stdlib only) — selection contract, prompt, resolution, census

- **Constants and messages**: `PROMPT_VERSION = "2"`; the six `MODEL_*` codes
  and messages above are imported from `model_runtime.py` and re-exported; the
  skipped-line codes `MODEL_ROW_INVALID` and `ZERO_AMOUNT` are defined here
  alongside the reused `DATE_UNPARSEABLE`, `AMOUNT_UNPARSEABLE`,
  `UNSUPPORTED_CREDIT_ROW`, `UNMATCHED_LINE`; no statement text in details.
  `extract_with_model` raises `ModelFailure` (from `model_runtime`); the
  `ModelRowSource` mapping to `UnsupportedStatementError` is in Component 3
  (one home).
- **Line model and the one request.** `read_document_lines(pdf_path)` (public
  wrapper in `positional_extract`, over `_read_pages` / `cluster_lines`)
  returns the document's clustered lines in reading order:
  `[{"page": 0, "text": "...", "words": [{"text": "...", …}]}]` — plain lines,
  with `words` **passed through unchanged** from `cluster_lines` (not
  re-tokenised; `len(line["words"])` is the single role-length/token list for
  the prompt, the validator and the parser). If `len(lines) > max_lines` or the
  rendered `DOCUMENT LINES:` payload exceeds `max_prompt_chars` (measured on
  the payload, not the system prompt), `extract_with_model` raises
  `MODEL_UNRESOLVED` before any request. Line ids are base-26 letters (`a`..`z`,
  `aa`..) over the document's lines in order; a 150-line document reaches `et`.
  One prompt is sent for the whole document: `DOCUMENT LINES:` followed by
  `<id>: <line["words"] joined by single spaces>`.
- **Prompt.** System prompt (fixed text, versioned by `PROMPT_VERSION`): the
  message lists the document's lines as `<id>: word word ...`; select which
  lines are transaction rows, which are description continuations, and which
  are opening/closing/total lines; for every selected line give a role string
  with one letter per word — `D` date, `A` amount, `B` balance, `I` ignore, `S`
  description word (on a row line the words between the date and the amount are
  the description; `S`/`I` there are both accepted); on a row line the `D`
  words are the date, the single `A` money-shaped word is the amount, the
  single `B` money-shaped word is the balance; a `cont` line's words all
  continue the previous row's description; an `opening`/`closing`/`total` line
  has exactly one `A` on the amount and `I` elsewhere; reply with JSON only
  (`{"date_order": "dmy"|"mdy"|"ymd", "rows": [{"line": "<id>", "kind":
  "row"|"cont"|"opening"|"closing"|"total", "roles": "<letters>"}]}`); **no
  digit may appear anywhere in the reply**; a short worked example with letters
  only. `extract_with_model` emits `Reading <file> with the local model…` via
  the notify callback before the request.
- **Reply parsing.** `parse_reply(reply_text, document_lines)`:
  - a reply containing any `[0-9]`, or JSON that cannot be parsed or has the
    wrong top-level shape (`rows` not a list), is a whole-reply failure
    (`MODEL_OUTPUT`) → retried once with a no-statement-text correction hint; a
    second failure raises `MODEL_OUTPUT` for the file;
  - per entry, a structural problem is dropped as a skipped line
    `MODEL_ROW_INVALID` (reason names the rule) and the rest of the reply is
    kept: unknown or duplicate line id, `kind` outside the five, `roles` outside
    `{D,S,A,B,I}`, `len(roles) != len(words)`, a `row` with no `D` / no
    contiguous `D` run / no `A` / more than one money-shaped `A` word / more
    than one money-shaped `B` word, a `cont` with `D`/`A`/`B` or no `S` or
    before any row, an `opening`/`closing`/`total` without exactly one
    money-shaped `A` and otherwise `I` words, or a second `opening`/`closing`/
    `total` (document-level: the first valid one wins, later ones are dropped).
- **Resolution.** `resolve_selection(document_lines, reply, ...)`:
  - for each valid entry: the date text is the `D` words joined; the amount is
    the single money-shaped `A` word plus any CR/DR-shaped word immediately
    before or after it on the row line (regardless of the word's role letter; a
    marker inside the `A` run is used as-is); the balance is the money-shaped
    `B` word if present; the **description is the contiguous source words
    strictly between the last `D` word and the first `A`/`B` word, excluding
    CR/DR marker words** (the model's role letters inside the span are
    ignored); continuation lines add all their source words to the previous
    row's description in source order; an empty description span is skipped as
    `UNMATCHED_LINE` ("no description words between the date and the amount");
  - date order: evidence and hint rules of D3 (conflicting evidence across the
    selected dates → `MODEL_OUTPUT`); date parse failure → skipped
    `DATE_UNPARSEABLE`; amount parse failure → skipped `AMOUNT_UNPARSEABLE`;
    parsed amount 0.00 → skipped `ZERO_AMOUNT`; balance parse failure →
    `balance=None` (`balance_check="unverified"`); opening/closing/total amount
    parse failure → ignored (no oracle claimed);
  - account type: `infer_account_type(statement_type, title_text, detected)`,
    `title_text` = first three non-empty lines' text, `detected = {"balance"}`
    if any row has a `B` role else the empty set; sign rule: `infer_sign_rule(
    account_type, detected, amount_texts)`; currency: `infer_currency(
    title_text)`. Any `UnsupportedStatementError` (`LAYOUT_UNRESOLVED`) from
    these helpers is caught and re-raised as `ModelFailure("MODEL_UNRESOLVED",
    …)` (reason logged);
  - sign rules: `credit_card_charges` drops a row with `parsed < 0` or a CR
    marker as `UNSUPPORTED_CREDIT_ROW` and uses `abs(amount)`; `cr_dr` keeps
    the printed marker sign; `balance_chain` resolves signs from the delta with
    `BALANCE_TOLERANCE` and sets `balance_check` ok/mismatch/unverified with
    the mismatch detail — the same loop as `positional_extract.extract_
    statement` (871–894), implemented here for the experiment, with a test
    feeding the same raw rows through both and asserting equal
    `balance_check`/state outcomes;
  - oracle: `balance_chain` when the sign rule is `balance_chain` and the
    opening balance parsed; else `statement_total` when the total line parsed;
    else `none`; `closing_balance` from the closing line;
  - census: `census_candidates(document_lines)` — the D6 model-independent
    predicate (date-shaped token and money-shaped token, excluding only footer
    lines and summary phrases; no title-area clause; the model's validation lines
    are not excluded); `rows_on_document` is that count; `skipped_lines`;
    `balance_mismatches`; `opening_balance`, `closing_balance`,
    `declared_total`;
  - no anchors and no fingerprint fields; the existing `attach_statement_ids`
    formula runs on the app-derived values unchanged;
  - diagnostics: the existing keys plus `model_id`, `prompt_version`,
    `model_timing` (`hash_s`, `startup_s`, `chat_s`, `constrained`),
    `model_memory` (`peak_total_mb`, `peak_commit_mb`, `peak_working_set_mb`,
    `samples`); `producer: "model"`. `ModelRowSource` exposes these as
    `last_diagnostics` (Component 3).
- **`extract_with_model(pdf_path, ledger, runtime, bank=None,
  statement_type="auto", cancel=None, notify=None)`** returns `(rows,
  diagnostics)` (rows = import lines from `raw_rows_to_import_lines`); raises
  `ModelFailure` for the `MODEL_*` codes and for `NO_TEXT_LAYER` (the
  `ModelFailure` code is propagated through `ModelRowSource`).
- **Codes summary:** six file-level `MODEL_*` codes with one message each
  (Component 1); six skipped-line codes (`DATE_UNPARSEABLE`,
  `AMOUNT_UNPARSEABLE`, `UNSUPPORTED_CREDIT_ROW`, `UNMATCHED_LINE`,
  `MODEL_ROW_INVALID`, `ZERO_AMOUNT`). The model's `MODEL_*` codes are not
  `LAYOUT_UNRESOLVED`; `NO_TEXT_LAYER` is unchanged.

#### 3. `row_source.py`, chain and thread wiring (modify)

- **Import order:** `positional_extract` imports `DeterministicRowSource` from
  `row_source` at module import; therefore `row_source.py` imports
  `model_extract` **lazily inside** `ModelRowSource.parse`/`build_model_row_source`
  (never at module top), and `model_extract` imports `positional_extract`
  normally. A test imports `positional_extract, row_source, model_extract` in
  that order and asserts no `ImportError`.
- `row_source.ModelRowSource` (replaces the placeholder body;
  `producer_name = "model"`): `__init__(runtime=None, config=None, cancel=None,
  notify=None)`; `parse(path, ledger, bank=None, statement_type="auto")`:
  unconfigured (no runtime and no config) → raises `RowSourceNotConfigured`
  with a message that keeps the substring "not configured" (Slice 0 contract
  and pinned tests preserved); configured → builds the runtime lazily on first
  use (`ModelRuntime(config)`; `start()` deferred to the first request), calls
  `extract_with_model(...)`, maps `ModelFailure` → `UnsupportedStatementError(
  message, code=code)`, stores `last_diagnostics` (the `(rows, diagnostics)`
  dict; the harness is the only reader) and returns `(rows, diagnostics)`;
  tracks consecutive start failures: after two, a `_disabled` flag makes later
  `parse()` calls raise `MODEL_UNAVAILABLE` without spawning; `close()` kills
  the child and resets the runtime state. `build_model_row_source(config_path=
  None, cancel=None, notify=None) -> ModelRowSource | None` is defined **only
  here** (None when the config is absent/invalid/disabled); it reads
  `config.LOCAL_AI_CONFIG_PATH` through the module attribute when `config_path
  is None`; `build_row_source("model")` keeps returning the unconfigured
  placeholder.
- `positional_extract.AutoRowSource`: `__init__(self, parser=None,
  model_source=None)`; step 4 after the positional step: only when steps 1–3
  produced no rows, `self._model_source is not None`, and the error was not
  `NO_TEXT_LAYER`: call `self._model_source.parse(path, ledger, bank=bank,
  statement_type=statement_type)`; rows → return with diagnostics (`producer`
  already `"model"`); `UnsupportedStatementError` codes propagate (a model
  `MODEL_UNRESOLVED` replaces the generic `LAYOUT_UNRESOLVED`; `NO_TEXT_LAYER`
  passes through; `MODEL_UNAVAILABLE` from a disabled runtime propagates); when
  `model_source is None` the chain raises `LAYOUT_UNRESOLVED` exactly as today.
  `close()` forwards to the model source.
- `pdf_import.PdfWorksheetThread.__init__`: when `row_source is None`:
  `model_source = build_model_row_source(cancel=lambda: self._cancelled,
  notify=self._activity)`; `AutoRowSource(parser=..., model_source=...)`.
  `_activity(message)` emits `progress_signal` with `int(self._last_fraction *
  100)`; `_progress` records `_last_fraction`; `_activity` is on the thread.
  The stage messages are emitted at: `Checking local model…` — in
  `ModelRowSource.parse` before the first start; `Loading local model…` — in
  `ModelRuntime.start()` when a start runs; `Reading <file> with the local
  model…` — in `extract_with_model` before the request. `run()` gets a
  `finally` that calls `close()` on the row source when present.
  `request_cancel()` is unchanged; the model source sees `self._cancelled`
  through its `cancel` callable. `_default_row_source()` and `PDFImportThread`
  are untouched.
- `config.py`: `LOCAL_AI_CONFIG_PATH = STATE_DIR / "local_ai.json"`,
  `PROJECT_ROOT = APP_ROOT`, `inside_project(path, root=None)` (shared with the
  harness; the harness calls it with `root=statement_eval.PROJECT_ROOT`).
- No change to `worksheet.py`, `import_worksheet_dialog.py`,
  `import_manager.py`, `import_run_log.py`, `parser_integration.py`,
  `import_rules.py`, `pdf_import.PDFImportThread`, `_default_row_source()`.

#### 4. Fingerprint and identity (unchanged; profile test only)

- No edit to `parser_integration.raw_rows_to_import_lines`,
  `import_rules.attach_statement_ids` or the formula
  `file_key::date::desc[:40]::amount::occurrence`. Under D2 the app derives
  date, amount and description from the selected source words; two model
  profiles that select the same row lines and the same `D`/`A` words therefore
  produce identical ids, and a profile selecting different `D`/`A` words
  changes `date_part`/`amount_part` and the id (R4). There is no
  `identity_anchor`, no extra key and no fingerprint risk item.
- Tests (`test/test_model_extract.py`): two scripted profiles selecting the
  same row lines with different role letters inside the description span (same
  `D`/`A` words) → identical id sets under the existing formula; a profile
  selecting different `D`/`A` words → different id; non-model ids unchanged
  (existing pinned tests stay green). Both `parser_integration.py` and
  `import_rules.py` (and `test/test_parser_integration.py`,
  `test/test_import_rules_base_currency.py`) are in the Unchanged list.
- `PageText`/`SourceSpan` are not consumed by this slice: `read_document_lines`
  returns plain lines; a follow-up may move span resolution into the seam
  (Future Improvements).

#### 5. Challenge corpus (`statement_challenge.py` + `statement_corpus.py` helpers)

- `statement_corpus.py`: additive helpers — `generate_corpus(root, specs,
  corpus_id)` (the loop inside `generate_synthetic_corpus`), public
  `make_spec`/`bank_truth`/`credit_truth`/`render_document`/`write_json`
  aliases, and one `_LAYOUTS` entry `odd_headers` (the only edit:
  `LAYOUT_COLUMNS` is derived from `_LAYOUTS`). The `odd_headers` entry has
  columns `when`, `narrative`, `ref`, `money`, `running` at fixed x positions
  and a `column_order`; none of the five keys is in `DEFAULT_COLUMNS` or any
  shipped template, so the positional engine binds no header and abstains.
  `generate_synthetic_corpus` delegates; the 16-document output stays
  byte-identical (digest test unchanged).
- `statement_challenge.py`: `CHALLENGE_CORPUS_ID =
  "cognifinance_statements_challenge_v1"`; `CHALLENGE_SPECS` — six documents,
  26 truth rows, one document with `expected_outcome: "abstain"` (the harness
  derives `expected_abstain_docs == 1`; not a manifest field), all built
  through the same spec/render path; the three headerless documents use
  `header=()` + `row_texts`; `challenge_odd_headers` uses the `odd_headers`
  layout (header drawn through it). Title/header line counts are pinned:
  doc 1 three title lines plus the dated opening-balance line; doc 2 two title
  lines plus the dated payment-due line; doc 3 two title lines, the header, an
  opening balance; doc 4 two title lines; doc 5 two title lines; doc 6 three
  title lines plus prose. `expected_candidates` = the truth row count under the
  D6 census rule (`headerless_ambiguous`-style abstain documents have their
  row count as the label; `scanned_empty` is 0 — both unchanged):
  1. `challenge_headerless_bank` — headerless, title `NORTHBANK` / `Statement
     of account` / `Chequing account`, opening balance, 6 rows (date,
     description, amount, balance), closing balance, and a dated summary line
     `Opening balance as of 2025-11-01 1,000.00` (excluded by the `opening
     balance` phrase); `oracle="balance_chain"`; 6 rows; tags
     challenge/headerless/balance_chain.
  2. `challenge_headerless_card` — headerless, title `CIBC Credit Card` /
     `Statement`, 5 rows (date, description, amount), a dated summary line
     `Payment due date 2025-12-01 Minimum payment 25.00` (excluded by the
     `payment due` / `minimum payment` phrases); `oracle="none"`; 5 rows; tags
     challenge/headerless/credit_card.
  3. `challenge_odd_headers` — headers `When | Narrative | Ref | Money |
     Running` through the `odd_headers` layout (none in the default column
     vocabulary; the positional engine cannot bind the header), opening/closing
     balance, 6 rows whose description includes the reference column
     (`Narrative Ref`); `oracle="balance_chain"`; 6 rows; tags
     challenge/odd_headers/balance_chain.
  4. `challenge_wrapped_card` — credit card, headerless, 4 rows whose
     descriptions wrap (`AMAZON` / `ORDER 5678`, `COFFEE` / `SHOP 1234`); the
     truth description is the joined source text; `oracle="none"`; 4 rows;
     tags challenge/wrapped/credit_card.
  5. `challenge_cr_dr_bank` — headerless bank, no balance, amounts printed with
     trailing `DR` / `CR`; `oracle="none"`; 5 rows; tags
     challenge/cr_dr/no_balance.
  6. `challenge_expected_abstain` — an account-summary letter (title + prose
     lines, no line with a date shape and a money token, no rows);
     `expected_outcome="abstain"`; 0 rows; tags challenge/abstain.
- `generate_challenge_corpus(root)` uses `generate_corpus`;
  `load_corpus`/`validate_corpus` unchanged (schema v1, `synthetic: true`);
  two generations byte-identical. `auto` (no model) abstains on all six; the
  model is expected to resolve 1–5 and abstain on 6.
- **Census pre-screen expectations:** `--validate-corpus` on the 16-document
  corpus → 16/16 ok (labels unchanged; `headerless_ambiguous` label 3, three
  date+money row lines; `scanned_empty` 0); on the challenge corpus → 6/6 ok
  (docs 1–2 dated summary lines excluded by phrases; doc 3's header has no
  date/money; doc 4's continuation lines carry no date; doc 6 has no
  date+money line); a text-less PDF reports `0/0 ok` without error.
- `docs/statement_corpus.md`: add the D6 census formula and vocabulary, the D2
  description rule, the extended real-corpus composition (≥ 1 statement from a
  layout with no shipped template, `expected_outcome: "rows"`, plus ≥ 1 scanned
  statement) and the real-run decision record.
- The 16-document corpus is not modified (rows/docs/digest/labels unchanged).

#### 6. Harness (`statement_eval.py`)

- **Producers and `--producer` default.** `model` = `ModelRowSource` behind the
  same automatic chain (`AutoRowSource` with `model_source`), i.e. exactly the
  app's behaviour with a model configured; `model_only` = `ModelRowSource`
  directly on every document. Both require `--local-ai-config`. `--producer`
  omitted = the **geometry producers only** (`PRODUCERS`), independent of
  `--local-ai-config`; `model`/`model_only` run only when named. The registry
  is built in `main` as `{**PRODUCERS, "model": <factory>, "model_only":
  <factory>}` around the config path; `--producer` validation checks the
  union; naming a model producer without `--local-ai-config` → exit 3 with
  `"producer 'model' requires --local-ai-config PATH"` (the message lists the
  union); naming a model producer when the config path loads to `None`/is
  invalid → exit 2 with a clear message and no run (not a silent
  `PARSE_ERROR`).
- **Lifetime.** `evaluate_document` keeps its `row_source_factory` parameter
  (existing call sites and tests unchanged); the producer factory returned to
  `evaluate_corpus` **caches** its single `ModelRowSource` instance;
  `evaluate_corpus` wraps the per-producer document loop in
  `try/finally` and calls `getattr(source, "close", None)` (the geometry
  sources have no `close()`); producers run sequentially, so two model
  producers create two children across the run, one at a time, each closed
  before the next starts. After each document the harness reads
  `source.last_diagnostics` (model producers only) and collects `model_timing`
  and `model_memory`: `cold_start_s` = the first model document's `hash_s +
  startup_s`; `chat_s` for `median_chat_s`/`max_chat_s` = expected-rows
  documents that actually sent a request (a document that failed before
  sending is excluded); `peak_total_mb` = max over the producer's lifetime.
- **Per-document result fields.** `evaluate_document` passes into
  `_score_document` two new fields from the prepared worksheet: `balance_mismatches`
  (the **count** of `data.balance_mismatches` for the file — the entries carry
  row descriptions and must not reach the report) and `lines_skipped` (from
  `FileRecord.lines_skipped`); the block builder uses them for
  `reported.balance_mismatches`, check `balance_mismatches` (0 on balance-chain
  documents, identified by the label `oracle == "balance_chain"`) and
  `partial_geometry_docs` (`auto` rows > 0 with shortfall > 0 or
  `lines_skipped` > 0). List both fields in `test/test_statement_eval.py`'s
  expected per-document keys.
- **Bar.** `build_bar` and `BAR_APPLIES_TO` keep their signature and their
  four-key output (`applies_to`, `thresholds`, `producers`, `pass`) for the
  16-document corpus and a non-synthetic `--corpus`; the eight pinned
  `build_bar(...)` calls and `test_report_top_level_shape` stay green. On the
  challenge corpus (`corpus.id == CHALLENGE_CORPUS_ID`) `build_report` overrides
  the block to `{applies_to, thresholds, producers: {}, pass: null, reason:
  "the challenge corpus is the model decision set"}` — the `reason` key is
  present only when the bar is not applicable; `render_markdown` prints the
  reason instead of `Overall bar pass: null`. On a non-synthetic corpus the bar
  keeps the unchanged 16-document thresholds and is **reported, not gated**, for
  the model decision; the record notes that `state_counts` is a synthetic-corpus
  expectation.
- **CLI.** Add `--synthetic-challenge` (mutually exclusive with `--synthetic`
  and `--corpus`; generates the challenge corpus into the auto temp dir, same
  in-repo exemption as `--synthetic`) and `--local-ai-config PATH`. The
  existing `--validate-corpus` mode gains the census comparison, **appended**
  to the existing `Corpus valid: <corpus_id> — N documents, digest <digest>`
  line (keeping "valid" and the document count): per document `id: app=N
  expected=M ok|MISMATCH` and a summary `census K/N ok`; schema validation still
  runs first; exit 0 when all match and 2 otherwise; the `--synthetic` branch
  gains the same comparison; a text-less PDF reports `0/0 ok`. No
  `--check-census`; no `--write-challenge-fixtures` (`docs/local_model.md`
  gives the one-line `generate_challenge_corpus(<dir>)` recipe). Existing flags
  and exit codes (0 ok, 2 corpus/schema/path error, 3 unknown/empty producer)
  unchanged.
- **Report.** Per-producer table gains `model` and `model_only` rows; new
  `model` block per D13: `evaluated`, `decisive`, `corpus_id`, `model`, `census`,
  `checks` (with the slugs `silent_wrong_rows`, `row_accuracy`,
  `abstention_unexpected`, `abstention_ok`, `failed_expected_abstain`,
  `shortfall`, `cannot_post`, `balance_mismatches`, `forbidden_codes`,
  `max_chat_s`, `cold_start_s`, `memory`, `value`), `latency`, `memory`, `value`,
  `reported`, `status`, `reason`, `pass`. `evaluated = ("model" in producers
  and corpus.id != SYNTHETIC_CORPUS_ID)`; `decisive = (_corpus_kind(corpus.root)
  == "non_synthetic")`; add `SYNTHETIC_CORPUS_ID` to the imports. The block's
  census is an independent all-document comparison (`census_candidates(
  read_document_lines(pdf))` against `labels.expected_candidates`; `checked` =
  number of documents) — not `summary["census_*"]`. `failed_expected_abstain`
  is computed in the block builder (expected-abstain documents whose failure
  code is a `MODEL_*` other than `MODEL_UNRESOLVED`; no `summarize_documents`
  edit). A non-synthetic run without `auto` → `inconclusive`, reason "auto
  producer not run"; a challenge run without `auto` leaves the `auto`-based
  value fields `null`. `schema_version` stays 1 and `evaluator` stays
  `"statement_eval/1"`. Markdown gains a `## Model decision` section (checks
  table, census, latency, memory `peak_total_mb`, value, reported metrics,
  status, reason, decisive, model id/manifest sha/prompt version) and a
  per-document outcome list for `model`, `model_only` and `auto`.
- **Privacy.** Real corpus (`synthetic: false`) reports and corpus stay outside
  the repo as today; the `model` block contains no statement text; a
  `local_ai.json`/weights/manifest inside the project root is refused with exit
  2 (same helper as the app; `config.inside_project(path,
  root=statement_eval.PROJECT_ROOT)`).
- **Expected fake-runtime challenge run**: `--producer auto,model,model_only`;
  `model` block `evaluated: true`, `decisive: false`, `status: "pass"`,
  `pass: true`, `reason: null`, `census: {checked: 6, ok: 6, mismatched: 0}`,
  `value: {expected_rows_docs: 5, expected_rows_docs_resolved: 5,
  auto_abstained_expected_rows_docs: 5, model_resolved_docs: 5,
  partial_geometry_docs: 0}`, `bar.pass: null` with reason
  `"the challenge corpus is the model decision set"`; `auto` abstains on all
  six (its own producer row); per-document for `model`:
  `challenge_headerless_bank` 6/6 correct, `Ready` 6, `balance_chain`;
  `challenge_odd_headers` 6/6, `Ready` 6, `balance_chain`;
  `challenge_headerless_card` 5/5, `Unverified` 5; `challenge_wrapped_card` 4/4
  with joined descriptions, `Unverified` 4; `challenge_cr_dr_bank` 5/5
  `Unverified` 5; `challenge_expected_abstain` abstained via `MODEL_UNRESOLVED`,
  zero rows; totals: 26 label rows, 26 extracted/paired/correct,
  `row_accuracy`/`recall`/`precision` 1.0, `silent_wrong_rows` 0, shortfall 0,
  `abstention_ok` 1, `abstention_unexpected` 0, `failed_expected_abstain` 0,
  `value` 5/5/5/5/0; `model_only` row: 26/26 correct (doc 6 abstains).
- **16-document regression with the model enabled**: `--synthetic --producer
  deterministic,template,positional,auto,model --local-ai-config <cfg>`:
  `bar.pass: true` unchanged; `model` block `evaluated: false`; model rows
  identical to `auto` where `auto` resolves; `scanned_empty` → `NO_TEXT_LAYER`;
  `headerless_ambiguous` reported (not gated); deterministic baseline
  unchanged.
- **`model_only` on the 16-document corpus** (optional, reported): the
  head-to-head accuracy/latency/silent-wrong of the model on the common
  layouts; `model_only` is not gated by the bar or the model criterion (the
  criterion is the chain `model` producer on the challenge/real corpora).

#### 7. Public helpers and small edits

- `positional_extract.py`: add public wrappers `read_document_lines(pdf_path)`
  (flattened `_read_pages` lines with `page`, `text`, `words`; `words` passed
  through unchanged), `money_tokens_in_line(line)`, `parse_amount_with_marker(
  text, style=None) -> tuple[Decimal | None, str | None]` and `cr_dr_marker(
  word) -> bool` (thin wrappers over `_money_tokens`, `_parse_amount_with_marker`,
  `_has_cr_dr` / `_CR_DR_SUFFIX_RE` / `_CR_DR_PREFIX_RE`); add the four new
  public names to `__all__`, existing entries unchanged; no refactor of
  `extract_statement` (the sign/balance loop stays as it is; the model module
  carries its own copy and the equivalence test); `AutoRowSource` model step/
  `close`.
- `find_date_shapes` is imported by `model_extract` from its home
  `statement_templates.py`.
- `config.py`: `LOCAL_AI_CONFIG_PATH`, `PROJECT_ROOT = APP_ROOT`,
  `inside_project(path, root=None)`; the harness calls
  `inside_project(path, root=statement_eval.PROJECT_ROOT)`.
- `row_source.py`: real `ModelRowSource`, `build_model_row_source`, `close()`,
  `last_diagnostics`, lazy `model_extract` import.
- `pdf_import.py`: `PdfWorksheetThread` model wiring, stage messages, close;
  `request_cancel` unchanged.
- `statement_corpus.py`: helpers/generalised generation and the `odd_headers`
  `_LAYOUTS` entry (D12).
- `Changelog.md`: `[Unreleased]` subsection `Local model extraction
  (experiment)`; no `APP_VERSION` bump.
- New docs: `docs/local_model.md` — config and manifest schemas, the
  `STATE_DIR`/`BASE_DIR` location, runtime recipes (llama.cpp `llama-server`
  with `--no-mmap`, Basalt `serve`, Ollama OpenAI endpoint), the
  `--host`/`--port`/`-c` flags, how to build the manifest and SHA-256, the
  licence check and the `commercial_ok` override, enable/disable, the kill
  switch/Job Object/ceiling/orphan behaviour, privacy and the owner trust
  boundary, the kill criterion and how to run the harness (`--validate-corpus`
  census, challenge, real), the `generate_challenge_corpus` recipe,
  limitations (text-layer only; three sign rules; a row line is date →
  description → amount → optional balance; one model per run; no OCR; no
  partial-geometry fallback; 150-line / 60,000-char cap; Windows-only guards;
  VRAM not measured).
- New tests: `test/test_model_extract.py` (prompt/ids/token list, reply
  parsing, description span, A-run rule, CR/DR with the marker as `I` and as
  `A`, date order incl. dotted and conflicting evidence, amount/balance/sign/
  oracle/census incl. `TOTAL FITNESS` and the summary phrases, over-cap,
  timing/memory, `ModelFailure` → `UnsupportedStatementError` mapping, two
  profile id stability under the existing formula, sign-loop equivalence,
  log-privacy `caplog` test, import-order assertion),
  `test/test_model_runtime.py` (config/manifest/weights + `context_tokens`
  bound, **in-repo config vs in-repo weights/manifest outcomes**, HTTP proxy
  env, redirecting fake, `0.0.0.0` bind → probe **accepts** →
  killed/`MODEL_UNAVAILABLE`, refused probe passes, child
  lifecycle, Job Object parent-kill, memory limit/sampler, timeout, cancel,
  crash, state machine/restart, two-start-failure disable, JSON-mode fallback,
  HTTP 400/413 mapping, unmeasurable tree, close, non-Windows fallback test),
  `test/test_statement_challenge.py` (challenge schema/determinism/counts/
  census rule/description rule; `auto` abstains; `--validate-corpus` 6/6 ok;
  fake-runtime model run; criterion pass/fail/inconclusive cases; separate
  one-document over-cap labelled fixture), helper `test/fake_model_runtime.py`
  (a stdlib OpenAI-compatible HTTP child with a deterministic selection policy
  over the prompt plus scripted modes: digit reply, malformed JSON, sloppy
  entry, omitted row, wrong amount, slow reply, memory hog, crash, redirecting,
  `0.0.0.0` bind, long/over-cap document).
  Modified tests: `test/test_auto_row_source.py` (chain order,
  model-only-on-abstention, `NO_TEXT_LAYER`, disabled unchanged, post-disable
  `MODEL_UNAVAILABLE`, `PdfWorksheetThread` wiring, stage messages, cancel,
  close, runtime restart, two-start-failure disable — the thread-wiring tests
  are 3b work), `test/test_statement_eval.py` (`model`/`model_only` with `auto`,
  `--producer` default, challenge flags, `--validate-corpus` census,
  `model` block pass/fail/inconclusive, bar rules, per-document fields, lifetime
  and sequential producers, CLI errors), `test/test_statement_corpus.py`
  (helpers, 16-document digest unchanged, challenge determinism, census and
  description rules, `odd_headers` entry), `test/test_row_source.py`
  (configured/unconfigured `ModelRowSource`, "not configured" message, close,
  disable).
- **Test isolation convention.** Because the pytest sandbox sets `TMP/TEMP` to
  `_gate_tmp/s1tmp` (inside the repo root), every model test that needs a fake
  config/weights/manifest monkeypatches the project-root seam
  (`config.PROJECT_ROOT` and/or `statement_eval.PROJECT_ROOT` to
  `tmp_path / "fake_project"`) and `config.LOCAL_AI_CONFIG_PATH` to a temp file;
  harness CLI tests either write the fake files outside the repo root or patch
  the seam; existing suites that construct `PdfWorksheetThread` isolate the
  default config path (a conftest autouse fixture pointing
  `config.LOCAL_AI_CONFIG_PATH` at a non-existent temp path, or an explicit
  `model_source`), so the real config card 3c writes into `STATE_DIR` cannot
  change them; `load_local_model_config`/`build_model_row_source` read the
  module attributes at call time so the monkeypatches work.
- Focused commands (both test gates stay the gate; use `python -m pytest`):
  - model: `python -m pytest test/test_model_extract.py
    test/test_model_runtime.py test/test_statement_challenge.py
    test/test_auto_row_source.py test/test_statement_eval.py
    test/test_statement_corpus.py test/test_row_source.py
    test/test_worksheet.py test/test_import_worksheet_dialog.py
    test/test_import_manager_pdf_worksheet.py -q`
  - 2b-1 focused and 2b-2 focused commands unchanged and still green (see the
    Slice 2 design Verification Plan and `slice2_handoff_summary.md`).
  - Harness (fake runtime): `python statement_eval.py
    --synthetic-challenge --validate-corpus`;
    `python statement_eval.py --synthetic-challenge --producer
    auto,model,model_only --local-ai-config <cfg> --md <tmp>/report.md
    --json <tmp>/report.json`; regression: `--synthetic --producer
    deterministic,template,positional,auto,model --local-ai-config <cfg>`;
    test logs/reports live under `_gate_tmp/slice3a/` (3a) and
    `_gate_tmp/slice3b/` (3b).
  - Real run (owner-supplied weights/runtime): challenge then real corpus as
    in CUJ 2/3; reports outside the repo; results recorded on the card.

## Alternatives Considered

| Alternative | Verdict |
|---|---|
| **A. Model fills a closed schema with values** (dates, amounts, descriptions as text) | Rejected. Model-emitted `"1,234.56"` is model-produced money; every later check verifies a number the model typed; descriptions would enter identity (brief lens 3). Selection of source words is the safe shape. |
| **B. Numeric row ids or character offsets in the reply** | Rejected. A digit anywhere in the reply contradicts the testable "no digit" invariant; character offsets are also brittle to whitespace/jitter. Base-26 letter line ids plus a per-word role string avoid both, and keep the id space small (150 lines cap). |
| **C. Model writes or cleans the description, or chooses its extent** | Rejected. Identity, merchant identity and the 40-character fingerprint would depend on model text or on the model's per-word boundary convention; the description is app-derived from the selected date/amount words (D2), and continuation lines are the only description choice the model makes. |
| **D. Model as the first producer, ahead of the deterministic parsers/templates** | Rejected for this slice. Clean layouts stay deterministic and fast (seconds, no child); the model is the fallback for layouts the pre-model chain cannot resolve (D4). The `model_only` producer measures the head-to-head question — is the model a workable general path? — without changing the app chain. |
| **E. Harness-only model, no app wiring** | Rejected. The experiment must measure the path that would ship: the same `ModelRowSource`, `AutoRowSource` step, `PdfWorksheetThread`, `prepare_worksheet` and posting path. The fake runtime makes that testable without weights. |
| **F. Endpoint URL to a user-started daemon (Ollama service, LM Studio, a hand-started server)** | Rejected. The app would not own the process, so it could not enforce the kill switch, memory ceiling, lazy start or no-startup cost (brief lines 88–89, 274). The config holds a command, not a URL, so the app cannot be pointed off the machine. |
| **G. Bundle an inference runtime in the app** (`llama-cpp-python` wheel, sidecar exe in the installer) | Rejected for this slice. No cp314 wheel is verified; packaging and licences are unproven; the base install must stay model-free. The runtime is user-supplied; a sidecar/optional requirements file is Future Improvements after the kill criterion. |
| **H. In-app weight download** (pinned URL + SHA, the CogniCapture pattern) | Rejected for this slice. The app downloads nothing and originates no request except to the loopback child it spawned (G7); user-supplied weights and a manifest; the app verifies the hash and `commercial_ok`. A downloader is a later, separate change. |
| **I. Model chooses account type, currency, sign or category** | Rejected. Account type, sign rule and currency are inferred by the app's deterministic rules from roles and title text; categories stay with the ledger rules (which only see source description text). The model selects; it does not classify money. |
| **J. Two-amount-column layouts (debit / credit columns)** | Out of scope for the experiment. The role string cannot distinguish a debit column from a credit column without extra roles the app would have to trust for sign; the brief's three sign rules stay. Future Improvement. |
| **K. OCR for scanned statements in the same slice** | Rejected. OCR is another runtime/dependency and a different failure mode; `NO_TEXT_LAYER` stays the answer for image-only PDFs. |
| **L. Phone extraction, desktop validation** (CogniCapture pattern) | Deferred, not rejected. The brief calls it the likely smart path; it avoids the desktop runtime, installer growth and hardware support contract. The desktop experiment comes first so the two can be compared with the same corpus and bar. Future Improvements. |
| **M. Benchmark the model on the 16-document corpus only** | Rejected. The pre-model chain already resolves that corpus (397/397); the model has almost nothing to add and the 2b-2 bar would be re-litigated. The challenge corpus is the model's set; the real corpus decides; `model_only` reports the common-layout comparison. |
| **N. Real corpus only, no synthetic challenge corpus** | Rejected for the plumbing stage. The real corpus is pending (the Slice 2 hand-off); the challenge corpus gives deterministic regression, the fake-runtime pass and the criterion arithmetic while real statements are unavailable. It never decides the kill criterion. |
| **O. Put the model in the 2b-2 bar's `applies_to`** | Rejected. The bar is the geometry corpus' contract; the model has its own criterion and corpus. Keeping `BAR_APPLIES_TO` unchanged protects the 2b-2 evidence; the bar is evaluated only on the 16-document corpus and a non-synthetic `--corpus`, so on the challenge corpus it reports `pass: null` with a reason. |
| **P. Model reports row counts / a census of its own** | Rejected. A model-reported census would verify the model against itself. The census is app-derived from the document and model-independent (D6), pre-registered in the label guide and checked by `--validate-corpus`; the model's misses show as shortfall and the model cannot shrink its own denominator. |
| **Q. New anchor-based fingerprint for model rows** (content hash `p{page}h{hash12}`) | Rejected as YAGNI once the description is app-derived (D2). The app derives date, amount and description from selected source words, so the existing formula already yields the same id set for two profiles that select the same row lines; the anchor added a second identity form, a branch in the pinned `attach_statement_ids` path and four tests for no extra stability. The existing formula is kept unchanged (D7); a profile that selects different `D`/`A` words changes the id under either scheme (R4). |
| **R. Default date order DMY without an inference or hint** | Rejected. `05/11/2025` would silently misparse; the app infers order from unambiguous dates, uses the hint only when the document is ambiguous, ignores a contradicted hint, and pins the per-order format tuples (D3). |
| **S. One prompt that asks the model for values, then validates** | Rejected — same as A; validation cannot make model-authored digits safe for identity or for "the app parses every digit". |
| **T. Monitor only the direct child's RSS** | Rejected. A runtime that spawns workers (or a wrapper that re-execs) would hide memory; the Windows Job Object memory limit is the hard primary ceiling, the 0.2 s sampler of the tree's private commit plus working set reports `peak_total_mb` and is the secondary guard for file-mapped weights, and an unmeasurable tree makes the model unavailable. VRAM is out of scope and recorded as such. |
| **U. Extend the 16-document `--synthetic` corpus with challenge docs** | Rejected. It would change the 16-document counts, digest and bar evidence; a separate corpus id (`--synthetic-challenge`) keeps both stable. |
| **V. Let the model choose the `total`/opening/closing amounts as digits** | Rejected — same digit invariant; those lines are selected with `A` roles on source words and parsed by the app. |
| **W. A block protocol** (chunked requests, block-local letters, offset merge) | Rejected for this experiment. Blocks existed only for the 500-row / 15-page stress document, which is outside the experiment (the criterion decides on statements up to 100 rows / 3 pages; the challenge documents are ≤ 10 lines). One request per document under hard caps (150 lines / 60,000 chars; over-cap abstains `MODEL_UNRESOLVED`) removes block lettering, offset merge, cross-block continuation state, per-block retries and the per-block-vs-document deadline question. Chunking large statements is a Future Improvement. |
| **X. `urllib.request` to the loopback endpoint** | Rejected. `urlopen` installs a proxy handler (WinINET/registry proxies on Windows) and follows redirects, so the prompt could reach a proxy or a redirect target. `http.client` to `127.0.0.1` has neither, and the bind-scope probe confirms the child is not listening beyond loopback (D8). |
| **Y. All-or-nothing reply validation for the whole reply** | Rejected. The digit invariant and unparseable JSON stay whole-file (after one retry), but a single bad role string or id must cost that entry, not the file; entries are dropped as `MODEL_ROW_INVALID` and the shortfall/census makes the loss visible. |
| **Z. Trust the runtime's own `--host`/port** | Rejected. The child is user-supplied and may default to `0.0.0.0` or a wrapper may drop the flag; after readiness a stdlib bind-scope probe connects to the machine's non-loopback IPv4 address on the allocated port and expects refusal, else kills with `MODEL_UNAVAILABLE` (D8). A Win32 TCP-table / `/proc` owning-PID walk was rejected as disproportionate: the residual port-allocation race is in the same trust domain as the user-supplied runtime and is documented (R10). |

## Non-Functional Requirements

- **Startup and idle cost.** No child process, no weights read and no model
  call at app startup or while idle; with no model config the only extra cost
  is one small config-file read when the worksheet thread is constructed.
- **Latency.** The model step runs only for files the pre-model chain cannot
  resolve; it runs in the existing background thread with the existing Cancel
  and stage messages; the single request timeout is 300 s; budgets per D13
  (chat time: ≤ 120 s challenge, ≤ 300 s real for a statement up to 100 rows /
  3 pages; cold start ≤ 90 s separately; measured on the dev machine; the
  16 GB iGPU floor is recorded as a support limit, not tested; statements over
  the 150-line / 60,000-char cap abstain `MODEL_UNRESOLVED`).
- **Memory.** A hard memory ceiling of 8192 MB enforced through the Windows Job
  Object's job-memory limit (recommended `--no-mmap` recipe puts the weights in
  private commit so the limit covers them), with a 0.2 s sampler of the child
  tree's private commit plus working set reporting the single checked quantity
  `peak_total_mb` and killing at the ceiling as a secondary guard for
  file-mapped weights; a breach yields `MODEL_MEMORY`, zero rows, nothing
  posted; GPU/VRAM is out of scope and recorded as not measured.
- **Reliability.** No partial row set is ever treated as a clean read (zero
  rows from a failed file; a dropped entry shows as shortfall/census shortfall);
  one message per `MODEL_*` code; failures are per-file (other files continue);
  a dead runtime is restarted for the next file and disabled after two
  consecutive start failures (later model-needing files get
  `MODEL_UNAVAILABLE`); no orphan child (Windows Job Object kill-on-close;
  `finally`, `atexit` and tree kill as secondary guards); the app is fully
  functional with the model absent, disabled, broken or killed.
- **Security and privacy.** The app sends the prompt only to the loopback child
  it spawned: `http.client` to `127.0.0.1`, no proxy lookup, no redirect, no
  endpoint URL in the config, no download or telemetry, and the bind-scope
  probe confirms the child is not listening beyond loopback; weights
  hash-verified; manifest `commercial_ok` required; config/weights/manifest
  outside the repo; prompt and reply not logged or persisted; failure details
  statement-free; child output discarded; reports/corpus privacy rules
  unchanged; the runtime binary's own logging/network behaviour is the owner's
  trust decision, as the party who supplies the runtime (R10); statement text
  is untrusted input — the reply is validated to letters/ids/roles only and the
  app never interprets model text as a value, instruction or command.
- **Dependencies and packaging.** No new Python dependency; no weights or
  runtime in the repo or the bundle; stdlib only in the model modules
  (`subprocess`, `http.client`, `socket`, `threading`, `hashlib`, `json`,
  `ctypes`, `atexit`); Qt-free; no packaging/spec change; `verify_dist` not
  affected.
- **Compatibility.** Windows (the product platform) is the supported
  experiment platform: Job Object, bind-scope probe and sampler are Windows
  APIs. On non-Windows only `terminate()`/`atexit` apply; recorded as a
  limitation, not a branch suite. Python 3.14 production venv; the runtime
  binary is the user's, not the app's.
- **Determinism.** Fake-runtime tests are deterministic; `temperature: 0` and
  `stream: false`, but a real runtime can still be non-deterministic across
  threads/offload; the existing fingerprint formula over app-derived values is
  stable for the same row lines; the experiment records one real run per model
  and notes repeatability.
- **Observability.** `producer: "model"`, `model_id`, `prompt_version` in
  diagnostics; `model_timing` and `model_memory`; debug logs without statement
  text; `model` block in report JSON/MD.
- **Maintainability.** One contract module (`model_extract.py`), one runtime
  module (`model_runtime.py`), a versioned prompt (`PROMPT_VERSION`), a
  deterministic challenge corpus, a scripted fake runtime, and additive edits
  to existing modules only (no positional-engine refactor, no fingerprint
  edit).
- **No UI regression.** No new screen; existing messages, states, coverage
  strings and the single posting path are unchanged; the only new visible
  strings are the stage messages and the six `MODEL_*` messages.

## Risks and Limits

- **R1 — Real model accuracy is unknown until measured.** A 3–8B model may
  mis-select words, dates or signs on real statements. Mitigation: selection
  only; app parses; balance/total oracle flags mismatches; `silent_wrong_rows
  == 0` is part of the kill criterion; the model is kept off if it fails.
- **R2 — The real corpus is not available yet (the Slice 2 hand-off).** Without
  it the decisive run cannot happen. Mitigation: the challenge run is
  feasibility only (`decisive: false`); the model stays off; the decision is
  recorded as deferred; the harness and criterion are ready for the real run.
- **R3 — Latency on the 16 GB iGPU floor.** A 3–8B model on an iGPU can exceed
  the budget; the dev machine (RTX 5060 4 GB + 31 GB RAM) is not the floor; the
  experiment's decisive documents are up to 100 rows / 3 pages (over the
  150-line cap abstains). Mitigation: background thread + Cancel; budgets per
  D13; the 3–4B speed floor measured first; the floor is recorded as a support
  limit; a failed latency budget is a legitimate kill result.
- **R4 — Cross-producer, across-profile and reader-change id differences.** A
  file previously imported under a non-model producer and later under the
  model has different ids; a profile that selects different `D`/`A` words, or a
  reader change that alters a row line's words, changes the id; a reconciled
  row has no duplicate protection (the matcher only sees unreconciled
  non-mobile rows, equal amounts, a date within 14 days and merchant similarity
  ≥ 0.6). Mitigation: the unchanged formula over app-derived values is stable
  for the same row lines across profiles; re-import through the same producer
  is caught by `_imported_id_exists`; `Possible match` is the safety net for
  unreconciled rows; a reconciled-row duplicate is a residual risk with a
  follow-up card if the real corpus shows it.
- **R5 — Model mis-signs a row** (credit-card charges vs payments, CR/DR,
  balance chain). Mitigation: app-side sign rules only; a CR/DR-shaped word
  adjacent to the amount token is part of the amount text regardless of the
  model's role letter; credit/payment rows on cards are never posted
  (`UNSUPPORTED_CREDIT_ROW`); balance-chain mismatch flags; `silent_wrong_rows
  == 0`; `Cannot post == 0`; `balance_mismatches == 0`.
- **R6 — Ambiguous numeric dates** (`05/11/2025`). Mitigation: order inferred
  from unambiguous dates; per-order format tuples with the slashed defaults
  removed from the fallback; hint used only when the document is ambiguous and
  ignored when contradicted; dotted dates count as dmy evidence; wrong dates
  are silent-wrong and fail the criterion.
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
  J). Mitigation: excluded from the challenge corpus; real-corpus misses are
  safe (shortfall/skip); Future Improvement.
- **R10 — Supply chain and trust for the runtime and weights.** Both are
  user-supplied and outside the package audit; the manifest hash covers the
  weights, not the runtime binary; the runtime can log the prompt or open its
  own sockets. Mitigation: no download, no bundling; `http.client` to
  `127.0.0.1` with no proxy/redirect and a bind-scope probe so the app's own
  request cannot leave the machine and the child is not listening beyond
  loopback; the port-allocation race (another local process taking the port
  between allocation and bind) is accepted and documented as in the same trust
  domain as the runtime; the owner's trust decision documented in
  `docs/local_model.md` and here; `commercial_ok` gate; the kill switch, Job
  Object memory limit and
  kill-on-close limit the runtime's footprint; the app makes no other network
  request.
- **R11 — Memory under-measurement.** A Job Object commit limit does not count
  file-mapped weights, so the recommended recipe passes `--no-mmap`; the 0.2 s
  sampler reports `peak_total_mb` (commit + working set) and kills at the
  ceiling as the secondary guard for mapped weights; a spike between samples
  can be missed by the sampler (the Job Object limit is the hard guard); GPU
  VRAM is out of scope and recorded as not measured; a runtime that detaches
  from its tree can hide memory (residual). Mitigation: the enforced Job Object
  limit, the tree-sum sampler from spawn to close, an unmeasurable tree →
  unavailable, the peak includes any breach sample, the peak is reported.
- **R12 — Orphan child after a crash.** `finally`/`atexit` do not run on a
  crash or Task Manager kill. Mitigation: Windows Job Object with
  `KILL_ON_JOB_CLOSE` (the child tree is assigned at spawn) is the primary
  guard; `finally`/`atexit`/tree kill remain secondary; a parent-kill test
  asserts the child dies; non-Windows has no such guard (limitation).
- **R13 — Prompt injection from statement text.** A malicious PDF could try to
  instruct the model. Mitigation: the reply is validated to letters/ids/roles
  only (any digit or unknown structure rejected); the app never interprets
  model text as a value or command; the structural guarantee is only that
  digits are source characters — a wrong but parseable word selection on a
  no-oracle document is a silently wrong `Unverified` row, which
  `silent_wrong_rows == 0` measures and `Unverified` + review mitigate; no tool
  channel exists.
- **R14 — Context and output limits.** `context_tokens` is validated at
  manifest load to be at least `max_output_tokens + ceil(max_prompt_chars / 3)`
  (≈ 24,096 with defaults); a document over `max_lines` (150) or
  `max_prompt_chars` (60,000) abstains `MODEL_UNRESOLVED` before sending; HTTP
  400/413 from the runtime is `MODEL_UNRESOLVED` (limit), not
  `MODEL_UNAVAILABLE`; `max_output_tokens` 4096 covers the capped document.
  Statements over the cap are outside the experiment (Future Improvements:
  chunking).
- **R15 — Fake-runtime confidence.** Passing fake tests proves plumbing, not
  accuracy. Mitigation: three separate evidence lines on the card (fake-runtime
  tests; challenge run; real-corpus run); no enablement claim without the real
  run; `decisive` flag; `pass: null` when not evaluated.
- **R16 — Challenge corpus overfits to the prompt/layouts we designed; census
  and description rules are pre-registered.** Mitigation: the real corpus is
  decisive; the challenge run is feasibility only; `--validate-corpus`
  reconciles the app census with the labels before the decisive run (a
  disagreement is `inconclusive`); the description rule is the same in the app
  and the label guide.
- **R17 — `commercial_ok` is self-asserted.** The owner edits the manifest and
  owns the licence decision; the app cannot verify licences. Mitigation: the
  recommended set is Apache-2.0; the field is required and checked; documented
  in `docs/local_model.md`; LFM2/Llama/Gemma require the owner's explicit
  manifest override and licence decision.
- **R18 — Real-model non-determinism.** Even at temperature 0, output can vary
  across runs; a second run may pick different rows. Mitigation: ids derive
  from app-parsed values; the experiment records one run per model and notes
  the variability; repeat-runs are a Future Improvement; the criterion is
  applied to the recorded run.
- **R19 — Config drift on a developer machine.** A forgotten `local_ai.json` in
  `STATE_DIR` would enable the model for every import. Mitigation: config-only
  enablement is explicit and outside the repo; the stage messages and
  `producer: "model"` make it visible; tests isolate config paths; the model
  stays the last step, so clean statements never reach it.
- **R20 — The window-modal dialog is blocked for a model read.** The existing
  `QProgressDialog` is window-modal; a read can take up to the 300 s request
  timeout. Mitigation: stage messages and a frozen percentage, Cancel kills the
  child within ~0.3 s, the timeout caps the wait, the wall clock is recorded; a
  modeless dialog or elapsed-time display is a Future Improvement.
- **R21 — Partial geometry reads are outside the experiment.** A layout the
  pre-model chain reads only partially never reaches the model in the app.
  Mitigation: stated in D4/Non-Goals; reported as `partial_geometry_docs`; the
  `model_only` producer shows what the model would do on those documents, so a
  follow-up can decide whether to admit the model on incomplete reads.

## Additional Resources

- **Brief:** `concepts_brief_local_ai.md` — Slice 3 at lines 260–261;
  non-negotiables at 264–274; identity at 36–42; model-produced money at 44–49;
  lens 5 at 60–66; lens 8 at 83–89; lens 9 at 91–99; lens 10 at 101–107; the
  product correction at 121–138; hardware and candidates at 201–217; latency
  open question at 247; staging at 252–275; open questions at 276–285.
- **Prior slices:** Slice 0 seam (`row_source.py`: `RowSource`, `PageText`,
  `SourceSpan`, `DeterministicRowSource`, `ModelRowSource`,
  `build_row_source`); Slice 1 worksheet
  (`docs/designs/prewrite_import_worksheet.md`); Slice 2 design
  (`docs/designs/measurement_and_positional_extraction.md`) and corpus guide
  (`docs/statement_corpus.md`).
- **Existing code the plan reuses:** `positional_extract.py` (`read_text_sample`,
  `cluster_lines`, `parse_date`, `parse_amount`, `_parse_amount_with_marker`,
  `infer_account_type`, `infer_sign_rule`, `infer_currency`, `_MONEY_TOKEN_RE`,
  `AutoRowSource`, `LAYOUT_UNRESOLVED_MESSAGE`, `NO_TEXT_LAYER_MESSAGE`);
  `find_date_shapes` from `statement_templates`; `parser_integration.
  raw_rows_to_import_lines`, `UnsupportedStatementError`; `worksheet.
  prepare_worksheet`, `_coverage_state`, `post_worksheet_rows`; `import_rules.
  attach_statement_ids` (unchanged); `pdf_import` threads; `statement_corpus`
  schema/generator; `statement_eval` metrics, bar, `_corpus_kind`, `--validate-
  corpus` and report; `config.STATE_DIR`, `APP_ROOT` and `_NO_WINDOW`.
- **Reference (architectural lessons only, not reuse):**
  `C:\Users\Jeremy\Project\CogniCapture` — `eval_receipts.py` (row-selection
  benchmark, roles, ranked candidates), `ModelManifest.kt` (id, revision,
  quantisation, SHA-256, licence, `commercial_ok`), `LlmRuntime.kt` (tiny
  runtime seam), `ModelManager.kt` (pinned downloads — not adopted here).
- **Runtimes available on the dev machine (for the experiment):**
  `llama.cpp` `llama-server` (recommended; OpenAI-compatible `/v1/models`,
  `/v1/chat/completions`, `--host`, `--port`, `-m`, `-c`, `--no-mmap`);
  Basalt `serve` (`C:\Users\Jeremy\AI\Basalt\bin\basalt.exe`, OpenAI/Anthropic
  HTTP, `--host`, `--port`); Ollama 0.40 (OpenAI-compatible endpoint; not
  app-spawned here).
- **Weights for the run (owner decision, 2026-12-26; revised 2026-12-27):**
  both Qwen3.5 sizes, Apache-2.0, run in **non-thinking mode** (Qwen3.5 thinks
  by default; pass `enable_thinking=false` through the runtime's chat-template
  kwargs; text-only GGUF, no `mmproj`; the models are multimodal + hybrid
  attention with 262k native context — the served context is set by `-c` and
  recorded in the manifest `context_tokens`, ≥ the 24,096 bound) — Qwen3.5-4B
  Q4_K_M first (speed floor; fits the 4 GB GPU; `unsloth/Qwen3.5-4B-GGUF`,
  2.55 GB, revision `e87f1764…`), then **Qwen3.5-9B Q4_K_M** (7–9B target;
  `unsloth/Qwen3.5-9B-GGUF`, 5.29 GB, revision `3885219b…`; same Feb-2026
  family, a clean 4B↔9B comparison). This supersedes the 2026-12-26 choice of
  Qwen2.5-7B-Instruct Q4_K_M for the second target (a Sep-2024 model, two
  generations older; kept only as an optional non-thinking baseline if ever
  wanted). Same prompt and criterion; manifest per artifact; weights and
  runtime supplied by the owner under `C:\Users\Jeremy\AI\local_model\`
  (outside the repo; llama.cpp `llama-server` b13732 Windows build, CUDA 13.5
  with a Vulkan backup; in b13732 the `--no-mmap` recipe is `--load-mode none`
  — the weights are loaded into private commit, the same intent as D9).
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
- Chunking large statements (beyond the 150-line cap) — the block protocol
  considered and deferred for this experiment; a content anchor or span-based
  identity if the existing formula proves unstable on real documents; the
  Slice 0 `PageText`/`SourceSpan` layer moved into the seam.
- Admit the model on partial geometry reads (rows > 0 with shortfall) once
  `model_only` shows it is strictly better there; two-amount-column layouts
  (debit/credit roles or header verification); multi-line rows with the amount
  on a separate line; headerless statements with no title; OCR for scanned
  documents.
- Unify the sign/balance loop between `model_extract` and `positional_extract`
  once the model is enabled; a GBNF grammar / constrained-decoding schema where the
  runtime supports it; a VRAM-aware memory budget; POSIX process guards if the
  experiment ever runs there.
- Tune prompts / try Granite-4.0-H-Tiny and Mistral 7B once the Qwen run gives
  a baseline; a 7–8B target vs 3–4B floor comparison on real documents.
- Repeat-run stability measurement (N runs per model) and per-model latency
  distribution.
- Model-assisted account-type or currency classification, verified by
  deterministic evidence; model-assisted description cleanup only if identity
  stays anchored and tested.
- More challenge documents and adversarial PDFs (prompt-injection fixtures,
  very wide/narrow columns, rotated text, two-column pages).
- Re-evaluate the chain order if the model turns out stronger than the
  pre-model chain on some layouts — evidence first.
- Modeless import progress or an elapsed-time indicator for long model reads
  (R20).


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
| Finalisation | Owner (gate: conclude review and finalize document) | this record; `slice3_delivery_report.md` | review concluded and document finalised 2026-12-26 |
| Post-finalisation amendment | Owner (2026-12-27) | card 3c comments #119, #120; this record | 3c weights revised to Qwen3.5-4B Q4_K_M + Qwen3.5-9B Q4_K_M (both Apache-2.0, non-thinking mode; `unsloth` GGUFs under `C:\Users\Jeremy\AI\local_model\`); Qwen2.5-7B-Instruct dropped as second target. After the first real-model runs exposed a defect in the `SYSTEM_PROMPT` worked example (roles shown as spaced `D S S A B` / `I A`, violating the one-letter-per-word rule), the example was corrected to `DSSAB` / `IA` with a clarifying sentence, `PROMPT_VERSION` bumped `1` → `2`, a regression test added, and the 4B/9B challenge runs re-run (v2). The kill criterion, contracts and thresholds are unchanged |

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

**Current state (2026-12-27).** The document is clean UTF-8, carries the
Stage 5–9 resolutions, and is **finalised after the EGM review (Stages 5–9)**;
the post-finalisation changes are the owner's 2026-12-27 amendment of the
3c weights (Qwen3.5-4B + Qwen3.5-9B, non-thinking mode — Additional Resources
and the "Post-finalisation amendment" row above) and the prompt
worked-example fix (`PROMPT_VERSION` `2` — same row). The review is closed. Slice 3
implementation status: **3a done/approved** (`t_9g1hv787`), **3b done/approved**
(`t_q93ntajp`), **3c in progress** (`t_2cgitpao`: challenge-corpus feasibility
runs with 4B then 9B; the labelled real corpus is pending, so the decisive
real-corpus run is recorded as deferred). The pre-review draft is kept as
`design_draft_slice3.md`; the delivery report is `slice3_delivery_report.md`.
