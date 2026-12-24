# Statement Measurement and Positional Extraction

*   **Author:** DRJKCT
*   **Status:** Finalised after EGM review (Stages 5–9)
*   **Date:** 2026-12-21

--------------------------------------------------------------------------------

## Overview

Slice 1 gave PDF imports a pre-write worksheet: every parsed row is staged,
validated, reviewed and only then posted. What it did not give is a way to
answer "how good is the extraction?" — the current CIBC and Tangerine parsers
are checked by unit tests on hand-written text, but nothing measures row
recall, field accuracy, the rate of wrong rows that look safe to post, or which
kinds of statements fail and why.

This design covers **Slice 2** of the local-AI plan (`concepts_brief_local_ai.md`,
lines 258–259), in two stages:

- **2a — measurement substrate.** A labelled-corpus format, a deterministic
  synthetic corpus generator (reportlab PDFs with known ground truth; the same
  schema holds real statements later, supplied by the owner outside the repo),
  a labelling guide, an evaluation harness that runs any `RowSource` through
  the Slice 1 worksheet pipeline, a closed failure taxonomy, and baseline
  numbers for the current deterministic parsers. 2a also carries the small
  structured-failure fields the baseline needs: `UnsupportedStatementError`
  with a machine-readable code at the four unsupported sites, a structured
  `code` on every skipped-line entry, and `FileRecord.failure_code`.
- **2b — positional extraction and first templates.** A deterministic positional
  engine over pdfplumber word coordinates (row clustering, header-anchored
  columns, wrapped descriptions, locale-aware dates and amounts, balance/total
  checks with an explicit "cannot validate" state, a candidate row count, and
  abstention when the layout cannot be resolved), declarative statement
  templates for the first layouts, and an automatic row-source chain
  (bank-specific parser first, then a matching template, then the positional
  engine, else abstain) that feeds the Slice 1 worksheet.

No model, no weights and no inference runtime are part of this slice. The
earlier generic deterministic PDF importer failed, so the positional and
template producers are built and **measured** through the same harness before
the automatic chain becomes the app's default; a wrong row still reaches the
user only through the worksheet, and an unresolved layout abstains with one
file error instead of posting part of a statement.

### What the synthetic corpus can and cannot prove

The synthetic corpus is the team's own drawing of sixteen statement layouts. It
can prove: that the harness runs every producer through the real worksheet code;
that the metric definitions and the failure taxonomy classify what they claim
to classify; that the corpus, report and baseline are deterministic; and that a
change to a template, a parser or the engine changes the measured numbers
(regression detection on those sixteen shapes). It cannot prove real-statement
recall, real abstention rate, or that the earlier failure is fixed on unseen
layouts: the fixtures and the engine are written by the same team, and the
corpus contains no real bank PDF. The real-corpus hand-off and decision rule
are named in Verification and Future Improvements; nothing in this slice is a
claim of commercial coverage for arbitrary bank or credit-card PDFs, and the
brief's statement that templates are an optimisation rather than the general
commercial path stands.

## The Problem

- **No measurement.** There is no corpus, no metric and no baseline. The
  current parsers are tested on hand-written text fragments; a change cannot be
  compared with the status quo, and a failure cannot be prioritised by
  frequency or severity.
- **Silent-wrong rows are the expensive failure.** A row that is wrong but
  lands in a default-selected state (`Ready` or `Unverified`) is posted unless
  the user notices. Today nothing measures that rate separately from ordinary
  errors.
- **The earlier generic importer failed for structural reasons.** The brief's
  evidence lists them: regex over flat `extract_text()` with no coordinates,
  one assumed column order per bank, wrapped descriptions lost, `float` amounts
  with no locale handling, English-only dates, sign inferred only from a balance
  trail, no "cannot validate" state and no abstention. A second attempt needs
  word coordinates, row clustering, header-anchored columns, locale parsing, an
  explicit validation result, refusal, and measurement — or it will repeat the
  failure.
- **Only two banks work.** `parse_statement_to_transactions` dispatches to CIBC
  or Tangerine and raises for anything else; `prepare_worksheet` records that as
  one file error, so the other files in the run continue, but the statement
  cannot be imported at all.
- **The real corpus is PII.** There is no agreed format or rule for keeping
  real statements out of the repository and out of logs while still measuring
  against them.
- **The worksheet has no producer beyond the two parsers.** Slice 1's
  `RowSource` seam and its `DeterministicRowSource` adapter exist, but nothing
  generic sits behind them, and the worksheet has no way to show a whole-file
  total check.

## Behaviour Deltas

