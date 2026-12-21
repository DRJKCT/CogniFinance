# Local AI for desktop import: PDF statements and paid documents

* **Author:** DRJKCT
* **Date:** 2026-12-18
* **Status:** second brainstorm round complete; no code changed

## Overview

The question is whether a local AI model should help with importing documents and with
projections. The scoped answer: **not yet, and not as the first deliverable.** The six review
lenses agree that the real gap is not model intelligence but the missing seam between parsing a
document and writing its rows to the ledger. That seam, plus a review screen and a way to
measure extraction quality, is useful on its own and is the prerequisite for any model.

Once that exists, a local model can be a second producer behind the same seam for the formats
where deterministic rules genuinely fail: text-layer PDF bank and credit-card statements from
banks with no parser, and paid receipts. It must select spans or rows from text the app already
extracted, never write money, never own merchant identity, and never compute a total. SMB
invoices are a separate product: the ledger has no invoice, vendor or payable domain, so invoice
capture is out of scope for this feature.

## What the six lenses concluded

### 1. The load-bearing work is the seam, not the model

Every importer posts row by row inside its worker; the review dialog opens only after the rows
are durable. There is no staged artifact, no run id, and no way to hand rows back to the GUI for
confirmation. "Staged for human confirmation" therefore describes a new subsystem, and it is
about 80% of the feature's cost.

The CSV importer already has the right shape: a parser that returns rows plus diagnostics, and a
poster supplied by the caller. The fix is to extend that shape to PDF and OFX, add a span layer
(page, line, character offsets), and build one pre-write review surface. That work is valuable
with no model at all.

### 2. The idempotency fingerprint forbids model-authored text

Row identity is built from file key, date, the first 40 characters of the description, amount
and occurrence. Tests pin that string literally. If a model writes or cleans the description,
the same PDF can fingerprint differently after a model change and post twice. Identity must be
computed from model-independent material only — file hash, date, amount, occurrence, and
source span — with a test that the same file produces the same id set across model profiles.

### 3. "Fill a closed schema" still means model-produced money

A model that emits `"1,234.56"` as output tokens is producing a figure, and every downstream
check then verifies a number the model typed. The safe contract is selection: the model returns
row ids or span offsets, and the application reads the characters and parses the amount with its
existing money code. The invariant "no model output contains a digit" is testable.

### 4. Validation is weaker than the plan assumes

Only one statement parser (a Tangerine bank format) sets a running-balance check. CIBC and
credit-card parses have no independent per-row oracle, and a whole-file total proves only the
sum. For invoices, subtotal plus tax is one equation over many line items and cannot localise an
error. The design must define **validation coverage** per file (rows proven by an arithmetic
chain divided by rows extracted), make "no oracle available" a visible state, and refuse a file
whose totals do not reconcile.

### 5. The failure cause may be geometry, not format diversity

The existing parsers break on line and column reconstruction: wrapped descriptions, multi-line
rows, columns flattened by `extract_text()`. A text-in model receives the same garbled order.
`pdfplumber` is already installed and its word and table extraction are unused. A failure
taxonomy on real documents must come before any model benchmark, so the decision is
model-versus-template with evidence rather than assumption.

### 6. The review problem is the product problem

At 300–500 rows, per-row confirmation is not review. The realistic shape is a batch verdict
(`500 rows read, 487 reconcile, 13 need you`), a mandatory line census (rows on the page, rows
staged, rows unreadable), a closed set of row states in plain words, and an exception list sorted
by money. No model percentages; no second meaning for green. The existing message box with 50
detail lines is not a review surface.

### 7. SMB invoices are a different product

There is no invoice, vendor, payable or receivable entity anywhere, no AP clearing workflow, and
no place to store a subtotal or tax split. Extracting an unpaid invoice would create an accrual
that is then double-counted when the payment imports from the bank. The mobile evidence is about
paid receipts. Scope this feature to bank and credit-card statements and paid receipts.

