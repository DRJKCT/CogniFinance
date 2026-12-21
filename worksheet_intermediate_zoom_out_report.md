# Stage 8 — Intermediate Zoom Out (post-Stage 7 revision)

**Target:** `docs/designs/prewrite_import_worksheet.md` (revised, 894 lines;
Detailed Implementation Plan from 748)
**Standard applied:** the zoom-out persona's own standard, the project record,
and the code the design reuses. Read-only.

**Verdict: materially improved, closer to implementable, but not ready.** The
revision answers most structural findings — sections, states, census,
coverage, Qt-free split, session concept, run-log relocation, conftest, copy —
and the Behaviour Deltas table replaces the old overclaim. Three blockers
remain, all in the duplicate path and the statement-id contract, and several
mitigations still claim more than the code does.

---

## What the revision got right (keep)

- Behaviour Deltas table; per-file errors preserving the pinned c3 contract;
  closed state table with defaults; `build_review_dict` adapter; Qt-free split
  (`import_rules.py`, `worksheet.py`, `import_run_log.py`); run log moved out
  of the ledger writer, capped, path-parameterised, disclosed as plaintext and
  non-tamper-evident, with `test/conftest.py` added; exception-first ordering
  + verdict line + exact copy + 500-row construction test; alternatives without
  "Rejected by author" and Alternative H; PySide6 throughout; Simple Review
  double-review disclosed; Tangerine-only census with separate `lines_skipped`.

## Blockers

### B1 — Re-import dead end: with no postable rows the dialog's only exit is Cancel, so CUJ 5's summary and `SuggestedMatchesDialog` are unreachable

**Scope:** CUJ 5, CUJ 6, copy, Duplicate classes, Behaviour Deltas, Posting,
session.

