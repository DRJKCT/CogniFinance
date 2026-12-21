# EGM Review Summary — Pre-write Import Worksheet (Slice 1)

**Design:** `docs/designs/prewrite_import_worksheet.md` (2058 lines, SHA-256
`6ADBDF7C48335D058D38773ADFB92139DDAD9772AF9B79ECDB31A01EA5D969A3`, finalized
2026-12-21)
**Run:** `/egm-review prewrite_import_worksheet.md`, interactive, Stages 5–9
**Author:** DRJKCT
**Verdict after resolution:** finalized for implementation planning; an
independent focused readiness review of the final revision returned **READY**
(no blockers) after the delivery-gate corrections below. Residual risks are
recorded at the end of this summary.

## Delivery gate and final verification (2026-12-21)

A `doublecheck_report` over this delivery (`worksheet_delivery_report.md`) came
back **challenged** and found two real problems:

1. **The final revision had not been independently reviewed.** The last Stage 9
   re-audit (`worksheet_implementation_readiness_reaudit_report.md`) reviewed the
   1673-line revision and said "not ready"; the lead-applied final pass (to 2005
   lines) had no reviewer verdict on record.
2. **Contradictions left by the final pass:** `merge_summaries` said "keeps
   `accepted`" in Components 2 while Decision 14/Posting said it sums;
   `build_run_record` said "confirmed-merge count" while the rest said successful
   merges; `_on_pdf_finished`/`_on_pdf_posted`/`action_keys` in Components 6 used
   unbound names; Decision 3 omitted the opening/closing-balance exclusion;
   "Review D" shorthand remained in Behaviour Deltas and the flow diagram.

Corrections applied, then a fresh independent implementation-readiness reviewer
was dispatched on the final revision. It first returned **NOT READY** with one
blocker (the same `_on_pdf_posted`/`action_keys`/`_on_pdf_finished` bindings
were still unfixed in **Detailed Implementation Plan item 6**, while Components
6 had been corrected). Item 6 was then made identical to Components 6, and the
reviewer's residual nits were addressed (unused manager imports, `pdf_import`
import direction, `prepare_worksheet`'s `row_source.parse` call, coverage `{n}`,
`row_signed_amount`/`row_account_label`, `shutdown()` returning `True`,
`None`-action handling, `QMessageBox.information` attribution, phasing and
checkpoints, CUJ 4 being fixture-driven, wrapper parameter fate, duplicated
name). A second focused reviewer then returned **READY — no blockers** on the
2051/2053-line revision; five small follow-up edits (Decision 14 wording,
phasing note, QMessageBox attribution, shorthand note, item-17 test additions)
produced the 2058-line delivered file, and a third focused reviewer confirmed
the exact delivered bytes (2058 lines, SHA-256 above) as **READY — no blockers**
(see `worksheet_final_readiness_review.md`, Review 3). Residual nits (a phasing
order footnote, a shared `{n}` symbol, duplicate shutdown coverage) are recorded
there and in the `doublecheck_report`.

## Stage record

| Stage | Report | Verdict at the time |
|---|---|---|
| 5 — Initial Zoom Out | `worksheet_zoom_out_report.md` | Not ready: 2 blockers (duplicate ownership; parse failure discards good files), census/coverage ahead of the only parser, missing sections. |
| 6 — Comprehension | `worksheet_comprehension_report.md` | Not self-contained: row-source seam, `row_key`/edit transport, log fields, states and copy undefined. |
| 7 — Critic | `worksheet_critic_report.md` | Fails as written: duplicate ownership, inert census, unvalidated `ready`, missing CUJs/Risks/NFRs. |
| 7 — Resolution | `worksheet_review_resolution.md` | Rewrote the feature half: post-write merge kept, `Already imported`/`Possible match`, Tangerine-only oracle, validation coverage, identity, session, run log moved out, required sections. |
| 8 — Intermediate Zoom Out | `worksheet_intermediate_zoom_out_report.md` | Not ready: re-import dead end, merge-reject writer, undefined ids, oracle/cancel/counting issues. |
| 8 — Re-audit | `worksheet_stage8_reaudit_report.md` | Not ready: counts claim false, `not_posted` breaks pinned tests, float amount contract, plus new flow contradictions. |
| 8 — Resolutions | `worksheet_stage8_resolution.md`, `worksheet_reaudit_resolution.md` | Three-way primary action, one writer for declined matches, ids for every row, disjoint verdict, log builder, etc. |
| 9 — Implementation Readiness | `worksheet_implementation_readiness_report.md` | Not executable: test boundary, `exc_info`, `validate_after_edit`, census test seam, outcome order, edit contract, wrapper cancel, `file_key`, match keys, oracle predicate. |
| 9 — Re-audit | `worksheet_implementation_readiness_reaudit_report.md` | Not ready: parse cancel, wrapper merchant callback, id precedence, edit gate, missing no-match branch, session thread, import list, `merged` count. |
| Final resolution | `worksheet_final_resolution.md` | All eight blockers and the majors applied; review finalized. |

