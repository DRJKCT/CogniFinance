# Stage 7 — Resolution Report

**Target:** `docs/designs/prewrite_import_worksheet.md` (revised; 894 lines,
Detailed Implementation Plan starts at line 748)
**Findings resolved:** `worksheet_critic_report.md` (design, structural, style)
**Decision:** apply the following fixes to the design.

## Fixes applied

| Finding | Resolution |
|---|---|
| B1 duplicate ownership split / "only writer" false | `post_worksheet_rows` is the only writer of new statement rows. `SuggestedMatchesDialog` and `_process_confirmed_matches` / `_process_rejected_matches` remain the only writers for merge decisions, after posting, unchanged. The worksheet shows `Possible match` rows as information and does not post or edit them. Added a Duplicate Classes table and Alternative H for moving merge pre-write (rejected). |
| B1 state model omits already-imported | Added `Already imported` state, computed by `_imported_id_exists` after the matcher (same order as today), not postable, counted as `skipped_duplicates`, kept in the summary. The matcher-first order keeps exact-re-import merge suggestions as they are today. |
| B2 census cannot fire / rows_unreadable undercounts | Census oracle limited to Tangerine bank statements: `rows_on_document` counts date-anchored lines via `TANGERINE_BANK_DATE_RE` before skip filtering; `shortfall = max(0, on_document - rows_parsed)`; `lines_skipped` reported separately. Other formats say completeness cannot be checked. `rows_unreadable` as a row count removed. |
| B3 `ready` without an oracle / validation coverage missing | Added per-file `oracle` (`balance_chain`/`none`) and `proven_rows`; `Ready` only when the balance chain checks the row and it passed; `Needs a check` on mismatch (default unselected); `Unverified` on `unverified`, missing `balance_check`, or no-oracle file (default checked, coverage line states the limit). Credit-card whole-file check is an explicit non-goal for this slice. |
| B4 missing CUJs, Risks, NFRs, Decisions, Resources | Added all sections in the sibling design's shape: 8 CUJs, Non-Functional Requirements, Risks and Limits, Decisions Carried from Review, Additional Resources, Future Improvements. |
| B5 parse failure discards already-parsed files | Per-file error records in `WorksheetData`; the bad file is listed in the dialog and the good file's rows can be posted. The compatibility wrapper preserves the existing partial-failure summary contract (`test_p1_import_correctness.py:225–258`). The "one behaviour change" claim is replaced with a Behaviour Deltas table. |
| M1 duplicate classification goes stale | Recorded as a limit in Risks; the matcher runs at prepare and the merge dialog re-reads the ledger after posting. No extra revalidation is added in this slice. |
| M2/M5 edited rows rotate the fingerprint | `imported_id` is computed from parsed values and never recomputed on an edit; `row_key` is stable; edits change posted content only. Re-import skips the edited row as already imported; recorded in Decisions and Risks. |
| M3 ledger refusals not pre-flighted | `import_rules.preflight_row` runs `lines_for_posting`, account resolution and the period-lock check in prepare; failures are `Cannot post` with the ledger's reason. Post-time refusal stays as the race backstop. |
| M4 date fallback in four places | Single normaliser in `import_rules`; the worksheet treats `None` as `Cannot post`; `_attach_statement_ids` moved to `import_rules` without the today fallback. The two post-write merge helpers keep their fallback and are recorded in Risks/Non-Goals (only reached with parsed dates). |
| M5 Qt-free module cannot use `pdf_import` helpers | New Qt-free `import_rules.py` owns `normalize_statement_date`, `lines_for_posting`, `attach_statement_ids`, `preflight_row`; `pdf_import` re-exports the first two. Merchant learning is passed to `post_worksheet_rows` as a callback. |
| M6 thread lifecycle across dialog | `ImportManager` owns a `_pdf_session` (parse → review → post); `is_import_running`, `_refuse_second_import` and `shutdown` read the session; progress-dialog Cancel is wired to the active worker; cancel paths for parse, dialog and post are specified. |
| M7 `PostSummary` vs `review` dict | `build_review_dict(data, post)` is the single adapter producing the existing keys; `_on_pdf_finished` is otherwise unchanged. |
| M8 run log inside the writer | New `import_run_log.py`; `import_manager` writes one line per terminal outcome, capped at 500 lines, path parameter; `IMPORT_RUN_LOG_PATH` added to config and `test/conftest.py`; plaintext and non-tamper-evident disclosed in Risks; merge outcomes not logged (stated). |
| M9 per-row table vs exception review | Rows ordered exception-first (Cannot post, Needs a check, Possible match, Already imported, Dropped, Unverified, Ready; by amount within a state); verdict line carries the batch counts; 500-row construction test; single "Post N rows" action with the count. |
| M10 batch-owner / cancel statements | Posting stays row-by-row `persist=True`, no ledger batch; the batch-owner sentence and Alternative E premise removed; cancel wiring added. |
| M11 compatibility-wrapper condition | Decided: `PDFImportThread` stays as a delegating composition for tests/direct callers; production uses the two workers and the dialog; eight suites named; concurrency test updated. |
| M12 multi-file aggregation | Per-file `FileRecord` with counts, coverage and error; totals summed; coverage/census shown per file. |
| M13 Simple Review double review | Stated in Decisions, Goals, CUJs and a dialog footer notice: posting does not mark rows reviewed; accepted rows still appear in Review. |
| M14 "Rejected by author" ×7 | Removed from all alternatives; reasons state the trade-off or cite the brief's Non-Goals; Alternative H added. |
| M15 PyQt6 | Design now says PySide6 everywhere; `AGENTS.md` correction noted as separate. |
| M16 "Missing rows are invisible" uncalibrated | Problem reworded: skipped lines are reported after the import; rows absorbed by header/keyword filters are not. |
| M17 "append-only" overclaim | Replaced with plain statements: plaintext JSONL, no hash chain, not tamper-evident, 500-line cap. |
| M18 copy and counts | Added exact Copy strings section (verdict, coverage, census, state labels, shortfall checkbox, post button, edit dialog, outcomes, zero-row); one table of counts; buttons say "Post N rows"; "possible duplicates" instead of "duplicates". |

## Deliberately contested / deferred

- **Credit-card whole-file total check** — the brief asks for it; this slice
  marks credit-card rows `Unverified` and defers the check (Non-Goal, Risks,
  Future Improvements).
- **Exception-only filter** — exception-first ordering is implemented; hiding
  ready rows is deferred (Future Improvements), so the Post count always
  matches visible checked rows.
- **Moving duplicate merge pre-write** — rejected (Alternative H); the merge
  dialog stays post-write.
- **Date fallback in the two post-write merge helpers** — out of scope in this
  slice; recorded in Risks.

## Residual risks carried to Stage 8

- Tangerine-only census; other formats report completeness unknown.
- Edited rows keep the statement id; re-import skips them as already imported.
- Merge path and its date fallback stay outside the worksheet and the run log.
- Exact re-import of an unreconciled row may still be a Possible match, as
  today.
- `PDFImportThread` remains a test compatibility composition, not a production
  path.