### 8. The 16 GB iGPU floor is a support contract

A 7–8B Q4 model is about 4.5–6 GB resident on a machine whose iGPU shares the same memory, beside
Windows, PyQt6, SQLCipher, pandas, matplotlib and document buffers. Latency is dominated by
prefill: a 500-row, 15-page statement is minutes, not seconds, and the existing import modal is
designed for seconds. The model must run in a child process with a kill switch and a hard RSS
ceiling, never on startup, and the feature must remain usable when it is absent.

### 9. Runtime, packaging and licensing are unproven

`requirements.txt` is hash-pinned for Python 3.14 on Windows and contains no inference runtime.
No cp314 wheel is verified; a source build is not a user-installable step. The defensible path
is an optional sidecar or a separate requirements file, with a manifest recording model id,
revision, quantisation, SHA-256, licence and `commercial_ok`. The supply-chain audit covers
packages only; a sidecar and weights are invisible to it. Apache-2.0 models (Granite 4.0,
Qwen, Mistral) are the default set; Llama and Gemma need licence review; LFM2 is usable only
below its US$10M revenue threshold unless a commercial licence is obtained.

### 10. The phone may be the better home for the model

The mobile project already ships the model pattern: pinned optional download, a tiny runtime
interface, row selection, field verification states and an evaluation harness. The desktop
already has an encrypted phone-to-desktop sync path with idempotent ids, held transactions and a
reprocess queue. Extracting on the phone and validating on the desktop avoids a new native
dependency, installer growth and a support contract for desktop hardware.

## Product correction from the owner (2026-12-18): verification surface and generic import

Two product requirements change the priority order:

1. **Simple Mode needs a user-verification surface.** Mobile scans currently land in the
   Reconciliation tab, and a model should feed the same kind of review path rather than write
   directly. But `simple_mode.py` marks Reconciliation as `STATUS_SIMPLIFIED` while the Simple
   sidebar only reaches it through "Show advanced screens" (`GROUP_MORE`). In practice a Simple
   user has no review surface at all. The verification flow — accept, edit, drop, with counts
   and reasons — is therefore a prerequisite, not a model feature. It should reuse the existing
   reconciliation matcher and row model rather than inventing a second review engine, and it
   must be reachable from the Simple main navigation, not hidden behind advanced screens.
2. **The dedicated CIBC and Tangerine PDF parsers are not a commercial import path.** A product
   sold to households and SMBs cannot carry one parser per bank. PDF import must cover arbitrary
   banks and credit cards, including scanned documents whose OCR is inconsistent and whose
   layouts and fonts are not standardised. Credit cards lack a running balance, so their
   validation is a whole-file total and row count rather than a per-row chain; that difference
   must be visible in the review, not hidden.

3. **Owner evidence: a generic deterministic PDF importer was already tried and failed.** Before
   the CIBC and Tangerine parsers, a generic PDF importer was attempted and was not reliable.
   The bank-specific parsers were the workaround. This contradicts the lenses' suggestion that
   positional extraction plus templates is the general answer. Templates remain useful for a
   known, high-volume format, but they are not a commercial solution for arbitrary bank and
   credit-card PDFs.

The order that follows: the verification surface is the prerequisite; the model is the general
PDF extraction path, feeding that surface; templates are an optimisation for formats that repeat
often. The model still never writes: it produces row or span candidates, the app parses every
digit, deterministic checks validate what they can, and the user verifies the rest.

## Why the early parser approach failed (code evidence, 2026-12-18)

The owner-provided early `parser_integration.py` shows the method, not just the outcome:

- Every parser is a hand-written regex over `page.extract_text()`, a flat string that has already
  discarded word positions and column boundaries. CIBC's parser assumes one exact column order
  (transaction date, posting date, description, category, amount); Tangerine's assumes a date
  pair followed by a trailing amount. Any layout variation breaks the match.
