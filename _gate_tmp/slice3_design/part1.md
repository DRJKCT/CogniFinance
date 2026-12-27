# Local Model Extraction

*   **Author:** DRJKCT
*   **Status:** Revised after EGM review (Stages 5–7); Stage 7 re-audit pending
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
  testable invariant. Model output never participates in the import
  fingerprint, merchant identity, categories, currency or totals.
- **Sits behind the existing seam, last in the chain.** `ModelRowSource`
  replaces the placeholder for configured runs and is tried only after the
  pre-model chain has produced no rows; rows still go through the Slice 1
  worksheet, the single posting path and the run log. A clean statement never
  reaches the model.
- **Runs only when the owner sets it up.** User-supplied weights and a
  user-supplied local runtime; no weights, downloads or inference runtime in the
  base install; no new required dependency; off by default (absent configuration
  means no behaviour change: one config-file read when the worksheet thread is
  constructed).
- **Has a written kill criterion.** Pre-registered before implementation and
  evaluated by the harness on a new synthetic *challenge corpus* of layouts the
  pre-model chain abstains on, and — decisively — on the labelled private real
  corpus from the Slice 2 hand-off. The model is kept for a follow-up enablement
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
  timeout, a kill switch and a memory ceiling sampled every 0.2 s; a failure is
  one user-visible message and zero rows.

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

