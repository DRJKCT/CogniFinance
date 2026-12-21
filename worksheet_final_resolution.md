# Stage 9 Re-audit — Final Resolution Report

**Target:** `docs/designs/prewrite_import_worksheet.md` (final; 2005 lines,
Detailed Implementation Plan from 1568)
**Findings resolved:** `worksheet_implementation_readiness_reaudit_report.md`
**Decision:** apply the final blockers/majors and finalize the review without a
second Stage 9 re-audit (the Stage 9 re-audit allowance is used).

## Blockers

| Finding | Resolution |
|---|---|
| B1 parse cancel unreachable | `WorksheetData.cancelled: bool`; `prepare_worksheet` checks `cancel()` before each file's read/hash/parse and returns `cancelled=True` on a stop; `_on_pdf_worksheet_ready` first checks `data.cancelled`, writes `build_run_record("cancelled_during_parse", self._log_files(session), data=None)`, calls `_finish_pdf_session()`, opens no dialog and emits nothing. This is the fourth write site in Decision 24 and the Run log. `PdfWorksheetThread`/`PdfPostThread`/`PDFImportThread` `run()` exception rules stated. |
| B2 wrapper merchant callback | `pdf_import._merchant_learning(ledger, tx, row)` looks up the module globals at call time; `PdfPostThread` and the wrapper both pass it; the wrapper accepts `postable_keys(data)`. `len(learning) == 2` holds. |
| B3 `Already imported` precedence | Decision 2 and the pipeline: matcher on valid rows → `Possible match`; then `_imported_id_exists` on every remaining row with an id (valid or invalid) → `Already imported`, overriding a row-rule failure; else row rules → `Cannot post`; else coverage. Bad-date → edit → post → re-prepare test added. |
| B4 Edit gate | Decision 25 and the state table: Edit enabled only for `Ready`, `Unverified`, `Needs a check`, `Cannot post` (and dropped forms); disabled for `Already imported` and `Possible match` (as Drop is). Dialog tests added. |
| B5 missing no-match branch | Components 6 and item 6 add the explicit `else`: session active, not cancelled, no suggested matches → `_complete_pdf_summary(data, post, declined=None, merged=0, merge_errors=[])`. A clean post app-path test is listed. |
| B6 session thread/phase | `session["thread"]` is assigned the parse, worksheet-post and declined-post workers; `session["phase"] = "post"` before each; signal connections named; `shutdown()` cancels/waits on `session["thread"]`; tests for shutdown-during-post and declined-worker error (`post_failed`). |
| B7 import list / patch targets | Item 6 and Components 6 list the exact module-level imports (`PdfWorksheetThread`, `PdfPostThread`, `ImportWorksheetDialog`, `PostSummary`, `build_review_dict`, `merge_summaries`, `postable_keys`, `primary_action`, `build_run_record`, `append_import_run`, `config`); tests patch `import_manager.ImportWorksheetDialog`/`PdfWorksheetThread`/`PdfPostThread`. |
| B8 `merged` counts failures | `merged = len(confirmations) - len(merge_errors)`; the log and the zero-post copy say "merged" only for successes; merge-fails test added. |

## Majors

- **M1 cancelled declined-match outcome** — `_complete_pdf_summary` tests
  `merged_post.cancelled`; Components and item 6 updated.
- **M2 "Posted X of Y rows"** — `PostSummary.accepted` is the total intended
  (worksheet batch + declined keys); `merge_summaries` sums `accepted`; Y =
  merged `accepted`, X = merged `posted`; all-`Possible match` cancel case
  ("Posted 1 of 3 rows…") added.
- **M3 mixed-oracle copy** — per-file blocks now carry a census clause and a
  coverage clause (`"{file}: balance check passed for all {n} rows"` /
  `"{file}: balance check passed for {proven} of {n} rows"` / `"{file}: no
  independent balance check for this format"`); aggregate coverage omitted when
  oracles differ; dialog test updated.
- **M4 CUJ 9 / account editing** — rewritten as close → create account in the
  account screens → re-import; missing-account refusal clears only on a new
  prepare; editing cannot change the account. Validation text and manual check
  updated.
- **M5 preflight exact membership** — `line[0] not in ledger.accounts` →
  `Missing account: {name}`; no `resolve_account_name`; case-variant fixture.
- **M6 malformed-row contract** — shape check (`isinstance(tx, dict)`,
  `lines` a list/tuple) → `"Row could not be read."`; `try/except (ValueError,
  KeyError, TypeError)`; `.get`-based id fallbacks; copy string added.
- **M7 amount edit / stale coverage** — `apply_amount_edit` clears
  `balance_check`; the row re-validates as `Unverified`; `FileRecord.proven_rows`
  removed and coverage recomputed from rows; Risks note added; tests updated.
- **M8 "checks the row if postable"** — checks only when the new state is
  `Ready` or `Unverified`; a `Needs a check` row stays unchecked; both dialog
  cases listed.
- **M9 declined-worker phase/error** — covered by B6; error in the declined
  worker logs `post_failed`; test listed.
- **M10 direct-call `QMessageBox.information`** — the no-review branch keeps the
  static `information(self.parent, title, summary)` call; only the title changes;
  an instance box is built only for the needs-review branch. Pinned test stays
  green.
- **M11 zero-post precedence** — Decision 18: cancelled → merges → duplicates →
  otherwise; cancelled/merges-only sentences do not mention already-imported
  rows; "Success" title never shown on a cancelled run.
- **M12 CUJ 8 scan under Auto Detect** — CUJ 8 now distinguishes a chosen-bank
  zero-row run (`no_rows`) from an Auto Detect scan (`parse_failed` with the
  bank-detection error); manual check names the fixture.
