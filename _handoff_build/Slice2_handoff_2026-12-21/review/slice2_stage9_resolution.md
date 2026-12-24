# Slice 2 — Stage 9 Resolution Record

**Findings source:** `slice2_implementation_readiness_report.md` (Stage 9, three
reviewers: implementation readiness, codebase details, style). Verdict at review
time: not ready; 1–2 blockers (the 2a/2b-1 split of the structured failure
fields; the CIBC lazy description/category split), 6–8 majors, nits. Two
reviewers (implementation readiness, style) found no blockers; the codebase
reviewer and the readiness reviewer found the 2a baseline dependency, and the
codebase reviewer found the CIBC fixture blocker.

**Action:** every finding was evaluated as valid and applied in the fourth
revision of `docs/designs/measurement_and_positional_extraction.md`. The
disposition detail is in the Stage 9 report (the "Resolved by" / "applied"
lines). Summary:

- **Structured failure fields moved to 2a:** `UnsupportedStatementError`
  (`.code`, four raise sites), ten skipped-line `code` values,
  `FileRecord.failure_code` after `oracle`, `worksheet.py` import of the
  exception; the 2a harness can now compute document codes, abstention and the
  `MISSED_ROW` cause. `FileRecord.producer`/`declared_total`/`rows_total`/
  `statement_total_ok`, `StagedRow.total_rejected` and the total override,
  recompute and post guard remain in 2b-1.
- **CIBC fixture rows one word:** `COFFEE Dining 20.00`, `GROCERY Groceries
  45.00`, `TRANSIT Transit 30.00`; wrapped `AMAZON Dining 45.00` + `ORDER
  5678` (truth `AMAZON ORDER 5678`; deterministic reads `AMAZON` → proper
  prefix → `DESCRIPTION_TRUNCATED`). The deterministic baseline is 15 paired,
  13 correct, 2 silent-wrong; `auto` keeps clean CIBC on the deterministic path
  with zero silent-wrong, so the bar is attainable.
- **Parser-attempted texts pinned:** all row texts are in the corpus table;
  the exclusion rule for Tangerine-bank keywords, Tangerine-credit-card header
  keywords and CIBC header/footer pairs is stated and tested.
- **Plan template and sequencing:** `### Target Files to Create/Modify`,
  `Type / Scope` on all 19 items, phasing and checkpoints.
- **Focused commands:** 2a, 2b-1 and 2b-2 commands include every touched and
  pinned file (`test_statement_eval.py`, `test_row_source.py`,
  `test_import_run_log.py`, `test_parser_census.py`, `test_import_rules_base_currency.py`,
  `test_statement_templates.py`).
- **2b-2 assertion flip** stated; `PDFImportThread` deterministic kept.
- **Bar block:** `state_counts` check added; `bar.pass` null when no producer in
  `applies_to` is registered.
- **Assertion homes:** aggregate tuples in `test_statement_eval.py`;
  per-document rows/states in `test_positional_extract.py` and
  `test_auto_row_source.py`; baseline tuple in `test_statement_eval.py`.
- **80-character description cap:** D8, R16, corpus rules (`validate_corpus`
  ≤ 80, test asserts), labelling guide, CUJ 8, hand-off.
- **Tenth skipped site** added; **field order** stated; **`rows_total`** added
  for the per-file `{sum}`; **`extract_statement` signature** forwards
  `statement_type` and `bank`; **post guard** pinned (to_post first, recompute,
  `_refusal` per accepted row, skip file, others proceed).
- **`oracle_checked`** defined as attempted documents with ≥1 row; deterministic
  `oracle_checked = 5`, `oracle_mismatch = 1`.
- **Seven template file names** listed; **packaging tests** in
  `test_statement_templates.py`; `verify_dist.py` run named for a rebuilt dist.
- **All nits** applied (see the Stage 9 report).

**Document state after this resolution:** 16 synthetic documents; 7 templates;
19 plan items across 3 cards; 400 truth rows, 397 label rows, 14 expected-rows
documents; bar thresholds and expected numbers as in Verification.

**Next:** the Stage 9 terminal gate; on "conclude", update this document's
`Status` and the Review Record's Stage 9 row, write the delivery report, and
close the review.
