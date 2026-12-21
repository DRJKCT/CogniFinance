# Stage 8 — Resolution Report

**Target:** `docs/designs/prewrite_import_worksheet.md` (revised again)
**Findings resolved:** `worksheet_intermediate_zoom_out_report.md`
**Decision:** apply fixes and run the one allowed Stage 8 re-audit.

## Blockers

| Finding | Resolution |
|---|---|
| B1 — N=0 re-import dead end | Primary action is now three-way: "Post N rows" (N > 0), "Review D possible duplicates" (N = 0 with Possible match rows), or "Done" (N = 0, rows exist, nothing postable). Review/Done post nothing and proceed to `_on_pdf_finished` (merge dialog / summary); Close/Cancel with postable rows stays the silent cancel. Added `duplicates_only`, `nothing_to_post`, `no_rows` outcomes; CUJ 5 and CUJ 6 rewritten; app-path tests added. |
| B2 — merge-reject writes outside the writer | Declined matches in the PDF path are mapped from the rejection's `imported_id` to the staged row and posted through `post_worksheet_rows(..., allow_possible_match=True)`. `_process_rejected_matches` remains for OFX and direct callers only. The run log is written after the merge dialog, so `posted` includes declined-match posts and `rejected_match_posts` records them; the button count, summary and log agree. CUJ 5 and Behaviour Deltas updated. |
| B3 — id undefined for rejected rows | `imported_id` is computed at prepare for **every** row: date part is the normalised date or `?` + raw date; amount part is `Decimal` or raw text; occurrence keyed on those. Never recomputed on edit. CUJ 4 and the Decision 5 text updated; test bad-date → edit → post → re-prepare → Already imported. |

## Majors

| Finding | Resolution |
|---|---|
| M1 — `is_import_running()` scope | `is_import_running() = self._pdf_session is not None or self._active_import_thread() is not None`; OFX/CSV keep the thread path; `_refuse_second_import` uses it; `shutdown()` handles both. |
| M2 — error path / `shutdown()` cannot clear session | Session holds `dialog` and `outcome`; new `_on_pdf_error` closes progress, rejects the dialog, clears the session, re-enables the button, writes one log line (`parse_failed`/`post_failed`); `shutdown()` calls `dialog.reject()` in review and is tested by direct call. |
| M3 — oracle requires closing balance | `oracle = "balance_chain"` when `opening_balance is not None` (the chain's precondition). Closing balance is not compared; recorded in Risks; test opening-present/closing-absent. |
| M4 — oracle overcounts dated footers / zero rows | Candidate = start-anchored `TANGERINE_BANK_DATE_RE.match`, at least two `TANGERINE_BANK_AMOUNT_RE` matches, first amount non-zero, before skip keywords. Tests: clean fixture shortfall 0, dated footer excluded, zero-amount excluded, lost row shortfall 1. `rows_parsed = len(rows)`. |
| M5 — verdict counts overlap / Dropped | Verdict parts are disjoint: rows read, ready, unverified, need a check, cannot be posted, already imported, possible duplicates, dropped. No "can be posted" total; Post count is checked rows. Verdict/coverage/census recompute after edit/drop. |
| M6 — select-all includes `Needs a check` | Label "Select all Ready and Unverified rows"; checks Ready + Unverified only; test added. |
| M7 — `parse_ms`/`post_ms` not derivable | `WorksheetData.prepare_ms` and `PostSummary.post_ms` computed by the functions; `build_run_record` takes them from data/post. |
| M8 — run log consumer / speculative fields | Consumer named (a person in this slice; Slice 2 measurement harness; `run_id` for future ledger-history link). Dropped `source` and `cancelled`; kept the fields that are derivable or needed for one line per outcome. |
| M9 — pre-write refusals shown as "rejected by the ledger" | `build_review_dict` puts `post.refused` in `rejected_by_ledger` and `Cannot post` rows + file errors in a new `not_posted` key. `_on_pdf_finished` renders `not_posted` as "N row(s) were not posted" / "=== Rows not posted ===", keeps the pinned `rejected_by_ledger` wording, and handles `cancelled` with the "Posted X of Y" copy. New detail test for `not_posted`. |
| M10 — wrapper contract under-specified | Wrapper accepts all postable rows (Ready, Unverified, Needs a check), emits `error_signal` only when `imported == 0` and a file error exists, otherwise `finished_signal`; retains `files`, `bank`, `statement_type`, `row_source`, `_cancelled`, `request_cancel()`, `TypeError`; no run-log write; recorded in Risks and Decision 12. |
| M11 — row-source seam elided | Protocol inline: `RowSource.parse(path, ledger, bank=None, statement_type="auto") -> (rows, diagnostics)`; threads build the late-bound `DeterministicRowSource`; `prepare_worksheet` requires a source and builds no default. |
| M12 — DIAG fixtures lack new keys | Missing `rows_on_document`/`oracle` mean `None`/`"none"`, rows Unverified. |

## Nits

- CUJ 4 and copy now use `"05/01/2026"` (a genuinely unreadable date).
- `import_rules.py` kept (small, pure); display helpers moved to the dialog
  module. Folding it into `worksheet.py` was considered and rejected to keep the
  pure-rules module small; the file count is stated in the plan.
- Derived counters removed from `WorksheetData`; `build_review_dict` and the
  dialog compute counts from rows/files.
- `preflight_row` returns `(lines, ())` or `(None, reasons)`; the checked set is
  named and the FX-line/line-balance checks are the post-time backstop.
- Leftover "both post actions" removed.
- Run-log write order stated: after the merge dialog, before the summary box.
- `tour_steps.py` copy and `AGENTS.md` PyQt6 corrected, both added to target
  files; `test/test_pdf.py` removed from the passing-suite list and described as
  a skipped standalone script.
- Multi-file `rows_on_document` log aggregation: sum when all known, else null.
- `coverage_label`/`census_label` are multi-line; per-file blocks specified.
- Drop is disabled for `Possible match` rows.
- Cancelled-post-zero copy: "Nothing was posted; the import was cancelled."
- Whole-slice rationale added as Decision 16 and Alternative I.
- `SourceSpan` remains unused; recorded in Future Improvements.

## Residual risks

- Tangerine-only census; a candidate line missing an amount or carrying zero is
  not counted.
- Closing balance not compared.
- Bad-date rows re-import as Cannot post if the raw date text changes.
- Merge confirm stays outside the writer and log; helpers keep their date
  fallback.
- No whole-file credit-card check; all credit-card rows Unverified.
- Run log plaintext, capped, no hash chain.