- **M13 census opening-balance branch / empty-text return / Risks** — helper
  excludes opening/closing-balance lines; both return dicts carry
  `rows_on_document` (0 for empty text); Risks corrected: empty/header
  descriptions appear in `skipped_lines`; the `lines_skipped == 0` shortfall is
  the zero-delta `amount == 0` drop (and opening/closing lines are now excluded).
- **M14 Tangerine oracle test stub** — item 16 names the two-call
  `pdfplumber.open` stub, `bank="tangerine"`, `statement_type="bank"`, and a
  ledger double for `apply_category_rules`.
- **M15 `_on_pdf_error` loses counts** — passes `session.get("data")`,
  `session.get("post")` and `_log_files` when present.
- **M16 preflight only when the date parses** — row rules stop at the first
  failing stage; a bad-date row reports only the date reason; test with a
  bad-date foreign-currency row on a locked account.
- **M17 `row_signed_amount` / unreadable amount sign** — formats
  `tx["amount"]` signed, never derives from lines; `apply_amount_edit` sign from
  the parsed amount or `direction` (outflow negative, default negative); Amount
  prefilled from `abs(tx["amount"])` when numeric else empty.
- **M18 dropped rows** — excluded from accepted/posted and `not_posted`, not in
  the log, excluded from their state's verdict count; select-all restores
  dropped Ready/Unverified rows.
- **M19 `_on_pdf_posted` / dead `outcome`** — `_on_pdf_posted` bullet in item 6;
  `session["outcome"]` removed.
- **M20 edit rebuild test** — `apply_amount_edit` lives in `worksheet.py` and is
  tested Qt-free; the dialog calls it.
- **M21 "Decision 18/21" cross-reference** — replaced by "Decision 18 and the
  Summary copy rules".
- **M22 select-all and dropped rows** — stated: restores dropped Ready/Unverified
  rows; never `Needs a check`.
- **M23 double-merge wording** — `_on_pdf_declined_finished` passes `declined`;
  `_complete_pdf_summary` is the only layer that calls `merge_summaries`.

## Nits

- Date strictness: exact `^\d{4}-\d{2}-\d{2}$` plus `strptime` (`2026-1-5` is
  rejected).
- Primary literal: `"Review {d} possible duplicates"` (singular `"Review 1
  possible duplicate"`) used in Goals, Decision 13 and copy; the plan marks the
  template.
- `"Success"` only when rows were posted, not cancelled, and nothing needs
  review.
- Missing-contra-account warning retained explicitly.
- Focused command adds `test_version.py`, `test_code_shape_guards.py`,
  `test_gate_integrity.py`, `test_p4_display_money.py`, `test_tour_steps.py`.
- Pipeline order stated once (read bytes/hash → parse → amounts → validation →
  ids → matcher → id check → states).
- Per-file catch is `except Exception as error`, so `RowSourceNotConfigured` is
  caught; the wrapper reports "not configured" on `error_signal`.
- `_on_pdf_worksheet_ready` uses `dialog.action()` keys.
- `import_manager` imports trimmed (no `default_selected_keys`); write sites call
  `append_import_run(config.IMPORT_RUN_LOG_PATH, record)`.
- Components item 9 aligns with plan item 9 (no `STATE_DIR` patch).
- "No count" vs "no oracle" separated in the census section.
- Multi-file block singular forms added.
- Build the summary's review from `build_review_dict(data, merged_post)`.
- Item 18 lists the five added gate suites as unchanged.

## Residual risks (accepted, recorded in the design)

- Tangerine-only census; keyword-skipped date-anchored lines stay invisible; the
  zero-delta `amount == 0` case can raise a shortfall with `lines_skipped == 0`.
- Closing balance not compared; year-less parsed dates not year-stable.
- Edited rows keep the statement id; bad-date rows need the same raw text on
  re-import; an amount edit drops the balance check for that row.
- Merge-confirm stays on the GUI thread and outside the log (successful `merged`
  count only).
- No whole-file credit-card check; credit-card rows are `Unverified`.
- Run log is plaintext, capped at 500, no hash chain.
- `PDFImportThread` remains a non-production compatibility composition with the
  legacy review dict.

## Delivery-gate addendum (2026-12-21)

The `doublecheck_report` for this delivery (`worksheet_delivery_report.md`) came
back **challenged** on two points, both addressed:

1. **Unreviewed final revision.** The final pass (to 2005 lines) had no
   independent verdict; the last Stage 9 re-audit targeted the earlier 1673-line
   revision. A fresh implementation-readiness reviewer was dispatched on the
   final revision. It returned **NOT READY** with one blocker — Detailed
   Implementation Plan item 6 still used unbound `data`/`action_keys` names that
   Components 6 had already corrected — plus mechanical nits. Item 6 was made
   identical to Components 6 and the nits were applied; a second focused
   reviewer then returned **READY — no blockers** (residual nits fixed or
   accepted). The design header now reads "Finalized after EGM review
   (Stages 5–9), delivery-gate corrections, and an independent focused readiness
   review (READY, 2026-12-21)".
2. **Contradictions in the final pass.** `merge_summaries` now sums `accepted`
   everywhere; `build_run_record` says `merged` is the successful-merge count;
   `_on_pdf_worksheet_ready` binds `action, action_keys = dialog.action()`;
   `_on_pdf_posted` and `_on_pdf_finished` use `session["data"]`/`session["post"]`
   (bound at the start of the session branch); Decision 3 includes the
   opening/closing-balance exclusion; the primary label is the literal
   `"Review {d} possible duplicates"` throughout.

The paused packaging residue (`packaging/`, `_gate_tmp/`) present in the
workspace is from a separate, earlier paused track and is not part of this
design delivery; the Slice 1 implementation running on card `t_32bd8cfq` is a
separate delivery unit verified on that card.
