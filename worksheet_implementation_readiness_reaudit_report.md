# Stage 9 — Re-audit (Consolidated)

**Target:** `docs/designs/prewrite_import_worksheet.md`, lines 1334–1673
(Detailed Implementation Plan), read against the feature half and the
repository.
**Reviewers:** implementation readiness, codebase details, style.
**Mode:** read-only.

**Verdict: not ready.** The ten original blockers are resolved, and the
signatures, field names, copy strings and pinned-suite behaviour largely check
out. The re-audit found new blockers in the seams written in the last pass:
the parse-cancel path has no producer or writer, the wrapper never passes the
merchant-learning callback, `Already imported` vs `Cannot post` precedence is
unstated, edit is not gated for `Already imported`/`Possible match`, the
no-suggested-matches branch is missing from `_on_pdf_finished`, the import list
and session thread pointer are incomplete, and `merged` counts failed merges.

## Resolution of the original ten blockers

| # | Status |
|---|---|
| B1 test file boundary | Resolved (items 13–18, focused command). |
| B2 `exc_info` logging | Resolved (logger `worksheet` ERROR record is captured by caplog). |
| B3 `validate_after_edit` / precedence | Resolved (`tx, ledger, file=None`; precedence stated). |
| B4 parser census seam | Resolved (pure helper + `pdfplumber.open` stub), with the opening-balance corner below. |
| B5 outcome ordering | Resolved; residual wording in Components fixed as M4 below. |
| B6 edit-field contract | Resolved (strict `%Y-%m-%d`, magnitude, fixed error strings). |
| B7 wrapper cancel/progress | Resolved. |
| B8 `tx["file_key"]` | Resolved. |
| B9 match keys | Resolved. |
| B10 oracle predicate | Resolved, with the opening-balance branch below. |

---

## Blockers

### B1 — Parse cancel: no cancel point, no handler, no write site, unreachable outcome
**Reviewers:** all three.

`prepare_worksheet` receives `cancel`, but nothing says where it is checked or
what it returns. `WorksheetData` has no `cancelled` field. `_on_pdf_worksheet_ready`
opens the dialog unconditionally. The log has "exactly three" write sites, none
of which emits `cancelled_during_parse`. `PdfWorksheetThread`/`PdfPostThread`
carry `error_signal` but no emission condition is stated.

