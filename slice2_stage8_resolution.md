# Slice 2 — Stage 8 Resolution Record

**Findings source:** `slice2_intermediate_zoom_out_report.md` (Stage 8
Intermediate Zoom Out; 2 blockers, 7 majors, 10 nits).
**Action:** every finding was evaluated as valid and applied in the third
revision of `docs/designs/measurement_and_positional_extraction.md`. The
disposition detail is recorded in the Stage 8 report (the "Fix applied" /
"corrected" / "added" lines of each finding). Summary:

- **B1** positional `credit` token and `debit_credit`: removed `debit_credit`,
  the `debit`/`credit` default and logical columns, and `locale_order`; three
  sign rules remain; `sign_rule == credit_card_charges` tested on
  `cibc_credit_clean`.
- **B2** `header.forbidden` detection: logical-column vocabulary stated;
  `forbidden` detected through template `columns` ∪ default vocabulary;
  `cr_dr_bank` non-match test; all seven shipped templates valid.
- **M1** baseline arithmetic: `Ready` 6, `Unverified` 9, 15 extracted rows,
  18 label rows, `recall = 0.833`, `precision = 1.0`, `row_accuracy = 0.722`,
  `ORACLE_MISMATCH` 1; baseline assertions include extracted rows and states.
- **M2** Tangerine credit-card regression: `tangerine_credit_total` fixture,
  `tangerine_credit_card` template, `%d-%b-%Y` date support; R10 states the
  unsupported wrapped-continuation case.
- **M3** recompute matched branch: resets every `total_rejected` row including
  dropped ones; dropped rows untouched only in the not-matched branch; `{n}`
  excludes dropped rows.
- **M4** `_apply_total_recompute()` recomputes every `statement_total` file;
  two-file Select-all test.
- **M5** real-corpus hand-off: D15 records owner decision, composition,
  storage, validation, record, and the 2b-1/2b-2 approval record; R15 and
  Verification updated.
- **M6** currency markers: collect and resolve (one → use; several → abstain;
  none → CAD); `US$`/`C$` markers; `$`-only limit in R7; conflict test.
- **M7** run-log v2 dropped; `FileRecord.producer` stays; run log v1 unchanged;
  Slice 1 Decision 17 superseded explicitly; per-file log field is a Future
  Improvement.
- **N1–N10** applied: no-text claim scoped; compensating-error test moved to
  2b-1; candidate predicate reads the date-column cell with month-name
  alternation; jitter gaps and column confinement stated; template → positional
  → abstain wording; `attempted` defined; CUJ 11 for the currency guard; `{n}`
  semantics; `oracle_checked`/`oracle_mismatch` field names; `bar.pass` requires
  all three producers; `_coverage_state` unchanged; planned artifacts marked.

**Document state after this resolution:** 16 synthetic documents (400 truth
rows; 397 label rows on 14 expected-rows documents); 7 shipped templates;
`template`/`positional` expect 14 attempted, 397 paired/correct, `silent_wrong`
0, 2 abstentions; `auto` the same with `census_ok` 13 and `census_unknown` 1;
`deterministic` baseline 6 attempted, 18 label rows, 15 extracted, 15 paired,
13 correct, `silent_wrong` 2, `ORACLE_MISMATCH` 1. Stage 9
(Implementation Readiness) runs next on the Detailed Implementation Plan.
