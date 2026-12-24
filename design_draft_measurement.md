# Statement Measurement and Positional Extraction

*   **Author:** DRJKCT
*   **Status:** Draft
*   **Date:** 2026-12-21

--------------------------------------------------------------------------------

## Overview

Slice 1 gave PDF imports a pre-write worksheet: every parsed row is staged,
validated, reviewed and only then posted. What it did not give is a way to
answer "how good is the extraction?" — the current CIBC and Tangerine parsers
are checked by unit tests on hand-written text, but nothing measures row
recall, field accuracy, the rate of wrong rows that look safe to post, or which
kinds of statements fail and why.

This design covers **Slice 2** of the local-AI plan, in two stages:

- **2a — measurement substrate.** A labelled-corpus format, a deterministic
  synthetic corpus generator (reportlab PDFs with known ground truth; the same
  schema will hold real statements later, supplied by the user outside the
  repo), a labelling guide, an evaluation harness that runs any `RowSource`
  through the Slice 1 worksheet pipeline, a closed failure taxonomy, and
  baseline numbers for the current deterministic parsers.
- **2b — positional extraction and first templates.** A deterministic
  positional engine over pdfplumber word coordinates (row clustering,
  header-anchored columns, wrapped descriptions, locale-aware dates and amounts,
  balance/total validation with an explicit "cannot validate" state, a census,
  and abstention when the layout cannot be resolved), declarative statement
  templates for the first layouts, and an automatic row-source chain
  (bank-specific parser → matching template → positional engine → abstain) that
  feeds the Slice 1 worksheet.

No model, no weights and no inference runtime are part of this slice. The
earlier generic deterministic PDF importer failed, so the positional and
template producers are built and **measured** through the same harness before
the automatic chain enables them for anything beyond the layouts the corpus
covers; a wrong row still reaches the user only through the worksheet, and an
unresolved layout abstains with one clear file error instead of posting part of
a statement.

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
  code evidence lists them: regex over flat `extract_text()` with no
  coordinates, one assumed column order per bank, wrapped descriptions lost,
  `float` amounts with no locale handling, English-only dates, sign inferred
  only from a balance trail, no "cannot validate" state and no abstention. A
  second attempt needs word coordinates, row clustering, header-anchored
  columns, locale parsing, an explicit validation-coverage result, refusal, and
  measurement — or it will repeat the failure.
- **Only two banks work.** `parse_statement_to_transactions` dispatches to CIBC
  or Tangerine and raises `Unsupported bank` otherwise, which aborts the whole
  multi-file run; a household or SMB statement from any other bank cannot be
  imported at all.
- **The real corpus is PII.** There is no agreed format or rule for keeping
  real statements out of the repository and out of logs while still measuring
  against them.
- **The worksheet has no producer beyond the two parsers.** Slice 1's
  `RowSource` seam and the `Auto`/`Deterministic` adapters exist, but nothing
  generic sits behind them.

## Goals

- **Corpus contract:** a versioned corpus directory with `manifest.json`,
  `documents/*.pdf` and `labels/*.json`; a labelling guide; a schema validator;
  and a deterministic synthetic generator that materialises at least eight
  documents covering clean CIBC/Tangerine layouts, a generic bank-with-running-
  balance layout, a generic credit-card layout, wrapped descriptions, a
  comma-decimal locale, CR/DR or parenthesis signs, a headerless/ambiguous
  layout, and a text-less (scanned) PDF. No real statement is stored in the
  repo; `--corpus <dir>` reads the same schema for a private real corpus later.
- **Evaluation harness:** `RowSource` producers are run through
  `prepare_worksheet` with an in-memory evaluation ledger (no writes) and
  compared with labels, reporting per producer and per document: row recall,
  precision and F1; date/amount/description field accuracy; **silent-wrong
  rate** (wrong rows that are default-postable); validation coverage
  (`Ready`/`Unverified`/`Needs a check`/`Cannot post`); abstention; census
  shortfall/unknown; failure-taxonomy counts; latency (p50/p95) and peak Python
  memory; and a report (JSON + Markdown) keyed by a corpus digest so two runs
  are comparable.
- **Failure taxonomy:** a closed set of codes with definitions and automatic
  assignment rules from mismatch shape and diagnostics; reports group by code.
- **Baseline:** the current deterministic parsers measured on the synthetic
  corpus before any new producer is enabled.
- **Positional engine and first templates:** the positional engine and
  declarative templates for the first layouts, exposed as `RowSource`s and in
  an automatic chain (deterministic → template → positional → abstain) used by
  the PDF import path; new layouts import through the Slice 1 worksheet; an
  unresolved layout abstains with one clear file error and posts nothing; the
  existing CIBC/Tangerine parsers stay first in the chain, so current behaviour
  is unchanged for statements they handle.
- **Measured decision:** the same harness numbers the positional/template
  producers and the automatic chain against the baseline; a written bar (row
  recall and silent-wrong rate, including zero silent-wrong on the synthetic
  corpus) decides whether the generic producer is enabled beyond the layouts
  the templates cover, or stays behind an explicit selection.
- **Constraints kept:** no model, no new dependency (reportlab and pdfplumber
  already ship), no ledger/schema change, no write from the harness, OFX/CSV
  and existing pinned suites unchanged, both gates green.

## Non-Goals

- No model, weights, inference runtime or phone path; those belong to Slice 3.
- No OCR for image-only PDFs. A PDF with no text layer is measured as an
  abstention; scanned-document OCR is out of this slice and is not assumed for
  the positional engine.
- No real statements in the repository, no real corpus committed, and no
  network upload. The user may later point `--corpus` at a private directory;
  this slice ships the format, the guide and the synthetic corpus.
- No replacement of the CIBC/Tangerine bank parsers; they remain the first
  producer in the automatic chain.
- No SMB invoices, no ledger schema change, no staging table, no new top-level
  screen, no new sidebar entry.
- No automatic posting or auto-apply: every positional/template row goes
  through the existing worksheet review.
- No new dependencies and no change to the ledger, audit, Simple Review, OFX/CSV
  or packaging code.
- No "templates as the commercial answer" claim: templates are measured as an
  optimisation for repeating layouts; the general path remains the model work
  in Slice 3.

## Behaviour Deltas

| Today | New |
|---|---|
| No corpus, no harness, no baseline numbers. | `python statement_eval.py --synthetic` prints a per-producer, per-document measurement table and failure counts; `--corpus <dir>` reads a private real corpus with the same schema. |
| A PDF from an unsupported bank raises "Unsupported bank" and the file fails. | 2b: the automatic chain tries the bank parser, then a matching template, then the positional engine; a template-covered or clean generic layout imports through the Slice 1 worksheet; if nothing resolves it, one file error "Unrecognised statement layout" and zero rows (abstain, no partial posting). |
| A scanned/text-less PDF fails with "Unable to detect bank". | 2b: "No extractable text found in the PDF."; measured as an abstention (`NO_TEXT_LAYER`); no OCR. |
| Wrapped descriptions in the generic path are lost. | 2b: the positional engine joins continuation lines into the row description; the CIBC/Tangerine deterministic path is unchanged. |
| Credit-card rows have no whole-file validation (Slice 1 deferred it): `oracle` is `balance_chain` or `none`, so credit-card rows are always `Unverified`. | 2b: the positional engine can validate a credit-card statement against its declared total; `oracle` gains `statement_total`; matching rows are `Ready`, a mismatch is `Needs a check`; coverage copy gains "Statement total matched for all N rows." / "… for P of N rows."; no total stays `Unverified`. |
| `parser_integration` raises plain `ValueError` for unsupported/undetectable statements. | 2b: the same four sites raise `UnsupportedStatementError(ValueError)` with unchanged messages; only the auto chain catches it; any other exception still fails the file as before. |
| Run log / Slice 1 behaviour otherwise. | Unchanged (no run-log or schema change; the producer id is a diagnostic used by the harness, not a log field). |