Cards: **2a** = harness plus the structured-failure fields the baseline needs;
**2b-1** = producers, templates and worksheet total/currency support behind the
existing seam (the app's default producer is unchanged); **2b-2** = the app
default switches to the automatic chain, only after the 2b-1 report meets the
bar.

| Card | Today | After |
|---|---|---|
| 2a | No corpus, no harness, no baseline numbers; the four unsupported parser raises are plain `ValueError`; skipped lines carry only a free-text reason; `FileRecord` has only an error string. | `python statement_eval.py --synthetic` prints the producer summary table and, when asked, a JSON/Markdown report with per-document results and a `bar` block; `--corpus <dir>` reads a private real corpus with the same schema. The synthetic corpus is generated into a temporary directory and never committed. `parser_integration` raises `UnsupportedStatementError(ValueError)` with `.code` at the four unsupported sites (messages unchanged; existing `except ValueError` callers keep working); every skipped-line entry gains a structured `code`; `FileRecord` gains `failure_code` (appended after `oracle`). The run log is unchanged (v1). |
| 2b-1 | No generic producer; `FileRecord` has no producer or total fields. | `PositionalRowSource`, `TemplateRowSource`, `AutoRowSource` and seven templates exist and are measured through `--producer template,positional,auto`, but `PdfWorksheetThread` still uses the deterministic parser by default. `FileRecord` gains `producer`, `declared_total`, `rows_total` and `statement_total_ok` (appended after `failure_code`); `StagedRow` gains `total_rejected` (after `match`). |
| 2b-1 | No whole-file total behaviour. | A producer that reports `oracle="statement_total"` and a `declared_total` makes the worksheet check the sum of the non-dropped rows: rows stay `Unverified` when the sum matches; every postable row of the file becomes `Cannot post` when it does not; the sum is recomputed on every edit, drop, un-drop and at post time. No production producer reports `statement_total` until 2b-2 enables the templates. |
| 2b-1 | `raw_rows_to_import_lines` stamps every row `statement_currency="CAD"`; `lines_for_posting` checks `statement_currency` only when a foreign-currency account is involved; `[RULE ENGINE DEBUG]` logs each outflow description at INFO. | A raw row may carry its own `statement_currency` (template/layout currency; default CAD); the line builder stamps that value. `lines_for_posting` refuses a row whose `statement_currency` differs from the ledger's base currency when no foreign-account conversion applies: `"This statement is in EUR, but the ledger's base currency is CAD. Posting would label the amounts with the wrong currency."` (existing foreign-account message unchanged). No FX conversion is added. The rule-engine line (inline `logging.getLogger(__name__).info(...)`, outflow rows only, `parser_integration.py:618`) becomes `.debug(...)`. |
| 2b-1 | `"No independent balance check for this format; rows are postable but unverified."` | `"No independent balance check; rows are postable but unverified."` The check is per file, not per format; a clean CIBC credit-card file (`oracle="none"`) shows the new sentence from 2b-1; balance-chain coverage lines are unchanged. Per-file clause: `"{file}: no independent balance check"`. |
| 2b-2 | A PDF from an unsupported bank, or one whose bank/type cannot be detected, fails with `"Unable to detect bank. Please choose the bank manually."`, `"Unable to detect statement type. Please choose Bank Account or Credit Card manually."`, `"Unsupported bank: X"` or `"CIBC bank statement parser not implemented yet."`. | The automatic chain tries the bank parser, then a matching template, then the positional engine; a template-covered or generic layout imports through the worksheet. If nothing resolves it: `"Unrecognised statement layout. The PDF was not imported."` and zero rows for that file (other files unaffected). Those four messages remain only in the compatibility `PDFImportThread` (deterministic parser alone). |
| 2b-2 | A scanned/text-less PDF under Auto Detect fails with `"Unable to detect bank…"`; with a bank preselected it returns zero rows and shows "No readable transactions were found. The PDF may be a scan without a text layer." | Through the automatic chain every path shows `"This PDF has no readable text; it may be a scanned image. Nothing was imported."`; measured as `NO_TEXT_LAYER`; no OCR. The worksheet's zero-row fallback sentence is unchanged; it is reachable only through a producer that returns no rows and no failure code (not through the automatic chain, which abstains with the new message). |
| 2b-2 | A CIBC/Tangerine row whose description wraps loses the continuation: the row is parsed with a shortened description and its continuation line is skipped; the shortened row is default-posted. | A deterministic result with any skipped line, a census shortfall or over-count, or zero rows on a PDF with text is not accepted: the chain tries the matching CIBC/Tangerine template; if that yields no rows, the positional engine; only if that also yields no rows does the file abstain. Clean CIBC/Tangerine statements (no skipped lines, no shortfall) take the deterministic path unchanged. Descriptions remain capped at 80 characters by `raw_rows_to_import_lines` (the line builder; existing product behaviour). Tangerine credit-card continuations that contain no amount are silently ignored by the existing parser (no skipped line, no census); those rows stay truncated in both paths until the parser reports them (R10). |
| 2b-2 | Credit-card rows always report `oracle="none"`, so every row is `Unverified`; a printed statement total is ignored. | A template/positional layout with a `total` line reports `oracle="statement_total"` and a `declared_total`; rows remain `Unverified` (a sum is not per-row proof); a matching sum adds "Statement total matched all N rows. The total checks the sum only; rows are unverified."; a mismatch puts every postable row of the file in `Cannot post` and the file posts nothing. Editing, dropping or restoring a row recomputes the sum and can make the file postable again. The deterministic CIBC path keeps `oracle="none"` unless the template escalates. |
| all | `Ready` means "individually proven by a balance chain". | Unchanged. A whole-file total never makes a row `Ready`; `statement_total` rows stay `Unverified`. |

## Goals

- **Corpus contract:** a versioned corpus directory with `manifest.json`,
  `documents/*.pdf` and `labels/*.json`; a labelling guide; a schema validator;
  and a deterministic synthetic generator that materialises **sixteen**
  documents: clean and wrapped CIBC credit-card shapes, clean and wrapped
  Tangerine bank shapes, a Tangerine credit-card statement carrying a printed
  total, a generic bank layout with a running balance, a three-page generic bank
  statement with a repeated header and a continuation line after a page break, a
  ten-page 350-row generic bank statement, a coordinate-jittered and word-split
  generic bank statement, a comma-decimal EUR bank statement, a CR/DR-suffix
  bank layout without a balance, a credit-card layout with a matching printed
  total, the same layout with a deliberately non-matching total, a generic
  credit-card statement whose payee contains "CIBC", a headerless/ambiguous
  layout, and a text-less (scanned) PDF. No real statement or generated PDF is
  stored in the repo; `--corpus <dir>` reads the same schema for a private real
  corpus later.
- **Evaluation harness:** every `RowSource` producer runs through
  `prepare_worksheet` with a fresh real `GeneralLedger` in a throwaway
  temporary directory (no write to any user ledger, no database in the repo),
  and is compared with the labels. Per producer and per document it reports:
  row pairing and field accuracy (`recall`, `precision`, `row_accuracy`), the
  **silent-wrong rows and rate** (wrong rows that are default-postable, plus
  default-postable extra rows), flagged-wrong rows, validation states,
  expected-versus-actual abstention, census and oracle results, currency
  checks, failure-taxonomy counts, per-document latency and Python peak memory,
  a JSON + Markdown report keyed by the corpus digest, template digest and tool
  versions, and a `bar` block that evaluates the bar for the producers subject
  to it.
- **Failure taxonomy:** a closed set of codes assigned from structured fields
  (exception code, diagnostics, skipped-line codes, label comparison — never
  from error-message text), with causes for missed rows; reports group by code
  and cause.
- **Baseline:** the current deterministic parsers measured on the synthetic
  corpus before any new producer is enabled; the expected numbers are written
  in this design (wrapped rows are truncated, not missed; CIBC/Tangerine clean
  rows are correct; generic layouts are unsupported; two rows are silent-wrong).
- **Positional engine, seven templates, automatic chain:** the positional
  engine and declarative templates for the first layouts, exposed as
  `RowSource`s and in an automatic chain (deterministic → template → positional
  → abstain); an unresolved layout abstains with one file error and posts
  nothing.
- **Measured decision, one rule:** the bar and its numbers are stated in
  Verification. It is evaluated on the 2b-1 harness report; the 2b-2 card (the
  two-line default change in `PdfWorksheetThread.__init__`) is written only when
  the owner has approved a 2b-1 report that meets the bar. If the bar is missed,
  the 2b-2 card is not written; the producers remain available only through
  `--producer` in the harness, and the app default stays the deterministic
  parser. There is no in-app producer selector in this slice. The owner's
  decision recorded for this slice (D15) is that the labelled real corpus is a
  post-slice hand-off; the synthetic report is the gate for 2b-2, with R1/R2/R15
  recorded, and the hand-off is the first post-slice item.
- **Constraints kept:** no model, no new dependency (reportlab 5.0.1 and
  pdfplumber 0.11.10 already ship), no ledger schema change, no write from the
  harness to a user ledger, OFX/CSV and existing pinned suites unchanged
  (modified Slice 1 tests listed in the plan), both gates green.

## Non-Goals

- No model, weights, inference runtime or phone path; those belong to Slice 3.
- No OCR for image-only PDFs. A PDF with no text layer abstains; scanned
  documents are not extracted.
- No real statements in the repository, no generated PDFs committed, and no
  network upload. The private real corpus lives outside the repo and is passed
  with `--corpus`. **Labelling the real corpus is the owner's hand-off after
  the three cards** (D15, Verification, Future Improvements): the brief's
  "labelled corpus of real statements" is served here by the schema, the guide,
  the harness and the real-corpus decision rule; the real statements themselves
  are not available in the repository, and the owner accepts that 2b-2 is gated
  on the synthetic bar with that limit recorded (R1/R2/R15). The hand-off's
  minimum composition and record are stated in Verification.
- No replacement of the CIBC/Tangerine bank parsers; they stay first in the
  chain.

## Decisions

- **D1 — Measure before building.** 2a (corpus, harness, taxonomy, structured
  failure fields, baseline) is implemented and reviewed before any producer
  exists.
- **D2 — Synthetic corpus now, private real corpus later.** The sixteen
  synthetic documents are generated into a temporary directory from code
  (`SYNTHETIC_SPECS`); nothing generated is committed. The same schema and
  loader serve a private real corpus. The synthetic results are a regression
  and self-consistency gate, not a quality claim.
- **D3 — Use the real ledger, not a stand-in.** The harness builds a fresh
  `GeneralLedger` in a temporary directory per document
  (`GeneralLedger(str(db), "00"*32)` then `set_base_currency(doc.currency)`,
  whose default accounts then follow the base currency) and removes the
  directory afterwards. There is no `EvaluationLedger` stub: the harness
  exercises the same `prepare_worksheet`, matcher, `_imported_id_exists`,
  preflight and currency code as the app. The throwaway ledger starts empty, so
  `Already imported` and `Possible match` are structurally zero in the report
  and are labelled as such.
- **D4 — What is measured.** Pairing metrics (`recall`, `precision`) count
  paired rows and say so; `row_accuracy` counts rows that are paired and
  correct on all five compared fields (date, amount, description, direction,
  contra account); `silent_wrong_rows` counts wrong paired rows and extra rows
  whose extracted row is default-postable (`Ready` or `Unverified`, not
  dropped) and `silent_wrong_docs` counts documents with at least one;
  `flagged_wrong_rows` counts wrong rows that are not default-postable
  (`Needs a check`, `Cannot post`, dropped). Abstention is scored separately
  against the manifest's `expected_outcome`; unattempted documents have no
  recall denominator. `attempted` means `outcome in {rows, empty}` (no failure
  code); an `empty` result on an expected-rows document is attempted, not an
  abstention, and is not counted in `abstention_unexpected`. Zero denominators
  report `null`. `silent_wrong_rate` is `silent_wrong_rows / label_rows` of
  attempted documents and is a ratio, not a percentage; it can exceed 1 when
  default-postable extras outnumber label rows.
- **D5 — Structured failure taxonomy.** Codes come from
  `UnsupportedStatementError.code`, `FileRecord.failure_code`, structured
  `skipped_lines[*]["code"]` values and label comparison. No code is derived
  from an error message or a skipped-line reason string.
- **D6 — `statement_total` is a file-level check, never per-row proof.** Rows
  stay `Unverified` (or `Needs a check` if a row also has a balance mismatch);
  a matching sum is reported as a whole-file check; a mismatch puts every
  postable row of the file in `Cannot post` (the file is refused, per the
  brief); the sum is recomputed from the current non-dropped rows on every
  edit, drop, un-drop (including ticking a dropped row and Select all) and at
  post time. `Ready` keeps its single meaning: individually proven by a balance
  chain. There is no `{proven} of {n}` partial form for a total.
- **D7 — The automatic chain accepts a deterministic result only when it is
  complete.** A deterministic parse is accepted when it raises nothing, returns
  at least one row, reports no skipped lines, and (when it reports a candidate
  count) reports no shortfall or over-count: `rows_on_document is None` or
  `rows_on_document == len(rows)`. Otherwise the chain tries a matching
  template, then the positional engine; if neither resolves the file, the chain
  abstains with the canonical message and posts nothing. A non-unsupported
  exception from the deterministic parser still fails the file as before (it is
  not a fallback case).
- **D8 — One label convention.** `amount` is `tx["amount"]`: bank rows are
  signed by balance effect (inflow positive, outflow negative); credit-card
  rows are positive charge magnitudes (the app's existing convention in
  `raw_rows_to_import_lines`). `direction` and `contra_account` are labelled
  and compared, so posting effect is measured. Year-less statement dates (CIBC
  `Nov 05`) are labelled `MM-DD` and compared by month and day; the app's
  existing year resolution is not scored. `statement_currency` is carried per
  raw row and compared with the document's labelled currency. `description` is
  the description as posted by the line builder, which caps it at 80
  characters; synthetic truth descriptions are at most 80 characters and
  labels carry the capped posted text (real statements longer than 80 are
  truncated by the existing product behaviour and labelled as posted; R16).
- **D9 — Templates are build-embedded read-only data.** Seven JSON templates
  live under `statement_template_data/shipped/` (file names `<id>.json`),
  resolved by `config.SHIPPED_STATEMENT_TEMPLATES_DIR` (dev: repo directory;
  frozen: `sys._MEIPASS / statement_template_data / shipped`), bundled through
  the PyInstaller spec's `datas`, count-checked by `verify_dist.py` and
  validated at load. There is no user-editable tier in this slice. Loading the
  shipped directory is fail-safe: a missing directory or an invalid file is
  logged and skipped (the valid templates, possibly none, are returned) and
  never raises. Only an explicitly passed `directory` (tests) raises
  `TemplateError` on an invalid file. The CIBC/Tangerine templates exist
  because the automatic chain uses them to recover skipped-line shortfalls
  (wrapped rows, a total line), not as a second parser for clean files.
- **D10 — Three cards, ordered by risk.** 2a (measurement substrate plus the
  structured failure fields the baseline needs: `UnsupportedStatementError`
  with `.code` at the four sites, skipped-line codes, `FileRecord.failure_code`),
  2b-1 (engine, templates, row sources, remaining `FileRecord` fields, worksheet
  total and currency checks; the app default is unchanged), 2b-2 (the default
  change in `PdfWorksheetThread.__init__`: import `AutoRowSource` and build it
  there; `_default_row_source()` is left untouched for the compatibility
  `PDFImportThread`), gated on the 2b-1 report and the bar.
- **D11 — Producer attribution without a run-log change.** `FileRecord.producer`
  (from diagnostics `producer` or the row source's `producer_name`) is recorded
  and appears in the harness report and per-document result; the run log keeps
  `SCHEMA_VERSION = 1` and its `files` shape. A per-file `producer` log field is
  deferred to the card that adds run-log analysis (Future Improvements). The
  harness measures in-process through `prepare_worksheet` and does not read the
  run log; this supersedes Slice 1 Decision 17's expectation that the Slice 2
  harness reads the log. The log's `rows_on_document` remains the producer's
  reported candidate count.
- **D12 — Privacy.** The synthetic corpus is generated in a temp directory; a
  corpus with any `"synthetic": false` document is refused when the corpus
  directory or a `--json`/`--md` report path resolves inside the project root;
  reports for the synthetic corpus may be written anywhere; a user-supplied
  synthetic `--corpus` directory and `--write-fixtures` are refused inside the
  project root. The automatic `--synthetic` temporary directory is created with
  `tempfile.TemporaryDirectory()` and removed in a `finally`; it is not refused
  when the platform temp directory happens to sit inside the project root (the
  repository guard test still requires it to be gone after the run).
  `PROJECT_ROOT = Path(__file__).resolve().parent`
  in `statement_eval.py`; every check resolves the candidate path (symlinks and
  relative paths) before comparing. Reports omit row text unless
  `--show-examples` is given. The rule-engine description log line moves from
  INFO to DEBUG and the harness sets the `parser_integration` logger to WARNING
  only for the duration of a run (saved and restored in a `finally`; nothing at
  import time). Labels are sensitive in their own right and the corpus digest is
  identifying.
- **D13 — Currency.** Statement currency comes from the template (`currency`
  field) or, with no template, from markers in the title/header area: collect
  every marker there — an explicit 3-letter code (`CAD`, `USD`, `EUR`, `GBP`),
  `US$`→USD, `C$`→CAD, `€`→EUR, `£`→GBP, `$`→CAD; if the markers resolve to one
  distinct currency, use it; if they resolve to more than one, abstain
  (`LAYOUT_UNRESOLVED`, currency cannot be determined); no marker → `CAD`. A
  `$`-only US statement is therefore inferred as CAD and posts as CAD: `$` does
  not distinguish CAD from USD, the worksheet has no currency field, and a real
  USD layout needs a template with `currency: "USD"` or an explicit `USD`/`US$`
  marker (R7). No FX conversion is added. `lines_for_posting` refuses any row
  whose `statement_currency` differs from the ledger's base currency when the
  row has no foreign-currency account to convert through:
  `"This statement is in {stmt}, but the ledger's base currency is {base}.
  Posting would label the amounts with the wrong currency."` (row-level reason,
  so it flows through the standard `Cannot post` path; the ledger's file-level
  message at `ledger.py` for the same condition is not reused because
  `preflight_row` reports per-row reasons). The existing foreign-account rule
  (statement currency must match the foreign account's currency) is unchanged.
  The EUR fixture runs with a EUR-based throwaway ledger and asserts the stamped
  `EUR`; a separate check runs the same EUR rows against a CAD-based ledger and
  expects `Cannot post` with the guard message.
- **D14 — Scope.** No model, no OCR, no new dependency, no ledger schema change,
  no run-log change, no auto-posting, no new screen. OFX/CSV, Simple Review,
  packaging beyond the template data entry and the spec's resource-path note,
  and the frozen Slice 1 design document are unchanged; Slice 1 code changes
  are listed in the plan and recorded here.
- **D15 — Real-corpus hand-off and acceptance.** The owner's recorded decision
  for this slice is synthetic fixtures only; the labelled real corpus is the
  first post-slice item. The hand-off is defined in Verification: owner (or
  delegate) labels at least 20 real statements covering CIBC credit card,
  Tangerine bank and Tangerine credit card, plus any other bank/layout the owner
  wants claimed, with at least one wrapped description, one credit-card
  statement with a printed total, one multi-page statement and one scanned
  statement; stored outside the repo; validated with `--validate-corpus`;
  measured with `--corpus`; the report and decision recorded in
  `docs/statement_corpus.md`. The owner accepts that 2b-2 is gated on the
  synthetic bar with R1/R2/R15 recorded; the 2b-1 report and the owner's
  approval are attached to the `impl-slice2b1` and `impl-slice2b2` cards (not
  committed to the repo) and summarised in `slice2_delivery_report.md`.

## Critical User Journeys

**CUJ 1 — Baseline measurement (2a).** Given the synthetic corpus, when a
developer runs `python statement_eval.py --synthetic`, then the console prints
one summary row per producer (`deterministic` in 2a) and the JSON/Markdown
report (when `--json`/`--md` are given) shows per-document results and the
`deterministic` baseline: attempted 6 documents, 18 label rows, 15 extracted
rows, 15 paired, 13 correct, `recall = 0.833`, `precision = 1.0`,
`row_accuracy = 0.722`, `silent_wrong_rows = 2` (`DESCRIPTION_TRUNCATED` on
`cibc_credit_wrapped` and `tangerine_bank_wrapped`), `silent_wrong_docs = 2`,
`abstention_ok = 2`, `abstention_unexpected = 8`, `UNSUPPORTED_FORMAT` ×10,
`MISSED_ROW` ×3 with cause `UNMATCHED_LINES` on
`generic_credit_card_cibc_payee`, `oracle_checked = 5`, `oracle_mismatch = 1`
(`tangerine_credit_total`), `census_ok = 2`, `census_unknown = 4`, states
`Ready` 6, `Unverified` 9, `Cannot post` 0; the `bar` block lists no producer
subject to the bar (`pass: null`).

**CUJ 2 — Private real corpus.** Given a private corpus directory outside the
repo labelled per `docs/statement_corpus.md`, when the owner runs
`python statement_eval.py --corpus <dir> --validate-corpus`, then validation
passes; running `--corpus <dir> --md <outside-path> --json <outside-path>` writes
the same report shape with no row text; a non-synthetic corpus inside the
project root, or a report path for it inside the project root, is refused with a
plain message.

**CUJ 3 — Generic bank statement through the worksheet (2b-2).** Given a
template-covered generic bank PDF with an opening balance and a running balance,
when the user imports it with Auto Detect, then the worksheet shows the rows as
`Ready`, the coverage line `"Balance check passed for all N rows."`, the census
line `"N of N rows on the document were read."`, all rows checked by default;
posting writes one transaction per row to the ledger; re-importing the same file
shows `Already imported` and posts nothing.

**CUJ 4 — Credit-card statement whose total matches (2b-2).** Given a
credit-card PDF whose printed total equals the sum of its rows, when the user
imports it, then the rows are `Unverified` (not `Ready`), the coverage line is
`"Statement total matched all N rows. The total checks the sum only; rows are
unverified."`, the rows are checked by default, and posting writes each charge
as an outflow (debit `Uncategorized Expense`, credit `Credit Card`).

**CUJ 5 — Credit-card statement whose total does not match (2b-2).** Given a
credit-card PDF whose printed total differs from the rows, when the user
imports it, then every postable row of the file is `Cannot post` with the
reason `"Statement total does not match the rows read: printed 121.00, rows sum
to 120.00."`, the coverage line is `"Statement total did not match the rows
read; nothing from the affected file can be posted."`, nothing is checked, and
the primary action shows `Done` and posts nothing. When the user edits the
mis-read row so the sum equals the printed total, the rows become `Unverified`
with the matching coverage line and are checked by default. When the user
instead drops the row that does not belong, the sum of the remaining rows
equals the total and those rows become `Unverified`. Ticking the dropped row
back on, or Select all, recomputes again; if the sum then differs, every
postable row becomes `Cannot post` and the primary action posts nothing. While
the sum differs, nothing posts; unchecking a row does not remove it from the
sum, so a user can post fewer rows than the total covers but never a set whose
non-dropped rows fail the total.

**CUJ 6 — Unrecognised layout (2b-2).** Given a PDF whose layout cannot be
resolved, when the user imports it (alone or with other files), then that file
shows one error, `"Unrecognised statement layout. The PDF was not imported."`,
zero rows from that file are staged, nothing from it is posted, and the other
files in the run are processed normally.

**CUJ 7 — Scanned PDF (2b-2).** Given an image-only PDF, when the user imports
it, then the file shows `"This PDF has no readable text; it may be a scanned
image. Nothing was imported."` and no rows are staged.

**CUJ 8 — Wrapped CIBC description (2b-2).** Given a CIBC credit-card PDF whose
description wraps onto a second line, when the user imports it under Auto Detect
(no bank selected), then the deterministic parser's skipped continuation line
makes the chain escalate; `match_template` applies no bank filter when `bank` is
`None`, so the `cibc_credit_card` template matches on its title markers, header
and date format; the worksheet shows the row with the continuation rejoined
into the description (the line builder still caps descriptions at 80
characters, and the synthetic row is well under the cap), the row is
`Unverified`, and the skipped continuation is no longer lost. The same happens
with the bank preselected (`bank="cibc"`).

**CUJ 9 — Clean CIBC/Tangerine statement (2b-2).** Given a clean CIBC
credit-card or Tangerine bank PDF (no skipped lines, no shortfall), when the
user imports it, then the deterministic parser's rows are used unchanged: same
states (`Unverified` for CIBC; `Ready` for Tangerine bank) and the same census
lines as Slice 1. Coverage lines are unchanged for Tangerine bank; a clean CIBC
credit-card file shows the new `none` sentence from 2b-1.

**CUJ 10 — Harness comparison for the decision (2b-1).** Given the 2b-1 code,
when a developer runs
`python statement_eval.py --synthetic --producer deterministic,template,positional,auto --md <tmpdir>/report.md --json <tmpdir>/report.json`,
then the report's `bar` block contains one pass/fail entry per bar line for
`template`, `positional` and `auto` (including the expected state counts); the
owner reads it, and the 2b-2 card is written only if the bar is met.

**CUJ 11 — Statement in a different currency from the ledger (2b-2).** Given a
CAD-base ledger and a EUR statement whose layout the chain resolves (templates
or positional), when the user imports it, then every row is `Cannot post` with
`"This statement is in EUR, but the ledger's base currency is CAD. Posting
would label the amounts with the wrong currency."`, the coverage and census
lines show the rows were read, nothing is posted, and the user can enter the
rows manually or use a ledger in the statement's currency.

## Technical Plan (Architecture)

### Measurement flow (2a)

```text
synthetic specs (statement_corpus.SYNTHETIC_SPECS)
        |  generate_synthetic_corpus(temp_dir)
        v
corpus dir: manifest.json + documents/*.pdf + labels/*.json     (temp; never committed)
        ^                              (same schema for a private real corpus, --corpus DIR)
        |
statement_eval CLI  --producer NAME
        |
        v
for each document:
    throwaway GeneralLedger(temp_db, "00"*32); set_base_currency(doc.currency)
    RowSource (deterministic | template | positional | auto)
        |
        v
    prepare_worksheet([pdf], ledger, row_source, bank=doc.bank, statement_type=doc.statement_type)
        |
        v
    WorksheetData: rows (states) + files (failure_code, producer, oracle, total fields) + skipped_lines
        |
        v
    match against labels + structured taxonomy codes  -->  JSON report + Markdown/console table
        keyed by corpus digest, template digest and tool versions; bar block
```

### Extraction flow (2b-2; in 2b-1 the producers exist but the default is unchanged)

```text
PdfWorksheetThread.__init__ (row_source=None)
        |
        v
AutoRowSource.parse(path, ledger, bank, statement_type)
        |  read the text sample once (read_text_sample); empty -> NO_TEXT_LAYER message
        |  1. DeterministicRowSource -> parse_statement_to_transactions
        |        raises UnsupportedStatementError?                -> try step 2
        |        accepted only when: >=1 row, skipped_lines empty,
        |        and rows_on_document is None or == len(rows)     -> return deterministic
        |        otherwise (zero rows, skipped lines, shortfall/over-count) -> try step 2
        v  2. match_template(sample, bank, statement_type)
        |        matched -> extract_statement(template, statement_type=statement_type, bank=bank); zero rows -> try step 3
        v  3. extract_statement(template=None, statement_type=statement_type, bank=bank)
        |        zero rows or cannot resolve -> raise LAYOUT_UNRESOLVED message
        v
rows + diagnostics  -->  Slice 1 prepare_worksheet -> worksheet dialog -> posting (unchanged)
```

### Components

#### 1. `statement_corpus.py` (new, 2a, Qt-free)

- `SCHEMA_VERSION = 1`; `CorpusError(ValueError)`.
- Dataclasses: `CorpusDocument(id, file, bank, statement_type, layout, locale, currency, pages, truth_rows, labels, tags, synthetic, expected_outcome)`; `LabelRow(index, date, description, amount: Decimal, balance: Decimal | None, direction, contra_account)`; `DocLabels(document_id, rows, opening_balance, closing_balance, expected_candidates, oracle)`; `Corpus(root, id, documents, digest)`.
- `validate_corpus(root) -> list[str]` collects every error:
  - manifest: `schema_version == 1`; `corpus_id` non-empty; `documents` non-empty list; per document: `id` slug and unique; `file` relative, exists, `.pdf`; `labels` relative, exists; `bank` string or null; `statement_type` in `{"bank","credit_card"}`; `layout` string; `locale` string; `currency` 3 uppercase letters; `pages` int >= 1; `truth_rows` int >= 0 and equals `len(labels.rows)`; `expected_outcome` in `{"rows","abstain"}` (default `"rows"`); `tags` list of strings; `synthetic` bool (default true); optional `sha256` equals the PDF's hash.
  - labels: `schema_version == 1`; `document_id` matches; `rows` list; per row: `index == position`; `date` is ISO `YYYY-MM-DD` or `MM-DD`; `description` non-empty and at most 80 characters; `amount` a Decimal string with two decimals; `balance` null or Decimal string; `direction` in `{"inflow","outflow"}`; `contra_account` in `{"Checking Account","Credit Card"}`; `opening_balance`/`closing_balance` null or Decimal string; `expected_candidates` int >= 0; `oracle` in `{"balance_chain","statement_total","none"}`.
- `load_corpus(root) -> Corpus` raises `CorpusError("\n".join(errors))`.
- `corpus_digest(root) -> str`: SHA-256 over sorted `(relative path, sha256)` of `manifest.json`, `labels/*.json`, `documents/*.pdf`.
- `generate_synthetic_corpus(root) -> Corpus`: writes `manifest.json`, `labels/<id>.json` (`indent=2`, `sort_keys=True`), `documents/<id>.pdf`; reportlab `Canvas(pagesize=(612, 792), invariant=1)`; `Helvetica` 9 pt; 40 pt margins; 12 pt leading; fixed column x positions per layout; wrapped descriptions drawn as a continuation line indented under the description column; repeated title/header/footer on multi-page documents; the scanned document draws a rectangle and no text; every word stays inside its column span (column boundaries at the midpoints of the header spans; no word closer than 12 pt to a boundary). No timestamps; two generations produce identical manifest, labels and PDF bytes (asserted with reportlab 5.0.1).
- `SYNTHETIC_SPECS`: the sixteen documents below. Each spec carries title/header/footer lines, row texts, rows as truth (`date`, `description`, `amount`, `balance`, `direction`, `contra_account`), opening/closing/declared total, `pages`, `expected_candidates`, `oracle`, `expected_outcome`; the generator returns the truth labels from the same spec.

**Corpus construction rules** (asserted in `test_statement_corpus.py`):

- Every truth description is at most 80 characters (the line builder caps
  descriptions at 80 in `raw_rows_to_import_lines`); labels carry the capped
  posted description.
- CIBC parser rows carry **one-word descriptions**: the CIBC regex splits
  description/category lazily, so `Nov 05 Nov 06 COFFEE Dining 20.00` yields
  description `COFFEE` and category `Dining`; the CIBC category word sits in the
  Category column and is ignored by the template/positional engine. A
  multi-word truth description appears only where the template/positional engine
  reads it (the wrapped row's joined text).
- Parser-attempted row descriptions avoid the deterministic parsers' substring
  filters: no Tangerine-bank skip keyword case-insensitively (`Tangerine`,
  `Statement`, `Page`, `Total`, `Balance`, `Transaction`, `Amount`, `Account
  Number`, `Closing Balance`, `Balance brought forward`, `Interest Rate
  Change`), no Tangerine credit-card header keyword case-sensitively (`Posted`,
  `Description`, `Category`, `Amount`, `Transaction`, `Date`, `Page`, `of`,
  `THANK YOU`), and no CIBC header/footer pair (`Trans`+`date`, `Post`+`date`,
  `Description`+`Amount`, `Card number`, `Page`+`of`).
- All balances and totals are consistent with the labels; `expected_candidates`
  equals `len(rows)` for every document (continuation lines and boilerplate are
  not candidates).

| id | layout | bank / type | shape and row texts | rows | oracle | expected |
|---|---|---|---|---|---|---|
| `cibc_credit_clean` | cibc_credit_card | cibc / credit_card | one header line carrying title and columns: `CIBC Credit Card Statement  Trans date  Post date  Description  Category  Amount` (the CIBC parser skips it via its `Trans`+`date` pattern); rows `Nov 05 Nov 06 COFFEE Dining 20.00`, `Nov 08 Nov 10 GROCERY Groceries 45.00`, `Nov 12 Nov 13 TRANSIT Transit 30.00`; labels `COFFEE` (20.00), `GROCERY` (45.00), `TRANSIT` (30.00), dates `11-05`, `11-08`, `11-12`, all outflow to `Credit Card`; `Card number 1234`; `Page 1 of 1` | 3 | none | rows |
| `cibc_credit_wrapped` | cibc_credit_card | cibc / credit_card | same header and rows, row 2 `Nov 08 Nov 10 AMAZON Dining 45.00` plus continuation line `ORDER 5678` under Description; truth description `AMAZON ORDER 5678` (date `11-08`, 45.00); the deterministic parser reads `AMAZON` (proper prefix → `DESCRIPTION_TRUNCATED`) | 3 | none | rows |
| `tangerine_bank_clean` | tangerine_bank | tangerine / bank | title `Tangerine Bank Statement`; header `Transaction Date  Transaction Description  Amount($)  Balance($)`; `Opening Balance  1,000.00`; rows `05 Nov 2025  COFFEE SHOP  20.00  980.00`, `10 Nov 2025  BILL PAYMENT  45.00  935.00`, `25 Nov 2025  PAYROLL DEPOSIT  30.00  965.00`; `Closing Balance  965.00`; footer `Tangerine Bank - Page 1 of 1`; labels −20.00 (bal 980.00), −45.00 (935.00), +30.00 (965.00) | 3 | balance_chain | rows |
| `tangerine_bank_wrapped` | tangerine_bank | tangerine / bank | same, row 2 `10 Nov 2025  AMAZON MARKETPLACE  45.00  935.00` plus continuation `ORDER 5678`; truth description `AMAZON MARKETPLACE ORDER 5678`; the deterministic parser reads `AMAZON MARKETPLACE` (proper prefix → `DESCRIPTION_TRUNCATED`) | 3 | balance_chain | rows |
| `tangerine_credit_total` | tangerine_credit_card | tangerine / credit_card | title `Tangerine Credit Card Statement`; header `Transaction Date  Posted Date  Description  Category  Amount`; rows `05-Nov-2025  06-Nov-2025  COFFEE SHOP  $20.00`, `08-Nov-2025  10-Nov-2025  GROCERY STORE  $30.00`, `12-Nov-2025  13-Nov-2025  TRANSIT PASS  $70.00` (Category column blank); `Total purchases  $120.00`; footer `Tangerine Bank - Page 1 of 1` | 3 | statement_total | rows |
| `generic_bank_columns` | generic_bank_columns | null / bank | title `Bank Statement`; header `Date  Description  Amount  Balance`; `Opening Balance  1,000.00`; rows `2025-11-05  COFFEE SHOP  20.00  980.00`, `2025-11-08  GROCERY STORE  45.00  935.00`, `2025-11-12  PAYROLL DEPOSIT  30.00  965.00`, `2025-11-20  TRANSIT PASS  15.00  950.00`; `Closing Balance  950.00`; `Page 1 of 1`; labels −20.00 (980.00), −45.00 (935.00), +30.00 (965.00), −15.00 (950.00) | 4 | balance_chain | rows |
| `generic_bank_multipage` | generic_bank_columns | null / bank | 3 pages, repeated title/header and `Page n of 3`; `Opening Balance  1,000.00`; 8 rows with balances: `2025-11-05 COFFEE SHOP 20.00 980.00`, `2025-11-07 GROCERY STORE 25.00 955.00`, `2025-11-12 AMAZON MARKETPLACE 45.00 910.00` (row 3 wrapped: continuation `ORDER 5678` at the top of page 2 after the repeated header; truth description `AMAZON MARKETPLACE ORDER 5678`), `2025-11-14 TRANSIT PASS 15.00 895.00`, `2025-11-18 PAYROLL DEPOSIT 30.00 925.00`, `2025-11-22 COFFEE SHOP 10.00 915.00`, `2025-11-26 GROCERY STORE 25.00 890.00`, `2025-11-28 TRANSIT PASS 15.00 875.00`; `Closing Balance  875.00`; labels −20.00, −25.00, −45.00, −15.00, +30.00, −10.00, −25.00, −15.00 | 8 | balance_chain | rows |
| `generic_bank_large` | generic_bank_columns | null / bank | 10 pages x 35 rows = 350 rows; repeated title/header and `Page n of 10`; `Opening Balance  1,000.00`; row i (1..350): date `2025-01-01` + (i−1) days, description `ITEM 001`..`ITEM 350`, amount −1.00 on odd i and +2.00 on even i, running balance cumulative (1000 −1 +2 −1 +2 …), closing balance 1,175.00; labels follow the same pattern | 350 | balance_chain | rows |
| `generic_bank_jitter` | generic_bank_columns | null / bank | as `generic_bank_columns` (4 rows, same labels); per-word offsets within 0.8 pt vertically and 1.2 pt horizontally; `COFFEE SHOP` drawn as two separate words with a 6 pt gap; `GROCERY STORE` drawn with a 12 pt gap between words; all words stay inside their column spans | 4 | balance_chain | rows |
| `european_comma_bank` | european_comma_bank | null / bank | title `Bank Statement`; header `Date  Description  Amount (EUR)  Balance (EUR)`; `Opening Balance  1.000,00`; rows `05.11.2025  COFFEE SHOP  20,00  980,00`, `08.11.2025  GROCERY STORE  45,00  935,00`, `12.11.2025  PAYROLL DEPOSIT  30,00  965,00`, `20.11.2025  TRANSIT PASS  15,00  950,00`; `Closing Balance  950,00`; `Page 1 of 1`; EUR; labels −20.00 (980.00), −45.00 (935.00), +30.00 (965.00), −15.00 (950.00) | 4 | balance_chain | rows |
| `cr_dr_bank` | cr_dr_bank | null / bank | title `Bank Statement`; header `Date  Description  Amount`; rows `2025-11-05  COFFEE SHOP  20.00 DR` (−20.00), `2025-11-08  REFUND  45.00 CR` (+45.00), `2025-11-12  TRANSIT PASS  15.00 DR` (−15.00); no balance; `Page 1 of 1`; labels direction outflow/inflow/outflow, contra `Checking Account` | 3 | none | rows |
| `generic_credit_card_columns` | generic_credit_card_columns | null / credit_card | title `Credit Card Statement`; header `Date  Description  Amount`; rows `2025-11-05  COFFEE SHOP  20.00`, `2025-11-08  GROCERY STORE  30.00`, `2025-11-12  TRANSIT PASS  70.00`; `Total purchases  120.00`; `Page 1 of 1`; labels 20.00/30.00/70.00, outflow to `Credit Card` | 3 | statement_total | rows |
| `generic_credit_card_mismatch` | generic_credit_card_columns | null / credit_card | same 3 rows (sum 120.00); `Total purchases  121.00` | 3 | statement_total | rows (refused: `Cannot post`) |
| `generic_credit_card_cibc_payee` | generic_credit_card_columns | null / credit_card | same layout; rows `2025-11-05  COFFEE SHOP  20.00`, `2025-11-08  CIBC VISA PAYMENT  30.00`, `2025-11-12  TRANSIT PASS  70.00`; `Total purchases  120.00`; `Page 1 of 1` | 3 | statement_total | rows |
| `headerless_ambiguous` | headerless | null / bank | title `Statement`; no header; rows `2025-11-05  COFFEE SHOP  20.00  980.00`, `2025-11-08  GROCERY STORE  45.00  935.00`, `2025-11-12  PAYROLL DEPOSIT  30.00  965.00` | 3 | none | abstain (`LAYOUT_UNRESOLVED`) |
| `scanned_empty` | scanned | null / bank | rectangle only; no text | 0 | none | abstain (`NO_TEXT_LAYER`) |

- No real personal data; names, merchants and amounts are invented.
- Totals: 400 truth rows; the 14 expected-rows documents carry 397 label rows
  (`headerless_ambiguous` has 3 truth rows and is expected to abstain;
  `scanned_empty` has 0). `expected_candidates` equals `len(rows)` for every
  document.

#### 2. `statement_eval.py` (new, 2a, Qt-free)

- **Throwaway ledger:** `make_evaluation_ledger(currency) -> (GeneralLedger, TemporaryDirectory)`; the caller closes the directory after the document. No stub; no write outside the temp directory.
- **Producers:** `PRODUCERS: dict[str, Callable[[], RowSource]]`. 2a: `{"deterministic": lambda: DeterministicRowSource()}`. 2b-1 adds `positional`, `template`, `auto` imported from `positional_extract`; there is no conditional "when present" logic in 2a.
- **Document evaluation:** for each producer and document: build the throwaway ledger, time `prepare_worksheet([pdf], ledger, row_source=producer(), bank=doc.bank, statement_type=doc.statement_type)` with `time.perf_counter` and `tracemalloc` peak; collect `FileRecord` (error, `failure_code`, `producer`, `oracle`, `declared_total`, `rows_total`, `statement_total_ok`, `rows_parsed`, `rows_on_document`, `lines_skipped`, `shortfall`), rows (`tx`, `state`, `dropped`, `reasons`) and `data.skipped_lines` filtered by `file` for the cause mapping (the causes are on `WorksheetData.skipped_lines`, not on `FileRecord`, which carries only `lines_skipped`).
- **Extracted row view:** `raw_date = tx["date"]`; `date = normalize_statement_date(raw_date)` (None if unparseable); `amount = normalize_amount(tx["amount"])`; `description = tx["description"]` (the posted, 80-character-capped text); `direction = tx.get("direction")`; `contra = tx.get("contra_account")`; `currency = tx.get("statement_currency")`; `state = row.state`; `dropped = row.dropped`; `default_postable = state in (READY, UNVERIFIED) and not dropped` using the constants from `worksheet.py`.
- **Row matching** (`match_rows(extracted, labels) -> list[Pair]`): one-to-one, greedy, four passes; in each pass build the candidate pairs not yet used, sort by `(-similarity, label_index, extracted_index)`, then take pairs whose two sides are still unused. `similarity` = `difflib.SequenceMatcher` ratio on `normalize_description` (uppercase, whitespace collapsed, stripped) of the descriptions. Passes: (1) amount equal and date equal; (2) amount equal; (3) date equal and similarity >= 0.6; (4) similarity >= 0.8. `date_equal(label, extracted)`: if the label is `MM-DD`, the extracted ISO date's month-day equals it; otherwise exact ISO equality. Unmatched label rows are missed; unmatched extracted rows are extra.
- **Compared fields per pair:** `date_ok`, `amount_ok` (signed Decimal equality; when absolute values are equal but signs differ → `AMOUNT_SIGN`), `description_ok` (normalized exact; `description_close` = similarity >= 0.9; one a proper prefix of the other → `DESCRIPTION_TRUNCATED`), `direction_ok`, `contra_ok`, `currency_ok` (extracted row's `statement_currency` equals the document's currency; a mismatch on an attempted row → row code `CURRENCY_MISMATCH`). `correct` = all five pair fields ok.
- **Document outcome:** `abstained` when `record.failure_code` is set; `rows` when rows were returned; `empty` when no rows and no failure code. `attempted` = outcome in `{rows, empty}`. Document codes: `failure_code`; `CENSUS_MISMATCH` when the record reports a candidate count that differs from the label's `expected_candidates`, or reports fewer candidates than rows parsed; `ORACLE_MISMATCH` when an attempted document that returned at least one row reports an oracle different from the label's; `CURRENCY_MISMATCH` on a row currency mismatch. No PDF is re-read for classification.
- **Row codes:** for each matched pair, the codes of the fields that failed, plus `CURRENCY_MISMATCH`; for each missed label row, `MISSED_ROW` with a `cause`: skipped-line codes map (`WRAPPED_LINE` → `WRAPPED_DESCRIPTION`, `DATE_UNPARSEABLE` → `DATE_FORMAT`, `AMOUNT_UNPARSEABLE` → `AMOUNT_FORMAT`, `UNSUPPORTED_CREDIT_ROW` → `UNSUPPORTED_CREDIT_ROW`, any other skipped code → `UNMATCHED_LINES`); with no skipped lines the cause is `NO_ROWS`; `OTHER` is the fallback (asserted never to occur on the synthetic corpus). For each extra extracted row, `EXTRA_ROW`. Every pair/extra/missed row has at least one code.
- **Silent/flagged:** `silent` = the row's extracted side is `default_postable` (for a pair, the extracted row; for an extra, the extra row); `flagged` = a wrong row that is not default-postable. `correct_rows` counts correct pairs. `wrong_rows = silent_wrong_rows + flagged_wrong_rows`.
- **Per-document result:** `id`, `layout`, `statement_type`, `expected_outcome`, `outcome`, `failure_code`, `producer`, `oracle_expected`, `oracle_reported`, `label_rows`, `extracted_rows`, `paired`, `missed`, `extra`, `correct_rows`, `recall`, `precision`, `row_accuracy`, `silent_wrong_rows`, `silent_wrong_rate`, `flagged_wrong_rows`, `state_counts` (all six states; `Already imported` and `Possible match` are always zero under the harness), `census` (`expected`, `reported`, `rows_parsed`, `shortfall`, `status`: `ok`/`mismatch`/`unknown`), `latency_ms`, `peak_python_mb`, `codes` (code → count), `causes`, `mismatches` (list of `{label_index | extra_index, extracted_index, codes, cause, silent, state}`; description/date text included only with `--show-examples`).
- **Per-producer summary:** `documents`, `expected_abstain_docs`, `expected_rows_docs`, `attempted_docs`, `abstained_docs`, `label_rows`, `extracted_rows`, `paired`, `missed`, `extra`, `correct_rows`, `recall`, `precision`, `f1`, `row_accuracy`, `row_accuracy_min_doc` (minimum over attempted documents with label rows), `silent_wrong_rows`, `silent_wrong_docs`, `silent_wrong_rate`, `flagged_wrong_rows`, `abstention_ok`, `abstention_unexpected`, `abstention_missing`, `census_ok`, `census_mismatch`, `census_unknown`, `oracle_checked`, `oracle_mismatch`, `state_counts`, `failure_counts`, `cause_counts`, `latency_ms` (`total`, `median`, `max`, `large_doc`), `peak_python_mb` (`max`). Denominators: `recall`/`row_accuracy`/`silent_wrong_rate` use the label rows of attempted documents; `precision` uses extracted rows of attempted documents; `recall`, `precision`, `f1`, `row_accuracy`, `silent_wrong_rate` are `null` when their denominator is 0. `abstention_unexpected` = expected-rows documents that abstained; `abstention_missing` = expected-abstain documents that did not abstain; `abstention_ok` = expected-abstain documents that abstained. `oracle_checked` = attempted documents that returned at least one row (every producer reports an oracle, including `none`); `oracle_mismatch` = those whose reported oracle differs from the label's.
- **Bar block** (in the JSON and the Markdown): `bar: {applies_to: ["template", "positional", "auto"], thresholds: {silent_wrong_rows: 0, silent_wrong_docs: 0, row_accuracy_min_doc: 0.95, recall: 0.98, precision: 0.98, abstention_unexpected: 0, abstention_missing: 0, abstention_ok: "expected_abstain_docs", state_counts: {"Ready": 376, "Unverified": 18, "Cannot post": 3}, forbidden_codes: ["CENSUS_MISMATCH", "ORACLE_MISMATCH", "CURRENCY_MISMATCH", "PARSE_ERROR"]}, producers: {name: {checks: {name: {value, threshold, pass}}, pass}}, pass}`. A producer in `applies_to` that is not registered is skipped; `pass` is `true` when every registered producer passes (a `positional` miss fails the overall gate even if `auto` passes), `null` when no producer in `applies_to` is registered (2a, or a run that registers only producers outside `applies_to`), `false` otherwise. The Markdown shows a "Bar check" table.
- **Report:** JSON `{schema_version: 1, evaluator: "statement_eval/1", corpus: {id, digest, documents: [{id, layout, expected_outcome}], expected_abstain_docs, expected_rows_docs}, tools: {reportlab, pdfplumber}, templates_digest, producers: {name: {summary, documents: {id: {...}}}}, bar, taxonomy: {row_codes, document_codes, causes}}`. Deterministic ordering (manifest document order, producer names sorted); no timestamps; no row text by default. "Deterministic" excludes `latency_ms` and `peak_python_mb` (per-run values; tests compare the report with those two fields normalised). `templates_digest` = SHA-256 over the shipped template files sorted by name (empty string in 2a).
- **Markdown:** corpus line; producer summary table; bar check table; per-document table; failure counts by code and cause; silent-wrong rows (indices and codes; text only with `--show-examples`); "how to read" note (pairing vs field accuracy; silent = default-postable; abstention scored separately; synthetic limits; the rate can exceed 1 with extras).
- **CLI** (`main(argv=None) -> int`): `--synthetic` (default; generate into a temporary directory with `tempfile.TemporaryDirectory()` and delete it in a `finally`; not refused if the platform temp directory sits inside the project root), `--corpus DIR`, `--producer NAME[,NAME]` (default all registered), `--json PATH`, `--md PATH`, `--show-examples`, `--validate-corpus`, `--write-fixtures DIR` (write the synthetic corpus to DIR and exit 0; nothing is written unless DIR is given). `PROJECT_ROOT = Path(__file__).resolve().parent`; every path is resolved (symlinks, relative) before comparison. Refusals: a non-synthetic corpus inside the project root → `"Refusing to read a non-synthetic corpus from inside the project root: {path}. Move it outside the repository."`; a `--json`/`--md` path for a non-synthetic corpus inside the project root → `"Refusing to write a report for a non-synthetic corpus inside the project root: {path}."`; `--write-fixtures` inside the project root → `"Refusing to write synthetic fixtures inside the project root: {path}."`; a user-supplied `--corpus` synthetic directory inside the project root → `"Refusing to use a synthetic corpus directory inside the project root: {path}."`. Reports for the synthetic corpus may be written anywhere; reports are attached to the card, not committed. Exit codes: 0 ok, 2 corpus/schema/path error, 3 unknown or empty producer.
- The harness never imports Qt and never opens a ledger outside its own temp directory. It sets the `parser_integration` logger to WARNING only for the duration of a run (saved and restored in a `finally`), never at import time.

#### 3. `docs/statement_corpus.md` (new, 2a)

Labelling guide: corpus layout; manifest and label field reference; how to label
a row (date as printed — `MM-DD` when the statement prints no year; description
as posted by the line builder, capped at 80 characters, with wrapped lines
joined by single spaces; `amount` as the app's statement amount, signed for
bank rows and positive charge magnitude for credit-card rows; `direction` and
`contra_account`; running balance when printed; `expected_candidates` and the
expected `oracle`); privacy (corpus and reports for a non-synthetic corpus
outside the repo and refused inside; labels are sensitive; the digest is
identifying; examples off by default; no network); `--validate-corpus`; how to
run `--corpus`; the synthetic corpus is generated and never committed; known
limits (no OCR, credit-card credits unsupported, no FX conversion, `$`-only
statements default to CAD, candidate count is heuristic, Tangerine credit-card
continuations without an amount, 80-character description cap); the real-corpus
hand-off (D15: at least 20 statements, composition, who labels, where stored,
validation, where the report and decision are recorded) and the decision rule
(a report that misses the bar triggers removal of the failing template(s) or
reverting the 2b-2 default).

#### 4. `Changelog.md` (modify, 2a/2b-1/2b-2)

`[Unreleased]` subsections: "Statement measurement harness and synthetic
corpus" (2a); "Positional extraction, statement templates and statement-total
validation" (2b-1); "Automatic statement layout fallback" (2b-2). No
`APP_VERSION` bump; new modules carry `For CogniFinance ver 0.9.73`.

#### 5. `statement_templates.py` (new, 2b-1, Qt-free) and `statement_template_data/shipped/*.json` (new, 2b-1)

- `TemplateError(ValueError)`; `Template` dataclass with the fields below;
  `load_templates(directory=None) -> list[Template]`; `match_template(text_sample, bank=None, statement_type=None) -> Template | None`.
- `directory=None` resolves `config.SHIPPED_STATEMENT_TEMPLATES_DIR` and is
  fail-safe: a missing directory logs a warning and returns `[]`; an invalid
  file is logged and skipped (the valid templates are returned); nothing on
  this path raises. An explicitly passed `directory` (tests only) raises
  `TemplateError` for an invalid file.
- Template JSON fields (all required unless marked optional; unknown keys rejected):
  - `schema_version` (1); `id`; `bank` (null for generic, or a bank name); `statement_type` (`bank`/`credit_card`); `title_markers` (non-empty list; any one, case-insensitive phrase, must appear in the text sample); `header` (`required`: list of logical column names; `forbidden`: list, may be empty); `columns` (logical column name → non-empty list of header tokens; logical names: `date`, `description`, `amount`, `balance`, `post_date`, `category`, `ignored`); `date_formats` (non-empty ordered list of `strptime` formats); `amount_style` (`decimal`: `"."`/`","`; `thousands`: `","`/`"."`/`" "`/`""`; `parentheses_negative`: bool; `currency_symbols`: list); `sign_rule` (`balance_chain`/`cr_dr`/`credit_card_charges`); `account_type` (`BANK`/`CREDIT_CARD`); `currency` (3 letters); `opening_balance` (token list, may be empty); `closing_balance` (token list, may be empty); `total` (token list, may be empty).
- Logical-column vocabulary (used by validation and matching): `date`, `description`, `amount`, `balance`, `post_date`, `category`, `ignored`.
- Header column detection: header words are matched longest-token-first, each word used once, so `post date`/`posting date`/`posted date` bind to `post_date` before the generic `date`, and `transaction date`/`trans date` bind to `date`; `category`/`categories` bind to `category` (ignored in output); tokens are compared case-insensitively with currency/punctuation markers stripped. A column is **detected** when any of its tokens matches a header word, using the union of the template's `columns` tokens and the default vocabulary (Component 6). Title words that are not column headings do not detect a column.
- Validation: enums, types, non-empty headers; `header.required` and `header.forbidden` are subsets of the logical-column vocabulary and are disjoint; every `header.required` name must also be a key of the template's `columns`; a `header.forbidden` name need not be in `columns` (it is detected through the default vocabulary); `strptime` formats valid; `total` only with a sign rule that can compare sums. All seven shipped templates must pass validation. `load_templates` sorts bank-specific templates before generic, then by id.
- `match_template`: the text sample must contain a header line; the template matches when (a) at least one `title_markers` phrase appears in the sample (case-insensitive), (b) every `header.required` logical column is detected and no `header.forbidden` column is detected (detection = template `columns` ∪ default vocabulary), and (c) at least one date-shaped token in the sample body parses under one of the template's `date_formats`. Bank filter: when `bank` is a bank name, named templates of other banks are skipped and generic templates stay eligible; when `bank` is `None` (Auto Detect), no bank filter applies and named templates compete on their title markers/header/date formats, sorted named-bank by id then generic by id. When `statement_type` is not `"auto"`, the template's `statement_type` must match. First match in the sorted order wins.
- Seven shipped templates, files `<id>.json` in `statement_template_data/shipped/` (sort order shown; the CIBC title contains "credit card statement", so the generic credit-card template is kept out of the CIBC file by the date-format condition: `%b %d` matches "Nov 05" and `%Y-%m-%d` does not; "Credit" in the CIBC title does not detect a column because the default vocabulary has no `credit` column):

| file / id | bank / type | title_markers | header required; forbidden | columns (tokens) | date_formats | amount_style | sign_rule; account_type; currency | opening / closing / total tokens |
|---|---|---|---|---|---|---|---|---|
| `cibc_credit_card.json` | cibc / credit_card | ["cibc credit card statement"] | [date, post_date, description, amount]; [balance] | date: [trans date, transaction date, date]; post_date: [post date, posting date, posted date]; description: [description, transaction description, details, particulars, memo]; category: [category, categories]; amount: [amount] | ["%b %d"] | decimal ".", thousands ",", parens true, symbols ["$"] | credit_card_charges; CREDIT_CARD; CAD | [] / [] / [total purchases] |
| `tangerine_bank.json` | tangerine / bank | ["tangerine bank statement"] | [date, description, amount, balance]; [] | date: [transaction date, date]; description: [transaction description, description, details, particulars, memo]; amount: [amount]; balance: [balance] | ["%d %b %Y"] | decimal ".", thousands ",", parens true, symbols ["$"] | balance_chain; BANK; CAD | [opening balance] / [closing balance] / [] |
| `tangerine_credit_card.json` | tangerine / credit_card | ["tangerine credit card statement"] | [date, post_date, description, amount]; [balance] | date: [transaction date, date]; post_date: [posted date, post date, posting date]; description: [description, transaction description, details, particulars, memo]; category: [category, categories]; amount: [amount] | ["%d-%b-%Y"] | decimal ".", thousands ",", parens true, symbols ["$"] | credit_card_charges; CREDIT_CARD; CAD | [] / [] / [total purchases] |
| `cr_dr_bank.json` | null / bank | ["bank statement"] | [date, description, amount]; [balance] | date: [date, transaction date, trans date]; description: [description, details, particulars, memo]; amount: [amount] | ["%Y-%m-%d"] | decimal ".", thousands ",", parens true, symbols ["$"] | cr_dr; BANK; CAD | [] / [] / [] |
| `european_comma_bank.json` | null / bank | ["bank statement"] | [date, description, amount, balance]; [] | date: [date, transaction date]; description: [description, details, particulars, memo]; amount: [amount]; balance: [balance] | ["%d.%m.%Y"] | decimal ",", thousands ".", parens true, symbols ["€"] | balance_chain; BANK; EUR | [opening balance] / [closing balance] / [] |
| `generic_bank_columns.json` | null / bank | ["bank statement"] | [date, description, amount, balance]; [] | date: [date, transaction date, trans date]; description: [description, transaction description, details, particulars, memo]; amount: [amount]; balance: [balance]; ignored: [category, categories] | ["%Y-%m-%d"] | decimal ".", thousands ",", parens true, symbols ["$"] | balance_chain; BANK; CAD | [opening balance] / [closing balance] / [] |
| `generic_credit_card_columns.json` | null / credit_card | ["credit card statement"] | [date, description, amount]; [balance] | date: [date, transaction date, trans date]; description: [description, transaction description, details, particulars, memo]; amount: [amount]; ignored: [category, categories] | ["%Y-%m-%d"] | decimal ".", thousands ",", parens true, symbols ["$"] | credit_card_charges; CREDIT_CARD; CAD | [] / [] / [total purchases] |

#### 6. `positional_extract.py` (new, 2b-1, Qt-free)

- **Text sample** (`read_text_sample(pdf_path) -> str`, one function used by `match_template`, `TemplateRowSource`, `AutoRowSource` and the engine's no-text check): open the PDF, for each page `extract_words(use_text_flow=False)`, cluster to lines with the rule below, join a line's words with single spaces and join lines with `"\n"`; the sample is all pages' lines. The sample is empty exactly when no page has any word; an empty sample is the `NO_TEXT_LAYER` condition. The header window is the first 15 non-empty sample lines. (The deterministic parser keeps its own three-page `extract_text()` sample internally; that is its own code and unchanged.)
- **Sign rules** (three; no `default_outflow`, no `debit_credit`): `balance_chain` (bank: running balance; sign from the delta), `cr_dr` (bank: CR positive, DR negative), `credit_card_charges` (credit card: a positive printed amount is a charge → `amount = +magnitude`, `direction = "outflow"`, contra `Credit Card`; a negative/parenthesised/CR amount is a credit/payment → recorded in `skipped_lines` with code `UNSUPPORTED_CREDIT_ROW` and counted as a candidate, never posted).
- **Account type** (when no template): template value first; else the explicit `statement_type` argument when it is `bank`/`credit_card`; else a `balance` column or a title/header containing "bank"/"chequing"/"savings" → `BANK`; else a title/header containing "credit card" → `CREDIT_CARD`; else abstain (`LAYOUT_UNRESOLVED`).
- **Sign rule** (when no template): `balance` column detected → `balance_chain`; else CR/DR suffixes in the amount column → `cr_dr`; else `CREDIT_CARD` account type → `credit_card_charges`; else abstain (`LAYOUT_UNRESOLVED`: sign cannot be inferred). A credit-card layout never infers `debit_credit`; the CIBC title word "Credit" does not create a `credit` column.
- **Currency** (when no template): scan the title/header area (the title lines and the header line) for markers: explicit 3-letter codes (`CAD`, `USD`, `EUR`, `GBP`), `US$`→USD, `C$`→CAD, `€`→EUR, `£`→GBP, `$`→CAD; collect all markers; if they resolve to one distinct currency, use it; if more than one distinct currency, abstain (`LAYOUT_UNRESOLVED`: currency cannot be determined); none → `CAD`. The template's `currency` field always wins when a template is used.
- **Text and lines:** `pdfplumber.open`; per page `extract_words(use_text_flow=False)`; no words on any page → `UnsupportedStatementError(code="NO_TEXT_LAYER", message=NO_TEXT_LAYER_MESSAGE)`; cluster: sort words by `(top, x0)`; start a line with the first unused word as its anchor; a word joins the current line while `abs(word.top - anchor) <= 2.0`; otherwise it starts a new line; sort each line's words by `x0`; line text = single-space join. (Jittered rows stay within one line because the anchor is the first word and the fixture keeps the vertical offset within 0.8 pt, so the within-row spread is at most 1.6 pt.)
- **Boilerplate recognition** (independent of row extraction): lines before the header line (the title area), the header line and repeated header lines, repeated title lines on later pages, `Page n of m` footers, `Card number ...` lines, opening-balance, closing-balance and total lines (by template tokens or the default tokens `opening balance`, `closing balance`, `total purchases`, `total charges`, `total amount`, `total`). Boilerplate lines are never rows and never candidates.
- **Header and columns:** a header line is the first non-boilerplate line in the first 15 non-empty sample lines whose tokens match logical columns from the template's `columns` or the default vocabulary: `date` (`date`, `trans date`, `transaction date`), `description` (`description`, `transaction description`, `details`, `particulars`, `memo`), `amount` (`amount`), `balance` (`balance`), `post_date` (`post date`, `posting date`, `posted date`), `category`/`ignored` (`category`, `categories`); matched longest-token-first, each header word used once. Column spans: each logical column covers its header words' x-range; boundaries between adjacent known columns are the midpoints; outer columns extend to the page margins. No header and no template → `UnsupportedStatementError(code="LAYOUT_UNRESOLVED", message=LAYOUT_INTERNAL_MESSAGE)`.
- **Rows:** iterate pages in order and, on each page, lines in reading order; boilerplate lines are skipped without clearing the pending row. A pending row (the last parsed row) survives boilerplate, including page footers and the next page's title/header, so a continuation line at the top of a new page attaches to the last row of the previous page. A non-boilerplate line whose **date-column cell** contains a date-shaped token starts a new row (pending becomes this row); its cells are the words in each column span, description words joined with single spaces. A non-boilerplate line whose date-column cell has no date-shaped token and that has at least one word in the description column appends its words to the pending row's description (a wrapped description). Any other non-boilerplate line goes to `skipped_lines`. A date-shaped token in the date column that fails to parse → the line is a candidate and goes to `skipped_lines` with `DATE_UNPARSEABLE`; amount missing/unparseable → candidate and `AMOUNT_UNPARSEABLE`; a non-positive amount on a credit-card layout → candidate and `UNSUPPORTED_CREDIT_ROW`; other unattached lines → `UNMATCHED_LINE`. `pending` is cleared only by a new row start (a line with no pending row and no date-shaped token is skipped). Risk R5 records that a non-row line with description-column words after a row is joined into that row; the corpus and real-corpus measurement are what catch it.
- **Candidate row count** (`rows_on_document`, independent of date/amount parsing): after boilerplate removal, a line is a candidate when either (a) its **date-column cell** text matches a date-shape regex — `\d{1,4}[./-]\d{1,2}(?:[./-]\d{2,4})?`, `\d{1,2}\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+\d{2,4}`, `\d{1,2}-(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*-\d{4}`, or `(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+\d{1,2}(?:\s+\d{4})?` — or (b) the line contains at least two money-shaped tokens, a money-shaped token being a word matching `^[-+(]?\s*(?:US\$|C\$|[$€£])?\s*\d[\d.,]*[.,]\d{2}\s*\)?$` or the same with a `CR`/`DR` suffix. The date-column cell is used (not the line's leftmost non-empty cell), so a continuation line such as `ORDER 5678` is not a candidate. `rows_on_document` = candidate count; `rows_parsed` = rows returned; shortfall = candidates − parsed. Residual blindness (a row with neither a date-shaped date cell nor two money-shaped tokens) is stated in Risks.
- **Dates:** `parse_date(text, formats)`: try the layout's ordered formats (template's, else default `%Y-%m-%d`, `%d %b %Y`, `%b %d %Y`, `%d %b %y`, `%d-%b-%Y`, `%d.%m.%Y`, `%d/%m/%Y`, `%m/%d/%Y`, `%b %d`); a date with no year is emitted as the raw matched text (`"Nov 05"`) so `normalize_statement_date` assigns the year exactly as it does for the CIBC parser; a date with a year is emitted ISO `YYYY-MM-DD`. For the CIBC two-date cell the trans date (first match) is used.
- **Amounts:** `parse_amount(text, style)`: strip currency symbols and spaces; parentheses → negative; trailing/leading `CR`/`DR` → sign plus a `(value, sign_marker)` result; thousands/decimal per the template's `amount_style`, or auto when no template (rightmost separator decides: `1,234.56` → dot decimal, `1.234,56` → comma decimal; a lone separator followed by 1–2 digits is the decimal); returns `Decimal` quantized to 2 places or None.
- **Validation and oracle:**
  - `balance_chain`: opening balance seed; for each row `delta = balance - previous_balance`; `|delta| == |amount|` within 0.01 → `ok`, sign from the delta; otherwise `mismatch` with a detail; no opening/previous → `unverified`; the closing balance is not compared (same as the Tangerine parser); oracle `balance_chain` only when an opening balance was found.
  - `cr_dr`, `credit_card_charges`: every parsed row carries `balance_check = "unverified"` and no `balance_mismatches`; the oracle is `statement_total` only when an unambiguous `declared_total` was found, else `none`.
  - `statement_total`: the first line matching the template's `total` tokens (or the default total tokens); if more than one total-like line matches, or the amount is not unambiguous, no declared total is used and the oracle is `none`; the check is `sum(non-dropped row amounts) == declared_total` (credit-card charges are positive, so the printed positive purchase total is compared directly); `statement_total` is reported only with a `declared_total`. No shipped layout produces `balance_check = "mismatch"`/`Needs a check` under a total.
  - Oracle summary: `balance_chain` (opening balance/chain), `statement_total` (unambiguous declared total), else `none`.
- **`extract_statement(pdf_path, ledger, template=None, statement_type="auto", bank=None) -> (rows, diagnostics)`**: the pipeline above; `template` values for `account_type`, `sign_rule`, `currency` and columns win when a template is used; otherwise the account-type rule may use `statement_type` and the title/header. Raw rows carry `account_type` (`BANK`/`CREDIT_CARD`), `date`, `description`, `amount`, `balance`, `balance_check`, `balance_check_detail`, `statement_currency`; rows become ledger-ready lines through `parser_integration.raw_rows_to_import_lines(raw, ledger)`; diagnostics: `producer` (`"template:<id>"` or `"positional"`), `bank`, `statement_type`, `skipped_lines` (`{"line", "code", "reason"}`; codes: `WRAPPED_LINE`, `DATE_UNPARSEABLE`, `AMOUNT_UNPARSEABLE`, `UNSUPPORTED_CREDIT_ROW`, `UNMATCHED_LINE`), `balance_mismatches`, `opening_balance`, `closing_balance`, `declared_total: Decimal | None`, `rows_on_document: int`, `oracle: "balance_chain" | "statement_total" | "none"`.
- **Row sources:**
  - `PositionalRowSource.parse(path, ledger, bank=None, statement_type="auto")`: `extract_statement(path, ledger, template=None, statement_type=statement_type, bank=bank)`.
  - `TemplateRowSource.parse(...)`: `sample = read_text_sample(path)`; empty → `UnsupportedStatementError(code="NO_TEXT_LAYER", message=NO_TEXT_LAYER_MESSAGE)`; `match_template(sample, bank, statement_type)`; none → `UnsupportedStatementError(code="LAYOUT_UNRESOLVED", message=NO_TEMPLATE_INTERNAL_MESSAGE)`; matched → `extract_statement(path, ledger, template=tpl, statement_type=statement_type, bank=bank)`.
  - `AutoRowSource(parser=None)`: `DeterministicRowSource(parser=self._parser)` when a parser is given (the app passes a lambda bound to `pdf_import.parse_statement_to_transactions`; the harness's `auto` uses the default `DeterministicRowSource()`). Deterministic raises `UnsupportedStatementError` → try step 2; returns → accept only when `len(rows) >= 1` and `skipped_lines` is empty and (`rows_on_document` is None or `rows_on_document == len(rows)`); otherwise try step 2. Any other exception propagates. Step 2: `sample = read_text_sample(path)`; empty → `UnsupportedStatementError(code="NO_TEXT_LAYER", message=NO_TEXT_LAYER_MESSAGE)`; `match_template(sample, bank, statement_type)` → matched → `extract_statement(template=tpl, statement_type=statement_type, bank=bank)`; a result with at least one row is returned (a shortfall is carried to the worksheet, not hidden); zero rows → step 3; unmatched → step 3. Step 3: `extract_statement(template=None, statement_type=statement_type, bank=bank)`; rows returned → return (shortfall carried to the worksheet); zero rows or `LAYOUT_UNRESOLVED` → `UnsupportedStatementError(code="LAYOUT_UNRESOLVED", message=LAYOUT_UNRESOLVED_MESSAGE)`; `NO_TEXT_LAYER` keeps its message. A template that matched but raises `LAYOUT_UNRESOLVED` falls through to step 3.
  - `positional_extract.py` imports `parser_integration`, `statement_templates`, `row_source`; it does not import `pdf_import`.

#### 7. `parser_integration.py` and `import_rules.py` (modify, 2a and 2b-1)

- `parser_integration.py`:
  - **2a:** Add `class UnsupportedStatementError(ValueError)` with `code` (default `"UNSUPPORTED_FORMAT"`); raise it at the four sites with the same messages: "Unable to detect bank. Please choose the bank manually.", "Unable to detect statement type. Please choose Bank Account or Credit Card manually.", "Unsupported bank: ...", "CIBC bank statement parser not implemented yet." All four use `code="UNSUPPORTED_FORMAT"`. Existing `except ValueError` callers keep working. `"code"` on every `skipped.append(...)` site (reasons and messages unchanged; existing tests asserting `line`/`reason` keep passing), per the table below.
  - **2b-1:** `raw_rows_to_import_lines`: `"statement_currency": r.get("statement_currency") or STATEMENT_CURRENCY` (existing parsers unchanged: no raw row sets it → CAD). The inline `logging.getLogger(__name__).info(f"[RULE ENGINE DEBUG] ...")` call at `parser_integration.py:618` (outflow rows only) becomes `.debug(`.

| site (current text of the reason) | code |
|---|---|
| CIBC: "did not match the expected CIBC transaction line format" | `UNMATCHED_LINE` |
| CIBC: "matched the transaction format but the amount could not be parsed" | `AMOUNT_UNPARSEABLE` |
| Tangerine credit card: "contains what looks like an amount but no transaction date pair was found nearby" | `UNMATCHED_LINE` |
| Tangerine credit card: "found a transaction date but could not locate an amount" | `AMOUNT_UNPARSEABLE` |
| Tangerine credit card: "amount text could not be located within the transaction line" | `AMOUNT_UNPARSEABLE` |
| Tangerine credit card: "amount text found but could not be parsed as a number" | `AMOUNT_UNPARSEABLE` |
| Tangerine bank: "no date at the start of the line -- possibly a wrapped description continuing from the line above" | `WRAPPED_LINE` |
| Tangerine bank: "found a transaction date but not both an amount and a balance" | `AMOUNT_UNPARSEABLE` |
| Tangerine bank: "amount text found but could not be parsed as a number" | `AMOUNT_UNPARSEABLE` |
| Tangerine bank: "matched date/amount/balance but description was empty or looked like a header" | `UNMATCHED_LINE` |

- `import_rules.py` (`lines_for_posting`, 2b-1): add the base-currency guard. Compute `stmt_ccy = tx.get("statement_currency")` before the foreign-account branch; when `foreign` is empty and `stmt_ccy` is set and differs from `ledger.base_currency`, raise `ValueError(f"This statement is in {stmt_ccy}, but the ledger's base currency is {ledger.base_currency}. Posting would label the amounts with the wrong currency.")`. The foreign-account branch and its existing message are unchanged. `preflight_row` already turns a `lines_for_posting` `ValueError` into the row reason, so the row becomes `Cannot post` with that message.

#### 8. `row_source.py` (modify, 2b-1)

- `DeterministicRowSource` gains `producer_name = "deterministic"` and keeps returning the parser's `(rows, diagnostics)` object unchanged (the existing identity test stays valid). `FileRecord.producer` falls back to `getattr(row_source, "producer_name", None)` when diagnostics carry no `producer` key.
- `AutoRowSource` copies the deterministic diagnostics dict before adding `"producer": "deterministic"` (so the parser's dict is not mutated).

#### 9. `worksheet.py` (modify, 2a and 2b-1)

- **2a:** import `UnsupportedStatementError` from `parser_integration` (no cycle: `parser_integration` imports nothing from `worksheet`/`row_source`); `FileRecord` gains `failure_code: str | None = None` **appended after `oracle`**; the exception branch sets `failure_code = error.code if isinstance(error, UnsupportedStatementError) else "PARSE_ERROR"` (the success branch leaves it `None`); `error = str(error)` stays. The `FileRecord` positional constructions in `test_import_run_log.py`, `test_worksheet.py` and `test_import_worksheet_dialog.py` keep working because the new fields are appended with defaults.
- **2b-1:** `FileRecord` gains, **after `failure_code`**: `producer: str | None = None`, `declared_total: Decimal | None = None`, `rows_total: Decimal | None = None`, `statement_total_ok: bool | None = None`; `StagedRow` gains `total_rejected: bool = False` **after `match`**.
- `prepare_worksheet` per file: `oracle` from diagnostics in `{"balance_chain", "statement_total", "none"}`; `declared_total = normalize_amount(diagnostics.get("declared_total"))`; when `oracle == "statement_total"` and `declared_total is None`, oracle falls back to `"none"`; `producer = diagnostics.get("producer") or getattr(row_source, "producer_name", None)`.
- After states are assigned, for a file with `oracle == "statement_total"`: compute `rows_sum = sum(amount)` over non-dropped rows whose `tx["amount"]` is a Decimal; `complete = all non-dropped rows have a Decimal amount`; `matched = complete and rows_sum == declared_total`; store `rows_total = rows_sum` and `statement_total_ok = matched`. When not matched, every row of the file that passed its own rules and is not `Already imported`/`Possible match` (state `Ready`, `Unverified` or `Needs a check`) becomes `Cannot post` with the total reason (if `complete`: `"Statement total does not match the rows read: printed {total}, rows sum to {sum}."`; else `"Statement total could not be checked: a row could not be read."`) and `total_rejected = True`. Both `{total}` and `{sum}` are Decimals formatted to two decimals with no currency symbol (`printed 121.00, rows sum to 120.00`). Rows already `Cannot post` for their own reasons keep their own reasons and `total_rejected = False`. When matched, no override. `_coverage_state` is unchanged: `Ready` only for `balance_chain` + `balance_check == "ok"`; `mismatch` → `Needs a check`; everything else → `Unverified`.
- `recompute_statement_total(data, file_index) -> bool | None`: recompute `rows_sum`, `complete`, `matched` over the current non-dropped rows with the same rule and the same reasons; update `file.rows_total`, `file.statement_total_ok`. When matched: every row of the file with `total_rejected` — including a dropped one — takes `_coverage_state(row.tx, file)` (normally `Unverified`; `Needs a check` if the row also carries a balance mismatch), `total_rejected = False`, reasons cleared; a dropped row stays `dropped = True` and unchecked, so ticking it back on is possible and triggers another recompute. When not matched: every currently postable row of the file (`Ready`, `Unverified`, `Needs a check`, not dropped, not `Already imported`/`Possible match`) becomes `Cannot post` with the current total reason and `total_rejected = True` — including a row whose own-rule failure an edit just fixed and every row of a previously matched file. Rows whose own rules failed stay `Cannot post` with their own reasons and `total_rejected = False`; dropped, `Already imported` and `Possible match` rows are untouched in this branch (a dropped row keeps its state; it is not posted and is excluded from the sum). Returns the match state.
- `post_worksheet_rows`: build `to_post` first (as today, filtering on state); then, for each `statement_total` file that has accepted rows in `to_post`, call `recompute_statement_total(data, file_index)`; if it returns `False`, append one `_refusal(row, date_value, description, total_reason)` per accepted row of that file to `refused` and `continue` without calling `lines_for_posting`/`record_transaction`; other files' rows proceed unchanged. The data mutation is intended (it is the same recompute the dialog uses); the post guard is a backstop because the dialog already refuses a mismatched file.
- `apply_amount_edit` unchanged (an amount edit clears `balance_check` on the edited row; the total recompute handles the file check).

#### 10. `import_worksheet_dialog.py` (modify, 2b-1: total coverage, recompute on every drop/restore)

- `coverage_text(data)`:
  - all files `balance_chain`: unchanged aggregate (`"Balance check passed for all {n} rows."` / `"Balance check passed for {proven} of {n} rows."`) and per-file clauses.
  - all files `none`: `"No independent balance check; rows are postable but unverified."` (per-file clause `"{file}: no independent balance check"` when there is more than one file).
  - all files `statement_total`: all matched → `"Statement total matched all {n} rows. The total checks the sum only; rows are unverified."`; some unmatched → `"Statement total did not match the rows read; nothing from the affected file can be posted."` when every unmatched file is `complete`, else `"Statement total could not be checked because a row could not be read; nothing from the affected file can be posted."`; per-file clauses when more than one file: matched → `"{file}: statement total matched all {n} rows (sum only; rows are unverified)"`; unmatched complete → `"{file}: statement total did not match the rows read (printed {total}, rows sum to {sum})"` (using `record.declared_total` and `record.rows_total`); unmatched incomplete → `"{file}: statement total could not be checked (a row could not be read)"`.
  - mixed oracles: no aggregate line; per-file clauses as above (balance_chain, statement_total matched/unmatched, none).
  - `{n}` is the non-dropped row count; the sentence is about the rows read, not postable rows.
- A helper `_apply_total_recompute()` recomputes **every** `statement_total` file in `data.files`; for every row whose state changed it sets `_checked[key] = (row.state in (READY, UNVERIFIED) and not row.dropped)` (assignment, so a row that became `Cannot post` is unchecked). It is called from `_on_edit` (after `validate_after_edit`), `_on_drop` (after toggling `dropped`), `_on_item_changed`'s restore branch and `_on_select_all_toggled`; the table and labels refresh afterwards. In `_on_item_changed`'s restore branch the recompute runs **before** the `state_item.setText` write and the `_checked` sync, so a row that becomes `Cannot post` after a dropped row is ticked back on shows `Cannot post` with the total reason immediately and is unchecked.
- `_row_editable`/`_row_droppable` already allow `Cannot post` rows; no change.
- `_census_line`/`census_text` unchanged; the candidate count for positional/template files is the producer's line-shape count (see Risks and the run-log note).

#### 11. `config.py` and packaging (modify, 2b-1)

- `config.py` (`import sys` is already present at line 19): add `APP_ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))`; `def statement_templates_dir(app_root=None) -> Path`: `root = Path(app_root) if app_root is not None else Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))`; return `root / "statement_template_data" / "shipped"`; `SHIPPED_STATEMENT_TEMPLATES_DIR = statement_templates_dir(APP_ROOT)`. No new user data directory.
- `packaging/cognifinance.spec`: add `(str(REPO_ROOT / "statement_template_data"), "statement_template_data")` to `datas`; update the spec's resource-path note (its "no `sys._MEIPASS` helper is required" sentence becomes stale once `config.py` resolves the frozen path) to say the bundled copy is resolved through `config.SHIPPED_STATEMENT_TEMPLATES_DIR`.
- `packaging/tools/verify_dist.py`: add `import json`; add an exact check (not the tax check's style — the tax check is a count plus one named file): the bundled `statement_template_data/shipped` directory contains exactly the seven expected file names (`cibc_credit_card.json`, `tangerine_bank.json`, `tangerine_credit_card.json`, `cr_dr_bank.json`, `european_comma_bank.json`, `generic_bank_columns.json`, `generic_credit_card_columns.json`) and each parses as JSON.

#### 12. `pdf_import.py` (modify, 2b-2 only)

- `PdfWorksheetThread.__init__`: when `row_source is None`, build `AutoRowSource(parser=lambda path, ledger, bank=None, statement_type="auto": parse_statement_to_transactions(path, ledger, bank=bank, statement_type=statement_type))` instead of `_default_row_source()` (two lines: import `AutoRowSource` and change this default). `_default_row_source()` and `PDFImportThread` keep the deterministic default unchanged. No other change.

#### 13. Copy strings (canonical)

User-visible (exact, used identically in code, CUJs, tests and manual checks):

- Unresolved layout: `"Unrecognised statement layout. The PDF was not imported."`
- No text layer: `"This PDF has no readable text; it may be a scanned image. Nothing was imported."`
- Currency guard row reason: `"This statement is in {stmt}, but the ledger's base currency is {base}. Posting would label the amounts with the wrong currency."`
- Total mismatch row reason: `"Statement total does not match the rows read: printed {total}, rows sum to {sum}."`
- Total uncheckable reason: `"Statement total could not be checked: a row could not be read."`
- Coverage and census sentences as in Component 10 (rows) and unchanged from Slice 1 (census).

Internal only (never shown to the user; used by producers and mapped by `AutoRowSource`): `"Layout could not be resolved"` (positional, `LAYOUT_UNRESOLVED`), `"No template matched this statement"` (template, `LAYOUT_UNRESOLVED`). The no-text message is both the producer's raise and the user message when it reaches the dialog. The four `parser_integration` messages are user-visible only through the compatibility `PDFImportThread`. The file-error copy names the cause and the consequence; there is no in-app next step for a scanned PDF because OCR is not supported, and the guide says to use a text-based PDF. CLI refusals for in-repo private paths are listed in Component 2.

#### 14. Failure taxonomy

**Row and pair codes** (closed): `MISSED_ROW` (with cause), `EXTRA_ROW`, `DATE_MISMATCH`, `AMOUNT_MISMATCH`, `AMOUNT_SIGN`, `DESCRIPTION_MISMATCH`, `DESCRIPTION_TRUNCATED`, `DIRECTION_MISMATCH`, `CONTRA_MISMATCH`, `CURRENCY_MISMATCH`.

**Document codes** (closed): `UNSUPPORTED_FORMAT`, `LAYOUT_UNRESOLVED`, `NO_TEXT_LAYER`, `PARSE_ERROR`, `CENSUS_MISMATCH`, `ORACLE_MISMATCH`, `CURRENCY_MISMATCH`.

**Causes for `MISSED_ROW`** (closed): `WRAPPED_DESCRIPTION`, `DATE_FORMAT`, `AMOUNT_FORMAT`, `UNSUPPORTED_CREDIT_ROW`, `UNMATCHED_LINES`, `NO_ROWS`, `OTHER`.

**Assignment rules:**

- Document code = `FileRecord.failure_code` when present (`UNSUPPORTED_FORMAT`, `LAYOUT_UNRESOLVED`, `NO_TEXT_LAYER` from `UnsupportedStatementError.code`; `PARSE_ERROR` for any other exception). An abstained document produces only its document code and no per-row codes; it is excluded from `recall`, `row_accuracy` and `silent_wrong_rate` denominators.
- `CENSUS_MISMATCH`: the record reports `rows_on_document` and it differs from the label's `expected_candidates`, or `rows_on_document < rows_parsed`. A missing reported count is `census_unknown`, not a mismatch.
- `ORACLE_MISMATCH`: an attempted document that returned at least one row and whose reported oracle differs from the label's `oracle`.
- `CURRENCY_MISMATCH`: on any extracted row whose `statement_currency` differs from the document's labelled `currency` (row code); the summary counts it as a document code too when it occurs.
- Pair field codes: `date_ok` false → `DATE_MISMATCH`; `amount_ok` false → `AMOUNT_SIGN` when `abs` values match, else `AMOUNT_MISMATCH`; `description_ok` false → `DESCRIPTION_TRUNCATED` when one normalized description is a proper prefix of the other, else `DESCRIPTION_MISMATCH`; `direction_ok` false → `DIRECTION_MISMATCH`; `contra_ok` false → `CONTRA_MISMATCH`.
- `MISSED_ROW` cause: from `data.skipped_lines` filtered to the file, by the code mapping in Component 2; no skipped lines and no rows → `NO_ROWS`; nothing else → `OTHER`.
- `silent` is a flag, not a code: a wrong pair or `EXTRA_ROW` is silent when its extracted row is default-postable. `OTHER` is the fallback and is asserted never to appear on the synthetic corpus.

#### 15. Tests and seams

- `test/test_statement_corpus.py` (2a): schema validation (valid synthetic corpus; missing manifest key; bad date; bad amount; description over 80 characters; duplicate id; wrong `truth_rows`; sha mismatch; unknown oracle; unknown direction); generator determinism (two generations → identical manifest, labels and PDF bytes); the sixteen expected ids/tags/outcomes and the 400/397 row totals; labels match specs; every truth description at most 80 characters; no parser-attempted row description triggers the parsers' substring filters (a table-driven check against the Component 1 rules); every PDF opens in pdfplumber and the scanned one has no text; `corpus_digest` stable; a repository guard that no `manifest.json` with a `corpus_id` and no `labels/*.json` exist inside the repo.
- `test/test_statement_eval.py` (2a; 2b-1 adds the aggregate and compensating-error tests): matching cases with an explicit expected pairing (four passes, tie-break order; date-only error; amount-sign error; truncated description; extra; missed); metric formulas (perfect producer → recall 1, precision 1, row_accuracy 1, silent-wrong 0; a wrong `Ready` row → silent-wrong 1; a wrong `Needs a check`/`Cannot post` row → flagged, not silent; an extra default-postable row → silent; zero denominators → null; `silent_wrong_rate` may exceed 1 with extras); a scripted producer with wrong rows that are default-postable `Unverified` → silent-wrong counted; taxonomy codes/causes from structured fields (including an uncoded skipped line → `UNMATCHED_LINES`); no message-substring classification; the real throwaway ledger runs `prepare_worksheet` with no `FileRecord.error` for a one-row producer; report JSON/Markdown shape, `bar` block and deterministic ordering (with `latency_ms`/`peak_python_mb` normalised); `--validate-corpus`; CLI exit codes; refusal of in-repo non-synthetic corpus/report paths and in-repo `--write-fixtures`; `templates_digest`; the `deterministic` baseline on the synthetic corpus: attempted 6, 18 label rows, 15 extracted rows, 15 paired, 13 correct, `recall = 0.833`, `precision = 1.0`, `row_accuracy = 0.722`, `silent_wrong_rows = 2`, `silent_wrong_docs = 2` (`DESCRIPTION_TRUNCATED` ×2: `cibc_credit_wrapped`, `tangerine_bank_wrapped`), `abstention_ok = 2`, `abstention_unexpected = 8`, `abstention_missing = 0`, `UNSUPPORTED_FORMAT` ×10, `MISSED_ROW` ×3 with cause `UNMATCHED_LINES` on `generic_credit_card_cibc_payee`, `oracle_checked = 5`, `oracle_mismatch = 1` (`tangerine_credit_total`), `census_ok = 2`, `census_unknown = 4`, `census_mismatch = 0`, states `Ready` 6, `Unverified` 9, `Cannot post` 0; no Qt import.
- `test/test_statement_eval.py` (2b-1 additions): the aggregate tuples for `template`, `positional` and `auto` (attempted 14; 397 label/extracted/paired/correct; recall/precision/row_accuracy 1.0; `row_accuracy_min_doc` 1.0; `silent_wrong_rows`/`silent_wrong_docs` 0; `abstention_ok` 2; `abstention_unexpected`/`abstention_missing` 0; `census_ok` 14 (13 for auto), `census_unknown` 0 (1 for auto), `census_mismatch` 0; `oracle_checked` 14, `oracle_mismatch` 0; `failure_counts` `LAYOUT_UNRESOLVED` 1, `NO_TEXT_LAYER` 1; `state_counts` `Ready` 376, `Unverified` 18, `Cannot post` 3; `bar.producers.*.pass` true, `bar.pass` true); the compensating-error producer: a producer reporting `oracle="statement_total"` and a matching `declared_total`, with two rows off by +10.00 / −10.00 so their sum equals the declared total → rows are default-postable `Unverified`, both wrong pairs are counted as `silent_wrong_rows = 2`, no row `Ready`; `bar.pass` null when only producers outside `applies_to` are registered.
- `test/test_positional_extract.py` (2b-1): line clustering (including the jittered fixture); header/column detection with and without a template (longest-token-first: `Post date` vs `date`; the CIBC title's "Credit" does not create a column; `sign_rule == credit_card_charges` on `cibc_credit_clean`); boilerplate recognition per page and the title area; wrapped description joining across a page break (the `generic_bank_multipage` rule); candidate count independent of date parsing (an unparseable-date row is a candidate and a shortfall; the `cibc_credit_wrapped` continuation is not a candidate, 3 candidates for 3 rows); `parse_amount` (comma decimal, dot thousands, parentheses, CR/DR, currency symbols, minus, unparseable); `parse_date` (all formats, year-less raw text, `%d-%b-%Y`, unparseable); sign rules (`balance_chain` ok/mismatch/unverified; `cr_dr`; `credit_card_charges`; a credit row → `UNSUPPORTED_CREDIT_ROW` shortfall); `statement_total` matched/mismatch/ambiguous-total→none; account-type, sign-rule and currency inference and abstention (the EUR marker; conflicting markers; `$`→CAD; explicit `statement_type` forwarded to `extract_statement`); `read_text_sample` empty ⇔ no words; per-document extraction expectations for `template` and `positional`: every expected-rows document parsed with the expected states (Ready/Unverified/Cannot post), `headerless_ambiguous` → `LAYOUT_UNRESOLVED`, `scanned_empty` → `NO_TEXT_LAYER`, `generic_credit_card_mismatch` → rows `Cannot post` with the total reason, `tangerine_credit_total` rows `Unverified`; `raw_rows_to_import_lines` reuse and the `RowSource` contract; the EUR document's rows carry `statement_currency="EUR"`; the CAD-ledger EUR check: the same EUR rows through a CAD-based throwaway ledger with `TemplateRowSource` → rows `Cannot post` with the currency-guard message.
- `test/test_statement_templates.py` (2b-1): template schema validation (all seven shipped files load and validate; unknown key, bad enum, `required` not in `columns`, `required`/`forbidden` overlap, invalid `strptime` format each raise `TemplateError` on an explicit directory); longest-token header matching; match order and filters (`bank=None` no filter finds `cibc_credit_card`/`tangerine_bank`/`tangerine_credit_card`; `bank="cibc"` skips named others; `cr_dr_bank` does not match a `Date Description Amount Balance` header; `generic_credit_card_columns` does not match the CIBC sample); `config.statement_templates_dir(tmp_path)` and the `sys._MEIPASS` branch; `load_templates()` from a monkeypatched `config.SHIPPED_STATEMENT_TEMPLATES_DIR` with seven copied files loads seven; an invalid file in the shipped directory is skipped with a warning (and a missing directory returns `[]`) while an explicit directory raises `TemplateError`; the `packaging/cognifinance.spec` text contains the `statement_template_data` `datas` entry and the updated resource-path note; the `verify_dist` seven-name/JSON check on a temporary fake `_internal/statement_template_data/shipped` (seven good files pass; six files fail; a malformed JSON fails) — import/run that check as a function.
- `test/test_auto_row_source.py` (2b-1): deterministic accepted for clean CIBC/Tangerine (template/positional not called); escalation on zero rows (the `generic_credit_card_cibc_payee` decoy and a fake zero-row parser), on skipped lines (wrapped CIBC/Tangerine → template rows with joined descriptions; a Tangerine credit-card total line → template rows with the total), on a census shortfall/over-count (fake deterministic parser); non-unsupported exceptions propagate; all-abstain raises `UnsupportedStatementError` with the canonical message and code; scanned-with-bank-selected raises `NO_TEXT_LAYER`; template/positional zero rows on a text PDF → canonical `LAYOUT_UNRESOLVED`; `match_template` with `bank=None` finds the CIBC/Tangerine templates on the wrapped fixtures (Auto Detect path), and with `bank="cibc"`/`"tangerine"` too; `UnsupportedStatementError` is a `ValueError` and the four `parser_integration` sites raise it with unchanged messages; `PdfWorksheetThread` default row source is still the deterministic parser in 2b-1; `DeterministicRowSource.producer_name` and the `AutoRowSource` diagnostics copy (`producer: "deterministic"`).
- `test/test_worksheet.py`, `test/test_import_worksheet_dialog.py` (modify, 2a and 2b-1): 2a — `failure_code` is `UNSUPPORTED_FORMAT` for an `UnsupportedStatementError` and `PARSE_ERROR` for a `RuntimeError`; 2b-1 — `statement_total` matched → rows `Unverified`, no `Ready`, coverage sentence, `rows_total`/`statement_total_ok`; mismatch → every postable row `Cannot post` with the total reason, zero postable, coverage sentence; edit one row to make the sum match → rows `Unverified` and checked; edit/drop in a previously matched file so the sum no longer matches → all postable rows `Cannot post` (not only previously flagged rows); drop a row so the remaining sum matches → `Unverified`; tick a dropped row back on and Select all un-drop that break the sum → recompute runs and rows become `Cannot post`; two-file Select all recomputes both files; a dropped `total_rejected` row becomes `Unverified` (still dropped, unchecked) when a drop makes the sum match, and can be ticked back on; `recompute_statement_total` leaves own-rule failures, `Already imported`/`Possible match` rows alone; post guard refuses a stale accepted set and `PostSummary.refused` carries the total reason; `post_worksheet_rows` never posts a mismatched total file; new `none` sentence and per-file clause; existing balance-chain/none cases updated only for the changed `none` sentence; a CAD-ledger EUR row shows `Cannot post` with the currency-guard reason; a CAD statement on a USD-base ledger shows `Cannot post` with the guard reason; four `prepare_worksheet` unit cases with a scripted row source: `producer` falling back to `producer_name`, `oracle=="statement_total"` with no `declared_total` → `"none"`, an unreadable amount under a total → `"Statement total could not be checked: a row could not be read."`, and a matched total row with a balance mismatch → `Needs a check` on recompute.
- `test/test_import_rules_base_currency.py` (Create, 2b-1): `lines_for_posting` base-currency guard; `preflight_row` reason; existing foreign-account rule unchanged; CAD statement through a CAD ledger unchanged; CAD statement through a USD-base ledger refused.
- `test/test_parser_integration.py` (modify, 2a and 2b-1): 2a — skipped-line entries carry the codes in the Component 7 table (all ten sites); `UnsupportedStatementError` raised with `.code == "UNSUPPORTED_FORMAT"`; 2b-1 — `statement_currency` passthrough on a raw row; the log line at DEBUG (a `caplog` check that the `[RULE ENGINE DEBUG]` record is not emitted at INFO).
- `test/test_parser_census.py`: unchanged; run in the focused commands (skipped-line `code` is additive).
- `test/test_pdf_import_ids.py`, `test/test_p1_import_correctness.py`, `test/test_row_source.py`, `test/test_import_run_log.py`, `test/test_import_manager_pdf_worksheet.py`: unchanged; verified by the gates and the focused commands (`test_row_source.py`'s identity assertion and `test_p1_import_correctness.py`'s exploded-parser RuntimeError case are the two seams the changes must keep green).
- New test modules import PySide6 directly (installed dependency) and add no import-time skip (`test_gate_integrity.py` pins the `allow_module_level=True` allowlist). A session-scoped fixture that generates the synthetic corpus once (`tmp_path_factory`) is recommended so the 350-row document is generated and reparsed once per run.
- Manual checks: `python statement_eval.py --synthetic`; `--write-fixtures <tmpdir>` then `--corpus <tmpdir>` gives the same numbers; import generated `generic_bank_columns.pdf` and `generic_credit_card_columns.pdf` through the app after 2b-2 (CUJ 3–5); import `headerless_ambiguous.pdf` and `scanned_empty.pdf` (CUJ 6–7); import `cibc_credit_wrapped.pdf` under Auto Detect and with CIBC selected (CUJ 8); import `cibc_credit_clean.pdf` (CUJ 9); import `tangerine_credit_total.pdf` (total check on the Tangerine credit-card format); import a EUR PDF against a CAD-base ledger (CUJ 11); re-import the same generic PDF (already imported); `--validate-corpus` on a hand-made small real-format corpus.

## Alternatives Considered

### Alternative A: Build the positional extractor first, add measurement later

-   **Pros**: faster to a new importer; no harness work up front.
-   **Cons**: the earlier generic deterministic importer was built without a corpus, baseline or silent-wrong metric and failed; templates would again be tuned on hand-written fragments; a layout change could not be shown to fix anything.
-   **Reason for Rejection**: measurement is the prerequisite that keeps the second attempt from repeating the first; 2a is implemented and reviewed first.

### Alternative B: Real labelled corpus first, harness second

-   **Pros**: the numbers would be about real statements immediately.
-   **Cons**: real statements are not in the repository, are PII, and need labelling and redaction before use; the harness and schema would be designed around a handful of documents; nothing would be testable in CI.
-   **Reason for Rejection**: the corpus format accepts real statements (`--corpus`), and the harness is built and tested against synthetic documents now; labelling the private corpus is the owner hand-off defined in Verification (D15), and the real-corpus decision rule is stated there.

### Alternative C: Templates only, no positional engine

-   **Pros**: small, deterministic; one file per layout to review.
-   **Cons**: every new layout needs a hand-written template; the earlier hand-written per-bank regex approach failed in the same way; the brief asks for positional extraction as the substrate under the templates.
-   **Reason for Rejection**: templates are per-layout hints on top of a coordinate-based engine; the chain tries both and the harness measures each.

### Alternative D: Positional engine only, no templates

-   **Pros**: fewer files; one generic producer.
-   **Cons**: header synonyms, date formats, amount styles and sign rules vary by bank/locale; without declarative hints the engine either guesses (silent-wrong risk) or abstains too often; the brief asks for "positional extraction and first templates".
-   **Reason for Rejection**: geometry and parsing belong in the engine; short per-layout hints belong in data.

### Alternative E: Add the local model in this slice

-   **Pros**: the model is the general path for arbitrary layouts; the harness would measure it alongside the deterministic producers.
-   **Cons**: weights, runtime, child process, kill switch, licence manifests and a hardware budget are Slice 3; launching a model before the measurement substrate and the review surface are settled repeats the brief's warning.
-   **Reason for Rejection**: Slice 3 by the brief's staging; the harness takes a model row source as another producer without redesign.

### Alternative F: OCR for scanned/image-only PDFs

-   **Pros**: covers the scanned-document case in the product correction.
-   **Cons**: a new dependency and an OCR accuracy surface the harness does not measure; the brief's Slice 2 scope (lines 258–259) excludes OCR.
-   **Reason for Rejection**: a text-less PDF is measured as an abstention (`NO_TEXT_LAYER`); OCR or the model can be added as a producer later.

### Alternative G: Replace the CIBC/Tangerine parsers with templates/positional now

-   **Pros**: one extraction path; less code to keep.
-   **Cons**: the two parsers are the only producers with pinned tests; replacing them before the new producers have measurements would change current import behaviour with no evidence.
-   **Reason for Rejection**: the deterministic parsers stay first; the CIBC/Tangerine templates exist so the chain can recover skipped-line shortfalls (wrapped descriptions, a total line) on those formats, and clean files still use the parsers.

### Alternative H: Keep the real corpus (or the generated synthetic corpus) in the repository

-   **Pros**: one place for everything; CI can run against it.
-   **Cons**: real statements are PII; generated PDFs are build artifacts whose bytes depend on the reportlab version; committing either risks accidental disclosure and makes the digest/comparability story harder.
-   **Reason for Rejection**: the synthetic corpus is generated into a temp directory from committed specs; the private real corpus lives outside the repo and is refused in-repo for non-synthetic documents.

### Alternative I: Treat a matching whole-file total as per-row proof (`Ready`)

-   **Pros**: a matching total would turn every credit-card row `Ready`; the coverage line would report a match.
-   **Cons**: a sum proves only the sum; two compensating errors (a mis-read amount and an opposite error, or a transposed pair) still sum to the total and every row would be default-selected as proven; editing one row would leave the other rows `Ready` against a sum that no longer holds; `Ready` would acquire a second meaning.
-   **Reason for Rejection**: rows stay `Unverified`; the total is a file-level check; a mismatch refuses the file (`Cannot post`); the sum is recomputed on every edit/drop/un-drop; the harness counts aggregate-consistent wrong rows as silent-wrong (tested with a compensating-error producer in 2b-1). `Ready` keeps one meaning.

### Alternative J: An in-memory `EvaluationLedger` stub instead of the real ledger

-   **Pros**: faster per document; no database file.
-   **Cons**: a stub drifts from the contract `prepare_worksheet` actually calls (it needs `ledger.transactions` for the matcher and `_imported_id_exists` for every id); the first draft's stub omitted both, which would have turned every document into `PARSE_ERROR` while its own test passed; the Slice 1 tests already build a real `GeneralLedger` on a temporary path per test.
-   **Reason for Rejection**: the harness uses a throwaway real `GeneralLedger` per document; it is the same code path as the app, cannot drift, and its cost is acceptable for sixteen documents.

### Alternative K: Match rows only by the exact (date, description, amount) tuple

-   **Pros**: one exact tuple match per row; no similarity thresholds.
-   **Cons**: a single wrong field becomes both a miss and an extra, so the taxonomy cannot say whether the date, the amount or the description was wrong.
-   **Reason for Rejection**: the documented four-pass pairing lets a paired row carry field-level codes while misses and extras stay separate; pairing and field accuracy are reported as different metrics.

### Alternative L: Put the harness under `test/` only

-   **Pros**: no new root modules; tests import it directly.
-   **Cons**: the harness is a tool the owner runs on a private corpus from the command line without pytest; `test/` helpers are not the product; the corpus generator and templates need stable import paths.
-   **Reason for Rejection**: `statement_corpus.py`, `statement_eval.py`, `statement_templates.py` and `positional_extract.py` are root modules with `test/` suites and a CLI.

### Alternative M: Probe with `pdfplumber.extract_table()` instead of writing the positional engine

-   **Pros**: a few dozen lines over the installed pdfplumber; evidence on whether `extract_table` recovers the two clean generic layouts.
-   **Cons**: `extract_table` handles ruled tables or relies on a text strategy that is itself header/column heuristics; the corpus layouts are borderless with wrapped rows, a running balance, CR/DR suffixes and credit-card totals, none of which a table dump resolves; no candidate count, sign rules or validation come with it.
-   **Reason for Rejection**: before the engine is written, the 2b-1 card runs a one-off `extract_table` probe on the two clean generic layouts and records the result in its report; if the probe extracts both clean generic layouts correctly with less code, the design is revised before the engine is built. It is not adopted as the engine up front because the missing pieces (census, wrapped lines, sign, validation) are the substance of the slice.

### Alternative N: Stop at 2a (measurement only, no producer)

-   **Pros**: strictly additive; zero product risk; adds a measured baseline without touching the default path.
-   **Cons**: the brief's Slice 2 includes positional extraction and first templates; the harness alone adds no import coverage; the producer can be built and measured behind the existing seam without touching the default path.
-   **Reason for Rejection**: 2b-1 builds the producers behind the seam and measures them; 2b-2 (the default flip) is only written when the bar is met. If the bar is missed, stopping before 2b-2 is the documented fallback.

## Non-Functional Requirements

-   **Privacy and security.** No real statement, generated PDF, label or report is committed to the repository; a non-synthetic corpus, or a report path for it inside the project root, is refused (resolved paths); `--write-fixtures` and any synthetic corpus directory inside the project root are refused; reports for the synthetic corpus may be written anywhere (attached to the card, not committed); reports omit row text unless `--show-examples` is given; the rule-engine description log line moves to DEBUG and the harness sets the `parser_integration` logger to WARNING only for the duration of a run (saved and restored); the throwaway evaluation ledgers live in temporary directories and are deleted; no network access.
-   **Performance.** The synthetic corpus of sixteen documents (397 label rows on the fourteen attempted documents; 400 truth rows in total, one 350-row ten-page document) runs in seconds on the development machine. Budget for the large document: `prepare_worksheet` under 20 s wall time and under 250 MB Python peak memory (reported, not a pytest assertion; a sanity test asserts 350 rows parsed). The fallback path opens the PDF up to four times (deterministic parser, text sample, extraction, and the deterministic parser's own sample); single-open optimisation is a Future Improvement. The gate suite grows by the new tests and the synthetic harness run; a session-scoped fixture that generates the corpus once is recommended.
-   **Determinism.** Two generations of the synthetic corpus produce identical manifest, labels and PDF bytes with reportlab 5.0.1; report ordering is fixed; no timestamps in the JSON; the report header carries the corpus digest, template digest and tool versions; "deterministic" excludes the per-run `latency_ms` and `peak_python_mb` (tests normalise those two fields). Corpus comparability depends on the pinned reportlab 5.0.1 (R12).
-   **Compatibility.** `UnsupportedStatementError` subclasses `ValueError`, so existing `except ValueError` callers keep working; the four messages are unchanged; `PDFImportThread` keeps the deterministic parser and `_default_row_source()` is untouched; `import_run_log` is unchanged (v1, same `files` shape); new `FileRecord`/`StagedRow` fields are appended with defaults so existing positional constructions keep working; no ledger schema change; no database migration.
-   **Rollback.** Revert the touched files; 2b-2 is a two-line default change in `PdfWorksheetThread.__init__` (see Verification Plan → Rollback).
-   **Readability of the new copy.** The new coverage, total-mismatch, currency-guard and file-error sentences use plain words and name the cause and consequence; the 900x600 worksheet must show the longer statement-total sentence without clipping (manual check listed under Verification Plan → Manual checks); the report includes a short "how to read" note.
-   **Offline.** The harness, engine and templates make no network call.

## Risks and Limits

-   **R1 — Synthetic corpus validity.** The sixteen documents are drawn by the same team that writes the engine, on fixed geometry; passing the bar is a regression and self-consistency gate, not evidence about real statements. The real-corpus report is the only evidence of generalisation; until it exists, the app default may be enabled (2b-2) only against the stated bar and with this limit recorded.
-   **R2 — The earlier failure is not proven answered.** Word coordinates, header anchoring, locale parsing, abstention and measurement address the listed structural causes, but only real-document numbers can show the fix is sufficient; the brief's position that templates are an optimisation for high-volume formats, not a commercial answer for arbitrary PDFs, stands. The real-corpus hand-off (D15, Verification) is the step that supplies those numbers.
-   **R3 — Whole-file total weakness.** A sum proves only the sum: compensating errors pass the total check. Rows stay `Unverified`, the coverage sentence says the check is sum-only, and the harness counts aggregate-consistent wrong rows as silent-wrong; a file whose total does not reconcile is refused entirely. Credit cards still have no independent per-row check (the brief's sense of "per-row oracle"), and nothing in this slice creates one.
-   **R4 — Credit-card credits and payments are unsupported.** A non-positive (credit/payment) amount on a credit-card layout is recorded in `skipped_lines` as `UNSUPPORTED_CREDIT_ROW`, counted as a candidate, and not posted; the worksheet then shows a shortfall. No synthetic document contains such a row; the limit is stated in the guide.
-   **R5 — Layout limits.** Header detection covers the first 15 non-empty lines; line clustering is anchored on a line's first word with a 2.0 pt tolerance; column boundaries are midpoints; a continuation line is any non-boilerplate line with no date-shaped date cell and words in the description column, and boilerplate (including a page footer and the next page's title/header) does not clear the pending row, so a continuation can cross a page break; a non-row line with description-column words after a row therefore joins that row's description. Rotated or skewed text, multi-column pages, ligatures, overlaid graphics, a second header style mid-document, or a row split with its amount on another page can defeat the engine; the result is an abstention or a shortfall, not a silent partial post; no OCR.
-   **R6 — Candidate count is a producer heuristic.** The candidate predicate is independent of date and amount parsing (a row whose date or amount fails to parse is still counted), but a row with neither a date-shaped date cell nor two money-shaped tokens is invisible; the corpus label count is the only independent completeness check. In production the credit-card "row count" is this heuristic count, not an independent count; the run log's `rows_on_document` records the producer's candidate count (the Tangerine census or the positional predicate), and the harness reports `census_unknown` where a producer (CIBC, Tangerine credit card) reports none.
-   **R7 — Currency.** No FX conversion is added. A statement whose currency differs from the ledger's base currency, with no foreign account to convert through, is refused by the new `lines_for_posting` guard (row-level reason); the foreign-account rule is unchanged. This changes behaviour for a non-CAD-base ledger importing a CAD statement (previously posted as base; now refused) and for a CAD-base ledger importing a EUR statement (previously posted as CAD; now refused) — both were mislabelling. A `$`-only US statement is inferred as CAD because `$` does not distinguish CAD from USD, and the worksheet has no currency field, so it posts as CAD unless a template declares `currency: "USD"` or the statement prints an explicit `USD`/`US$` marker; the guide records this limit. Generic layouts without a marker default to CAD; the EUR fixture runs with a EUR-based throwaway ledger and asserts the stamp, and a separate check runs the EUR rows against a CAD-based ledger expecting `Cannot post`.
-   **R8 — Privacy.** The private corpus, its labels and its reports are sensitive; the digest is identifying; file names appear in logs on parser failure (use non-identifying names); labels contain descriptions and amounts; `--show-examples` is opt-in and prints row text only for the user's own terminals. Enforcement of "outside the repo" is automatic only for non-synthetic corpus/report paths; it cannot prevent a user copying a report elsewhere.
-   **R9 — Template delivery and tampering.** Templates are read-only data inside the app bundle; a user with write access to the install directory can edit them (as with any bundled file); the load validates the schema and skips invalid files, `verify_dist.py` checks the bundled seven-file set, and a missing or invalid directory degrades to positional-only. A user-editable template tier is a Future Improvement, not part of this slice.
-   **R10 — Auto-chain escalation changes some CIBC/Tangerine imports.** A clean deterministic parse is accepted only when it has no skipped lines, no shortfall or over-count and at least one row. The synthetic clean CIBC and Tangerine documents are drawn so the deterministic parser has zero skipped lines (the CIBC title and column header are one line the parser's `Trans`+`date` pattern skips; the Tangerine title/header/footer are keyword-skipped). A real CIBC/Tangerine statement with an odd skipped line now goes through the template (or, if the template yields no rows, the positional engine; only if that also yields no rows does it abstain with the canonical error rather than posting partial rows). Tangerine credit-card continuations that contain no amount are silently ignored by the existing parser (no skipped line, no census), so a wrapped Tangerine credit-card row stays truncated in both the deterministic and automatic paths until the parser reports it; the template is reached when a skipped line carries an amount (for example a `Total purchases` line, as in `tangerine_credit_total`). A statement that mentions CIBC or Tangerine as a payee and is dispatched to that parser with a statement type whose parser returns zero rows (the `generic_credit_card_cibc_payee` shape) escalates to the template; a statement dispatched to a parser that returns clean rows with no skipped lines is still treated as that bank.
-   **R11 — Credit-card "matching total" ambiguity.** When a statement prints more than one total-like line or an amount that cannot be read unambiguously, the engine reports `oracle="none"` and rows stay `Unverified`; it never guesses which total applies or manufactures a mismatch.
-   **R12 — Baseline drift.** The synthetic baseline is asserted by the gate tests; real-corpus numbers can drift when statements or templates change. Every report carries the corpus digest, template digest and tool versions, and the baseline lives in `test_statement_eval.py`, not only in a card comment. Corpus byte-comparability depends on the pinned reportlab 5.0.1; a future bump changes the corpus digest and regenerates the baseline.
-   **R13 — Performance.** The large document is ten pages / 350 rows; real statements can be 15 pages / 300–500 rows; the per-file PDF open cost (up to four opens on the fallback path) is acceptable for a single-file import but not benchmarked on real PDFs. Latency and peak memory are reported for the corpus, not as user-facing guarantees.
-   **R14 — `statement_total` changes Slice 1 behaviour.** A file with `oracle="statement_total"` now refuses every postable row on mismatch and recomputes on edit/drop/un-drop; this is reachable only through a producer that reports the oracle and is tested in the harness and focused Slice 1 tests before 2b-2 enables templates in the app.
-   **R15 — Real corpus not yet measured.** The brief's "labelled corpus of real statements" is delivered as format + guide + harness + decision rule; the labelled private corpus itself is the owner's post-slice hand-off (D15). Until it exists, R1/R2 stand and the bar is synthetic evidence only; the owner accepts that 2b-2 is gated on the synthetic bar.
-   **R16 — Description cap.** `raw_rows_to_import_lines` caps descriptions at 80 characters (existing product behaviour). Synthetic truth descriptions are at most 80 characters and labels carry the posted text; a real description longer than 80 characters is truncated before it reaches the worksheet and is labelled as posted, so the real-corpus report cannot distinguish engine truncation from the posting-layer cap. A real-corpus description that matters beyond 80 characters is a Future Improvement.

## Additional Resources

-   Local-AI plan brief: `concepts_brief_local_ai.md` — Slice 2 scope (lines 258–259); product correction (lines 109–138); "Why the early parser approach failed" (lines 140–164); abstention instead of partial posting (lines 160–164); the non-negotiables (lines 264–274: every degraded state has exactly one user-visible message; no model output in fingerprint/merchant/currency; OFX/QFX never enter extraction).
-   `AGENTS.md` — project architecture, interpreter and gates.
-   `docs/designs/prewrite_import_worksheet.md` — Slice 1 worksheet contract (`Ready` = individually proven; states; census; oracle `balance_chain`/`none`; one writer; run log; Decision 17 amended by D11).
-   `docs/statement_corpus.md` — the labelling guide and corpus schema (created in 2a).
-   `parser_integration.py` — `raw_rows_to_import_lines`, `parse_statement_to_transactions`, bank detection, the four unsupported raise sites, the ten skipped-line sites, `STATEMENT_CURRENCY` (2a: exception, codes; 2b-1: currency passthrough, DEBUG line).
-   `import_rules.py` — `normalize_statement_date`, `normalize_amount`, `lines_for_posting`, `preflight_row` (2b-1: base-currency guard).
-   `row_source.py` — `RowSource`, `DeterministicRowSource`, `ModelRowSource`, the `(rows, diagnostics)` contract (2b-1: `producer_name`).
-   `worksheet.py` — `StagedRow`, `FileRecord`, `_coverage_state`, `prepare_worksheet`, `validate_after_edit`, `apply_amount_edit`, `post_worksheet_rows`, `build_review_dict` (2a: `failure_code`; 2b-1: total fields and recompute).
-   `import_worksheet_dialog.py` — `coverage_text`, `census_text`, `_on_edit`, `_on_drop`, `_on_item_changed`, `_on_select_all_toggled` (2b-1: coverage and `_apply_total_recompute`).
-   `import_run_log.py` — `SCHEMA_VERSION`, `build_run_record` (unchanged); `import_manager.py` — `_log_files` (unchanged).
-   `reconciliation_matcher.py` — `extract_suggested_matches` (reads `ledger.transactions`).
-   `pdf_import.py` — `PdfWorksheetThread`, `_default_row_source`, `PDFImportThread`, `PdfPostThread` (2b-2: `PdfWorksheetThread.__init__` default).
-   `config.py` — `BASE_DIR` (existing); `APP_ROOT`, `statement_templates_dir`, `SHIPPED_STATEMENT_TEMPLATES_DIR` (added in 2b-1); `packaging/cognifinance.spec` — `datas` and resource-path note (2b-1); `packaging/tools/verify_dist.py` — bundle checks (2b-1); `tax_templates/` — the existing data-template precedent.
-   `requirements.txt` — pinned `reportlab==5.0.1`, `pdfplumber==0.11.10`.

## Future Improvements

-   **Real-corpus hand-off (first post-slice item):** the owner labels a private corpus per `docs/statement_corpus.md` (D15 composition: at least 20 statements covering CIBC credit card, Tangerine bank and Tangerine credit card, plus any other bank/layout the owner wants claimed; at least one wrapped description, one credit-card statement with a printed total, one multi-page statement and one scanned statement) and runs `python statement_eval.py --corpus <dir>` for all four producers; the report and decision are recorded in `docs/statement_corpus.md` against the bar; a miss triggers removal of the failing template(s) and/or reverting the 2b-2 default.
-   Local model row source (Slice 3) registered as another harness producer, measured against the same corpus and bar.
-   A held-out fixture set written by a different author; thresholds recorded from real documents.
-   OCR for scanned statements, as its own producer with its own metrics.
-   Credit-card payments/credits as proper postings (debit `Credit Card`, credit the paying account), which needs a design beyond `raw_rows_to_import_lines`.
-   FX conversion for imported foreign-currency statements; a statement-currency field in the worksheet (so a `$`-only USD statement is visible).
-   A description longer than the 80-character posting cap (raise or surface the full text).
-   A single PDF open per file on the fallback path; caching the text sample.
-   A user/community template directory under the user data directory once templates can be updated without an app release.
-   An independent per-row check for credit cards (e.g. parsing the statement's running card balance history, when printed).
-   A `table` probe producer using `pdfplumber.extract_table` kept as a measured baseline alongside the positional engine.
-   A per-file `producer` field in the run log (schema v2) when a consumer exists (run-log analysis over `producer` counts); producer identity in the worksheet per-file line.
-   Replacing the CIBC/Tangerine deterministic parsers with templates after real-corpus evidence.

## Detailed Implementation Plan

Implementation is staged in **three cards**: 2a (measurement substrate plus the
structured failure fields the baseline needs), 2b-1 (positional engine,
templates, row sources, worksheet total and currency checks; the app default is
unchanged), 2b-2 (the default change in `PdfWorksheetThread.__init__`), gated on
the 2b-1 report and the bar in Verification. Each card starts after the previous
one is reviewed and approved.

### Target Files to Create/Modify

| Card | Create | Modify |
|---|---|---|
| 2a | `statement_corpus.py`, `statement_eval.py`, `docs/statement_corpus.md`, `test/test_statement_corpus.py`, `test/test_statement_eval.py` | `parser_integration.py` (exception, codes), `worksheet.py` (`failure_code`), `test/test_parser_integration.py`, `Changelog.md` |
| 2b-1 | `statement_templates.py`, `statement_template_data/shipped/<seven files>`, `positional_extract.py`, `test/test_positional_extract.py`, `test/test_auto_row_source.py`, `test/test_statement_templates.py`, `test/test_import_rules_base_currency.py` | `parser_integration.py` (currency, DEBUG), `import_rules.py`, `row_source.py`, `worksheet.py`, `import_worksheet_dialog.py`, `config.py`, `packaging/cognifinance.spec`, `packaging/tools/verify_dist.py`, `statement_eval.py`, `test/test_statement_eval.py`, `test/test_worksheet.py`, `test/test_import_worksheet_dialog.py`, `test/test_parser_integration.py`, `Changelog.md` |
| 2b-2 | (none) | `pdf_import.py`, `test/test_auto_row_source.py`, `Changelog.md` |

### Phasing and checkpoints

- **2a:** items 1–2 first (corpus, harness), then items 3–7 (guide, changelog,
  parser exception/codes, worksheet `failure_code`, tests). Checkpoint after
  item 2: `test_statement_corpus.py` + `test_statement_eval.py` green with the
  baseline numbers. Checkpoint after item 5/6: the pinned suites
  `test_parser_integration.py`, `test_parser_census.py`, `test_worksheet.py`,
  `test_import_worksheet_dialog.py`, `test_import_run_log.py`,
  `test_row_source.py`, `test_p1_import_correctness.py`, `test_pdf_import_ids.py`
  green, then the focused 2a command and both gates.
- **2b-1:** items 8–13 (the Slice 1 code changes: templates/data,
  parser_integration/import_rules, row_source, worksheet, dialog,
  config/packaging) first; checkpoint on the pinned suites
  (`test_worksheet.py`, `test_import_worksheet_dialog.py`,
  `test_import_rules_base_currency.py`, `test_parser_integration.py`,
  `test_parser_census.py`, `test_row_source.py`, `test_pdf_import_ids.py`,
  `test_p1_import_correctness.py`, `test_import_run_log.py`,
  `test_import_manager_pdf_worksheet.py`) before building the engine; then item 14
  (`positional_extract.py`), item 15 (`statement_eval.py`), the new tests and
  the focused 2b-1 command, the harness report, then both gates.
- **2b-2:** item 19 only, after the owner approves the 2b-1 report; focused
  command, manual checks, both gates.

### 2a — measurement substrate and structured failure fields

#### 1. `statement_corpus.py` (Create, 2a, Qt-free)

-   **Type / Scope**: corpus schema, validation, digest, synthetic generator (sixteen specs; 400 truth rows; 397 label rows on the fourteen expected-rows documents).
-   **Proposed Changes**: the module, dataclasses, `validate_corpus`, `load_corpus`, `corpus_digest`, `generate_synthetic_corpus` and `SYNTHETIC_SPECS` exactly as in Component 1, including the description-length and parser-attempted-row rules; deterministic reportlab output; no committed PDFs or labels.

#### 2. `statement_eval.py` (Create, 2a, Qt-free; 2b-1 registers the new producers)

-   **Type / Scope**: throwaway-ledger factory, matching, metrics, taxonomy, report, bar block, CLI with `PROJECT_ROOT` refusals.
-   **Proposed Changes**: as in Component 2. 2a registers `deterministic` only; `templates_digest` is `""` until 2b-1; the `bar` block has `producers: {}` and `pass: null`; `--write-fixtures`, `--validate-corpus`, `--synthetic`, `--corpus`, `--json`, `--md`, `--show-examples`, `--producer`; exit codes 0/2/3; the logger save/restore.

#### 3. `docs/statement_corpus.md` (Create, 2a)

-   **Type / Scope**: labelling guide and privacy rules (including the 80-character description rule, the parser-attempted-row rules, and the D15 hand-off composition and decision record).
-   **Proposed Changes**: as in Component 3.

#### 4. `parser_integration.py` (Modify, 2a)

-   **Type / Scope**: structured failure fields only; no parsing change.
-   **Proposed Changes**: `UnsupportedStatementError(ValueError)` with `.code` (default `"UNSUPPORTED_FORMAT"`); the four raise sites use `code="UNSUPPORTED_FORMAT"` with unchanged messages; `"code"` on all ten `skipped.append(...)` sites per the Component 7 table; reasons and messages unchanged.

#### 5. `worksheet.py` (Modify, 2a)

-   **Type / Scope**: `FileRecord.failure_code` and the exception classification.
-   **Proposed Changes**: `from parser_integration import UnsupportedStatementError`; `FileRecord` gains `failure_code: str | None = None` appended after `oracle`; the per-file exception branch sets `failure_code = error.code if isinstance(error, UnsupportedStatementError) else "PARSE_ERROR"`; the success branch leaves it `None`; existing positional `FileRecord` constructions keep working.

#### 6. `Changelog.md` (Modify, 2a)

-   **Type / Scope**: release notes.
-   **Proposed Changes**: `[Unreleased]` subsection "Statement measurement harness and synthetic corpus".

#### 7. Tests (Create/modify, 2a)

-   **Create**: `test/test_statement_corpus.py`, `test/test_statement_eval.py` as in Tests and seams (the deterministic baseline numbers and the description/keyword rules; the matching, metric, taxonomy, report, bar, CLI and path-refusal tests).
-   **Modify**: `test/test_parser_integration.py` (skipped codes for all ten sites; `UnsupportedStatementError.code`).
-   **Unchanged and run**: `test_parser_census.py`, `test_worksheet.py`, `test_import_worksheet_dialog.py`, `test_import_run_log.py`, `test_row_source.py`, `test_p1_import_correctness.py`, `test_pdf_import_ids.py`.

### 2b-1 — positional extraction, templates, chain, worksheet total and currency checks

#### 8. `statement_templates.py` (Create, 2b-1, Qt-free) and `statement_template_data/shipped/*.json` (Create, 2b-1; seven files)

-   **Type / Scope**: template schema, loader, validator, matcher; seven shipped files `cibc_credit_card.json`, `tangerine_bank.json`, `tangerine_credit_card.json`, `cr_dr_bank.json`, `european_comma_bank.json`, `generic_bank_columns.json`, `generic_credit_card_columns.json` with the token tables in Component 5.
-   **Proposed Changes**: as in Component 5; the fail-safe shipped load, the `bank=None` match rule, the `forbidden` detection through the default vocabulary and the longest-token header matching; the JSON example below is the template contract.

```json
{
  "schema_version": 1,
  "id": "generic_bank_columns",
  "bank": null,
  "statement_type": "bank",
  "title_markers": ["bank statement"],
  "header": {
    "required": ["date", "description", "amount", "balance"],
    "forbidden": []
  },
  "columns": {
    "date": ["date", "transaction date", "trans date"],
    "description": ["description", "transaction description", "details", "particulars", "memo"],
    "amount": ["amount"],
    "balance": ["balance"],
    "ignored": ["category", "categories"]
  },
  "date_formats": ["%Y-%m-%d"],
  "amount_style": {
    "decimal": ".",
    "thousands": ",",
    "parentheses_negative": true,
    "currency_symbols": ["$"]
  },
  "sign_rule": "balance_chain",
  "account_type": "BANK",
  "currency": "CAD",
  "opening_balance": ["opening balance"],
  "closing_balance": ["closing balance"],
  "total": []
}
```

#### 9. `positional_extract.py` (Create, 2b-1, Qt-free)

-   **Type / Scope**: positional engine and row sources.
-   **Proposed Changes**: as in Component 6. Before the engine is written, run a one-off `pdfplumber.extract_table` probe on `generic_bank_columns` and `generic_credit_card_columns` and record the result in the `impl-slice2b1` card's report (Alternative M).

#### 10. `parser_integration.py` and `import_rules.py` (Modify, 2b-1)

-   **Type / Scope**: currency passthrough, log level, base-currency guard; no parser logic change.
-   **Proposed Changes**: `parser_integration.py` — `raw_rows_to_import_lines` honours a raw row's `statement_currency` (default `STATEMENT_CURRENCY`); the inline `logging.getLogger(__name__).info(f"[RULE ENGINE DEBUG] ...")` at line 618 (outflow rows only) becomes `.debug(`. `import_rules.py` — the base-currency guard in `lines_for_posting` per Component 7; existing foreign-account rule unchanged.

#### 11. `row_source.py` (Modify, 2b-1)

-   **Type / Scope**: producer identity only.
-   **Proposed Changes**: `DeterministicRowSource.producer_name = "deterministic"`; the parser's diagnostics object is returned unchanged; `AutoRowSource` (in `positional_extract.py`) copies diagnostics before stamping `producer`.

#### 12. `worksheet.py` (Modify, 2b-1)

-   **Type / Scope**: the remaining `FileRecord`/`StagedRow` fields, the statement-total override, recompute and post guard.
-   **Proposed Changes**: after `failure_code`, `FileRecord` gains `producer`, `declared_total`, `rows_total`, `statement_total_ok`; `StagedRow` gains `total_rejected` after `match`; `prepare_worksheet` oracle/declared-total/producer handling and the total override; `recompute_statement_total` (full semantics in Component 9, matched branch uses `_coverage_state`); post-time guard in `post_worksheet_rows` (build `to_post` first, then recompute each `statement_total` file with accepted rows; on `False`, one `_refusal` per accepted row with the total reason and skip posting that file; other files proceed); `_coverage_state` unchanged.

#### 13. `import_worksheet_dialog.py` (Modify, 2b-1)

-   **Type / Scope**: total coverage copy and the recompute wiring on every drop/restore path.
-   **Proposed Changes**: `coverage_text` branches per Component 10 (using `record.declared_total` and `record.rows_total`); row/file-error strings per Component 13; `_apply_total_recompute()` (all `statement_total` files, `_checked` assignment formula) called from `_on_edit`, `_on_drop`, `_on_item_changed`'s restore branch (before `state_item.setText` and the `_checked` sync) and `_on_select_all_toggled`; table and labels refresh.

#### 14. `config.py`, `packaging/cognifinance.spec`, `packaging/tools/verify_dist.py` (Modify, 2b-1)

-   **Type / Scope**: template directory resolution and bundle checks.
-   **Proposed Changes**: `config.py` — `APP_ROOT`, `statement_templates_dir(app_root=None)`, `SHIPPED_STATEMENT_TEMPLATES_DIR = statement_templates_dir(APP_ROOT)` (`import sys` is already present); `datas` entry `(REPO_ROOT / "statement_template_data", "statement_template_data")` and the updated resource-path note in the spec; `verify_dist.py` — `import json`, exact seven expected file names in `statement_template_data/shipped`, each parses as JSON.

#### 15. `statement_eval.py` (Modify, 2b-1)

-   **Type / Scope**: register the new producers, template digest, bar block.
-   **Proposed Changes**: import and register `template`, `positional`, `auto` from `positional_extract`; `templates_digest` from `config.SHIPPED_STATEMENT_TEMPLATES_DIR`; the `bar` block for the three producers (including the `state_counts` check); the compensating-error and aggregate tests added to `test_statement_eval.py`; no other metric change.

#### 16. `Changelog.md` (Modify, 2b-1)

-   **Type / Scope**: release notes.
-   **Proposed Changes**: `[Unreleased]` subsection "Positional extraction, statement templates and statement-total validation".

#### 17. Tests (Create/modify, 2b-1)

-   **Create**: `test/test_positional_extract.py`, `test/test_auto_row_source.py`, `test/test_statement_templates.py`, `test/test_import_rules_base_currency.py`.
-   **Modify**: `test/test_statement_eval.py`, `test/test_worksheet.py`, `test/test_import_worksheet_dialog.py`, `test/test_parser_integration.py`.
-   **As in Tests and seams.**

#### 18. Design finalisation and review record

-   **Type / Scope**: this document and the review artefacts.
-   **Proposed Changes**: update this document's `Status` to "Finalised after EGM review (Stages 5–9)"; replace the Stage 9 `(pending)` entries in the Review Record with `slice2_implementation_readiness_report.md` and `slice2_stage9_resolution.md`; the Stage 7, re-audit and Stage 8 resolution records already exist and are unchanged; create `slice2_delivery_report.md` at delivery.

### 2b-2 — enable the automatic chain (gated)

#### 19. `pdf_import.py` (Modify, 2b-2) and tests

-   **Type / Scope**: the default change.
-   **Proposed Changes**: `PdfWorksheetThread.__init__` builds `AutoRowSource` with the late-bound `parse_statement_to_transactions` lambda when `row_source is None` (two lines: import `AutoRowSource` in `pdf_import.py`, change the default in `PdfWorksheetThread.__init__`; `_default_row_source()` and `PDFImportThread` are untouched, Component 12). In `test/test_auto_row_source.py`, **flip the 2b-1 assertion** that `PdfWorksheetThread`'s default row source is the deterministic parser so it asserts `AutoRowSource`, and keep the compatibility `PDFImportThread` deterministic assertion (also pinned in `test/test_row_source.py`). Add cases: a generic template PDF through `PdfWorksheetThread` default → `prepare_worksheet` rows/states/coverage/oracle; a clean CIBC and a clean Tangerine synthetic PDF → deterministic producer; a wrapped CIBC PDF under Auto Detect (`bank=None, statement_type="auto"`) → template rows with joined descriptions; a Tangerine credit-card total PDF → template rows with the total; a headerless PDF → one file error with the canonical message; a scanned PDF → `NO_TEXT_LAYER` message; a CAD-base ledger with a EUR PDF → rows `Cannot post` with the currency-guard reason; a parser RuntimeError still fails the file (the exploded-parser RuntimeError case in `test_p1_import_correctness.py` (c3)). Update `Changelog.md` (2b-2). Run the manual checks in CUJ 3–11.

### Verification Plan

-   **Interpreter**: `python` below means
    `C:\Users\Jeremy\Project\.venv\Scripts\python.exe` (Python 3.14), with
    `QT_QPA_PLATFORM=offscreen` and `QT_API=pyside6`.
-   **2a focused command**:
    `python -m pytest test/test_statement_corpus.py test/test_statement_eval.py test/test_parser_integration.py test/test_parser_census.py test/test_worksheet.py test/test_import_worksheet_dialog.py test/test_import_run_log.py test/test_row_source.py test/test_p1_import_correctness.py test/test_pdf_import_ids.py -q`.
    CLI: `python statement_eval.py --synthetic`,
    `python statement_eval.py --synthetic --validate-corpus`,
    `python statement_eval.py --write-fixtures <tmpdir>` then
    `python statement_eval.py --corpus <tmpdir>` (same numbers), and
    `--json`/`--md` into `<tmpdir>`.
-   **2b-1 focused command**:
    `python -m pytest test/test_positional_extract.py test/test_auto_row_source.py test/test_statement_templates.py test/test_import_rules_base_currency.py test/test_statement_eval.py test/test_worksheet.py test/test_import_worksheet_dialog.py test/test_import_run_log.py test/test_row_source.py test/test_parser_integration.py test/test_parser_census.py -q`.
    Harness:
    `python statement_eval.py --synthetic --producer deterministic,template,positional,auto --md <tmpdir>/report.md --json <tmpdir>/report.json`;
    the report and the `extract_table` probe result are attached to the
    `impl-slice2b1` card (not committed), and `python packaging/tools/verify_dist.py`
    is run when a `dist/` is rebuilt.
-   **Gate 1**: `python -m pytest test -q --ignore=test/ui`.
-   **Gate 2**: `python -m pytest test/ui -q`.
-   **2b-2 focused command**:
    `python -m pytest test/test_auto_row_source.py test/test_row_source.py test/test_import_manager_pdf_worksheet.py test/test_p1_import_correctness.py test/test_pdf_import_ids.py -q`;
    then the manual checks.
-   **Bar for 2b-2** (evaluated on the 2b-1 report; the owner approves the report
    before 2b-2 is written; the report is attached to `impl-slice2b1`, the
    approval note to `impl-slice2b2`): for `template`, `positional` and `auto` on
    the sixteen-document synthetic corpus:
    - `abstention_unexpected == 0`, `abstention_missing == 0`,
      `abstention_ok == 2` (`headerless_ambiguous` → `LAYOUT_UNRESOLVED`,
      `scanned_empty` → `NO_TEXT_LAYER`);
    - `silent_wrong_rows == 0` and `silent_wrong_docs == 0`;
    - `row_accuracy_min_doc >= 0.95` (and therefore overall `row_accuracy >= 0.95`);
    - `recall >= 0.98`, `precision >= 0.98`;
    - `state_counts == {"Ready": 376, "Unverified": 18, "Cannot post": 3}`;
    - no `CENSUS_MISMATCH`, `ORACLE_MISMATCH`, `CURRENCY_MISMATCH` or
      `PARSE_ERROR` codes.
    The expected numbers (the aggregate tuples asserted in `test_statement_eval.py`,
    per-document rows/states asserted in `test_positional_extract.py` and
    `test_auto_row_source.py`, and reproduced by the report): `template` and
    `positional` — 14 attempted documents, 397 label rows, 397 extracted rows,
    397 paired, 397 correct, `recall = 1.0`, `precision = 1.0`,
    `row_accuracy = 1.0`, `row_accuracy_min_doc = 1.0`, `silent_wrong_rows = 0`,
    `silent_wrong_docs = 0`, `abstention_ok = 2`, `abstention_unexpected = 0`,
    `abstention_missing = 0`, `census_ok = 14`, `census_unknown = 0`,
    `census_mismatch = 0`, `oracle_checked = 14`, `oracle_mismatch = 0`, failure
    counts `LAYOUT_UNRESOLVED` 1, `NO_TEXT_LAYER` 1; states `Ready` 376,
    `Unverified` 18, `Cannot post` 3; `auto` — 14 attempted, 397 label rows,
    397 extracted rows, 397 paired, 397 correct, `recall = 1.0`,
    `precision = 1.0`, `row_accuracy = 1.0`, `row_accuracy_min_doc = 1.0`,
    `silent_wrong_rows = 0`, `silent_wrong_docs = 0`, `abstention_ok = 2`,
    `abstention_unexpected = 0`, `abstention_missing = 0`, `census_ok = 13`,
    `census_unknown = 1` (clean CIBC uses the deterministic path and reports no
    candidate count), `census_mismatch = 0`, `oracle_checked = 14`,
    `oracle_mismatch = 0`, failure counts `LAYOUT_UNRESOLVED` 1,
    `NO_TEXT_LAYER` 1, the same states (producers: deterministic for
    `cibc_credit_clean` and `tangerine_bank_clean`; template for the other twelve
    expected-rows documents);
    `deterministic` baseline (recorded, not gated) — 6 attempted documents, 18
    label rows, 15 extracted rows, 15 paired, 13 correct, `recall = 0.833`,
    `precision = 1.0`, `row_accuracy = 0.722`, `silent_wrong_rows = 2`,
    `silent_wrong_docs = 2` (`DESCRIPTION_TRUNCATED` on `cibc_credit_wrapped`
    and `tangerine_bank_wrapped`), `abstention_ok = 2`,
    `abstention_unexpected = 8`, `abstention_missing = 0`, `UNSUPPORTED_FORMAT`
    10, `MISSED_ROW` 3 with cause `UNMATCHED_LINES` on
    `generic_credit_card_cibc_payee`, `oracle_checked = 5`, `oracle_mismatch = 1`
    (`tangerine_credit_total`), `census_ok = 2`, `census_unknown = 4`,
    `census_mismatch = 0`, states `Ready` 6, `Unverified` 9, `Cannot post` 0,
    `Already imported`/`Possible match` 0.
    The bar's overall `pass` is true only when `template`, `positional` and
    `auto` all pass (a `positional` miss blocks 2b-2 even if `auto` passes); with
    no producer in `applies_to` registered (2a), `bar.pass` is `null`. If the bar
    is missed, 2b-2 is not written; the failing template/producer is fixed or
    removed in 2b-1 and the report is re-run.
-   **CAD-ledger currency check** (2b-1): extract the `european_comma_bank` rows
    with `TemplateRowSource` and run `prepare_worksheet` against a CAD-based
    throwaway ledger; every row is `Cannot post` with
    `"This statement is in EUR, but the ledger's base currency is CAD. Posting
    would label the amounts with the wrong currency."`; the EUR-based run keeps
    the rows `Ready` with `statement_currency="EUR"`.
-   **Real-corpus hand-off (D15)** (after the three cards): the owner (or
    delegate) labels at least 20 real statements covering CIBC credit card,
    Tangerine bank and Tangerine credit card, plus any other bank/layout the
    owner wants claimed, including at least one wrapped description, one
    credit-card statement with a printed total, one multi-page statement and one
    scanned statement; stored outside the repo; validated with
    `--validate-corpus`; measured with `--corpus <dir>` for all four producers.
    The report and decision are recorded in `docs/statement_corpus.md`. If the
    bar is missed on real documents, a follow-up card removes the failing
    template(s) and/or reverts the 2b-2 default; this hand-off is the step that
    lifts R1/R2/R15. A description longer than 80 characters is labelled as
    posted (R16).
-   **Approval record:** the `impl-slice2b1` card carries the synthetic report
    and the `extract_table` probe result; the `impl-slice2b2` card carries the
    owner's approval of that report; both are summarised in
    `slice2_delivery_report.md` (created at delivery).
-   **Manual checks** (CUJ 3–11; CUJ 1–2 are the 2a CLI/automated checks): the
    900x600 worksheet copy check for CUJ 4 and CUJ 5; re-import of a generic PDF
    shows `Already imported`; a non-synthetic `--corpus` or report path inside
    the repo is refused; `--show-examples` off by default.
-   **Rollback**: revert the touched files; 2b-2 is a two-line change in
    `PdfWorksheetThread.__init__`; removing a template file from
    `statement_template_data/shipped` (or reverting the 2b-2 default) disables
    that layout's fallback; run-log v1 unchanged; no ledger migration; no data
    is rewritten.

## Review Record

EGM review artifacts for this design (repo root):

| Stage | Artifact | Verdict / findings | Status |
|---|---|---|---|
| 5 | `slice2_zoom_out_report.md` | 4 blockers, 4 majors, 6 nits | resolved (`slice2_stage7_resolution.md`) |
| 6 | `slice2_comprehension_report.md` | 2 blockers, 16 majors, 13 nits | resolved in the Stage 7 revision |
| 7 | `slice2_critic_report.md` | 7 blockers, 18 majors, nits (3 reviewers) | resolved (`slice2_stage7_resolution.md`) |
| 7 re-audit | `slice2_critic_reaudit_report.md` | 1 blocker, 9 majors, nits (3 reviewers); prior findings confirmed resolved | resolved (`slice2_stage7_reaudit_resolution.md`) |
| 8 | `slice2_intermediate_zoom_out_report.md` | 2 blockers, 7 majors, 10 nits; architecture holds | resolved (`slice2_stage8_resolution.md`) |
| 9 | `slice2_implementation_readiness_report.md` | 1–2 blockers, 6–8 majors, nits (3 reviewers); numbers and chain traced correct | resolved (`slice2_stage9_resolution.md`) |
| delivery | `slice2_delivery_report.md` | review record and next steps | created 2026-12-21 |

The revisions applied across the stages: 2a/2b-1/2b-2 card split with the
structured failure fields (`UnsupportedStatementError.code`, ten skipped-line
codes, `FileRecord.failure_code`) in 2a so the baseline is measurable; real
throwaway `GeneralLedger` instead of an `EvaluationLedger` stub; `statement_total`
as a file-level check with mismatch refusal, recompute on every edit/drop/un-drop
and a post-time guard, rows kept `Unverified`; `FileRecord`/`StagedRow` fields
appended with defaults; sixteen-document corpus (listed in Component 1) with
one-word CIBC descriptions, pinned parser-attempted row texts, a multi-page
page-turn continuation, a 350-row document, a jitter fixture, a CIBC-payee
decoy, a total-mismatch document, a Tangerine credit-card total document, and a
compensating-error producer test in `test_statement_eval.py` (not a corpus
fixture); the 80-character description cap stated in D8/R16 and the guide;
`MM-DD` labels for year-less CIBC dates; posting-effect comparison; seven
build-embedded templates with `config.statement_templates_dir`, spec `datas`,
a spec resource-path note update and `verify_dist` seven-name/JSON check;
`header.forbidden` detection through the default vocabulary; three sign rules
(`balance_chain`, `cr_dr`, `credit_card_charges`); the positional currency rule
and the real base-currency guard in `lines_for_posting`; `read_text_sample`,
the page-turn continuation rule and the candidate-date regexes; `FileRecord.producer`
in the report with the run log unchanged; the `bar` block including the
`state_counts` check; one enablement rule with the bar, owner, artefact and
real-corpus hand-off (D15); Risks (R1–R16), NFR, CUJs, Decisions and Additional
Resources sections.