## Final design contract (what was settled)

- **Flow:** `PdfWorksheetThread` (no writes) → `ImportWorksheetDialog` →
  `PdfPostThread` (row-by-row `persist=True`, no ledger batch). `PDFImportThread`
  remains a test-only compatibility composition with the legacy review dict.
- **States:** `Ready`, `Unverified`, `Needs a check`, `Cannot post`,
  `Already imported`, `Possible match`, plus a `Dropped` flag. Edit and Drop are
  disabled for `Already imported`/`Possible match`.
- **Duplicates:** the matcher claims `Possible match` rows; the existing
  `SuggestedMatchesDialog` decides after posting; confirmed merges use the
  existing edit/void path; declined matches post through `post_worksheet_rows`
  in a second `PdfPostThread`. `_imported_id_exists` runs on every remaining row
  with an id and overrides a row-rule failure (`Already imported`).
- **Counts:** `accepted` = rows a post call was asked to post (worksheet batch +
  declined keys, summed by `merge_summaries`); `posted` = actually written;
  `rejected_match_posts` = declined portion; `merged` = successful merges; the
  button count is the worksheet batch only and the footer says duplicates are
  decided after posting.
- **Census:** Tangerine bank statements only; candidate = after the skip-keyword
  and opening/closing-balance filters, start-anchored date, ≥2 amount matches,
  `amounts[-2]` non-zero. `rows_on_document` is `None` for other formats;
  `oracle` is independent (`opening_balance` present). Known shortfall gates
  "Post N rows" until acknowledged.
- **Identity:** `imported_id` from parsed values (`Decimal` amounts, `?raw` date
  placeholder when unreadable), assigned to every row, never recomputed on edit;
  `tx["file_key"]` kept; all six matcher keys plus legacy `"file"`.
- **Edit:** date must match `YYYY-MM-DD`; amount is a positive magnitude with
  sign preserved; an amount edit clears `balance_check` (→ `Unverified`);
  checking after an edit only for `Ready`/`Unverified`.
- **Session:** `import_manager` owns the session across parse → dialog → post →
  merge → summary; `session["thread"]` tracks every worker; Close/Cancel always
  rejects and logs `cancelled_at_dialog`; parse cancel returns `cancelled=True`
  and logs `cancelled_during_parse`; zero rows log `no_rows`/`parse_failed`;
  `shutdown()` cancels the active worker or rejects the dialog.
- **Summary and log:** four write sites
  (`_on_pdf_worksheet_ready`, `_complete_pdf_summary`, `_on_pdf_dialog_closed`,
  `_on_pdf_error`); `import_manager` reads `config.IMPORT_RUN_LOG_PATH` at call
  time; conftest patches it; 500-line cap; plaintext, not tamper-evident;
  outcomes `posted`, `cancelled_during_post`, `post_failed`, `duplicates_only`,
  `nothing_to_post`, `cancelled_at_dialog`, `cancelled_during_parse`,
  `parse_failed`, `no_rows`; zero-post copy never says "Imported 0 transactions
  successfully."; "Success" only when rows were posted, not cancelled, and
  nothing needs review.

## Residual risks carried into implementation

- Tangerine-only census; keyword-skipped date-anchored rows stay invisible; a
  zero-delta `amount == 0` candidate can raise a shortfall with
  `lines_skipped == 0`.