## Technical Plan (Architecture)

### Measurement flow (2a)

```text
synthetic specs (statement_corpus.SYNTHETIC_SPECS)
        |  generate_synthetic_corpus(dir)
        v
corpus dir: manifest.json + documents/*.pdf + labels/*.json
        ^                              (same schema for a private real corpus, --corpus DIR)
        |
statement_eval CLI  --producer NAME
        |
        v
for each document:
    EvaluationLedger(currency=doc.currency)          (in memory; no ledger DB, no writes)
    RowSource (deterministic | positional | template | auto)
        |
        v
    prepare_worksheet([pdf], ledger, row_source, bank=doc.bank, statement_type=doc.statement_type)   [Slice 1]
        |
        v
    WorksheetData rows (states)  -->  match against labels  -->  metrics + taxonomy codes
        |
        v
    JSON report + Markdown/console table, keyed by corpus digest
```

### Extraction flow (2b)

```text
PdfWorksheetThread (row_source=None)
        |
        v
AutoRowSource.parse(path, ledger, bank, statement_type)
        |  1. DeterministicRowSource -> parse_statement_to_transactions
        |        raises UnsupportedStatementError?  -- no --> return (unchanged path)
        v  2. match_template(pdf text sample, bank, statement_type)
        |        matched? -> extract_statement(template)
        v  3. extract_statement(template=None)      (header-anchored auto layout)
        |        cannot resolve? -> raise UnsupportedStatementError("Unrecognised statement layout...")
        v
rows + diagnostics  -->  Slice 1 prepare_worksheet -> worksheet dialog -> posting (unchanged)
```

### Components

1. **`statement_corpus.py` (new, 2a, Qt-free).**
   - `SCHEMA_VERSION = 1`; `CorpusError(ValueError)`.
   - Dataclasses: `CorpusDocument(id, file, bank, statement_type, layout, locale, currency, pages, rows_expected, labels, tags)`; `LabelRow(index, date, description, amount: Decimal, balance: Decimal | None)`; `DocLabels(document_id, rows, opening_balance, closing_balance, rows_on_document, oracle)`; `Corpus(root, id, documents, digest)`.
   - `validate_corpus(root) -> list[str]`: manifest fields and version; every `file`/`labels` exists under the root; ids unique; labels valid (ISO dates, Decimal-string amounts, `index` sequence, `len(rows) == rows_expected`); optional manifest `sha256` matches the PDF; a real-corpus document may set `"synthetic": false` and `bank: null`.
   - `load_corpus(root) -> Corpus` raises `CorpusError` with the full list; `corpus_digest(root)` = SHA-256 over sorted `(relative path, sha256)` of `manifest.json`, `labels/*.json` and `documents/*.pdf`.
   - `generate_synthetic_corpus(root) -> Corpus`: writes `manifest.json`, `documents/<id>.pdf` (reportlab; `invariant=1` for stable bytes; fixed ids/text, no timestamps), `labels/<id>.json`; returns the loaded corpus.
   - `SYNTHETIC_SPECS`: ten documents, each `{id, layout, bank, statement_type, locale, currency, tags, title, rows[], opening/closing/total}`; the generator draws a page with the given header/title/footer and row lines using fixed x/y geometry and returns the truth rows:
     1. `cibc_credit_clean` — text in the CIBC credit-card shape (`Nov 05 Nov 06 COFFEE SHOP Dining 20.00`, header/footer lines with "Trans date"/"Post date"/"Description Amount"/"Card number"/"Page 1 of 1"); bank `cibc`, statement type `credit_card`.
     2. `cibc_credit_wrapped` — one row whose description wraps to a second line; the truth description is the joined text.
     3. `tangerine_bank_clean` — Tangerine bank shape: `Transaction Date  Transaction Description  Amount($)  Balance($)`, `Opening Balance`, dated rows with amount+balance, `Closing Balance`; bank `tangerine`, `bank`.
     4. `tangerine_bank_wrapped` — one wrapped description row; truth is the joined description.
     5. `generic_bank_columns` — new layout: `Date | Description | Debit | Credit | Balance` (running balance, opening/closing), bank `null`, `bank`.
     6. `generic_credit_card_columns` — new layout: `Trans Date | Post Date | Description | Amount` with parentheses negatives and a `Total` line; bank `null`, `credit_card`; total equals the signed sum.
     7. `european_comma_bank` — `DD.MM.YYYY`, `1.234,56`, `EUR`, headers `Date | Description | Amount | Balance`, opening/closing; bank `null`, `bank`.
     8. `cr_dr_bank` — `Date | Description | Amount | Balance` absent; amount column carries `CR`/`DR` suffixes (`120.00 CR`, `45.00 DR`); bank `null`, `bank`.
     9. `headerless_ambiguous` — dated rows with three numeric columns and no header line; truth rows exist; expected producer outcome: abstain (`LAYOUT_UNRESOLVED` for positional/template; deterministic raises unsupported).
     10. `scanned_empty` — a page with only a drawn rectangle (no text); truth rows 0; expected: abstain (`NO_TEXT_LAYER`).
   - Labels JSON: `{"schema_version": 1, "document_id": "...", "rows": [{"index": 0, "date": "2025-11-05", "description": "COFFEE SHOP", "amount": "-20.00", "balance": "980.00"}], "opening_balance": "1000.00" | null, "closing_balance": "934.80" | null, "rows_on_document": 3, "oracle": "none" | "balance_chain" | "statement_total"}`. `amount` is signed, two decimals, as a string; `rows_on_document` is the expected independent candidate count (or null when the layout has no oracle).
   - The synthetic generator never includes real personal data; names/amounts are invented.

