# Stage 9 — Implementation Readiness Report (Consolidated)

**Target:** `docs/designs/measurement_and_positional_extraction.md`, Detailed
Implementation Plan, Verification Plan and Review Record (lines 855–1103 at
review time; third revision), feature half read as context.
**Reviewers:** implementation readiness, codebase details, style.
**Standard:** `implementation-readiness-standard.md` (style: persona checks and
sibling comparison).

**Verdict: not ready at review time; no unresolved blockers after the fixes
recorded in `slice2_stage9_resolution.md`.** The arithmetic and the chain trace
out correctly against the real parser code (confirmed independently by three
reviewers), and the pinned-suite compatibility checks hold. The defects were
scope/ordering/contract precision in the plan and two fixture/field problems
that would have made the asserted numbers unattainable.

## Confirmed holding

- **Corpus and bar arithmetic** (re-derived from the table): 16 documents, 400
  truth rows, 397 label rows on 14 expected-rows documents; `template`/
  `positional` states 376 `Ready` + 18 `Unverified` + 3 `Cannot post` = 397;
  `census_ok` 14, `oracle_checked` 14, `oracle_mismatch` 0; `auto` `census_ok`
  13 + `census_unknown` 1 (clean CIBC deterministic reports no count),
  producers deterministic×2 + template×12; deterministic baseline 6 attempted,
  18 label rows, 15 extracted, 15 paired, 13 correct, `recall` 0.833,
  `precision` 1.0, `row_accuracy` 0.722, silent-wrong 2, states `Ready` 6 /
  `Unverified` 9, `UNSUPPORTED_FORMAT` 10, `MISSED_ROW` 3 `UNMATCHED_LINES`,
  `ORACLE_MISMATCH` 1, `census_ok` 2 / `census_unknown` 4.
- **Chain behaviour against real code:** the CIBC-payee decoy returns 0 rows +
  skipped lines without raising; the clean CIBC header line is skipped by the
  `Trans`+`date` pattern; the clean Tangerine file has zero skipped lines; the
  Tangerine total line is skipped `UNMATCHED_LINE`; the EUR→CAD guard hits the
  `foreign` empty branch; `_coverage_state` already yields `Ready` only for
  `balance_chain` + `ok`; the four unsupported raise sites and ten skipped sites
  are exact; `FileRecord` positional constructions keep working when fields are
  appended; the run log is genuinely unchanged; `PDFImportThread` is untouched
  by the 2b-2 change; `test_row_source.py` and `test_p1_import_correctness.py`
  seams hold.

## Blocker at review time

**B1 (implementation readiness, codebase details, style) — the 2a baseline
depended on structured fields scheduled in 2b-1; and the CIBC lazy
description/category split made the clean CIBC rows wrong.**
- (a) 2a's `abstention_ok`/`UNSUPPORTED_FORMAT`/`MISSED_ROW` cause numbers need
  `UnsupportedStatementError.code`, `FileRecord.failure_code` and skipped-line
  codes, which were placed in 2b-1 (`FileRecord.producer`,
  `declared_total`/`statement_total_ok` too).
- (b) `CIBC_LINE_RE` splits lazily: `Nov 05 Nov 06 COFFEE SHOP Dining 20.00`
  yields description `COFFEE` and category `SHOP Dining` (the existing suite
  pins that behaviour), so a `COFFEE SHOP` label would score
  `DESCRIPTION_TRUNCATED` on clean CIBC rows → silent-wrong in `auto` → the bar
  could never pass.

**Resolved by:** moving `UnsupportedStatementError` + `.code` at the four
sites, the ten skipped-line codes and `FileRecord.failure_code` (with the
`worksheet.py` import) into **2a**; pinning CIBC rows to **one-word
descriptions** with the category in the Category column (`COFFEE Dining`,
`GROCERY Groceries`, `TRANSIT Transit`; wrapped row `AMAZON Dining` +
continuation `ORDER 5678`, truth `AMAZON ORDER 5678`; deterministic reads
`AMAZON`, a proper prefix → `DESCRIPTION_TRUNCATED`); pinned row texts for all
parser-attempted documents and an exclusion rule for the parsers' substring
filters.

## Major findings (all resolved)

- **Plan template (readiness M1, M2):** add `### Target Files to Create/Modify`
  and a `Type / Scope` line for every item (12 of 18 lacked it); add phasing and
  checkpoints (2a items 1–2 then 3–7; 2b-1 items 8–13 with a pinned-suite
  checkpoint before the engine; 2b-2 item 19).