**Required change:** `prepare_worksheet` checks `cancel()` between files (and
before each file's read/parse), stops and returns partial data with
`cancelled=True` (or sets a flag); `_on_pdf_worksheet_ready` first checks
`data.cancelled`, and if so closes progress, writes
`build_run_record("cancelled_during_parse", self._log_files(session), data=None)`,
calls `_finish_pdf_session()`, opens no dialog and emits nothing; name this as
the fourth write site in Decision 24 and the Run log; state each worker's
`run()` wraps its body in `try/except Exception` and emits `error_signal(str(
error))`; add the parse-cancel test and manual check.

### B2 — The compatibility wrapper never passes `merchant_learning`, so `test_pdf_import_ids.py:60` fails
**Reviewers:** codebase, style, readiness (M-3).

`post_worksheet_rows(..., merchant_learning=None)` skips merchant learning;
only `PdfPostThread` is told to pass the callback. `test_pdf_import_ids.py`
monkeypatches `pdf_import.record_merchant_learning_for_last_transaction` and
asserts `len(learning) == 2` through the wrapper, and is listed as passing
unchanged.

**Required change:** item 5 and Components 5: the wrapper also passes the
`pdf_import` merchant-learning callback (which looks up the module-level
`record_merchant_learning_for_last_transaction` and `category_leg_index` at call
time, preserving the monkeypatch seams), using `postable_keys(data)` for the
accepted rows; add the callback to the wrapper's retained surface.

### B3 — `Already imported` vs `Cannot post` precedence unstated; item 13's test needs `Already imported`
**Reviewers:** readiness (M-6), codebase (B2).

Normative pipeline: validate → ids → matcher on valid rows → states. A
re-prepared bad-date row fails the date rule, so the natural reading is
`Cannot post`; item 13 and CUJ 4 require `Already imported` after the edited row
was posted. `_imported_id_exists` is only described as running after the
matcher.

**Required change:** state once: matcher on valid rows → `Possible match`; then
`_imported_id_exists` on every remaining row that has an id (valid or invalid)
→ `Already imported`, overriding a row-rule failure; else row-rule failure →
`Cannot post`; else coverage state. Add the state-matrix case "bad-date row
whose `?raw` id exists".

### B4 — Edit is not gated for `Already imported` / `Possible match`
**Reviewers:** readiness (B-2), codebase (M9).

Drop is disabled for those states; Edit has no equivalent rule. Editing an
`Already imported` row re-validates it to `Ready`/`Unverified`, it gets checked,
and posts with the unchanged id → ledger refuses it. Editing a `Possible match`
row drops the match state (suggested matches derive from state), posts it in
the batch and bypasses `SuggestedMatchesDialog`.

**Required change:** state Edit is enabled only for `Ready`, `Unverified`,
`Needs a check` and `Cannot post` (and their dropped forms); disabled for
`Already imported` and `Possible match`. Add the assertion to item 15 and the
row table.

### B5 — `_on_pdf_finished` has no branch for "session active, not cancelled, no suggested matches"
**Reviewers:** readiness (M-1), codebase (implied).

The session branches cover cancelled, suggested matches present, and merge
dialog rejected. The common clean post (CUJ 1), `Done` with D == 0, and the
accepted > 0 / all refused `post_failed` run have no path to
`_complete_pdf_summary`, so the summary, log, `data_imported` and session
cleanup never happen and the session leaks.

**Required change:** add the explicit branch: session active, not cancelled,
`review["suggested_matches"]` empty → `_complete_pdf_summary(data, post,
declined=None, merged=0, merge_errors=[])`.

### B6 — `session["thread"]`/`phase` not updated for the post and declined workers
**Reviewers:** readiness (M-4), codebase (M7), style (M-F).

`shutdown()` cancels/waits on `session["thread"]`; only the parse worker is
implied to be stored. If it still names the finished parse thread while a post
or declined-match worker writes, `shutdown()` returns and `closeEvent` closes
the ledger under a live writer. The declined worker's phase is not set to
`"post"`, so an error there logs `parse_failed`; the post workers' signal
connections are only implied.

**Required change:** state that `session["thread"]` (and/or `self.import_thread`)
is assigned every worker the session starts, `session["phase"] = "post"` before
each post worker, and each worker's `finished_signal`/`error_signal` is
connected to its slot; add shutdown-during-post and declined-worker-error tests.

### B7 — `import_manager` module-level names for its own tests are missing
**Reviewers:** readiness (M-2), style (N5).

Item 6's import list omits `PdfWorksheetThread`, `PdfPostThread` and
`ImportWorksheetDialog`, yet item 18 patches `import_manager.PdfWorksheetThread`/
`PdfPostThread` and item 17 stubs the dialog. `PostSummary` is also used.

**Required change:** state the import lines: `from pdf_import import
PdfWorksheetThread, PdfPostThread, normalize_statement_date` (replacing
`PDFImportThread`), `from import_worksheet_dialog import
ImportWorksheetDialog`, `from worksheet import PostSummary, build_review_dict,
merge_summaries, postable_keys, primary_action`, `from import_run_log import
build_run_record, append_import_run`, `import config`; item 17 patches
`import_manager.ImportWorksheetDialog`/`PdfWorksheetThread`/`PdfPostThread`.

### B8 — `merged = len(confirmations)` counts failed merges
**Reviewers:** readiness (M-10), style (N13).

`_process_confirmed_matches` returns one message per merge that failed; using
`len(confirmations)` makes the log and the zero-post copy claim a merge that did
not happen.

**Required change:** `merged = len(confirmations) - len(merge_errors)` in item 6
and the feature half (or copy says "confirmed"); add a merge-fails case.

---

## Majors

- **M1 — Cancelled declined-match outcome uses `post.cancelled` instead of the
  merged summary.** `_complete_pdf_summary` must test `merged_post.cancelled`
  (the OR of both workers); fix Components 6 and item 6; add the declined-cancel
  case.
- **M2 — "Posted X of Y rows before cancelling." has no defined Y.** For a
  cancelled declined-match post `accepted` is the worksheet count and can be 0 or
  less than posted. Define `Y = accepted + rejected_match_posts` (the rows the
  run intended to post) or a separate sentence; carry the declined worker's key
  count on the session/summary; add the all-`Possible match` cancelled case.
- **M3 — Mixed-oracle copy claims per-file coverage but the block is
  census-only.** Add a per-file coverage clause using the three coverage
  sentences keyed by file, or drop the claim; pin the strings in item 15.
- **M4 — CUJ 9 / manual check require account editing, which is forbidden.**
  Rewrite: Close, create the account in Money, re-import; `prepare_worksheet`
  now clears the missing-account refusal and the row is Ready/Unverified with
  the same id. Replace Validation 783–784 accordingly.
- **M5 — `preflight_row` "resolves" accounts vs the ledger's exact membership.**
  State the exact test: `name not in ledger.accounts` → `Missing account:
  {name}` (no `resolve_account_name`); add a case-variant fixture.
- **M6 — Malformed-row contract undefined.** Shape check (`isinstance(tx, dict)`,
  `lines` a sequence of 3/4-tuples), caught exceptions `(ValueError, KeyError,
  TypeError)`, reason copy (e.g. `"Row could not be read."`), and `.get`-based id
  fallbacks for missing description/amount/date in `attach_statement_ids`.
- **M7 — Amount edit leaves `balance_check`/`proven_rows` stale.** Decide:
  clear `balance_check` on an amount edit (→ `Unverified`, still postable) and
  recompute coverage from rows, or retain the parsed check and record the limit
  in Risks; add the edited-amount state assertion.
- **M8 — "checks the row if postable" auto-checks a `Needs a check` row after an
  edit.** Check only when the new state is `Ready` or `Unverified` and not
  dropped; a `Needs a check` row stays unchecked; add both dialog cases.
- **M9 — Declined-worker phase/error wiring** (see B6); an error in the review
  phase would log `parse_failed`; name the connections and add a case.
- **M10 — Direct-call no-review path must keep calling
  `QMessageBox.information`.** `test_import_identity_hardening.py` patches only
  the static method and reads `captured["text"]`; build a `QMessageBox` instance
  only for the needs-review branch, and pass the Decision 18 title to
  `information(...)` in the other.
- **M11 — Zero-post leading-sentence precedence.** State the order for mixed
  conditions (cancelled → merges → duplicates → otherwise), and whether
  `already_imported > 0` is mentioned on cancelled/merges-only runs.
- **M12 — CUJ 8 scan under Auto Detect reports `parse_failed`, not `no_rows`.**
  State the precondition (choose bank/statement type, or use a text-bearing
  zero-row fixture) and name the fixture in the manual check.
- **M13 — Census opening-balance branch and empty-text early return.**
  `count_tangerine_bank_rows` must exclude lines containing "opening balance"
  (the parser consumes them before keyword/date checks); both return sites of
  `_parse_tangerine_bank_statement_full`, including the empty-text early return,
  must carry `rows_on_document` (0 for empty text); correct the Risks sentence
  (an empty/header description does appear in `skipped_lines`; the
  `lines_skipped == 0` shortfall comes from the `amount == 0` drop after sign
  inference and/or a dated opening-balance line).
- **M14 — Tangerine oracle test needs the same `pdfplumber.open` stub** for
  `oracle == "balance_chain"` and the empty/`no_rows` paths; state the call
  arguments (`bank="tangerine"`, `statement_type="bank"`) and the two-call stub.
- **M15 — `_on_pdf_error` logs `data=None`/`post=None` even in the post phase**,
  losing counts; pass the session's `data`/`post` when present or record the
  limit in Risks.
- **M16 — `preflight_row` must run only when the date parses** (or `date_str`
  `None` reaches FX conversion and `period_lock_violation`), else a bad-date
  foreign-currency row on a locked account raises `TypeError` and aborts
  prepare; add the test.
- **M17 — `row_signed_amount` undefined; edited amount's sign source** for rows
  whose parsed amount was unreadable (prefill from numeric amount or empty;
  sign from the contra-account side/direction).
- **M18 — Dropped rows invisible in summary/log.** State intended (accepted/post
  only) or add a dropped count; verdict must exclude dropped rows from their
  state's count.
- **M19 — `_on_pdf_posted` has no bullet in item 6**, and `session["outcome"]`
  is dead; add the bullet and drop the field or name its consumer.
- **M20 — Item 13's "edited amount rebuilds lines" test cannot exercise
  production code** (the rebuild lives in the dialog); move the rebuild into a
  named `worksheet.py` helper called by the dialog, or drop the Qt-free duplicate.
- **M21 — "Decision 18 / 21 copy" cross-reference is wrong** (Decision 21 is the
  edit contract); use "Decision 18 and the Summary copy rules".
- **M22 — `select_all_checkbox` and dropped rows**; **N8** — state whether it
  restores dropped Ready/Unverified rows.
- **M23 — `_on_pdf_declined_finished` double-merge wording**; say which layer
  calls `merge_summaries` so `imported` is not added twice.

## Nits

- Date strictness: `datetime.strptime(text, "%Y-%m-%d")` accepts `2026-1-5`;
  either state the normalisation or add a regex check.
- Primary button literal: plan shorthand `Review D possible duplicates` — mark as
  the template `Review {d} possible duplicates`.
- "Success" title for a cancelled partial post: decide whether cancelled counts
  as needing review.
- Missing-contra-account warning: keep or drop deliberately.
- Focused command: add `test_version.py`, `test_code_shape_guards.py`,
  `test_gate_integrity.py`, `test_p4_display_money.py`, `test_tour_steps.py`.
- Item 2/Components 2 pipeline shorthand reads as hashing twice; use the
  Validation order (read bytes/hash → parse → amounts → validation → ids →
  matcher → states).
- `except Exception as error` (not `ValueError`) for the per-file parse catch,
  so `RowSourceNotConfigured` is caught; wrapper reports "not configured" on
  `error_signal`.
- `PdfWorksheetThread`/`PdfPostThread` `run()` error emission (see B1).
- `_on_pdf_worksheet_ready` should use `dialog.action()` keys; `accepted_keys()`
  excludes non-postable/dropped rows.
- `import_manager` imports `default_selected_keys`/`primary_action` unused; drop
  or name the use; state the write sites call
  `append_import_run(config.IMPORT_RUN_LOG_PATH, record)`.
- Stale `STATE_DIR` clause in Components item 9; align with plan item 9.
- "No oracle" vs "no count": a Tangerine-bank file with no opening balance has
  a count and `oracle == "none"`; reword the census bullet.
- Tangerine oracle test: name the function and the stub.
- Multi-file block singular form ("1 of 1 rows read").
- `session["outcome"]` dead; build the summary's review from
  `build_review_dict(data, merged_post)`.

## Verified consistent (no change)

- All signatures, field names, outcome names and the focused command's 16 paths
  line up between the two halves and the code; the legacy review dict reproduces
  all pinned suites; the 30-row cancel, `exc_info`, `file_key`, six match keys,
  id form and wrapper error-signal rules check out.
- `AGENTS.md:2,16`, `tour_steps.py:412` + following sentence, `Changelog.md`
  `[Unreleased]`/`**Simple Review queue**`, `test_version.py`,
  `test_tour_steps.py`, `test_p4_display_money.py` scan, and conftest patch
  target are compatible with the plan.
- Tone is declarative, with no hyperbole or filler.

**Recommended order of fixes:** B1, B2, B3, B4, B5, B6, B7, B8; then M1–M7,
M10, M13, M16; then the rest and the nits.