2. **`statement_eval.py` (new, 2a, Qt-free; also imports 2b producers when present).**
   - `EvaluationLedger(currency="CAD")`: attributes `base_currency`, `accounts` (a dict of simple objects with `.currency`, for `Checking Account` and `Credit Card` as contra accounts, plus `Groceries`, `Uncategorized Expense`, `Uncategorized Income`, `Dining`, `Shopping` and any category names in the synthetic corpus); `apply_category_rules(description)` returns `None` (so the parsers' defaults are measured); `period_lock_violation(tx_date, account_names)` returns `None`; `convert_to_base` raises `ValueError("No exchange rate for evaluation")` if ever needed (none of the synthetic documents needs FX; the corpus is single-currency per document and the ledger's base currency is that document's currency). No database, no writes.
   - `PRODUCERS` registry: `deterministic` → `DeterministicRowSource()`. 2b adds `positional`, `template`, `auto` from `positional_extract`; in 2a `--producer` accepts only `deterministic`.
   - `evaluate_corpus(corpus, producer_names) -> dict` report:
     - For each producer and document: build a fresh `EvaluationLedger(doc.currency)`, call `prepare_worksheet([pdf], ledger, row_source=..., bank=doc.bank, statement_type=doc.statement_type)` (no writes), then compare `data.rows`/`FileRecord` with the labels; catch nothing — `prepare_worksheet` records per-file errors.
     - Extracted row view: `(date, description, amount, state, dropped)` from `StagedRow.tx` and `row.state`; `default_postable = state in {"ready", "unverified"} and not dropped`.
     - **Row matching** (one-to-one, greedy, deterministic):
       1. pair by exact signed amount and exact ISO date (ties: higher description similarity, then lower index);
       2. pair remaining by exact signed amount;
       3. pair remaining by exact ISO date with description similarity ≥ 0.6;
       4. pair remaining by description similarity ≥ 0.8.
       Unmatched label rows → `MISSED_ROW`; unmatched extracted rows → `EXTRA_ROW`. Description similarity = `difflib.SequenceMatcher` ratio on normalized text.
     - **Field correctness** for a pair: `date` exact; `amount` exact signed Decimal; `description` exact on normalized text (uppercase, whitespace collapsed) — a `close` flag records similarity ≥ 0.9. A pair with any wrong field is a `wrong_row`; `silent_wrong` = a wrong pair or an `EXTRA_ROW` whose extracted row is default-postable.
     - **Metrics** per producer: `documents`, `label_rows`, `extracted_rows`, `matched`, `missed`, `extra`, `recall = matched/label_rows`, `precision = matched/extracted_rows`, `f1`, `date_accuracy`, `amount_accuracy`, `description_accuracy` (exact), `description_close_rate`, `wrong_rows`, `silent_wrong_rows`, `silent_wrong_rate = silent_wrong_rows / label_rows`, `flagged_wrong_rows` (wrong rows not default-postable), `abstained_documents`, `abstention_rate`, `census_checked`, `census_mismatch`, `state_counts` (`Ready`/`Unverified`/`Needs a check`/`Cannot post`/`Already imported`/`Possible match`), `latency_ms` (`p50`, `p95`, `total`), `peak_python_mb`, `failure_counts` by code. Per document: the same counts plus `expected.rows_on_document` vs diagnostic, oracle, extraction error, and `mismatches` (`{label_index|extra_index, codes, silent, cause}`; example text included only with `--show-examples`).
     - `silent_wrong_rate` is the headline metric; a wrong row the app marks `Needs a check` or `Cannot post` is *flagged* and counted separately, because the worksheet exists to catch it.
     - **Failure taxonomy** (closed constant `FAILURE_CODES`): row codes `MISSED_ROW`, `EXTRA_ROW`, `DATE_MISMATCH`, `AMOUNT_MISMATCH`, `AMOUNT_SIGN` (abs equal, sign differs), `DESCRIPTION_MISMATCH`, `DESCRIPTION_TRUNCATED` (one description is a proper prefix of the other); document codes `UNSUPPORTED_FORMAT`, `LAYOUT_UNRESOLVED`, `NO_TEXT_LAYER`, `PARSE_ERROR`, `CENSUS_MISMATCH`. `cause` on a missed row (optional): `WRAPPED_DESCRIPTION` when `skipped_lines` reasons mention a wrapped/continuation line, `DATE_FORMAT`, `AMOUNT_FORMAT`, `LAYOUT_UNRESOLVED`, `NO_TEXT_LAYER`, `UNSUPPORTED_FORMAT`. Assignment rules are explicit and tested; every mismatch gets at least one code (else `OTHER`, which the synthetic run is asserted never to produce).
   - **Report:** JSON `{schema_version: 1, corpus: {id, digest, documents}, producers: {name: {summary, documents}}, taxonomy: FAILURE_CODES, generated_with: "statement_eval"}`; Markdown renders: corpus line; per-producer summary table; per-layout/per-document table; failure counts table; silent-wrong list (row index + codes only unless `--show-examples`); a short "how to read" note. Console prints the summary table.
   - **CLI** (`main(argv=None) -> int`): `--synthetic` (default), `--corpus DIR`, `--producer NAME` (comma list; default all registered), `--json PATH`, `--md PATH`, `--show-examples`, `--validate-corpus`, `--write-fixtures DIR` (materialise the synthetic corpus for inspection/manual import). Exit 0 ok, 2 corpus error, 3 unknown/empty producer.
   - Timing: `time.perf_counter()` around `prepare_worksheet`; memory: `tracemalloc` peak; the report labels the memory figure "Python allocations" and latency includes pdfplumber parsing (the real cost).
   - The harness never writes to a ledger and never imports Qt.

3. **`statement_templates.py` (new, 2b, Qt-free) and `statement_templates/shipped/*.json`.**
   - Template schema (`schema_version: 1`): `id`, `bank` (`generic` or a bank name), `statement_type` (`bank`/`credit_card`), `title_markers` (any-of words for the document title), `header` (required/optional column names), `columns` (per logical column: header tokens), `date_formats` (ordered `strptime` formats), `amount_style` (`decimal`, `thousands`, `parentheses_negative`, `cr_dr_suffix`, `currency_symbols`), `sign_rule` (`balance_chain` | `debit_credit` | `cr_dr` | `parentheses` | `default_outflow`), `account_type` (`BANK` | `CREDIT_CARD`), `opening_balance`/`closing_balance` tokens, `total` tokens (optional; credit-card whole-file check).
   - `load_templates(dir=None) -> list[Template]` validates every shipped file (unknown keys rejected; required keys; known `sign_rule`/`statement_type`); `match_template(text_sample, bank=None, statement_type=None) -> Template | None`: bank/type filter when given, then title markers + required header tokens; specific-bank templates before generic; deterministic order.
   - First shipped templates: `tangerine_bank.json`, `cibc_credit_card.json` (parity with the existing parsers), `generic_bank_columns.json`, `generic_credit_card_columns.json`, `european_comma_bank.json`, `cr_dr_bank.json`.
   - No user-editable templates in this slice (loader accepts a directory parameter for tests); template files are data, validated at load, and changes go through review.

4. **`positional_extract.py` (new, 2b, Qt-free).**
   - `extract_statement(pdf_path, template=None) -> (rows, diagnostics)`:
     1. **Text and words:** pdfplumber `extract_words(use_text_flow=False)` per page; if no words on any page → `UnsupportedStatementError("No extractable text found in the PDF.")`.
     2. **Lines:** cluster words by `top` within 2.0 pt; sort by `x0`; text = words joined by single spaces; retain word x-ranges and `top`.
     3. **Header and columns:** a header line is a line in the first 15 non-empty lines whose word tokens match a column vocabulary (`date`/`trans date`/`transaction date`/`posting date`, `description`/`details`/`particulars`/`memo`, `amount`, `debit`/`withdrawal`, `credit`/`deposit`, `balance`), taken from the template when present or the default vocabulary. Column spans: each header token covers its words' x-range; boundaries are the midpoints between adjacent header spans; a column extends to the page edge on its outer side. No header and no template → `UnsupportedStatementError("Layout could not be resolved")`.
     4. **Rows and cells:** a line whose date-column text parses under the layout's date formats starts a row; its cells are the words falling in each column span (description joined with spaces, amounts parsed); a following line with no parseable date and words in the description column appends to the row's description (**wrapped description**); opening/closing/total lines are recognised by the template/header tokens and recorded as non-rows; other lines go to `skipped_lines` with a reason.
     5. **Amounts and dates:** `parse_amount(text, style)` handles currency symbols, thousands/decimal separators per style (or auto for generic: `1,234.56` vs `1.234,56` decided by the rightmost separator), parentheses negatives, leading/trailing minus, and `CR`/`DR` suffixes; `parse_date(text, formats)` tries the template's formats then the generic list (`%Y-%m-%d`, `%d %b %Y`, `%b %d %Y`, `%d/%m/%Y`, `%d.%m.%Y`, `%m/%d/%Y` with the layout locale ordering) and returns ISO or None.
     6. **Sign and validation:** `balance_chain` (running balance, opening balance seed, delta within 0.01 of the magnitude → `ok` and signed by the delta; mismatch → `mismatch`; no opening/previous → `unverified`); `debit_credit` (debit column negative, credit positive); `cr_dr` suffix; `parentheses`; `default_outflow` (all positive amounts → negative, `balance_check="unverified"`, sign assumed). Credit-card whole-file: if the layout's `total` line is found, compare the signed sum with the total → all rows `ok` (oracle `statement_total`) or all rows `mismatch` with a detail; if no total, `unverified`/oracle `none`.
     7. **Census:** `rows_on_document` = number of date-anchored candidate lines (including those that fail to parse → shortfall); `rows_parsed` = parsed rows; `lines_skipped`; `oracle` = `balance_chain` when an opening balance/chain is present, `statement_total` when a total check applies, else `none`.
     8. **Rows out:** raw row dicts with `account_type` (`BANK`/`CREDIT_CARD` from the template or from a balance column/credit-card title), `date` ISO, `description`, `amount` signed Decimal, `balance`, `balance_check`, `balance_check_detail`; then `parser_integration.raw_rows_to_import_lines(raw, ledger)` for ledger-ready lines (reusing the existing category/contra logic); diagnostics include `producer` (`template:<id>` or `positional`), `layout`, `bank`, `statement_type`, `skipped_lines`, `balance_mismatches`, `opening_balance`, `closing_balance`, `rows_on_document`, `oracle`.
   - **Row sources:** `PositionalRowSource` (`extract_statement(template=None)`); `TemplateRowSource` (match then extract; raises `UnsupportedStatementError("No template matched this statement")` when none); `AutoRowSource(parser=None)`:
     1. `DeterministicRowSource(parser=lambda ...: parse_statement_to_transactions(...))` (late-bound to `pdf_import.parse_statement_to_transactions` when built by `PdfWorksheetThread`);
     2. on `UnsupportedStatementError` only: read the text sample; try `match_template` → extract with the template; else `extract_statement(template=None)`;
     3. any other exception propagates (a parser crash is not a fallback case);
     4. if the positional engine cannot resolve the layout it raises `UnsupportedStatementError("Unrecognised statement layout — the PDF was not imported.")` and nothing is posted.
   - `positional_extract.py` imports `parser_integration` (for `UnsupportedStatementError`, `raw_rows_to_import_lines`), `statement_templates`, `row_source`; it must not import `pdf_import` (no cycle).

5. **`parser_integration.py` (2b, modify).** Add `class UnsupportedStatementError(ValueError)`; raise it at the four unsupported/undetectable sites ("Unable to detect bank", "Unable to detect statement type", "Unsupported bank", "CIBC bank statement parser not implemented yet"); messages unchanged; existing `except ValueError` callers (including pinned tests) keep working. No parsing logic change.

6. **`pdf_import.py` (2b, modify).** `PdfWorksheetThread(files, ledger, bank=None, statement_type="auto", row_source=None, parent=None)`: when `row_source is None`, build `AutoRowSource` with the late-bound `pdf_import.parse_statement_to_transactions` parser instead of a bare `DeterministicRowSource`; the compatibility `PDFImportThread` keeps its `DeterministicRowSource` default (pinned tests unchanged). `PdfPostThread`, the dialog, the manager and the run log are unchanged (the producer id stays a diagnostic; run-log `producer` is a Future Improvement).

7. **`worksheet.py` and `import_worksheet_dialog.py` (2b, modify: whole-file total oracle).**
   - `oracle` vocabulary becomes `"balance_chain" | "statement_total" | "none"`.
   - `validate_after_edit`/prepare: `Ready` when `tx.balance_check == "ok"` and the file's oracle is `balance_chain` or `statement_total`; `Needs a check` on `mismatch`; `Unverified` on `unverified`/missing/`none`.
   - Coverage copy: `balance_chain` keeps the existing sentences; `statement_total` adds `"Statement total matched for all {n} rows."` / `"Statement total matched for {proven} of {n} rows."`; `none` keeps the no-independent-check sentence. The mixed-oracle aggregate rule from Slice 1 is unchanged (aggregate coverage omitted when oracles differ; per-file blocks carry the coverage clause, now including the statement-total form).
   - Slice 1 tests for `validate_after_edit`/coverage gain the `statement_total` cases; the existing `balance_chain`/`none` tests stay.

8. **`docs/statement_corpus.md` (new, 2a).** Labelling guide: corpus layout, manifest/labels fields, how to label a row (date as it reads, full description with wrapped lines joined, signed amount as posted, running balance when printed, expected candidate count and oracle), privacy (outside the repo, redact account numbers/names/addresses, `"synthetic": false`, no real data in fixtures/reports by default), `--validate-corpus`, and how to run `--corpus`.

9. **`Changelog.md` (modify, 2a and 2b).** `[Unreleased]` subsections: "Statement measurement harness and synthetic corpus" (2a) and "Positional extraction, statement templates and statement-total validation" (2b). No `APP_VERSION` bump; new modules carry `For CogniFinance ver 0.9.73`.

### Corpus schema (example)

`manifest.json`:

```json
{
  "schema_version": 1,
  "corpus_id": "synthetic-v1",
  "description": "Synthetic statement corpus generated by statement_corpus.py",
  "documents": [
    {"id": "generic_bank_columns", "file": "documents/generic_bank_columns.pdf",
     "bank": null, "statement_type": "bank", "layout": "generic_bank_columns",
     "locale": "en-CA", "currency": "CAD", "pages": 1, "rows_expected": 3,
     "labels": "labels/generic_bank_columns.json",
     "tags": ["synthetic", "generic", "bank"], "synthetic": true}
  ]
}
```

`labels/<id>.json`:

```json
{
  "schema_version": 1,
  "document_id": "generic_bank_columns",
  "rows": [
    {"index": 0, "date": "2025-11-05", "description": "COFFEE SHOP",
     "amount": "-20.00", "balance": "980.00"}
  ],
  "opening_balance": "1000.00",
  "closing_balance": "934.80",
  "rows_on_document": 3,
  "oracle": "balance_chain"
}
```

### Failure taxonomy

| Code | Scope | Assigned when |
|---|---|---|
| `MISSED_ROW` | row | a label row is unmatched by the extraction; `cause` names the evidence (`WRAPPED_DESCRIPTION` when a skipped line's reason mentions a wrapped/continuation line; `DATE_FORMAT`/`AMOUNT_FORMAT` when the skipped reason names them; `LAYOUT_UNRESOLVED`/`NO_TEXT_LAYER`/`UNSUPPORTED_FORMAT` when the document abstained or the file error says so) |
| `EXTRA_ROW` | row | an extracted row matches no label row; silent when default-postable |
| `DATE_MISMATCH` | pair | matched pair whose date differs |
| `AMOUNT_MISMATCH` | pair | matched pair whose signed amount differs and the absolute values differ |
| `AMOUNT_SIGN` | pair | matched pair whose absolute amounts match but the sign differs |
| `DESCRIPTION_MISMATCH` | pair | matched pair whose normalized descriptions differ and neither is a prefix of the other |
| `DESCRIPTION_TRUNCATED` | pair | matched pair where one normalized description is a proper prefix of the other (wrapped/continuation text lost or extra text appended) |
| `UNSUPPORTED_FORMAT` | document | the producer raised an unsupported-statement error (unknown bank/type) |
| `LAYOUT_UNRESOLVED` | document | header/columns could not be resolved |
| `NO_TEXT_LAYER` | document | the PDF has no extractable text |
| `PARSE_ERROR` | document | the producer raised an unexpected exception |
| `CENSUS_MISMATCH` | document | a known `rows_on_document` differs from the expected value, or a known shortfall is not reported |
| `OTHER` | any | fallback; asserted never to occur on the synthetic corpus |

`silent_wrong` is a flag on a row (`MISSED_ROW` cannot be silent; a wrong pair or `EXTRA_ROW` is silent when the extracted row is default-postable), not a code; reports group silent-wrong rows by code.

### Tests and seams

- `test/test_statement_corpus.py`: schema validation (valid synthetic corpus; missing manifest key; bad date/amount; duplicate id; wrong `rows_expected`; sha mismatch); generator determinism (two generations produce identical manifest/labels/PDF bytes); the synthetic corpus has the ten expected ids/tags and labels match specs; every synthetic PDF opens in pdfplumber; the scanned PDF yields no text.
- `test/test_statement_eval.py`: matching algorithm cases (exact pair; date-only error; amount-sign error; truncated description; extra row; missed row; wrapped cause); metric formulas on hand-built `WorksheetData`/labels (perfect producer → recall 1, precision 1, silent-wrong 0; injected wrong default-postable row → silent-wrong 1); taxonomy assignment; `EvaluationLedger` exposes the read-only surface and never writes; `evaluate_corpus` on a tiny temp corpus; JSON/Markdown report shape and deterministic ordering; `--validate-corpus`; CLI exit codes; corpus digest stable; the baseline `deterministic` run on the synthetic corpus records the expected failures (e.g. wrapped descriptions missed, generic layouts unsupported, scanned abstention). No Qt import.
- `test/test_positional_extract.py`: line clustering; header detection with/without template; column span assignment; wrapped description joining; `parse_amount` (thousands/decimal comma, parentheses, CR/DR, currency symbols, minus); `parse_date` (all formats, locale ordering, unparseable); sign rules (`balance_chain` ok/mismatch/unverified; `debit_credit`; `cr_dr`; `parentheses`; `default_outflow`); statement-total ok/mismatch/no-total; census and shortfall; abstention for headerless and empty-text; template load/validate/match; ten-document synthetic corpus extraction expectations (clean layouts parse, headerless/scanned abstain); RowSource contract and `raw_rows_to_import_lines` reuse.
- `test/test_auto_row_source.py`: deterministic first for CIBC/Tangerine synthetic PDFs (template/positional not called); fallback on `UnsupportedStatementError` to template, then positional; non-unsupported exception propagates; all-abstain raises one `UnsupportedStatementError` with "Unrecognised statement layout"; `UnsupportedStatementError` is a `ValueError` and the four `parser_integration` sites raise it with unchanged messages; `PdfWorksheetThread` default source is the auto chain and imports a generic template PDF end-to-end through `prepare_worksheet` (states, census, oracle); the compatibility `PDFImportThread` still uses the deterministic parser (pinned tests unchanged).
- `test/test_worksheet.py`, `test/test_import_worksheet_dialog.py` (modify, 2b): `statement_total` oracle → `Ready`/`Needs a check`/`Unverified`; coverage copy; mixed-oracle aggregate with `statement_total` and `balance_chain`.
- Pinned suites unchanged: the whole existing list must pass; only the new/modified Slice 1 tests above change.
- Manual checks: `python statement_eval.py --synthetic` (baseline table), `--write-fixtures <dir>` then import a generated generic-bank PDF through the app (worksheet, coverage line "Statement total matched…" or "Balance check passed…"), import the headerless PDF (file error "Unrecognised statement layout"), import the scanned PDF (file error "No extractable text…"), run `--validate-corpus` on a hand-made small real-format corpus.

## Alternatives Considered

### Alternative A: Build the positional extractor first, add measurement later

-   **Pros**: faster to a new importer; no harness work up front.
-   **Cons**: the earlier generic deterministic importer was built the same way and failed; without a corpus, a baseline and a silent-wrong metric there is no way to tell whether the new engine is better, or whether a layout change fixed anything; templates would be tuned on hand-written fragments like before.
-   **Reason for Rejection**: the brief's evidence says the earlier attempt failed for structural reasons; measurement is the prerequisite that keeps the second attempt from repeating it.

### Alternative B: Real labelled corpus first, harness second

-   **Pros**: the numbers would be about real statements immediately.
-   **Cons**: real statements are PII and not yet available; labelling and redaction take time; the harness and schema would be designed around a handful of documents and might not generalise; nothing would be testable in CI.
-   **Reason for Rejection**: the owner chose synthetic fixtures for now; the same schema accepts a private real corpus later, so the harness is built and tested against synthetic documents first.

### Alternative C: Templates only, no positional engine

-   **Pros**: small, deterministic, easy to review per layout.
-   **Cons**: every new layout needs a hand-written template; the earlier failure was exactly this approach (per-bank regex assumptions); the brief asks for positional extraction as the substrate under the templates.
-   **Reason for Rejection**: templates are an optimisation on top of a coordinate-based engine, not a replacement for it; the auto chain tries both and the harness measures each.

### Alternative D: Positional engine only, no templates

-   **Pros**: fewer files; one generic producer.
-   **Cons**: header synonyms, date formats, amount styles and sign rules vary by bank/locale; without declarative hints the engine either guesses (silent-wrong risk) or abstains too often; the brief asks for "positional extraction and first templates".
-   **Reason for Rejection**: the engine should do geometry and parsing; short per-layout hints belong in data, not in more code branches.

### Alternative E: Add the local model in this slice

-   **Pros**: the model is the general path for arbitrary layouts; the harness would measure it alongside the deterministic producers.
-   **Cons**: weights, runtime, child process, kill switch, licence manifests and a hardware budget are Slice 3; shipping a model before the measurement substrate exists repeats the brief's warning about models without a review surface and without numbers.
-   **Reason for Rejection**: Slice 3 by the brief's staging; the harness is written so a model row source can be added as another producer without redesign.

### Alternative F: OCR for scanned/image-only PDFs

-   **Pros**: covers the scanned-document case in the product correction.
-   **Cons**: a new dependency and a large accuracy surface; the harness would need OCR-quality metrics; the brief's non-negotiables keep the model/OCR work out of the deterministic path for now.
-   **Reason for Rejection**: this slice measures a text-less PDF as an abstention (`NO_TEXT_LAYER`) and keeps the door open for OCR or the model to be added as a producer later.

### Alternative G: Replace the CIBC/Tangerine parsers with templates/positional now

-   **Pros**: one extraction path; less code to keep.
-   **Cons**: the two existing parsers are the only producers with years of pinned behaviour; replacing them before the new producers have measurements would put current imports at risk to prove a point.
-   **Reason for Rejection**: the deterministic parsers stay first in the auto chain; templates for those formats are added as parity candidates and compared by the harness before any replacement is considered.

### Alternative H: Keep the real corpus in the repository

-   **Pros**: one place for everything; CI can run against it.
-   **Cons**: real statements are PII; a private corpus in a repo risks accidental commits and makes redaction harder to enforce; the repository already ships no real user data.
-   **Reason for Rejection**: synthetic fixtures stay in the repo; real statements live in a private directory the user controls and are passed with `--corpus`.

### Alternative I: Leave credit-card rows `Unverified` (no `statement_total` oracle)

-   **Pros**: no change to Slice 1's oracle vocabulary or coverage copy; no Slice 1 files touched in 2b.
-   **Cons**: the brief says a credit card's whole-file total and row count is its validation and must be visible in the review; a matching total would keep every credit-card row `Unverified`, and a mismatching total would not raise `Needs a check`; the positional engine would compute the total and then throw the result away.
-   **Reason for Rejection**: the whole-file check is the credit-card validation the brief asks for; extending `oracle` with `statement_total` is a small, additive change (`Ready` accepts it, coverage copy gains one sentence) and keeps the row states honest.

### Alternative J: Run the harness against a real ledger database per document

-   **Pros**: exercises the exact ledger write path; closer to a live import.
-   **Cons**: a SQLCipher database per document is slow, needs a passphrase and creates files; the harness is measuring extraction and validation, not persistence; a write path in an evaluation tool is a needless risk; the ledger's own tests already cover posting.
-   **Reason for Rejection**: an in-memory `EvaluationLedger` exposes only the read-only surface the parsers and `preflight_row` use; the harness never opens a ledger or writes a row.

### Alternative K: Match rows only by the exact (date, description, amount) tuple

-   **Pros**: trivial and unambiguous.
-   **Cons**: a single wrong field turns one row into both a miss and an extra, so metrics cannot say whether the date, the amount or the description was wrong; the failure taxonomy would collapse.
-   **Reason for Rejection**: a documented greedy matching with fallbacks by amount, then date+similarity, then similarity lets a matched pair carry field-level codes while misses and extras stay separate; the matching rules are tested.

### Alternative L: Put the harness under `test/` only

-   **Pros**: no new root modules; tests import it directly.
-   **Cons**: the harness is a user-facing tool for the later real corpus and must run from the command line without pytest; `test/` helpers are not the product; the corpus generator and templates need stable import paths.
-   **Reason for Rejection**: `statement_corpus.py`, `statement_eval.py`, `statement_templates.py` and `positional_extract.py` are root modules with `test/` suites and a CLI; the harness is a tool, not a test fixture.

## Detailed Implementation Plan

Implementation is staged in **two cards**: 2a (measurement substrate) first, then
2b (positional extraction, templates, auto chain, oracle extension). 2b starts
after 2a is reviewed and approved, because 2b's acceptance evidence is produced
with the 2a harness.

### 2a — measurement substrate

#### 1. `statement_corpus.py` (Create, 2a, Qt-free)

*   **Type / Scope**: Corpus schema, validation, digest, synthetic generator.
*   **Proposed Changes**:
    - `SCHEMA_VERSION = 1`; `CorpusError(ValueError)`.
    - Dataclasses: `CorpusDocument(id, file, bank, statement_type, layout, locale, currency, pages, rows_expected, labels, tags, synthetic)`; `LabelRow(index, date, description, amount: Decimal, balance: Decimal | None)`; `DocLabels(document_id, rows, opening_balance, closing_balance, rows_on_document, oracle)`; `Corpus(root, id, documents, digest)`.
    - `validate_corpus(root) -> list[str]` (all errors, not first only):
      - manifest: `schema_version == 1`; `corpus_id` non-empty; `documents` non-empty list; each doc: id slug and unique; `file` relative, exists, `.pdf`; `labels` relative, exists; `bank` string or null; `statement_type` in `{"bank", "credit_card"}`; `layout` string; `locale` string; `currency` 3 uppercase letters; `pages` int >= 1; `rows_expected` int >= 0 and equals `len(labels.rows)`; `tags` list of strings; `synthetic` bool (default true); optional `sha256` equals the PDF's hash.
      - labels: `schema_version == 1`; `document_id` matches; `rows` list; each row: `index == position`; `date` ISO `YYYY-MM-DD`; `description` non-empty string; `amount` string parseable as a signed Decimal with 2 decimals; `balance` null or parseable Decimal string; `opening_balance`/`closing_balance` null or Decimal string; `rows_on_document` null or int >= 0; `oracle` in `{"balance_chain", "statement_total", "none"}`.
    - `load_corpus(root) -> Corpus` raises `CorpusError("\n".join(errors))`.
    - `corpus_digest(root) -> str`: SHA-256 over sorted `relative_path + "\0" + sha256(file)` for `manifest.json`, `labels/*.json`, `documents/*.pdf`.
    - `generate_synthetic_corpus(root) -> Corpus`: writes `manifest.json`, `labels/<id>.json` (`indent=2`, `sort_keys=True`), `documents/<id>.pdf`; reportlab `Canvas(pagesize=(612, 792), invariant=1)`; `Helvetica` 9 pt; 40 pt margins; header/title lines then rows at 12 pt leading with columns placed at fixed x positions; wrapped descriptions drawn as a continuation line indented under the description column; optional opening/closing/total lines; the scanned document draws a rectangle and no text. No timestamps; regenerating twice gives identical bytes.
    - `SYNTHETIC_SPECS`: the ten documents in the Technical Plan (`cibc_credit_clean`, `cibc_credit_wrapped`, `tangerine_bank_clean`, `tangerine_bank_wrapped`, `generic_bank_columns`, `generic_credit_card_columns`, `european_comma_bank`, `cr_dr_bank`, `headerless_ambiguous`, `scanned_empty`), each with title/header/footer text, rows as truth (`date` ISO, `description` as the full joined text, signed `amount` string, `balance` string or None), opening/closing/total and the expected `rows_on_document`/`oracle`; the CIBC/Tangerine docs use line shapes the existing parsers match (`Nov 05 Nov 06 COFFEE SHOP Dining 20.00`; `05 Nov 2025  COFFEE SHOP  20.00  980.00` plus `Opening Balance`/`Closing Balance` lines and the header/footer words their skip lists expect).
    - No real personal data; names/merchants are invented.

#### 2. `statement_eval.py` (Create, 2a, Qt-free; 2b adds producer imports)

*   **Type / Scope**: evaluation ledger, metrics, matching, taxonomy, report, CLI.
*   **Proposed Changes**:
    - `EvaluationLedger(currency="CAD")`: `base_currency`; `accounts` dict of simple objects with `.currency` covering `Checking Account`, `Credit Card`, `Groceries`, `Dining`, `Shopping`, `Uncategorized Expense`, `Uncategorized Income` (all in the document's currency); `apply_category_rules(description) -> None`; `period_lock_violation(tx_date, account_names) -> None`; `convert_to_base` raises `ValueError("No exchange rate in evaluation")` (never reached for single-currency documents). No database, no writes.
    - `PRODUCERS: dict[str, Callable[[], RowSource]]` = `{"deterministic": lambda: DeterministicRowSource()}` in 2a; 2b registers `positional`, `template`, `auto`.
    - Data: `ExtractedRow(index, date, description, amount: Decimal | None, state, dropped, default_postable)` (`default_postable = state in {"ready", "unverified"} and not dropped`); `Pair(label_index, extracted_index, date_ok, amount_ok, description_ok, description_close, similarity)`.
    - `match_rows(extracted, labels) -> list[Pair]`: greedy, deterministic, four passes as in the Technical Plan (exact amount+date; exact amount; exact date + similarity >= 0.6; similarity >= 0.8); ties by similarity then index; one-to-one.
    - `normalize_description(text) -> str`: uppercase, collapse whitespace, strip.
    - `classify_failures(...) -> dict`: row/pair codes and document code per the taxonomy; `cause` on `MISSED_ROW` from `skipped_lines` reasons (wrapped/continuation → `WRAPPED_DESCRIPTION`; date → `DATE_FORMAT`; amount → `AMOUNT_FORMAT`) else from the document failure (`UNSUPPORTED_FORMAT`/`LAYOUT_UNRESOLVED`/`NO_TEXT_LAYER`); an unknown case maps to `OTHER` (asserted never on the synthetic corpus).
    - Document failure classification: read the PDF text once (pdfplumber); if no text → `NO_TEXT_LAYER`; else map the `FileRecord.error` message: "Layout could not be resolved"/"Unrecognised statement layout" → `LAYOUT_UNRESOLVED`; "Unsupported bank"/"Unable to detect bank"/"Unable to detect statement type"/"No template matched"/"not implemented" → `UNSUPPORTED_FORMAT`; anything else → `PARSE_ERROR`.
    - `evaluate_document(doc, labels, producer_name) -> dict`: fresh `EvaluationLedger(doc.currency)`; `prepare_worksheet([pdf], ledger, row_source=producer(), bank=doc.bank, statement_type=doc.statement_type)`; time it (`perf_counter`); `tracemalloc` peak; compare; build the per-document result (counts, metrics, states, census expected vs actual, taxonomy counts, mismatch records; example text only when `show_examples`).
    - `evaluate_corpus(corpus, producer_names, show_examples=False) -> dict`: aggregate per producer; totals; `latency_ms` p50/p95/total; `failure_counts`.
    - `render_markdown(report) -> str`: corpus line (id, digest, docs); summary table per producer; per-document table; failure counts; silent-wrong rows (codes + indices; text only with `--show-examples`); "how to read" note.
    - `main(argv=None) -> int`: `--synthetic` (default), `--corpus DIR`, `--producer NAME[,NAME]`, `--json PATH`, `--md PATH`, `--show-examples`, `--validate-corpus`, `--write-fixtures DIR`; exit 0/2/3. Console prints the summary table.
    - Never imports Qt and never opens a ledger database.

#### 3. `docs/statement_corpus.md` (Create, 2a)

*   **Type / Scope**: Labelling guide and privacy rules for the real corpus.
*   **Proposed Changes**: corpus layout; manifest and label field reference; how to label (date as printed, full description with wrapped text joined by single spaces, signed amount, running balance when printed, expected candidate count and oracle); redaction and privacy (keep real statements outside the repo, redact account/card numbers, names and addresses, set `"synthetic": false`, examples off by default, no network); `--validate-corpus`; how to run `--corpus`; known limits (no OCR for scans).

#### 4. `Changelog.md` (Modify, 2a)

*   **Type / Scope**: Release notes.
*   **Proposed Changes**: `[Unreleased]` subsection "Statement measurement harness and synthetic corpus". No `APP_VERSION` bump; new modules carry `For CogniFinance ver 0.9.73`.

#### 5. `test/test_statement_corpus.py` (Create, 2a)

*   **Type / Scope**: Corpus tests.
*   **Proposed Changes**: validation (valid synthetic corpus; missing manifest key; bad date; bad amount; duplicate id; wrong `rows_expected`; sha mismatch; unknown oracle); generator determinism (two runs → identical manifest, labels and PDF bytes); the ten expected ids/tags; labels match specs; every PDF opens in pdfplumber and the scanned one has no text; `corpus_digest` stable.

#### 6. `test/test_statement_eval.py` (Create, 2a)

*   **Type / Scope**: Harness/metric/taxonomy tests.
*   **Proposed Changes**: matching cases (exact; date wrong; sign wrong; truncated; extra; missed with `WRAPPED_DESCRIPTION` cause); metric formulas (perfect producer → recall 1, precision 1, silent-wrong 0; injected default-postable wrong row → silent-wrong 1 and rate over label rows; flagged wrong row not silent); taxonomy codes; `EvaluationLedger` surface and no-write; `evaluate_corpus` on a tiny temp corpus with a fake producer; JSON/Markdown shape and deterministic ordering; `--validate-corpus`; CLI exit codes; digest in the report; the `deterministic` baseline on the synthetic corpus shows the expected failures (wrapped rows missed, generic layouts unsupported, headerless/scanned abstentions, CIBC/Tangerine clean parsed); no Qt import.

### 2b — positional extraction, templates, auto chain

#### 7. `statement_templates.py` (Create, 2b, Qt-free) and `statement_templates/shipped/*.json` (Create)

*   **Type / Scope**: Declarative template schema, loader, validator, matcher.
*   **Proposed Changes**:
    - `TemplateError(ValueError)`; `Template` dataclass (or validated dict) with `id`, `bank`, `statement_type`, `title_markers`, `header_required`, `header_optional`, `columns`, `date_formats`, `amount_style`, `sign_rule`, `account_type`, `opening_balance_tokens`, `closing_balance_tokens`, `total_tokens`.
    - `load_templates(directory=None) -> list[Template]`: load `shipped/*.json` (or the given directory), validate types/keys and enums (`statement_type` in bank/credit_card; `sign_rule` in balance_chain/debit_credit/cr_dr/parentheses/default_outflow; `account_type` in BANK/CREDIT_CARD), reject unknown keys; sorted bank-specific then generic, id order.
    - `match_template(text_sample, bank=None, statement_type=None) -> Template | None`: filter by bank (a `generic` template matches any bank; a named template only its bank) and by statement_type when not `"auto"`; then `title_markers` any-of in the sample (case-insensitive) and all required header tokens present in a header-like line; first match.
    - Shipped files: `tangerine_bank.json`, `cibc_credit_card.json`, `generic_bank_columns.json`, `generic_credit_card_columns.json`, `european_comma_bank.json`, `cr_dr_bank.json`, each with the exact header tokens, date formats, amount style, sign rule, account type and balance/total tokens matching the synthetic corpus.

#### 8. `positional_extract.py` (Create, 2b, Qt-free)

*   **Type / Scope**: positional engine and row sources.
*   **Proposed Changes**:
    - `ROW_Y_TOLERANCE = 2.0`; `DATE_FORMATS_DEFAULT` (ISO, `%d %b %Y`, `%b %d %Y`, `%d %b %y`, `%d.%m.%Y`, `%d/%m/%Y`, with locale order `DMY`/`MDY` from the template or `DMY` default).
    - `_lines(page)`: `extract_words(use_text_flow=False)` → cluster by `top` within tolerance → lines with words, text and x-ranges.
    - `_find_header(lines, template)`: header = first line among the first 15 non-empty lines whose words contain the allowed column tokens (template `columns` tokens or the default vocabulary); returns `(line_index, {column: (x0, x1)})` with spans from header words and midpoints between adjacent spans; `None` if no header.
    - `_parse_amount(text, style)`: strip currency symbols/spaces; parentheses → negative; trailing/leading `CR`/`DR`; decimal/thousands per style or auto (rightmost separator); returns `Decimal` quantized 2dp or None.
    - `_parse_date(text, formats)`: tries the ordered formats; returns ISO or None.
    - `_build_rows(lines, header_index, columns, template)`: date-anchored starts; cells per column; continuation lines (no parseable date, words in the description column) append to the previous row's description with a single space; opening/closing/total lines recognised; non-row lines recorded in `skipped_lines` with a reason; a row with an unparseable amount/date/balance goes to `skipped_lines` and counts as an unreadable candidate.
    - `_sign_and_validate(raw_rows, layout, opening, closing, total)`: sign and `balance_check` per rule; credit-card total: `ok` and `oracle="statement_total"` when the signed sum equals the declared total, `mismatch` with a detail when it differs, `unverified`/`oracle="none"` when no total; bank chain: `ok`/`mismatch`/`unverified`, `oracle="balance_chain"` when an opening/chain exists else `"none"`.
    - `extract_statement(pdf_path, ledger, template=None) -> (rows, diagnostics)`: pipeline above; raises `UnsupportedStatementError("No extractable text found in the PDF.")` on an empty text layer and `UnsupportedStatementError("Layout could not be resolved")` when no header/template; returns ledger-ready lines via `raw_rows_to_import_lines(raw, ledger)` and diagnostics `{producer, layout, bank, statement_type, skipped_lines, balance_mismatches, opening_balance, closing_balance, rows_on_document, oracle}`.
    - `PositionalRowSource.parse`: `extract_statement(path, ledger, template=None)`.
    - `TemplateRowSource.parse`: read the text sample; `match_template`; if none raise `UnsupportedStatementError("No template matched this statement")`; `extract_statement(path, ledger, template=tpl)`.
    - `AutoRowSource(parser=None)`: deterministic via `DeterministicRowSource(parser=self._parser)` when `_parser` is given, else the default; on `UnsupportedStatementError` only: read the sample text; if empty raise `UnsupportedStatementError("No extractable text found in the PDF.")`; try `match_template` → template extraction; else positional extraction; a layout-unresolved positional error becomes `UnsupportedStatementError("Unrecognised statement layout — the PDF was not imported.")`; any other exception propagates.
    - `positional_extract.py` imports `parser_integration`, `statement_templates`, `row_source`; it does not import `pdf_import`.

#### 9. `parser_integration.py` (Modify, 2b)

*   **Type / Scope**: Exception type only.
*   **Proposed Changes**: add `class UnsupportedStatementError(ValueError)`; raise it at the four sites ("Unable to detect bank. Please choose the bank manually.", "Unable to detect statement type. Please choose Bank Account or Credit Card manually.", "Unsupported bank: ...", "CIBC bank statement parser not implemented yet.") with the same messages; no parsing logic change; existing `except ValueError` callers and pinned tests keep working.

#### 10. `pdf_import.py` (Modify, 2b)

*   **Type / Scope**: default row source for the worksheet thread.
*   **Proposed Changes**: `PdfWorksheetThread.__init__` builds `AutoRowSource(parser=lambda path, ledger, bank=None, statement_type="auto": parse_statement_to_transactions(path, ledger, bank=bank, statement_type=statement_type))` when `row_source is None` (import `AutoRowSource` from `positional_extract`); `PDFImportThread` keeps `DeterministicRowSource` as its default (pinned tests unchanged); no other change.

#### 11. `worksheet.py` and `import_worksheet_dialog.py` (Modify, 2b: whole-file total oracle)

*   **Type / Scope**: Oracle vocabulary and coverage copy.
*   **Proposed Changes**:
    - `worksheet.py`: `READY_ORACLES = {"balance_chain", "statement_total"}`; prepare and `validate_after_edit` treat a row as `Ready` when `tx.get("balance_check") == "ok"` and the file's oracle is in `READY_ORACLES`; `Needs a check` on `mismatch`; otherwise `Unverified`. Coverage counts stay computed from rows (non-dropped `Ready` rows = proven; `{n}` = non-dropped rows read).
    - `import_worksheet_dialog.py`: coverage line by oracle: `balance_chain` keeps "Balance check passed for all {n} rows." / "Balance check passed for {proven} of {n} rows."; `statement_total` adds "Statement total matched for all {n} rows." / "Statement total matched for {proven} of {n} rows."; `none` keeps "No independent balance check for this format; rows are postable but unverified." Per-file coverage clauses: `"{file}: balance check passed for all {n} rows"` / `"{file}: balance check passed for {proven} of {n} rows"` / `"{file}: statement total matched for all {n} rows"` / `"{file}: statement total matched for {proven} of {n} rows"` / `"{file}: no independent balance check for this format"`. Aggregate: shown only when all files share the same oracle; omitted when oracles differ (per-file clauses carry it); the no-independent sentence only when every file is `none`.
    - `FileRecord.oracle` documented as `"balance_chain" | "statement_total" | "none"`; `parser_integration` diagnostics from the Slice 1 parsers stay `balance_chain`/`none`.

#### 12. `test/test_positional_extract.py` (Create, 2b)

*   **Type / Scope**: Engine and row-source tests.
*   **Proposed Changes**: line clustering; header/column detection with and without a template; wrapped description joining; `_parse_amount` (comma decimal, dot thousands, NBSP, parentheses, CR/DR, currency symbols, minus, unparseable); `_parse_date` (all formats, locales, unparseable); sign rules (`balance_chain` ok/mismatch/unverified; `debit_credit`; `cr_dr`; `parentheses`; `default_outflow`); statement-total ok/mismatch/none; census and shortfall; abstention (headerless, empty text, no template matched); template load/validate/invalid-schema/match order; the synthetic corpus extraction expectations (clean layouts parse; headerless/scanned abstain); `raw_rows_to_import_lines` reuse and `RowSource` contract.

#### 13. `test/test_auto_row_source.py` (Create, 2b)

*   **Type / Scope**: Auto chain, app path, exception type.
*   **Proposed Changes**: deterministic first for CIBC/Tangerine synthetic PDFs (template/positional not called); fallback on `UnsupportedStatementError` to template then positional; non-unsupported exceptions propagate; all-abstain raises `UnsupportedStatementError` with "Unrecognised statement layout"; `UnsupportedStatementError` is a `ValueError` and the four `parser_integration` sites raise it with unchanged messages; `PdfWorksheetThread` default source imports a generic template PDF through `prepare_worksheet` end-to-end (rows, states, census, oracle `statement_total` / `balance_chain`); `PDFImportThread` still uses the deterministic parser (pinned suites unchanged).

#### 14. `test/test_worksheet.py`, `test/test_import_worksheet_dialog.py` (Modify, 2b)

*   **Type / Scope**: Slice 1 tests for the new oracle value.
*   **Proposed Changes**: `statement_total` file with `balance_check="ok"` → `Ready`; `mismatch` → `Needs a check`; no total → `Unverified`; `validate_after_edit` with `file.oracle="statement_total"`; coverage copy (all matched / partly matched / mixed-oracle per-file clauses); existing `balance_chain`/`none` cases unchanged.

#### 15. `Changelog.md` (Modify, 2b)

*   **Type / Scope**: Release notes.
*   **Proposed Changes**: `[Unreleased]` subsection "Positional extraction, statement templates and statement-total validation".

#### 16. `docs/designs/measurement_and_positional_extraction.md`

*   **Type / Scope**: Final design document (this draft, finalized).
*   **Proposed Changes**: Save the approved design; review record and reports alongside the Slice 1 ones.

### Verification Plan

*   **Interpreter**: `python` below means
    `C:\Users\Jeremy\Project\.venv\Scripts\python.exe` (Python 3.14), with
    `QT_QPA_PLATFORM=offscreen` and `QT_API=pyside6`.
*   **2a focused tests**: `python -m pytest test/test_statement_corpus.py test/test_statement_eval.py -q`;
    then the harness CLI: `python statement_eval.py --synthetic`,
    `python statement_eval.py --synthetic --validate-corpus`,
    `python statement_eval.py --write-fixtures <tmpdir>` and `--corpus <tmpdir>` on
    the written fixtures (same numbers), and `--json`/`--md` output paths.
*   **2b focused tests**: `python -m pytest test/test_positional_extract.py test/test_auto_row_source.py test/test_worksheet.py test/test_import_worksheet_dialog.py -q`;
    then `python statement_eval.py --synthetic --producer deterministic,template,positional,auto --md report.md --json report.json`.
*   **Gate 1**: `python -m pytest test -q --ignore=test/ui` (green, exit 0).
*   **Gate 2**: `python -m pytest test/ui -q` (green, exit 0).
*   **2b acceptance evidence and bar**: the card attaches the harness report for
    `deterministic`, `template`, `positional` and `auto` on the synthetic corpus.
    A shipped template must show `silent_wrong == 0` and `recall >= 0.95` on every
    document it matches; the bare positional producer must show `silent_wrong == 0`
    and `recall >= 0.95` on every clean generic/European/CR-DR document;
    `headerless_ambiguous` and `scanned_empty` must abstain; the CIBC/Tangerine
    clean and wrapped documents must keep the deterministic path as the first
    producer. A template or the positional fallback that misses the bar is not
    enabled (excluded from `shipped/`, or the auto chain keeps only the template
    step) and the report says which and why.
*   **Manual checks**: run the CLI on the synthetic corpus and read the report;
    `--write-fixtures <dir>` then import `generic_bank_columns.pdf` and
    `generic_credit_card_columns.pdf` through the app (worksheet, coverage line,
    summary); import `headerless_ambiguous.pdf` (file error "Unrecognised
    statement layout"); import `scanned_empty.pdf` (file error "No extractable
    text found in the PDF."); import a CIBC/Tangerine synthetic PDF (deterministic
    path, unchanged states); re-import the same generic PDF (already-imported
    skip); run `--validate-corpus` on a hand-made small real-format corpus.
*   **Rollback**: revert the touched files; no schema, no migration; the 2b
    oracle extension is additive (a file with `balance_chain`/`none` behaves as
    before).