- **Focused commands (readiness M3/M7, codebase M7):** 2b-1 focused command now
  includes `test_statement_eval.py`, `test_row_source.py`, `test_import_run_log.py`
  and `test_parser_census.py`; 2b-2 focused command includes `test_row_source.py`;
  2a focused command covers all touched/pinned suites.
- **2b-2 assertion flip (readiness M4):** item 19 now says to flip the 2b-1
  `PdfWorksheetThread` default-source assertion and keep the `PDFImportThread`
  deterministic assertion.
- **Bar block (readiness M5):** `thresholds` gains
  `state_counts: {"Ready": 376, "Unverified": 18, "Cannot post": 3}` so every
  bar line has a pass/fail entry; `bar.pass` is `null` when no producer in
  `applies_to` is registered.
- **Assertion homes (readiness M6):** aggregate tuples are asserted in
  `test_statement_eval.py`; per-document rows/states in
  `test_positional_extract.py` and `test_auto_row_source.py`; the Verification
  text says so.
- **80-character description cap (readiness M7, codebase M6):** stated in D8
  and R16, in the corpus rules (`validate_corpus` rejects labels over 80; the
  corpus test asserts it), and in the labelling guide; labels carry the posted
  description; CUJ 8 reworded; the real-corpus hand-off and R16 record it.
- **Skipped-site table (codebase M1, readiness M1):** added the tenth site,
  CIBC "matched the transaction format but the amount could not be parsed" →
  `AMOUNT_UNPARSEABLE`.
- **`FileRecord`/`StagedRow` field order (codebase M2, readiness M2):** new
  `FileRecord` fields appended after `oracle`/`failure_code`; `total_rejected`
  after `match`; existing positional constructions keep working; the plan says
  so.
- **Per-file mismatch `{sum}` (codebase M3):** `FileRecord.rows_total` added
  (computed in prepare and recompute); per-file clause uses `declared_total` and
  `rows_total`; the incomplete-total variant of the per-file clause is defined.
- **`extract_statement` signature (codebase M4, readiness M4):**
  `extract_statement(pdf_path, ledger, template=None, statement_type="auto", bank=None)`;
  `PositionalRowSource`, `TemplateRowSource` and `AutoRowSource` forward
  `statement_type` and `bank`; template values win.
- **Parser-attempted row texts (codebase M5):** all row texts pinned in the
  corpus table plus the exclusion rule for Tangerine-bank keywords,
  Tangerine-credit-card header keywords and CIBC header/footer pairs.
- **Post guard contract (readiness M3):** build `to_post` first, then recompute
  each `statement_total` file with accepted rows; on `False`, one `_refusal`
  per accepted row with the total reason and skip posting that file; other files
  proceed; the data mutation is intended; `PostSummary.refused` carries the
  reason.
- **`oracle_checked` (readiness M5):** defined as attempted documents that
  returned at least one row (any reported oracle, including `none`); deterministic
  `oracle_checked = 5`, `oracle_mismatch = 1`.
- **Template file names (readiness M7):** the seven `<id>.json` names are listed
  in Component 5, item 8, item 14 and the Verification/tests.
- **Packaging tests (readiness M8):** new `test_statement_templates.py` covers
  `config.statement_templates_dir(tmp_path)`/`sys._MEIPASS`, the spec `datas`
  entry and the resource-path note, and the `verify_dist` seven-name/JSON check
  on a fake `_internal` tree (seven good pass; six or malformed fail);
  `python packaging/tools/verify_dist.py` is named for a rebuilt `dist/`.

## Nits applied

`import sys` already in `config.py`; report paths in `<tmpdir>` and reports
attached to cards, not committed; "c3" named as the exploded-parser RuntimeError
case in `test_p1_import_correctness.py`; `locale_order` removed from the Review
Record; single Rollback bullet under Verification; item 18 finalisation
instructions; `auto` full tuple; item 2 baseline fields aligned with
Verification; template/config tests moved to `test_statement_templates.py`;
manual checks limited to CUJ 3–11; `slice2_delivery_report.md` named; Review
Record carries stage verdicts/counts; item 13 points at Component 10 for
coverage and Component 13 for strings; Additional Resources marks the 2b-1
config additions; the log call is the inline `.info(` at line 618 (outflow rows
only); `worksheet.py` imports `UnsupportedStatementError`; `PROJECT_ROOT` defined
and resolved; `_checked` assignment formula; restore-path recompute ordering;
spec resource-path note update; matched-branch state via `_coverage_state`;
new test modules add no import-time skip; logger saved/restored per run;
"deterministic" excludes `latency_ms`/`peak_python_mb`; cause source is
`data.skipped_lines`; `test_parser_census.py` named; four prepare unit cases
added; session-scoped corpus fixture suggested.

*Read-only review; no files were modified by the reviewers.*