Like the Slice 2 synthetic corpus, a synthetic challenge set proves plumbing,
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
  synthetic challenge set proves from what only the real corpus can decide.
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
| Import fingerprint | `file_key::date::desc[:40]::amount::occurrence` | For rows carrying an app-derived `identity_anchor`: `file_key::date::anchor::amount::occurrence`, where `anchor = p{page}h{hash12}` is a content hash of the row line's normalised source text and page (D7); non-model rows unchanged |
| File errors / messages | `Unrecognised statement layout. The PDF was not imported.` (model disabled), `This PDF has no readable text; it may be a scanned image. Nothing was imported.` | Model codes `MODEL_UNAVAILABLE`, `MODEL_TIMEOUT`, `MODEL_MEMORY`, `MODEL_OUTPUT`, `MODEL_UNRESOLVED`, `MODEL_CANCELLED`, each with exactly one message, zero rows, nothing posted; a `MODEL_*` failure is a failed file, not a layout abstention; `MODEL_UNRESOLVED` on a document whose expected outcome is abstain counts as `abstention_ok` in the `model` block (D13); `NO_TEXT_LAYER` unchanged |
| Import progress / cancel | `Parsing <file>...`; Cancel stops between files | When the model step runs: `Checking local model…`, `Loading local model…` (only when startup is needed) and `Reading <file> with the local model (block N of M)…` on the existing progress signal; Cancel kills the child within ~0.3 s and stops the run; the existing window-modal dialog is the only surface |
| Harness | producers deterministic, template, positional, auto; 16-document corpus; 2b-2 bar | Adds the `model` producer (the chain with the model step), the `model_only` producer (the model on every document), the challenge corpus (`--synthetic-challenge`), `--local-ai-config`, `--check-census`, and the `model` decision block. The 2b-2 `bar` block and `BAR_APPLIES_TO` are unchanged; on a challenge run with `--producer model,model_only` no bar-subject producer is registered, so `bar.pass` is `null` by the existing rule (no `build_bar` change); the 16-document and real-corpus bar evaluation is unchanged |
| Config / artifacts | No `local_ai.json`, no manifest, no weights | Optional `STATE_DIR/local_ai.json` (`config.STATE_DIR = BASE_DIR / "SystemState"`; `BASE_DIR` is `COGNIFINANCE_BASE_DIR` or `~/CogniSuite` by default — outside the repository) plus user-supplied `model_manifest.json`, weights and runtime command; absent/disabled/unparseable/malformed config = disabled (today's behaviour, logged); config, weights and manifest inside the repo are refused |
| Packaging / dependencies | Unchanged | Unchanged: no new requirement, no bundled runtime/weights, no spec/bundle change; the runtime and weights are user-supplied |
| Ledger / schema / run log / OFX/QFX / templates / pre-model chain | Unchanged | Unchanged |

## Goals

- **G1 — Span selection with no model-authored digits, and an app-derived
  description.** The model receives the document as lettered source lines (in
  bounded blocks) and returns only letter ids, role letters and letter enums:
  `kind` (`row`/`cont`/`opening`/`closing`/`total`), a role string per selected
  line (`D` date, `A` amount, `B` balance, `I` ignore; `S` only on `cont`
  lines) and an optional `date_order` (`dmy`/`mdy`/`ymd`). The application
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
- **G3 — Child-process runtime with a kill switch, a sampled hard ceiling and
  no orphan on parent death.** The runtime is a user-supplied local executable
  started on demand (never at app startup) and reused across the files of one
  run; the parent enforces a startup timeout, a per-block request timeout,
  cancel polling (0.2 s), a sampled memory ceiling (0.2 s, private commit of the
  child process tree) and a kill switch (user cancel, app exit, timeout,
  ceiling breach); a Windows Job Object (kill-on-close) or the POSIX parent
  watch kills the child if the app itself dies; a killed or failed request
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
  reported per document and for the large document; the 16 GB iGPU floor is
  recorded as a limit where the dev machine differs.
- **G6 — A written kill criterion, pre-registered.** The normative check list
  is D13 (Verification Plan); the numbers below are short form. On the
  challenge corpus and — decisively — on the labelled real corpus: no
  silent-wrong rows or documents, `row_accuracy >= 0.95`, `recall >= 0.95`, safe
  abstention, total shortfall within budget (≤ 2% of label rows over
  expected-rows documents, 0 on every balance-chain document), no `Cannot post`
  rows, no `ORACLE_MISMATCH`/`CURRENCY_MISMATCH`/`PARSE_ERROR` codes, latency
  within the agreed budget (chat time: ≤ 120 s per challenge statement; real ≤
  300 s for a statement up to 100 rows / 3 pages and ≤ 900 s for the
  15-page/500-row stress document; cold start ≤ 90 s separately; measured on
  the dev machine, the 16 GB iGPU floor recorded as a support limit), peak
  private commit ≤ 8192 MB with no `MODEL_MEMORY` kill, and on the real corpus
  at least one document the `auto` producer abstains on is resolved by `model`.
  A failed real run means the model is kept off or removed and the result is
  recorded. The criterion is strict; a likely outcome for a 3–8B model over
  ≥ 20 real statements is that a check fails and the model is not enabled —
  that is a legitimate, recorded result, not a reason to soften the criterion
  after the fact.
- **G7 — Local only, within what the app controls.** The prompt is sent only to
  the loopback child the app spawned; the config carries no endpoint URL; the
  app's own code makes no other network request (no download, no telemetry) and
  uses `http.client` to `127.0.0.1` so there is no proxy lookup and no
  redirect; the parent verifies after readiness that the port is bound to
  loopback and owned by the child's process tree; weights are hash-verified;
  prompt and reply are not logged or persisted; failure details contain no
  statement text. The runtime binary's own logging or network behaviour is a
  user trust decision (R10). The private corpus stays outside the repository.
- **G8 — Scope kept.** No new required dependency in `requirements.txt`; no
  weights or runtime in the repo or the app bundle; no ledger schema change; no
  OFX/QFX path change; no model output in fingerprint, merchant identity,
  categories or currency; no auto-apply; no new top-level screen; no refactor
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
  a post-ship change (Future Improvements).
- **No real-corpus collection here.** Labelling the private corpus is the
  owner's Slice 2 hand-off (measurement design D15); this slice defines the
  criterion that the real run will decide and runs the synthetic challenge set
  in the meantime.
- **No phone route, no SMB invoices, no receipts, no projections, no schema
  change.** The phone path is weighed in Alternatives; invoices and receipts
  are a separate product; the ledger's arithmetic stays in the engine.