- The only generic code is keyword scoring to guess "bank vs credit card" and the bank name.
  `parse_statement_to_transactions` then dispatches to CIBC or Tangerine and raises
  `Unsupported bank` otherwise, which aborts the whole multi-file run.
- Wrapped descriptions are explicitly detected but not reconstructed; they are added to
  `skipped_lines` and the row is lost.
- Amounts are parsed as `float`, with no locale handling for non-breaking spaces, comma decimals,
  CR/DR columns or currency symbols; dates are English-only.
- Credit cards have no running balance, so sign cannot be inferred from a balance trail, and the
  code defaults to treating unmatched rows as outflows.
- Unparsed dates fall back to today, and a partial parse still posts the rows it did find, with
  the skipped lines shown only after the write.

A viable generic attempt therefore needs a different substrate before better regexes: word-level
coordinates, row clustering, header-anchored column detection, locale-aware amounts and dates,
balance/total validation with an explicit "cannot validate" state, a row census, and abstention
instead of partial posting. Per-bank templates become an optimisation on top of that substrate,
and a model is the fallback for pages the geometry layer cannot resolve.

## Early PDF import evidence (owner-provided, 2026-12-18)

The early `pdf_import.py` shows the architecture the current version inherited:

- The thread is a thin writer: it calls `parse_statement_to_transactions(path, ledger, bank,
  statement_type)`, then posts each returned row directly. All extraction intelligence lives in
  `parser_integration`.
- The early thread has no staged review and no file key in the row id (the current version adds
  both). It also falls back to today's date when a date cannot be parsed, and records statement
  balances as reconciliation checkpoints.
- The model seam therefore already exists in the right place: a model adapter can implement the
  same `parse_statement_to_transactions` contract (rows plus diagnostics), and the tests already
  monkeypatch that function. What is missing is the pre-write stage and a verification surface,
  not a new integration point.
- The silent-wrong date fallback is a defect the model path would trigger constantly, especially
  on non-English documents; it must become a rejected row before any model work.
- A generic deterministic parser retry would live in `parser_integration`, not in this thread,
  and needs a labelled corpus and a decision rule to avoid repeating the first attempt.

## Evidence from CogniCapture (reference, not reuse)

Read from `C:\Users\Jeremy\Project\CogniCapture`:

- Qwen3.5-2B/4B Q4_K_M GGUF, Apache 2.0, optional user-initiated download with a pinned SHA-256.
- llama.cpp behind a small runtime interface; the model selects existing OCR row ids rather than
  writing fields.
- Field verification states (`PROVEN`, `AGREED`, `DISPUTED`, `SUSPECT`, `ABSENT`, `UNVERIFIED`)
  and a "flag, don't force" review.
- `eval_receipts.py` reports per-scan accuracy, coverage, precision on unflagged scans and
  silent-wrong rate.
- SMB invoices are explicitly out of scope there too.

These are architectural lessons only. The desktop must not copy the mobile model sizes, code or
document assumptions; mobile and desktop are different products.

## Desktop hardware and model candidates

The owner's floor is 16 GB RAM with integrated graphics. A 7–8B Q4 model is the target class; a
3–4B model is the speed fallback. Selection is by measured accuracy at an agreed latency budget
on real documents, not by preference.

Candidates to benchmark with the same prompts and grammar:

- **Granite-4.0-H-Tiny** — 7B total, 1B active MoE, 4 attention plus 36 Mamba2 layers, 128K
  context, Apache 2.0, 12 languages including French. Attractive on a 16 GB iGPU because memory
  is sized by total parameters while compute per token is close to a 1B model. Verify GGUF and
  llama.cpp support for the hybrid architecture.
- **Qwen2.5/3 7–8B** and **Mistral 7B** — Apache 2.0 dense references.
- **A 3–4B model** as the speed floor.
- **LFM2-8B-A1B** — technically attractive (8.3B total, 1.5B active, 32K context, strong CPU
  decode), but its LFM Open License v1.0 allows commercial use only below US$10M annual revenue.
  Benchmark candidate, not shipped default, unless the threshold is accepted.