`Possible match` rows are not posted ("decided after posting in
`SuggestedMatchesDialog`"), and `Already imported` rows are not posted. The Post
button is "disabled when N is 0", where N is the number of checked postable
rows. `_on_pdf_finished` — the only place that shows the summary and opens
`SuggestedMatchesDialog` — is reached only after a post. So when every row is
`Already imported` or `Possible match`:
- CUJ 5's summary can never appear;
- the merge dialog is unreachable for the exact re-import that today produces
  `bank_to_bank` / `mobile_to_bank` matches (`test/test_pdf_merge_dedup.py`);
- the log records `cancelled_at_dialog` for a no-op re-import and has no
  "nothing to post" outcome.

The compatibility wrapper hides this because it calls `_on_pdf_finished`
directly.

**Required change:** define a terminal path when N = 0: enable the primary
button when there are `Possible match` rows (e.g. "Review {d} possible
duplicates") and when every row is `Already imported` (e.g. "Done" showing the
existing summary without posting), or route Cancel-with-nothing-postable through
the summary. Add a named "nothing to post" outcome, update CUJ 5/CUJ 6 and add
an app-path test for an all-`Possible match` re-import.

### B2 — "The only writer of new statement rows" is still false: the merge-reject path posts new rows after the worksheet post, and the counts disagree

**Scope:** Decision 1, Goals, Posting, Run log; `import_manager._on_pdf_finished`,
`_process_rejected_matches`.

`_process_rejected_matches` is not a merge decision: it calls
`record_transaction(..., persist=True, surface="import")` — a new statement row —
and `_on_pdf_finished` adds `rejected_count` to `imported_count`. Clicking
"Post 12 rows" then rejecting two suggested matches posts 14 rows; the button
said 12, the summary says 14, and the run log (written from `PostSummary` before
the merge dialog opens) says `posted: 12`. The same split defeats the shortfall
acknowledgement and the row-state filter: a matched row rejected in the dialog
posts regardless of its state.

**Required change:** pick one and state it once: (1) make
`_process_rejected_matches` post through the same writer (same validation, id
from `parsed_tx`), or (2) say plainly that declining a `Possible match` posts
that row afterwards, outside the worksheet's count and preflight, and make the
Post button, summary and run log honest about it (e.g. log `posted` after the
merge dialog or add `rejected_match_posts`). Update the copy so a user is not
told the batch is 12 when the run can write 14.

### B3 — `imported_id` is undefined and self-contradictory for the rows the new date rule rejects

**Scope:** Validation and preflight, Identity and edits, Decision 5, Goals,
CUJ 4, Duplicate classes.

The design says a rejected row "gets no `imported_id`", yet also "keeps its
original id" after a failed edit and "the row's id is the one it would have had
from its parsed values" after fixing a rejected row. A row rejected because its
date does not normalise has no parsed date, so the id formula cannot be
evaluated. If the id is computed from the edited date when the user fixes it,
then (a) it is not "computed from the parsed source values before the dialog",
and (b) a re-import of the same PDF parses the unreadable date again → no id →
`Cannot post`, so the edited-and-posted row is never recognised as
`Already imported`; the re-import idempotency claim fails for exactly the rows
the edit path exists to serve. A rejected-for-missing-account row is different
again: its parsed date/amount/description are valid, so its id is computable
from parsed values, yet the text says it gets none.

**Required change:** define the id contract for invalid rows explicitly.
Either compute the id at prepare for every row from the raw parsed values,
using a stable placeholder for an unreadable date (the raw date string or a
fixed `"?"`), so "never recomputed on an edit" holds and re-import reproduces
it; or state that `Cannot post` rows have no id, the id is assigned on the
first edit that makes the row valid, from the parsed values where available and
the edited date only where the parsed date is unreadable, and adjust CUJ 4 and
the re-import claim. Add the test: bad date → edit → post → re-prepare the same
file.

---

## Majors

- **M1 — `is_import_running()` scope breaks OFX/CSV refusal and the pinned
  fake-worker test.** OFX/CSV set `self.import_thread` and never a
  `_pdf_session`; the concurrency test injects `manager.import_thread = busy`
  and asserts it. Define `is_import_running() = self._pdf_session is not None
  or self._active_import_thread() is not None`, and say `shutdown()` handles
  both.
- **M2 — The error path and `shutdown()` cannot clear the session; no outcome
  exists for an unexpected failure.** `_pdf_session` holds only phase, thread,
  data — no dialog handle. `_on_import_error` never touches `_pdf_session`.
  Add the dialog (or a reject callable) to the session; define a PDF error
  handler that clears the session, closes the progress dialog, re-enables the
  button and writes one log line; name the outcome for an unexpected
  prepare/post exception; state whether `shutdown()` can reach a modal `exec()`
  or is tested by direct call.
- **M3 — `oracle = "balance_chain"` requires a closing balance the chain never
  uses.** The parser seeds the chain from `opening_balance` only; `closing_balance`
  is stored but never compared. A file with opening but no closing would get
  `oracle = "none"`, every row `Unverified`, and the false coverage line "No
  independent balance check for this format". Derive `oracle` from the chain's
  actual precondition (`opening_balance is not None`), or use the closing
  balance as an extra whole-file check. Add the opening-present/closing-absent
  test.
- **M4 — The census oracle overcounts date-prefixed non-transaction lines.**
  "Counts lines matching `TANGERINE_BANK_DATE_RE` before skip keywords" counts
  a dated footer ("05 Nov 2025 Page 1 of 2") and any date-led non-transaction
  line, producing a false shortfall that blocks Post on a fully parsed
  statement. Also `rows_parsed = len(rows)` excludes zero-amount rows the
  parser drops. Pin start-anchored `.match` as the parser uses; either count
  date-anchored lines that also carry at least two amount matches, or state the
  false-positive assumption and add a dated-footer test plus a clean-sample
  `shortfall == 0` test; define `rows_parsed` against rows before the zero drop.
- **M5 — Verdict counts overlap and disagree with the Post count.** "can be
  posted" includes `Needs a check` rows while the button counts checked rows:
  "12 can be posted · 2 need a check" with "Post 10 rows". Make the verdict
  parts disjoint (e.g. ready+unverified as "ready", check separately) and state
  whether the verdict updates on edit/drop and where `Dropped` is counted.
- **M6 — `select_all_checkbox` includes `Needs a check` rows**, defeating the
  per-row default and the "only if the user ticks it" rule. Exclude them from
  bulk selection ("Select all ready rows") or say the default is convenience
  only.
- **M7 — `build_run_record` cannot compute `parse_ms`/`post_ms`.** Add
  `prepared_at` to `WorksheetData` and `posted_at` to `PostSummary` (or carry
  the durations), or replace both with one `duration_ms`.
- **M8 — The run log still has no consumer and carries speculative fields.**
  Name what reads it now (e.g. the Slice 2 measurement harness; `cat` is the
  only reader in this slice) and justify each field, or cut to the fields needed
  for one-line-per-outcome and drop `schema_version`, `source`, `run_id`,
  `cancelled` until a reader exists.
- **M9 — Pre-write refusals and file errors are shown afterwards as "rejected
  by the ledger"; the cancel prefix has no display site.** `build_review_dict`
  puts `Cannot post` rows and file errors into `rejected_by_ledger`, which
  `_on_pdf_finished` prints as "rejected by the ledger" (pinned by
  `test/test_pdf_rejection_detail.py:86–89`). `_on_pdf_finished` also reads
  neither `review["error"]` nor `review["cancelled"]`, so the "Posted X of Y"
  prefix has no home. Either change `_on_pdf_finished` (and name the changed
  test) to say "not posted", or split a new key; say where the prefix renders.
- **M10 — The compatibility wrapper contract is under-specified.** State the
  `error_signal` condition (`imported == 0` and at least one file error, else
  `finished_signal`), the preserved attributes (`files`, `bank`,
  `statement_type`, `row_source`, `_cancelled`, `request_cancel`), constructor
  validation, and whether `Needs a check` rows are accepted by the wrapper or
  deliberately dropped (the wrapper "accepts default-postable rows" = Ready +
  Unverified, so a direct caller's mismatch row — posted today — is skipped;
  record that delta).
- **M11 — The row-source seam is still not defined.** `row_source.parse(...)`
  with ellipsis; production construction unstated. Name the protocol, and state
  that the threads build `DeterministicRowSource(parser=lambda …:
  pdf_import.parse_statement_to_transactions(...))` late-bound so the
  monkeypatch seam holds, and that `prepare_worksheet` builds no default.
- **M12 — Existing monkeypatched diagnostics lack the new keys.** State that
  missing `rows_on_document`/`oracle` mean `None`/`"none"`, so the existing
  `DIAG` fixtures load unchanged.

## Nits

- "Jan 5" is not an unreadable date (`%b %d` is supported); use `"05/01/2026"`,
  `"January 5"` or `"N/A"` in the copy and CUJ 4.
- `import_rules.py` could be the pure section of `worksheet.py`; four new
  modules + two new thread classes for one worksheet. `row_account_label` /
  `row_signed_amount` are presentation helpers, not rules.
- Derived counters on `WorksheetData` (`unverified_count`,
  `already_imported_count`, `has_shortfall`, `suggested_matches`) are a second
  source of truth; compute in `build_review_dict`/dialog from rows.
- Preflight is a subset, not "the ledger's own rules": `record_transaction`
  also refuses FX-line and out-of-balance failures. Pick a type
  (`(lines | None, reasons: tuple[str, ...])`).
- Leftover "both post actions" says "there is one button, so this is
  automatic".
- Run-log write order differs between the flow diagram and Component 6; state
  it and what happens if `_on_pdf_finished` raises.
- `tour_steps.py:412` still claims "Bank files are checked and previewed before
  anything is posted" (untrue for OFX/CSV); `AGENTS.md` PyQt6 correction is not
  in the target list; `test/test_pdf.py` is a skipped standalone script, not a
  passing suite.
- Multi-file `rows_on_document` aggregation in the log is undefined; single
  `coverage_label`/`census_label` vs per-file lines; Drop of a `Possible match`
  row withdraws its suggestion or is unavailable; cancelled-post-zero copy
  ("Posted 0 of 5 rows" plus "Imported 0 transactions successfully.").

## What was lost or deferred

Nothing central was dropped. Exception-only filter, credit-card whole-file
check and pre-write merge are deferred and recorded. The two-step smaller slice
(Stage 5 F13) was not revisited and the slice grew; say why the whole slice in
one line. `SourceSpan` remains unused.

**Strongest single fix:** make the duplicate path one coherent flow first. B1,
B2 and B3 are the same question the earlier reviews kept circling: *what is the
write and who owns it?* Decide in one place: `post_worksheet_rows` writes every
new statement row, including a declined `Possible match`; the dialog offers a
real path to `SuggestedMatchesDialog` even when nothing is postable; and every
row that can be edited has an `imported_id` defined before the dialog, so
re-import recognises it. Then the "Post N rows" count, the summary and the run
log can all be true at once.

*Read-only review; no files were modified.*