- Closing balance not compared; year-less parsed dates are not year-stable.
- Edited rows keep the statement id; bad-date rows need the same raw text on
  re-import; an amount edit drops the balance check for that row.
- Merge confirm remains on the GUI thread and outside the run log (`merged`
  count only); the two merge helpers keep their old date fallback.
- No whole-file credit-card check; credit-card rows are `Unverified`.
- Run log plaintext, capped, no hash chain.
- `PDFImportThread` is a non-production compatibility path.

## Dispatch record and current state

- **Card:** `t_32bd8cfq` on `cognifinance-bug-remediation`, title "Local AI
  Slice 1: pre-write import worksheet", assignee `impl-slice1`, reviewer
  `rev-fix`, priority 1, tags `local-ai`, `import`, `slice-1`, eight acceptance
  criteria c1–c8. Created 2026-12-21T13:46:18Z, claimed by `impl-slice1`
  13:48:15Z.
- **Order (recorded honestly):** the card was created and claimed before the
  design reached its final bytes (mtime 2026-12-21T14:07:56Z) and before the
  independent READY verdict on those bytes (Review 3). The implementer was
  notified of the corrected contract at 13:57:28Z and again at 14:15:44Z
  (frozen revision, 2058 lines, SHA-256
  `6ADBDF7C48335D058D38773ADFB92139DDAD9772AF9B79ECDB31A01EA5D969A3`; item 6 /
  Components bindings; `merge_summaries` sums `accepted`; `merged` = successful
  merges; Decision 3 opening/closing-balance exclusion; literal
  `"Review {d} possible duplicates"`; Decision 18 copy). `impl-slice1`
  confirmed the design hash matched the frozen revision at 14:16:25Z and built
  against it.
- **Claim lapse:** the original claim expired at 14:08:30Z and the board swept
  the card back to `ready` while the implementer was still working; the lead
  re-claimed it for `impl-slice1` at 14:15:29Z and told the implementer to
  heartbeat/re-claim. The card is `in_progress`/`review` with a live claim
  again.
- **Delivery-gate record on the card:** comment 104 records the frozen revision,
  the review verdicts, the notification and the claim history.
- **Current state at the time of writing:** `impl-slice1` submitted (handoff
  #205; reported focused 301 passed, non-UI gate 1390 passed / 35 skipped / 4
  subtests, UI gate 569 passed); `rev-fix` is reviewing the card. Slice 1
  implementation verification belongs to the card's review, not to this design
  delivery.

## Implementation outcome

- **Card `t_32bd8cfq`: done (attempt 2, rework 1).** `rev-fix` approved handoff
  #208. `impl-slice1` delivered the design's create/modify list: `import_rules.py`,
  `worksheet.py`, `import_run_log.py`, `import_worksheet_dialog.py`; changes to
  `pdf_import.py`, `import_manager.py`, `parser_integration.py`, `config.py`,
  `test/conftest.py`, `AGENTS.md`, `tour_steps.py`, `Changelog.md`,
  `test/test_p1_7_concurrency_hardening.py`; and five new test files.
- **Rework (attempt 1 → 2):** `rev-fix` requested changes on two display-helper
  deviations plus a nit: `row_signed_amount` formatted with a default dollar
  instead of `ledger.base_currency` (GBP/JPY now covered), `row_account_label`
  read `category_account` instead of deriving the category side from the row's
  lines (now lines-derived, never reads `category_account`), and unused
  `postable_keys`/`primary_action` imports in `import_manager.py` (removed).
- **Final evidence (independent reviewer runs, production PySide6 venv):**
  focused design command **304 passed**; non-UI gate **1393 passed, 35 skipped,
  4 subtests**; UI gate **569 passed**. The frozen design hash was unchanged
  throughout.
- **Board:** 72/73 cards done; only the paused packaging card `t_m6z884au`
  remains `ready`.

## Next step

Slice 1 is done. The user commits manually; the paused packaging track can be
resumed, or Slice 2 (measurement corpus/eval harness) or a manual 900×600 visual
pass of the worksheet can follow. The delivery-gate report remains challenged on
process-order facts (dispatch before the final verdict, the 7-minute claim lapse,
the shared workspace), not on the design content; see
`worksheet_delivery_report.md`.