## Goals vs. Non-Goals

### In scope for the first release

- A pre-write statement worksheet: injectable row source, span layer, validation outcomes,
  line census, exception review, one posting path, run log, model-independent fingerprint.
- Deterministic coverage of additional statement formats through positional extraction and
  declarative templates.
- Measurement: a labelled corpus and an evaluation harness reporting per-row accuracy,
  validation coverage, silent-wrong rate, latency and peak memory.

### Out of scope

- A model in the first release; weights, downloads or inference runtime in the base install.
- Any ledger schema change or staging table; staged rows live in the review dialog only.
- SMB invoices, vendor records, AP clearing and tax-split storage.
- Model-authored money, descriptions used for identity, merchant identity or categories.
- Model confidence percentages, auto-apply, new top-level screens.
- Projections generated by a model; all arithmetic stays in the engine.

## Alternatives Weighed

| Alternative | Verdict |
|---|---|
| Model first, with staged suggestions | Rejected: the staging seam does not exist; building it is the real work and is useful without a model. |
| Model fills a schema with dates and amounts | Rejected: model-produced money and model-dependent fingerprints; selection by span is the safe shape. |
| Declarative statement templates plus positional extraction | Chosen first: deterministic, testable, uses the existing template governance pattern, and covers the modal formats. |
| Review queue as the visible feature | Chosen: converts existing diagnostics into an editable pre-write table; the only surface any future producer may target. |
| Desktop 7–8B model on 16 GB iGPU | Deferred: unverified wheel, unverified hybrid support, minutes-scale latency, support cost; revisit only with measurements and a kill criterion. |
| Phone extraction, desktop validation | Chosen as the likely smart path: reuses the shipped model pattern and the encrypted sync contract. |
| LFM2 as shipped default | Rejected: revenue-threshold licence forces a model swap on success; manifest-only candidate. |
| SMB invoice extraction | Deferred as a separate product: no AP domain, no clearing, double-counting risk. |

## Key Decisions & Staging for Next Steps

1. **Slice 0 — seam (about a week).** One injectable row source for PDF, the span layer, and a
   `NotConfigured` model adapter. No behaviour change.
2. **Slice 1 — worksheet (2–3 weeks).** Pre-write review dialog with validators, line census,
   exception queue, run log, model-independent fingerprint, both presentations.
3. **Slice 2 — measurement (3–5 weeks).** Labelled corpus of real statements; evaluation
   harness; failure taxonomy; positional extraction and first templates.
4. **Slice 3 — model experiment (2–3 weeks after Slice 2).** One Apache-2.0 model family, child
   process, span-selection output, user-supplied weights, off by default, written kill criterion.
5. **SMB invoices** are a separate design with a schema change; not part of this feature.

Non-negotiable rules:

- The model may return row ids or spans only; the app parses every digit and formats every
  amount.
- No model output participates in the import fingerprint, merchant identity or currency.
- No schema change; staging is in-memory for the duration of one review.
- OFX/QFX never enter an extraction path; their deterministic ids stay.
- Model artifacts are manifests with revision, hash, quantisation, licence and `commercial_ok`.
- The feature is absent-first: the app is fully functional with no model installed, and every
  degraded state has exactly one user-visible message.
- Inference runs in a child process with a kill switch and a hard memory ceiling.

### Open questions

1. How many distinct statement layouts do the target customers actually hold? If it is under
   ten, templates plus positional extraction may be sufficient and the model unnecessary.
2. Where will the labelled corpus of real statements and receipts come from, and how will it be
   redacted?
3. Is the phone route acceptable as the "smart" extraction path, keeping the desktop
   model-free?
4. What latency per statement is acceptable: seconds, or a background batch of minutes?
5. Does the product claim "no AI" or "local AI, optional and offline"?
