# Pre-write Import Worksheet

*   **Author:** DRJKCT
*   **Status:** Finalized after EGM review (Stages 5–9), delivery-gate corrections, and an independent focused readiness review (READY, 2026-12-21)
*   **Date:** 2026-12-21

--------------------------------------------------------------------------------

## Overview

CogniFinance has two presentations over one ledger: **Pro** (the full set of
tabs) and **Simple** (a smaller Home/Money/Plans/Reports surface). Today a PDF
statement is parsed and its rows are posted to the ledger in the same worker
loop; the user sees a progress dialog and, afterwards, a summary of skipped or
merged rows. A bad parse is discovered only after the rows are posted.

This design adds a **pre-write import worksheet** for PDF statements. Parsing
runs first in a worker that writes nothing and produces an in-memory
`WorksheetData`: staged rows with their statement id, a validation state, the
parser's skipped lines, a per-file census, and per-file validation coverage. A
modal dialog shows a one-line verdict, the census and coverage lines, and the
rows exception-first. The user accepts, edits or drops rows; only then does a
second worker post the accepted rows. A small run log records each terminal
outcome.

The worksheet is the missing seam between parsing and writing. It does not add
a table or a schema change: staged rows live in memory for one import. OFX/QFX
and CSV imports are unchanged. The local model is not part of this slice; when
it arrives it is another `RowSource` feeding the same worksheet.

The existing post-write **Simple Review queue** (a separate screen that lists
unreconciled rows in Simple Mode) is unchanged: posting from the worksheet does
not mark rows as reviewed. See Decisions.

**Coverage limit stated up front:** the only completeness oracle in this slice is
the Tangerine bank-statement parser, which the local-AI brief calls "not a
commercial import path". CIBC and credit-card formats are `Unverified` and say
completeness cannot be checked; their whole-file total check is a later slice.

## The Problem

- **Review happens after the write.** `PDFImportThread.run()` parses, attaches
  fingerprint ids, partitions suggested matches, and calls
  `record_transaction` in one pass. A rejected or wrong row is corrected with
  void or edit after the fact.
- **The parser's diagnostics are under-used.** `skipped_lines`,
  `balance_mismatches` and the worker's `unverified_count` are shown only in a
  summary after the import; they cannot stop a row from being posted.
- **Missing rows are visible only when the parser recorded them.** A statement
  whose lost rows were placed in `skipped_lines` is reported after the import.
  A lost row absorbed by a header or keyword filter is not recorded at all, so
  a 40-row summary cannot be told apart from a 45-row document whose loss the
  parser could not classify.
- **There is no row census.** The parser does not count how many rows the
  document contains, so completeness cannot be checked before posting.
- **Validation is uneven.** Only the Tangerine bank-statement parser sets a
  per-row `balance_check`; CIBC and credit-card parses set none. A row without
  any indicator would otherwise look "ready".
- **The seam exists but is unused.** Slice 0 introduced `row_source.py` with
  `RowSource`, `DeterministicRowSource`, `ModelRowSource`, `PageText` and
  `SourceSpan`; PDF import still posts from inside its worker.
- **A model cannot be added safely yet.** A model row source needs a staging
  surface that validates and confirms its output before anything is written.

## Behaviour Deltas

| Today | New |
|---|---|
| A date that does not parse posts with today's date. | The row state is Cannot post with reason "Date could not be read: '05/01/2026'"; it is not posted. |
| A row the ledger will refuse (missing account, no FX rate, locked period) is refused at post time, after the write starts. | Detected in prepare as Cannot post with the ledger's reason and shown in the dialog. The post-time refusal remains the backstop for checks preflight does not repeat. |
| A parse failure in file 2 of a multi-file run leaves file 1's rows already posted; the summary carries the error. | File 2's error is recorded against that file and shown in the dialog; file 1's rows are posted only when the user confirms. The compatibility wrapper preserves the old partial-failure review dict. |
| A zero-row parse ends in "Imported 0 transactions successfully." | The dialog states that no transactions were read; no summary; only Close; the log records `no_rows` or `parse_failed`. |
| An already-imported row is skipped and counted in the summary. | The same skip is shown as Already imported in the worksheet; the summary keeps the count. |
| Suggested duplicates are resolved in `SuggestedMatchesDialog` after posting; rejecting a suggestion posts the row through `_process_rejected_matches`. | Suggested duplicates are shown as Possible match and are not posted by the worksheet. `SuggestedMatchesDialog` still decides after posting; an accepted merge uses the existing edit path, and a declined match is posted in a second `PdfPostThread` through `post_worksheet_rows` — the same writer as every other new statement row. |
| A re-import of a reviewed statement shows every row as a ledger rejection, or nothing can be posted and only Cancel is available. | Already imported rows are recognised before posting and never reach the ledger. When nothing is selected, the primary action is `"Review {d} possible duplicates"` or `"Done"`, which still reaches the merge dialog / summary; Close/Cancel always means "do nothing". |
| CIBC/credit-card imports report 0 rows could not be balance-checked (the summary only counts an explicit `unverified` flag). | The summary counts rows in the `Unverified` state, matching the worksheet (a CIBC statement reports N). |
| `PDFImportThread` is the application path. | It remains only as a compatibility composition for existing direct callers and tests; the application path is two workers and the dialog. |

The date rule, the pre-write preflight, the `unverified_count` definition and the
declined-match routing are the intended behaviour changes; the other rows are
consequences of moving the review before the write.

## Goals

- A PDF import writes nothing until the user confirms in the worksheet;
  Close/Cancel always posts nothing and leaves the ledger unchanged.
- A closed state set — `Ready`, `Unverified`, `Needs a check`, `Cannot post`,
  `Already imported`, `Possible match` — plus a `Dropped` flag, each with a
  stated default selection, and one primary action that always says what it
  will do: `"Post {N} rows"`, `"Review {d} possible duplicates"` (singular
  `"Review 1 possible duplicate"`), or `"Done"`.
- `Cannot post` rows are never postable. `Needs a check` rows are unselected by
  default. `Ready` and `Unverified` rows are selected by default.
- Every row has an `imported_id` computed at prepare from its parsed values
  (amounts normalised to `Decimal`; `float` from the parsers accepted), including
  rows that cannot post; the id never changes on an edit; re-importing the same
  PDF reproduces the same ids (tested, including a bad-date row edited to valid
  and posted, and a float-amount fixture).
- Duplicate handling: fingerprint-already-imported rows are `Already imported`;
  suggested matches are `Possible match` and go to `SuggestedMatchesDialog`
  after posting; a declined match is posted through `post_worksheet_rows` in a
  worker, and its count is recorded separately.
- Census: the Tangerine bank-statement parser supplies an independent
  `rows_on_document` (date-anchored candidate lines after the skip-keyword
  filter, with a non-zero transaction amount `amounts[-2]`). A known shortfall
  is visible and disables the primary `"Post {N} rows"` action until acknowledged.
  Formats without an independent count say so.
- Validation coverage is shown per file. Rows in a file with no independent
  check are `Unverified`, not `Ready`; a balance-chain mismatch is `Needs a
  check`.
- One JSON run-log line per terminal outcome, written after the merge dialog
  finishes, outside the ledger writer, with a defined field set and a 500-line
  cap.
- Both test gates pass; the existing PDF import tests pass through the
  compatibility wrapper unchanged; changed or new behaviour has new tests.
- No ledger schema change; no change to OFX/QFX, CSV or investment imports.

## Non-Goals

- No model extraction and no local runtime in this slice.
- No worksheet for OFX/QFX or CSV imports.
- No ledger table, migration, or persisted staged rows. Staged rows are in
  memory for one import.
- No new top-level screen; the worksheet is a modal dialog inside the existing
  PDF import flow.
- No pre-write duplicate merge: `SuggestedMatchesDialog` remains the merge
  decision point after posting; only the post-decision write moves to the
  single writer.
- No credit-card whole-file total check in this slice. Formats without a
  running balance are `Unverified`; the whole-file check is a later slice.
- No account editing in the worksheet. Date, description and amount (simple
  two-line rows) are editable; account changes happen in Money after posting.
- No new run-log reader or UI; the log is read by a person or the Slice 2
  measurement harness.
- No change to the Simple Review queue, the ledger's write/void/edit rules, or
  the period lock.
- No automatic posting of unconfirmed rows.
- No posting on the GUI thread: the worksheet batch and declined matches both
  run on `PdfPostThread`.

## Decisions Carried from Review

1. **One writer for new statement rows.** `post_worksheet_rows` is the only
   writer of new statement rows: rows accepted in the dialog, and rows from
   declined `Possible match` decisions (posted from a second `PdfPostThread`,
   with the same id and validation, `allow_possible_match=True`).
   `_process_confirmed_matches` remains the merge writer and still uses
   `void_transaction` + `edit_transaction` + `mark_reconciled`;
   `_process_rejected_matches` stays for OFX and direct callers only, and the
   PDF application path does not use it.
2. **Already-imported rows and classification precedence.** After the matcher
   claims `Possible match` rows, `_imported_id_exists(row.imported_id)` is
   evaluated for **every** remaining row that has an id, valid or invalid; an
   existing id makes the row `Already imported` (not postable, no decision,
   counted as `skipped_duplicates`, not in `not_posted`), overriding a row-rule
   failure. Only rows that are neither `Possible match` nor `Already imported`
   fall through to the row-rule states (`Cannot post`) or the coverage states
   (`Needs a check`, `Ready`, `Unverified`). This order is the same as today
   (matcher before the id check) and makes a re-import of a statement whose
   bad-date row was edited and posted show that row as `Already imported`.
3. **Census oracle scope.** `parser_integration` supplies `rows_on_document`
   for Tangerine bank statements and `None` for every other parser. A candidate
   is a non-blank line that is not an opening/closing-balance line and not caught
   by the skip-keyword filter, matches `TANGERINE_BANK_DATE_RE` at the start,
   and has at least two `TANGERINE_BANK_AMOUNT_RE` matches after the date whose
   second-to-last match (`amounts[-2]`, the parser's transaction amount) is
   non-zero; the count is computed by `count_tangerine_bank_rows(text)` and
   returned by `_parse_tangerine_bank_statement_full`. `rows_unreadable` as a
   row count is dropped; `lines_skipped` is reported separately. Formats with no
   oracle say "Completeness cannot be checked for this format."
4. **Validation coverage.** Each file carries `oracle` (`balance_chain` or
   `none`). `oracle` is `balance_chain` when the parser found an
   `opening_balance` — the chain's actual precondition — whether or not a
   closing balance was found (the chain never compares the closing balance;
   recorded in Risks). Coverage is computed from the rows' current states: a
   non-dropped row in state `Ready` is proven; `Needs a check` on `mismatch`;
   `Unverified` on `unverified`, missing `balance_check`, or a file with
   `oracle == "none"`. An amount edit clears `balance_check`, so that row
   becomes `Unverified` and is no longer proven.
5. **Amounts and identity.** `prepare_worksheet` normalises `amount =
   Decimal(str(amount))` via `import_rules.normalize_amount` (American spelling,
   matching `normalize_statement_date` and the rest of the tree) for the
   parsers' `float` values before validation, id construction and counting; a
   non-numeric, `bool`, non-finite or zero amount is `Cannot post`. `imported_id`
   is computed at prepare for every row from: `file_key` (first 16 hex of the
   file SHA-256), the normalised parsed date (or `?` followed by the stripped raw
   date text, e.g. `?05/01/2026`, or `?` when empty), the parsed description
   (`[:40]`), the amount (`f"{amount:.2f}"` for every numeric amount; raw text
   only when non-numeric) and the occurrence counter. The id is never recomputed
   on an edit. It is byte-identical to the old `_attach_statement_ids` form for
   the parsers' 2-decimal amounts (a source supplying a float with more decimals
   can differ in the second decimal), so pre-existing ledger rows re-import as
   the same ids. `attach_statement_ids` also sets `tx["file_key"] = file_key` on
   every row (kept from the old helper; pinned by
   `test_import_identity_hardening.py` and read by `_process_rejected_matches`).
   `StagedRow.match` carries the matcher entry as returned (all six keys:
   `parsed_tx`, `pending_id`, `tier`, `date_diff_days`, `merchant_similarity`,
   `match_type`); the legacy wrapper adds `"file": row.file_name` to each
   suggestion. A future model row source must return parsed rows whose text is
   source-derived (span selection) and never model prose; the app parses dates
   and amounts.
6. **Date policy owner.** `import_rules.normalize_statement_date` is the single
   normaliser. The worksheet treats `None` as `Cannot post`. The post-write
   merge helpers keep their existing fallback and are out of scope; they only
   see rows whose dates parsed. Year-less credit-card dates resolve against the
   current year, so a re-import across a calendar-year boundary can produce
   different ids (Risks).
7. **Posting is row-by-row, not one ledger batch.** Posting calls
   `record_transaction(..., persist=True)` per row as today. There is no ledger
   batch, so a mid-post cancel leaves already-posted rows in place and merchant
   learning can run after each post.
8. **Thread/session lifecycle.** `ImportManager` owns an import session from
   the start of parsing until the summary or cancellation completes, including
   the time the dialog is open. `is_import_running()` is
   `self._pdf_session is not None or self._active_import_thread() is not None`
   (so OFX/CSV keep their thread-based behaviour), `_refuse_second_import()`
   uses it, and `shutdown()` handles both the session thread and an open
   dialog.
9. **Run log is not the ledger writer's job.** `worksheet.post_worksheet_rows`
   returns counts; `import_manager` writes the run-log line after the merge
   dialog decision and before the summary box. The compatibility wrapper does
   not write the log.
10. **Simple Review stays separate.** Posting from the worksheet does not mark
    rows reviewed; accepted rows appear in Review as before. The dialog says so.
11. **PySide6.** All Qt code uses PySide6 (the project migrated from PyQt6 on
    2026-12-20). `AGENTS.md` still says PyQt6 and is corrected in this slice.
12. **Compatibility wrapper.** `PDFImportThread` stays as a delegating
    composition for existing tests and direct callers, with no posting loop of
    its own and no dialog; the production path is `PdfWorksheetThread` →
    `ImportWorksheetDialog` → `PdfPostThread`. Its review dict is the **legacy**
    shape: `rejected_by_ledger` is `post.refused` plus `not_posted` (pre-write
    refusals and file errors) and there is no `not_posted` key, so the pinned
    review-dict tests pass unchanged; the legacy `suggested_matches` entries add
    `"file": row.file_name`. The wrapper passes `cancel=lambda: self._cancelled`,
    the progress wrapper and the `pdf_import` merchant-learning callback into
    `prepare_worksheet`/`post_worksheet_rows` (the callback looks up the
    module-level `record_merchant_learning_for_last_transaction` and
    `category_leg_index` at call time, preserving the monkeypatch seams), so the
    pinned 30-row cancel and `len(learning) == 2` tests still pass. The
    application path uses the split keys.
13. **Close/Cancel versus the primary action.** Close/Cancel always rejects: it
    posts nothing, shows no summary and logs `cancelled_at_dialog` (or `no_rows`
    / `parse_failed` when zero rows were read). Only the primary action
    proceeds: `"Post {N} rows"` runs the post worker; `"Review {d} possible
    duplicates"` posts nothing, opens the merge dialog and logs `duplicates_only`
    unless a declined match is then posted; `"Done"` posts nothing, shows the
    summary and logs `nothing_to_post`. The primary label depends only on N and
    D: N > 0 → `"Post {N} rows"`; else D > 0 → `"Review {d} possible
    duplicates"`; else (rows exist) → `"Done"`. Zero rows → primary disabled,
    Close only.
14. **Counts are honest and defined once.** `"Post {N} rows"` is the worksheet
    batch: the checked postable rows. The merge dialog can later add up to D
    rows by declining possible matches; the dialog footer says so. `PostSummary.
    accepted` is the number of rows a post call was asked to post: the worksheet
    batch for `PdfPostThread(N)`, and the declined keys for the second worker;
    `merge_summaries` sums both, so the merged `accepted` is the total the run
    intended to post. `posted` is the number actually written (`base.imported +
    declined.imported` in `merge_summaries`; `post.imported` for a single
    worker); `rejected_match_posts` is the declined-match portion of `posted`;
    `merged` counts successful merges. The button count never claims to include
    declined matches.
15. **Verdict counts are disjoint.** The verdict line reports `Ready`,
    `Unverified`, `Needs a check`, `Cannot post`, `Already imported`, `Possible
    match` and `Dropped` separately; a dropped row is counted under `Dropped`
    and excluded from its state's count, so the parts sum to rows read. "Post N
    rows" is the number of checked rows. Verdict, coverage and census lines
    recompute after an edit or drop.
16. **The slice stays whole.** Stage 5's two-step option was considered and
    rejected: the state model, census, coverage and the one-writer rule are one
    contract; a first step without coverage or census would ship a dialog whose
    states and counts are provisional.
17. **Run log fields and consumer.** The log is read by a person in this slice
    and by the Slice 2 measurement harness; `run_id` will later link a line to
    ledger history. Fields not derivable or without a reader are dropped (no
    `source`, no `cancelled`; `outcome` carries cancellation). The builder
    accepts `data=None` and/or `post=None` for pre-post outcomes.
18. **Summary at zero posts, and the leading-sentence order.** When the final
    posted count is 0, the leading sentence is never "Imported 0 transactions
    successfully." Precedence: cancelled → "Nothing was posted; the import was
    cancelled." or, when some rows were posted, "Posted X of Y rows before
    cancelling." where X = final `posted` and Y = merged `accepted` (the total
    intended: worksheet batch + declined keys; e.g. an all-`Possible match` run
    with 3 declined keys and 1 posted reads "Posted 1 of 3 rows before
    cancelling."); else successful merges > 0 → "Nothing was posted. M possible
    duplicates were merged into existing rows." (singular "1 possible duplicate
    was merged into existing rows."); else `already_imported > 0` → "Nothing new
    was posted. Skipped N line(s) already imported from this statement (duplicate
    statement id)."; else "Nothing was posted." A cancelled or merges-only
    sentence does not mention already-imported rows. The box title is "Import
    Complete - Review Needed" when anything needs review, "Success" only when
    rows were posted, not cancelled, and nothing needs review, else "Import
    Complete".
19. **Declined matches post on a worker.** After `SuggestedMatchesDialog`
    accepts, confirmed merges are applied on the GUI thread (edits only, no new
    rows, as today), then declined matches are posted by a second
    `PdfPostThread` (progress dialog, cancel allowed), and only then are the
    merged `PostSummary`, the log line and the summary box produced. A
    declined-match refusal is a post-time refusal in `rejected_by_ledger`. When
    the worksheet post was cancelled, `_on_pdf_finished` skips the merge dialog
    and the declined worker entirely. Rejections are mapped from their
    `imported_id` to the staged `Possible match` row key; `merged` and
    `merge_errors` are stored on the session before the second thread starts
    (`finished_signal` carries only its `PostSummary`).
20. **`unverified_count` follows the dialog.** `build_review_dict` counts rows
    in the `Unverified` state, so the summary's "could not be balance-checked"
    line matches the worksheet (CIBC/credit-card imports now report N instead of
    0). This is a listed behaviour delta.
21. **Edit field contract.** The Date field accepts exactly `YYYY-MM-DD`: it must
    match `^\d{4}-\d{2}-\d{2}$` and parse with `datetime.strptime(text,
    "%Y-%m-%d").date()`; `2026-1-5`, `Jan 5` and any other text show `"Enter a
    date as YYYY-MM-DD."`. The Amount field holds a positive magnitude parsed by
    `simple_inputs.parse_amount`; its `ValueError` is shown as `"Enter an amount
    like 20.00."`. `worksheet.apply_amount_edit(tx, magnitude)` rebuilds a simple
    two-line row with the same accounts and direction (debit line `dr =
    magnitude`, credit line `cr = magnitude`), sets `tx["amount"]` to the signed
    Decimal (the parsed row's sign; if the parsed amount was unreadable, the sign
    comes from `tx["direction"]`, outflow negative, inflow positive, default
    negative), and clears `tx["balance_check"]` because the chain verified the
    parsed amount, so the row re-validates as `Unverified` (still postable).
    Date and description edits keep `tx["balance_check"]`. The table shows the
    signed value via `row_signed_amount` (formatting `tx["amount"]` with
    `currency.format_money(..., signed=True)`; it does not derive a sign from the
    lines).
22. **Outcome ordering.** After the merge dialog, using the merged summary:
    `merged_post.cancelled` → `cancelled_during_post`; final posted > 0 →
    `posted`; `merged_post.accepted > 0` → `post_failed`; D > 0 →
    `duplicates_only`; else `nothing_to_post`. `accepted` is the merged total
    intended (Decision 14).
23. **Census count predicate.** A candidate row is a non-blank line that is not
    consumed as an opening/closing-balance line and not caught by the Tangerine
    bank skip-keyword filter, matches `TANGERINE_BANK_DATE_RE` at the start, and
    has at least two `TANGERINE_BANK_AMOUNT_RE` matches after the date whose
    second-to-last match (`amounts[-2]`) is non-zero — the same selection the
    parser uses. Keyword-skipped and opening/closing-balance date-anchored lines
    are not counted (no phantom shortfall); candidates that pass the filter and
    fail to parse (bad amount, missing balance, empty/header description) are
    counted and appear in `skipped_lines`. A candidate that passes the filter and
    parses but whose inferred amount ends at zero (the `amount == 0` drop after
    sign inference) is the only counted-but-not-parsed case that can leave
    `lines_skipped == 0`; it still raises a shortfall (recorded in Risks).
24. **Run-log files and write sites.** The manager builds `files` for the log
    with one helper: `[{"name": FileRecord.file_name, "sha256":
    FileRecord.sha256}]` from `data.files` when data exists, else `[{"name":
    os.path.basename(path), "sha256": None}]` from the session's selected paths;
    `build_run_record` takes that list and does no hashing. The **four** write
    sites are `_on_pdf_worksheet_ready` (`cancelled_during_parse`),
    `_complete_pdf_summary`, `_on_pdf_dialog_closed` (`no_rows`/`parse_failed`/
    `cancelled_at_dialog`) and `_on_pdf_error` (`parse_failed`/`post_failed`);
    each calls `append_import_run(config.IMPORT_RUN_LOG_PATH, record)`.
25. **Drop and Edit gates.** `Dropped` is a flag; Drop is enabled for every row
    except `Already imported` and `Possible match`. Edit is enabled only for
    `Ready`, `Unverified`, `Needs a check` and `Cannot post` (and their dropped
    forms); it is disabled for `Already imported` and `Possible match`, so an
    edit cannot turn one into a postable row. A dropped row whose state is
    postable is restored by checking it (or by `select_all_checkbox`, which
    checks every Ready/Unverified row, restoring dropped ones, and never a
    `Needs a check` row); a dropped `Cannot post` row needs no restore. Dropped
    rows are excluded from accepted/posted and from `not_posted`; they are not
    recorded in the run log (only the verdict's `Dropped` count shows them), and
    they are excluded from their state's verdict count (Decision 15).

## Critical User Journeys (CUJs)

### CUJ 1: Clean Tangerine bank statement

*   **Given**: a Tangerine bank-statement PDF whose rows all parse and whose
    balance chain passes, with an opening balance.
*   **When**: the user starts PDF import and the worksheet opens.
*   **Then**: the verdict reads "12 rows read · 12 ready"; coverage reads
    "Balance check passed for all 12 rows."; census reads "12 of 12 rows on the
    document were read."; all 12 rows are Ready and checked; the primary action
    reads "Post 12 rows". Posting writes 12 rows, the summary reports 12, the
    rows appear in Simple Review as unreviewed, and one run-log line is written
    with `outcome: "posted"`, `posted: 12`, `accepted: 12`.

### CUJ 2: A known shortfall

*   **Given**: a Tangerine bank statement with 12 candidate rows, one of which
    the parser lost so only 11 rows were read.
*   **When**: the worksheet opens.
*   **Then**: census reads "11 of 12 rows on the document were read; 1 row could
    not be read."; the shortfall checkbox appears; "Post 11 rows" is disabled
    until the checkbox is ticked; after ticking and posting, the run log records
    `rows_on_document: 12`, `rows_parsed: 11`, `posted: 11`.

### CUJ 3: Format without an independent check

*   **Given**: a CIBC credit-card PDF (no running balance).
*   **When**: the worksheet opens.
*   **Then**: coverage reads "No independent balance check for this format; rows
    are postable but unverified."; each row is Unverified and checked; census
    reads "Completeness cannot be checked for this format." Posting proceeds
    when the user confirms; the summary reports "12 transaction(s) could not be
    balance-checked".

### CUJ 4: A row with a bad date, fixed or dropped

*   **Given**: a row whose date text is `"05/01/2026"` (not a supported format).
*   **When**: the worksheet opens.
*   **Then**: the row is Cannot post with reason "Date could not be read:
    '05/01/2026'", unchecked and uncheckable; its `imported_id` still exists,
    built from the raw date (`?05/01/2026`). The other rows can be posted. If
    the user edits the date to `2026-01-05`, the row becomes Ready (it is in a
    balance-chain file), its statement id does not change, and it can be posted.
    Re-importing the same PDF after that shows the posted row as Already
    imported, even though its raw date is still unreadable (the `?` id matches
    the posted id). If left, the row is not posted and appears in the summary
    under rows not posted.

### CUJ 5: Re-importing the same PDF

*   **Given**: the same statement was already imported and its rows are in the
    ledger (reconciled).
*   **When**: the worksheet opens again.
*   **Then**: every row is Already imported; the primary action reads "Done";
    pressing it posts nothing and shows the existing summary with "Nothing new
    was posted. Skipped 12 line(s) already imported from this statement
    (duplicate statement id)."; the log records `outcome: "nothing_to_post"`,
    `already_imported: 12`, `posted: 0`.

*   **And when** the matcher instead offers merges (an unreconciled re-import):
    the rows are Possible match; the primary action reads "Review 2 possible
    duplicates". Nothing is posted before the merge dialog opens. Confirming a
    merge edits/voids through the existing merge path and counts as a successful
    merge in `merged`; declining a match posts that row in the second post
    worker, adding to `posted` and `rejected_match_posts`, and the run's
    `accepted` becomes the total intended (worksheet batch + declined keys). If
    nothing is posted, the outcome is `duplicates_only`; if a match is declined,
    the outcome is `posted`. A run with only Possible match rows that declines
    two and cancels after one posts logs `cancelled_during_post` with `posted: 1`
    and `accepted: 2`, and the summary reads "Posted 1 of 2 rows before
    cancelling."

### CUJ 6: Cancel at the dialog, and cancel during posting

*   **Given**: the worksheet is open, or posting has started.
*   **When**: the user chooses Close/Cancel.
*   **Then**: at the dialog, nothing is posted and no summary box appears; one
    run-log line records `outcome: "cancelled_at_dialog"` — whether or not rows
    were checked. During posting, rows already posted stay posted; the summary
    reads "Posted 3 of 5 rows before cancelling." (or "Nothing was posted; the
    import was cancelled." when none); the log records
    `outcome: "cancelled_during_post"`, `posted: 3`.

### CUJ 7: One bad file in a multi-file run

*   **Given**: two PDFs are selected; the second cannot be parsed.
*   **When**: the worksheet opens.
*   **Then**: the second file is listed with its error ("bad.pdf: statement
    parser exploded"); the first file's rows are available and can be posted on
    confirmation; the summary reports the file error under rows not posted; the
    log records the file error and the posted counts.

### CUJ 8: Zero rows

*   **Given**: a PDF that yields zero transaction rows with a bank and statement
    type selected (the Tangerine/CIBC credit-card empty-text early return, or a
    text-bearing fixture with no transaction rows).
*   **When**: the worksheet opens.
*   **Then**: it reads "No readable transactions were found. The PDF may be a
    scan without a text layer."; only Close is available; closing the dialog
    posts nothing, shows no summary, and writes one run-log line with
    `rows_parsed: 0`, `outcome: "no_rows"` (or `parse_failed` when a file error
    was also recorded).

*   **And** a scanned PDF under Auto Detect finds no bank: `parse_failed` with the
    file error "Unable to detect bank. Please choose the bank manually."; the
    dialog shows that error line; `outcome: "parse_failed"`.

### CUJ 9: A row whose account does not exist yet

*   **Given**: a row whose account does not exist in the ledger.
*   **When**: the worksheet opens.
*   **Then**: the row is Cannot post with reason "Missing account: Not An
    Account"; the summary reports it under rows not posted (not "rejected by
    the ledger"). Editing date, description or amount cannot change the account,
    so the row stays Cannot post. The user closes the dialog, creates the
    account in the account screens, and re-imports the same PDF: prepare now
    clears the missing-account refusal, the row is Ready (or Unverified by the
    file's coverage), and it posts with the same statement id.

## Technical Plan (Architecture)

### Flow

```text
files
  |
  v
PdfWorksheetThread (worker, no ledger writes)
  |  row_source.parse(...) -> rows + diagnostics
  |  per file: census, preflight, amounts, ids, matcher, states
  v
WorksheetData (in memory)
  |
  v
ImportWorksheetDialog (GUI, pre-write)
  |  edit / drop / select / acknowledge shortfall
  |  primary: "Post {N} rows" | "Review {d} possible duplicates" | "Done" | Close
  v
Accepted?  --Close--> cancelled_at_dialog (or no_rows/parse_failed) -> log, no summary
  |
  +-- "Post {N} rows" --> PdfPostThread(N) --> _on_pdf_finished
  +-- "Review {d} possible duplicates" --> empty PostSummary --> _on_pdf_finished (merge dialog)
  +-- "Done" --> empty PostSummary --> _on_pdf_finished (summary only)
  |
  v
_on_pdf_finished:
  SuggestedMatchesDialog (if any)
    confirm -> _process_confirmed_matches (edits only, no new rows)
    decline -> second PdfPostThread(declined keys) -> post_worksheet_rows
  merge summaries -> run-log line -> summary box -> clear session
```

### Components

1. **`import_rules.py` (new, Qt-free).** Pure rules moved out of
   `pdf_import.py` so `worksheet.py` and its tests import no Qt:
   - `normalize_statement_date(value, reference_date=None)` (moved unchanged;
     re-exported from `pdf_import.py`);
   - `lines_for_posting(tx, ledger, date_str)` (moved unchanged; re-exported
     from `pdf_import.py`);
   - `attach_statement_ids(rows, file_key, occurrence_counts)` — the old
     `_attach_statement_ids`, public: reads with `.get` (missing/garbage
     `description`, `amount`, `date` fall back to `""`/raw text), normalises the
     amount to `Decimal`, builds `f"{amount:.2f}"` (raw text only for
     non-numeric), uses the raw-date `?` placeholder, sets `tx["file_key"] =
     file_key` on every row, and has no today fallback;
   - `normalize_amount(value) -> Decimal | None`: `Decimal(str(value))` for
     int/float/Decimal/numeric str; None for `None`, non-numeric text, `bool`,
     and non-finite values (`NaN`, `Infinity`);
   - `preflight_row(tx, ledger, date_str) -> tuple[list | None, tuple[str, ...]]`:
     first the shape check: `if not isinstance(tx, dict) or not isinstance(tx.get(
     "lines"), (list, tuple)): return None, ("Row could not be read.",)`. Then
     `lines_for_posting` inside `try/except (ValueError, KeyError, TypeError)`;
     checks each account with the ledger's **exact** membership test —
     `if line[0] not in ledger.accounts: reasons.append(f"Missing account:
     {line[0]}")` (no `resolve_account_name`, so a case variant is refused here
     exactly as `record_transaction` refuses it); checks the period lock with
     `ledger.period_lock_violation(date_str, [line[0] for line in lines])`
     (unpacking with `line[0]`, since `lines_for_posting` returns 3-tuples and
     4-tuples); the reason is the ledger's message verbatim. It is called only
     when the date parsed, so `date_str` is never `None`. It does not repeat the
     FX-line and line-balance checks `record_transaction` also performs; those
     stay as the post-time backstop.
   - No Qt, no ledger writes, no network, no display helpers.
2. **`worksheet.py` (new, Qt-free).**
   - States: `READY`, `UNVERIFIED`, `NEEDS_CHECK`, `REJECTED`,
     `ALREADY_IMPORTED`, `POSSIBLE_MATCH`. `REJECTED` renders as "Cannot post".
     `Dropped` is a `dropped` flag, not a state.
   - `StagedRow(row_key, file_index, file_name, tx, parsed_tx, imported_id,
     state, reasons, edited=False, dropped=False, match=None)`. `match` carries
     the matcher entry as returned (all six keys: `parsed_tx`, `pending_id`,
     `tier`, `date_diff_days`, `merchant_similarity`, `match_type`) for
     `Possible match` rows.
   - `FileRecord(file_index, file_name, sha256, error, rows_parsed,
     rows_on_document, lines_skipped, shortfall, oracle)` — `proven_rows` is not
     stored; coverage is recomputed from the rows' current states (an amount edit
     clears `balance_check`).
   - `WorksheetData(run_id, files, rows, skipped_lines, balance_mismatches,
     prepare_ms, cancelled=False)` — no derived counters; `cancelled=True` when
     `prepare_worksheet` stopped because `cancel()` returned True.
   - `PostSummary(run_id, accepted, imported, refused, rejected_match_posts,
     cancelled, post_ms)` — `accepted` = number of keys this call was asked to
     post (Decision 14); no `errors` field; unexpected per-row exceptions are
     recorded in `refused` with a reason.
   - `prepare_worksheet(files, ledger, row_source, bank=None,
     statement_type="auto", progress=None, cancel=None) -> WorksheetData`:
     never writes. `row_source` is required (no default built here) and is
     called as `row_source.parse(path, ledger, bank=bank,
     statement_type=statement_type)` for each file;
     `progress(fraction, message)` and `cancel() -> bool` are callables.
     `cancel()` is checked before each file's read/hash/parse; when it returns
     True, prepare stops and returns the partial `WorksheetData` with
     `cancelled=True`. The normative pipeline order is: read bytes and hash →
     parse → normalise amounts → validate rows (date; if the date parses, amount,
     description, preflight) → attach ids to every row → matcher on valid rows →
     `_imported_id_exists` on every remaining row with an id (→ `Already
     imported`, overriding a row-rule failure, Decision 2) → classify states. A
     per-file parse exception (`except Exception as error`) is caught, logged
     with `logger.exception("PDF Import: %s failed: %s", file_name, error)` on
     logger `worksheet` at ERROR level (the root caplog handler captures it), and
     recorded on `FileRecord.error`; it does not abort the other files.
   - `post_worksheet_rows(data, accepted_keys, ledger, progress=None,
     cancel=None, merchant_learning=None, allow_possible_match=False) ->
     PostSummary`: the only writer of new statement rows; never writes the run
     log. `accepted = len(accepted_keys)`. Rows in `Ready`, `Unverified` or
     `Needs a check` post when accepted and not dropped; a `Possible match` row
     posts only when `allow_possible_match=True` (declined-match path).
     `Rejected`, `Already imported` and dropped rows never post.
     `merchant_learning=None` skips merchant learning for that call;
     `merchant_learning(ledger, tx, row)` is called after each successful post.
   - `apply_amount_edit(tx, magnitude) -> dict`: returns a dict copy with the
     signed `amount` set (parsed sign, or `direction` when the parsed amount was
     unreadable; outflow negative, inflow positive, default negative), the
     simple two-line row rebuilt (debit line `dr = magnitude`, credit line `cr =
     magnitude`, same accounts/direction), and `balance_check` removed. Used by
     the dialog and tested Qt-free.
   - `validate_after_edit(tx, ledger, file=None) -> (state, reasons)`: row rules
     first (date; if it parses, amount, description, preflight) → `Cannot post`;
     else `Needs a check` if `tx.get("balance_check") == "mismatch"`; else `Ready`
     iff `file` is not None and `file.oracle == "balance_chain"` and
     `tx.get("balance_check") == "ok"`; else `Unverified`. `prepare_worksheet`
     uses the same precedence. An amount edit has cleared `balance_check`, so
     the row becomes `Unverified`.
   - `build_review_dict(data, post, legacy=False) -> dict`.
   - `default_selected_keys(data)` (Ready + Unverified, not dropped),
     `postable_keys(data)` (Ready + Unverified + Needs a check, not dropped),
     `primary_action(data, checked_keys)` returning `("post", keys)`,
     `("review", [])`, `("done", [])` or `(None, [])`.
   - `merge_summaries(base, declined)` combining the worksheet post and the
     declined-match post into one `PostSummary` (adds `imported`, extends
     `refused`, ORs `cancelled`, sums `accepted = base.accepted +
     declined.accepted`, sets `rejected_match_posts = declined.imported`).
3. **`import_run_log.py` (new, Qt-free).**
   - `build_run_record(outcome, files, data=None, post=None, merged=0) -> dict`:
     `files` is `[{"name", "sha256"}]` (sha256 may be null) and is always passed
     by the manager; counts come from `data`/`post` when present, else
     zero/`None`; `prepare_ms` from `data`, `post_ms` from `post`, else `None`;
     `posted` = `post.imported`, `rejected_match_posts` =
     `post.rejected_match_posts`; `merged` is the successful-merge count
     (`len(confirmations) - len(merge_errors)`), passed in as `merged`.
   - `append_import_run(path, record, max_lines=500) -> bool`: appends one JSON
     line; truncates to the newest `max_lines` lines when over the cap; catches
     `OSError`, logs on `import_run_log`, returns False.
4. **`import_worksheet_dialog.py` (new, PySide6).**
   - `WorksheetRowEditDialog(parent, row, ledger, file=None, is_dark=False)`:
     edits date, description and amount; returns the edited `tx` or None. Date
     must match `^\d{4}-\d{2}-\d{2}$` and parse with
     `datetime.strptime(text, "%Y-%m-%d").date()`; anything else (`2026-1-5`,
     `Jan 5`, year-less) shows `"Enter a date as YYYY-MM-DD."`. Amount is a
     positive magnitude parsed with `simple_inputs.parse_amount`; its
     `ValueError` is shown as `"Enter an amount like 20.00."`. On Apply the
     dialog calls `worksheet.apply_amount_edit(tx, magnitude)` when the amount
     changed (rebuilds the simple two-line row, sets the signed amount, clears
     `balance_check`) and otherwise returns the date/description edit with the
     existing `balance_check`. Amount is prefilled from `abs(tx["amount"])` when
     numeric, else empty; the sign for a row whose parsed amount was unreadable
     comes from `tx["direction"]` (outflow negative, inflow positive, default
     negative). Multi-line rows allow date and description only. Edit is not
     reachable for `Already imported` or `Possible match` (Decision 25).
   - `ImportWorksheetDialog(data, ledger, parent=None, is_dark=False)`: modal;
     verdict, coverage and census lines (the coverage/census labels are
     multi-line when several files); shortfall checkbox; exception-first table;
     Edit/Drop (Edit disabled for `Already imported`/`Possible match`; Drop as
     Decision 25); select-all (checks every Ready/Unverified row, restoring
     dropped ones; never `Needs a check`); primary button; Close;
     `accepted_keys()`; `action()` returning `("post", keys)`, `("review", [])`,
     `("done", [])` or `(None, [])`; `set_dark_mode(is_dark)`.
   - Edit handoff: after `WorksheetRowEditDialog` returns a `tx`, the main
     dialog calls `validate_after_edit(tx, ledger, file)` with the row's
     `FileRecord`, assigns `row.tx`, `row.state`, `row.reasons` and
     `row.edited = True` (the id, `row_key` and `parsed_tx` are unchanged),
     checks the row only when its new state is `Ready` or `Unverified` and it is
     not dropped (a `Needs a check` row stays unchecked), and recomputes the
     verdict, coverage (from the rows' current states), census labels and the
     primary button.
   - Display helpers live here: `row_signed_amount(tx, ledger)` formats
     `tx["amount"]` with `currency.format_money(value, ledger.base_currency,
     signed=True)` (no sign derivation from lines); `row_account_label(tx)`
     renders the Account/Category column as the account name(s) of the lines
     other than the contra account, joined by `, ` (falling back to the contra
     account when there is no category side); `row_account_label` and
     `row_signed_amount` are also usable by the tests.
   - Test-facing attributes: `count_label`, `coverage_label`, `census_label`,
     `rows_table`, `shortfall_checkbox`, `select_all_checkbox`, `edit_button`,
     `drop_button`, `primary_button`, `cancel_button`, `status_label`.
5. **`pdf_import.py` (modify).**
   - `PdfWorksheetThread(files, ledger, bank=None, statement_type="auto",
     row_source=None, parent=None)`: signals `progress_signal(int, str)`,
     `finished_signal(object)` (WorksheetData), `error_signal(str)`,
     `request_cancel()`; builds a late-bound
     `DeterministicRowSource(parser=lambda path, ledger, bank=None,
     statement_type="auto": parse_statement_to_transactions(...))` when no
     source is given, so the existing
     `pdf_import.parse_statement_to_transactions` monkeypatch seam holds; runs
     `prepare_worksheet` with `cancel=lambda: self._cancelled` and
     `progress=lambda fraction, message: self.progress_signal.emit(int(fraction
     * 100), message)`.
   - `PdfPostThread(data, accepted_keys, ledger, allow_possible_match=False,
     parent=None)`: same signals with `PostSummary`; runs
     `post_worksheet_rows` with the merchant-learning callback and the same
     `cancel`/`progress` wrappers.
   - `PDFImportThread`: compatibility composition only. It defines a
     `_merchant_learning(ledger, tx, row)` callback that looks up the module
     globals `record_merchant_learning_for_last_transaction` and
     `category_leg_index` at call time, passing `merchant_key`,
     `merchant_display` and `category_suggested` when the row's state is
     `Possible match` and `category_line_index` always. `run()`:
     `prepare_worksheet`, accepts `postable_keys(data)` (Ready, Unverified and
     Needs a check — matching what the old worker posted), runs
     `post_worksheet_rows(data, keys, self.gl, progress=..., cancel=lambda:
     self._cancelled, merchant_learning=self._merchant_learning)`, builds the
     **legacy** review dict (`build_review_dict(data, post, legacy=True)`, which
     adds `"file"` to each suggestion and folds `not_posted` into
     `rejected_by_ledger`), and emits: `error_signal(first_file_error)` when
     `imported == 0` and at least one file error exists; otherwise
     `finished_signal(imported, review)` (with `review["error"]` set to the first
     file error when present). Per-file parse failures are logged once in
     `prepare_worksheet`. An unexpected exception in `run()` is caught: if
     `imported == 0` it emits `error_signal(str(error))`, else it emits
     `finished_signal(imported, review)` with `review["error"]` and a
     `rejected_by_ledger` entry, as the old outer `except` did. It retains
     `files`, `bank`, `statement_type`, `row_source`, `_cancelled`,
     `request_cancel()`, the constructor `TypeError` for a source without
     `parse`, and the late-bound default source. It does not write the run log.
   - `PdfWorksheetThread.run()` and `PdfPostThread.run()` wrap their bodies in
     `try/except Exception as error` and emit `error_signal(str(error))`; the
     manager's `error_signal` slot is `_on_pdf_error`.
   - Re-exports `normalize_statement_date` and `lines_for_posting` from
     `import_rules`.
6. **`import_manager.py` (modify).**
   - Module-level imports: `import config` (read `config.IMPORT_RUN_LOG_PATH` at
     each write site; no by-value import); `from pdf_import import
     PdfWorksheetThread, PdfPostThread, normalize_statement_date`;
     `from import_worksheet_dialog import ImportWorksheetDialog`;
     `from worksheet import PostSummary, build_review_dict, merge_summaries`;
     `from import_run_log import build_run_record, append_import_run`. The tests patch
     `import_manager.ImportWorksheetDialog`, `import_manager.PdfWorksheetThread`
     and `import_manager.PdfPostThread`.
   - Session: `self._pdf_session` dict-like with `phase` (`"parse"`,
     `"review"`, `"post"`), `thread`, `data`, `post`, `dialog`, `files` (selected
     paths), `started_at`, `merged`, `merge_errors`. There is no `outcome` field
     (outcomes are computed at each write site). In the bullets below, `session`
     is shorthand for `self._pdf_session`, and `confirmations`/`rejections` are
     `dialog.get_confirmations()`/`dialog.get_rejections()`.
   - `_finish_pdf_session()`: the one teardown helper — closes the progress
     dialog if any, clears `self._pdf_session`, clears `self.import_thread`,
     re-enables `btn_import_pdf` when the window has it. Used by every terminal
     path below.
   - `_log_files(session, data=None) -> list[dict]`: from `data.files` when data
     is present (`[{"name": rec.file_name, "sha256": rec.sha256}, ...]`), else
     from the session's selected paths (`[{"name": os.path.basename(path),
     "sha256": None}, ...]`); no hashing in the manager. Used at all four log
     write sites, each of which calls
     `append_import_run(config.IMPORT_RUN_LOG_PATH, record)`.
   - `start_pdf_import`: **keeps** the refuse check, the file picker, the seed
     account bootstrap (`Credit Card`, `Uncategorized Expense`, `Checking
     Account`) and the `btn_import_pdf` disable; replaces only the worker wiring:
     create the session with `files` = the selected paths, show the progress
     dialog, start `PdfWorksheetThread(files, self.gl, bank=bank,
     statement_type=statement_type)`, store `session["thread"] = thread`, set
     `session["phase"] = "parse"`, connect `progress_signal`, `canceled` →
     `request_cancel()`, `finished_signal` → `_on_pdf_worksheet_ready`,
     `error_signal` → `_on_pdf_error`.
   - `_on_pdf_worksheet_ready(data)`: close progress. If `data.cancelled`: write
     `build_run_record("cancelled_during_parse", self._log_files(session),
     data=None)`, `_finish_pdf_session()`, open no dialog, no summary, no
     `data_imported`; return. Otherwise set `session["data"] = data`, phase
     `"review"`; open `ImportWorksheetDialog(data, self.gl, self.parent,
     is_dark=getattr(self.parent, "is_dark_mode", False))`; store as
     `session["dialog"]`; `exec()`; clear `dialog`.
     - Rejected → `_on_pdf_dialog_closed(data)`.
     - Accepted → `action, action_keys = dialog.action()`; `action_keys` are the
       keys it returns (identical to `dialog.accepted_keys()`, which excludes
       non-postable and dropped rows); a `None` action is treated as rejected →
       `_on_pdf_dialog_closed(data)`:
       - `"post"`: `session["phase"] = "post"`, progress dialog, start
         `PdfPostThread(data, action_keys, self.gl)`; store
         `session["thread"] = thread`; connect `progress_signal`, `canceled` →
         `request_cancel()`, `finished_signal` → `_on_pdf_posted`,
         `error_signal` → `_on_pdf_error`.
       - `"review"` / `"done"`: build the empty `PostSummary(data.run_id, 0, 0,
         [], 0, False, 0)` and set `session["post"] = empty`; call
         `_on_pdf_finished(0, build_review_dict(data, empty))`; no post worker,
         no progress dialog.
   - `_on_pdf_dialog_closed(data)`: outcome = `parse_failed` if zero rows and any
     file error, `no_rows` if zero rows and no errors, else
     `cancelled_at_dialog`; write the log (`build_run_record(outcome,
     self._log_files(session, data), data=data)`); `_finish_pdf_session()`; no
     summary, no `data_imported`.
   - `_on_pdf_posted(post)`: close progress; set `session["post"] = post`; call
     `_on_pdf_finished(post.imported, build_review_dict(session["data"], post))`.
   - `_on_pdf_finished(imported_count, review)`: existing summary /
     `SuggestedMatchesDialog` logic, with the following when a PDF session is
     active. Let `data = session["data"]` and `post = session["post"]` at the
     start of the session branch; the calls below use those local names:
     - If `session["post"].cancelled`: skip the merge dialog and the declined
       worker; call `_complete_pdf_summary(data, post, declined=None, merged=0,
       merge_errors=[])`.
     - Else if `review["suggested_matches"]`: open `SuggestedMatchesDialog`. On
       Accepted, run confirmed merges through `_process_confirmed_matches`
       (edits only, no new rows); `merge_errors` is its returned list;
       `merged = len(confirmations) - len(merge_errors)`. Map each rejection's
       `imported_id` to the staged `Possible match` row key. If any keys, store
       `session["merged"] = merged` and `session["merge_errors"] =
       merge_errors`, set `session["phase"] = "post"`, start the second
       `PdfPostThread(data, keys, self.gl, allow_possible_match=True)` (progress
       dialog, `canceled` → `request_cancel()`, `finished_signal` →
       `_on_pdf_declined_finished`, `error_signal` → `_on_pdf_error`), and store
       `session["thread"] = thread`. Otherwise call
       `_complete_pdf_summary(data, post, declined=None, merged=merged,
       merge_errors=merge_errors)`.
     - Else if the user rejects the merge dialog: call
       `_complete_pdf_summary(data, post, declined=None, merged=0,
       merge_errors=[])`.
     - **Else** (session active, not cancelled, no suggested matches): call
       `_complete_pdf_summary(data, post, declined=None, merged=0,
       merge_errors=[])`.
     - Direct callers without a session keep the existing summary path and the
       `_process_rejected_matches` fallback; no log; Decision 18's leading
       sentence and box-title rule apply to them too, and the old
       `if duplicates: summary += "\n\nSkipped …"` append applies only when the
       final posted count is > 0. The no-review branch still calls the static
       `QMessageBox.information(self.parent, title, summary)` (only `title`
       changes per Decision 18); a `QMessageBox` instance is built only for the
       needs-review branch.
   - `_on_pdf_declined_finished(declined_post)`: close progress; read
     `session["merged"]` and `session["merge_errors"]`; call
     `_complete_pdf_summary(data, session["post"], declined=declined_post,
     merged=..., merge_errors=...)` (the single layer that calls
     `merge_summaries`). Read `data` from `session["data"]`.
   - `_complete_pdf_summary(data, post, declined, merged, merge_errors)`:
     `merged_post = merge_summaries(post, declined)` when declined is present,
     else `post`; `final_posted = merged_post.imported`; D = count of
     `Possible match` rows. Outcome per Decision 22, using the merged summary:
     `merged_post.cancelled` → `cancelled_during_post`; `final_posted > 0` →
     `posted`; `merged_post.accepted > 0` → `post_failed`; D > 0 →
     `duplicates_only`; else `nothing_to_post`. Write the log
     (`build_run_record(outcome, self._log_files(session, data), data=data,
     post=merged_post, merged=merged)`), show the summary box with the copy
     from Decision 18 and the Summary copy rules (built from
     `build_review_dict(data, merged_post)`) and the `not_posted` /
     `rejected_by_ledger` / merge-error details, `_finish_pdf_session()`, emit
     `data_imported`.
   - `_on_pdf_error(message)`: for both PDF workers — close progress, reject the
     dialog if open, outcome = `post_failed` when the session phase is `"post"`
     else `parse_failed`, write the log
     (`build_run_record(outcome, self._log_files(session, session.get("data")),
     data=session.get("data"), post=session.get("post"))`), `_finish_pdf_session()`,
     show the existing error box; no `data_imported`. OFX/CSV keep
     `_on_import_error`.
   - `is_import_running()` = `self._pdf_session is not None or
     self._active_import_thread() is not None`; `_refuse_second_import()` uses
     it; `shutdown()` requests cancel on `session["thread"]` and waits (the
     parse, worksheet-post and declined-post workers are each stored there), or
     calls `session["dialog"].reject()` when the session is in review and then
     returns `True`, and keeps the existing `self.import_thread` path for
     OFX/CSV.
   - Progress-dialog Cancel connects to the active worker's
     `request_cancel()`; the progress dialog closes before the worksheet opens.
7. **`parser_integration.py` (modify).**
   - Add to diagnostics: `rows_on_document: int | None`, `oracle:
     "balance_chain" | "none"`; update the `parse_statement_to_transactions`
     docstring.
   - `_parse_tangerine_bank_statement_full(text)` returns `rows_on_document` in
     **both** return dicts, including the empty-text early return (`0`), computed
     by a pure helper `count_tangerine_bank_rows(text)` with the Decision 23
     predicate: non-blank line, not an opening/closing-balance line (the parser
     consumes `"opening balance"`/`"closing balance"` before the keyword and
     date checks), not caught by the skip keywords,
     `TANGERINE_BANK_DATE_RE.match(line.strip())`, at least two
     `TANGERINE_BANK_AMOUNT_RE` matches after the date, and the second-to-last
     match (`amounts[-2]`, the parser's transaction amount) non-zero. Keyword and
     balance-line hits are not counted; candidates that pass the filter and fail
     to parse (bad amount, missing balance, empty/header description) are
     counted and appear in `skipped_lines`.
   - `parse_statement_to_transactions` copies `rows_on_document` into the
     diagnostics and sets `oracle = "balance_chain" if opening_balance is not
     None else "none"`. The closing balance is not required and not compared
     (Risks).
   - CIBC and Tangerine credit card: `rows_on_document = None`,
     `oracle = "none"`. No other parser logic changes.
8. **`config.py` (modify).** Add `IMPORT_RUN_LOG_PATH = STATE_DIR /
   "import_runs.jsonl"`.
9. **`test/conftest.py` (modify).** Add
   `monkeypatch.setattr(config, "IMPORT_RUN_LOG_PATH", d / "import_runs.jsonl")`
   inside the sandbox fixture so no test writes the real user log; no `STATE_DIR`
   patch (it is computed at import and would not redirect the constant).
10. **`AGENTS.md` (modify).** Correct both "PyQt6" occurrences to "PySide6":
    the Project Overview line 2 and the Presentation pillar line 16 (the
    migration landed 2026-12-20).
11. **`tour_steps.py` (modify).** In the Simple tour step
    `id="money.import"` (`screen="Simple Money"`, around line 412), change
    "Bank files are checked and previewed before anything is posted." to "PDF
    bank statements are checked and previewed before anything is posted."; do
    not touch the following OFX/QFX/CSV sentence.

### Row states and the dropped flag

| State / flag | Meaning | Postable | Default | Notes |
|---|---|---|---|---|
| `Ready` | balance chain applies and this row passed | yes | checked | only in a `balance_chain` file |
| `Unverified` | no independent check applies (no oracle, missing or `unverified` balance check) | yes | checked | coverage line states the limit; counted in `unverified_count` |
| `Needs a check` | balance chain mismatch | yes, only if the user ticks it | unchecked | remains postable |
| `Cannot post` | date/amount/description unreadable, or a preflight refusal (missing account, no FX rate, locked period) | no | unchecked, not checkable | reason shown; still has an `imported_id` |
| `Already imported` | statement id already in the ledger | no | unchecked, not checkable, Edit and Drop disabled | counted as `skipped_duplicates`; overrides a row-rule failure (Decision 2) |
| `Possible match` | the matcher offers a merge | no, in the worksheet | unchecked, not checkable, Edit and Drop disabled | decided after posting; a declined match posts through the worker |
| `Dropped` (flag) | the user removed the row from this import | no | unchecked | the row keeps its state; restored by checking it (or select-all) when its state is Ready/Unverified; counted under `Dropped` only (excluded from its state's verdict count, accepted/posted and `not_posted`); not in the run log. Drop is enabled for every row except `Already imported` and `Possible match`; a dropped `Cannot post` row needs no restore |

`row_key` is `f"{file_index}:{row_index}"`, assigned once in prepare and never
changed. `accepted_keys` are `row_key` values. An edit replaces `row.tx` and
sets `row.edited = True`; `row.imported_id`, `row.parsed_tx`, `row.row_key` and
`row.dropped` stay unchanged.

### Duplicate classes

| Class | Detected by | State | Posted by worksheet | Decided by |
|---|---|---|---|---|
| Statement id already in the ledger | `_imported_id_exists` after matching | `Already imported` | no | nobody (skip) |
| Same id matched to an unreconciled ledger row, or a pending mobile row | `extract_suggested_matches` | `Possible match` | no | `SuggestedMatchesDialog` after posting; declined match posts through `post_worksheet_rows` in a worker |
| Two identical rows in one file | occurrence counter in `attach_statement_ids` | both get distinct `imported_id`s | yes | nobody (both post) |
| Row edited to resemble an existing row | not detected again | current row state | according to state | not re-matched; recorded as a limit |

The matcher runs before `_imported_id_exists`, as today, so an exact re-import
that becomes a merge suggestion still goes to the merge dialog.

### Validation and preflight

- Normative pipeline order in `prepare_worksheet`: read bytes and hash the file
  → call the row source → normalise amounts (`normalize_amount`: `Decimal(str(
  value))`; `None` for `None`, non-numeric text, `bool`, `NaN`/`Infinity`) →
  validate rows → attach ids to every row → run the matcher on valid rows →
  classify states and build the census.
- Row-level rules, in order, **stopping at the first failing stage**: date
  parses; if it does not, the row is `Cannot post` with `"Date could not be
  read: {raw!r}"` only, and amount/description/preflight are not evaluated
  because preflight needs a date (so `date_str` is never `None`). If the date
  parses: amount is numeric and non-zero (`"Amount could not be read: {raw!r}"`,
  `"Amount must not be zero."`); description is non-empty (`"Description is
  empty."`); then `preflight_row` returns lines (`"Row could not be read."`,
  `"Missing account: {name}"`, or the `lines_for_posting` / period-lock message
  verbatim). A failure is `Cannot post`; the row still gets an `imported_id`
  (Decision 5) but is not matched and not posted (unless the id already exists →
  `Already imported`, Decision 2).
- `preflight_row` covers: the shape check; `lines_for_posting` inside
  `try/except (ValueError, KeyError, TypeError)`; **exact** account membership
  (`line[0] not in ledger.accounts` → `Missing account: {name}`, matching
  `record_transaction`; no `resolve_account_name`); and
  `ledger.period_lock_violation(date_str, [line[0] for line in lines])`.
  `record_transaction` also checks FX-line validity and line balance at post
  time; those remain the backstop, not duplicates of preflight.
- `validate_after_edit(tx, ledger, file=None)` re-runs the row rules and then
  applies the coverage precedence: `Cannot post` on a row-rule failure; else
  `Needs a check` if `tx.get("balance_check") == "mismatch"`; else `Ready` iff
  `file` is not None and `file.oracle == "balance_chain"` and
  `tx.get("balance_check") == "ok"`; else `Unverified`. A row that fails keeps
  its original id.
- A row edited from `Cannot post` back to valid becomes `Ready` (in a
  `balance_chain` file with `balance_check == "ok"`) or `Unverified` (an amount
  edit clears `balance_check`, so it becomes `Unverified`; a date or description
  edit keeps it); the matcher is not re-run, and the row's id is the one
  assigned from its parsed values at prepare. CUJ 4's row is in a `balance_chain`
  file and its date edit keeps `balance_check == "ok"`, so it becomes Ready.
- A missing-account refusal is cleared only on a **new prepare** after the
  account exists (the user closes the dialog, creates the account in the account
  screens, and re-imports); editing date, description or amount cannot change
  the account. `lines_for_posting` refusals (no FX rate, unsupported
  foreign-currency shape) remain on a re-import because nothing adds an FX rate.

### Census and validation coverage

- **Oracle:** Tangerine bank statements only, computed by
  `count_tangerine_bank_rows(text)` from the text the parser already extracts
  and returned in `_parse_tangerine_bank_statement_full`'s result dict (both
  return sites), then copied into diagnostics. A candidate row is a non-blank
  line that is not an opening/closing-balance line, passes the skip-keyword
  filter, matches `TANGERINE_BANK_DATE_RE` at the start, and has at least two
  `TANGERINE_BANK_AMOUNT_RE` matches after the date whose second-to-last match
  (`amounts[-2]`, the parser's transaction amount) is non-zero. Keyword and
  balance-line hits are not counted (no phantom shortfall); candidates that pass
  the filter and fail to parse are counted and appear in `skipped_lines`.
  `rows_parsed = len(rows)`; `lines_skipped = len(skipped_lines)`; `shortfall =
  max(0, on_document - rows_parsed)`.
- **No count (rows_on_document is None):** `shortfall = None`; the dialog says
  completeness cannot be checked and shows `lines_skipped` separately. This is
  independent of the coverage oracle: a Tangerine bank file with no opening
  balance still has a count and `shortfall`, but `oracle == "none"` (its rows are
  `Unverified`).
- **Coverage:** `oracle == "balance_chain"` when the Tangerine bank parser found
  an opening balance. `proven` is computed from the rows' current states: the
  number of non-dropped rows in state `Ready` (an amount edit clears
  `balance_check`, so that row becomes `Unverified` and is no longer proven);
  `{n}` in the coverage sentences is the number of non-dropped rows read, so
  `proven <= n` and dropped rows appear in neither count.
- Per file: name, SHA-256, error, counts, coverage. The verdict and census
  lines are sums; per-file census and coverage lines are shown under the summary
  when more than one file is present (the labels are multi-line), so a
  credit-card file without an oracle cannot share a denominator with a bank
  file that has one.
- The shortfall acknowledgement is required for the primary `"Post {N} rows"`
  action: it stays disabled while a known shortfall is unacknowledged.
  `"Review {d} possible duplicates"` and `"Done"` post nothing, so they are not
  gated.
- A missing `rows_on_document`/`oracle` in diagnostics means `None`/`"none"`
  (rows `Unverified`), so existing test fixtures load unchanged.
- If `rows_parsed > rows_on_document` (oracle under-count), `shortfall` is 0 and
  the census line reads "{parsed} rows were read; the document count is
  {on_document}." with no gate.

### Identity and edits

- `imported_id = f"{file_key}::{date_part}::{description[:40]}::{amount_part}::{occurrence}"`,
  with `file_key` = first 16 hex of the SHA-256 of the file; `date_part` = the
  normalised parsed date, or `?` + the stripped raw date (e.g. `?05/01/2026`,
  or `?` when empty); `amount_part` = `f"{amount:.2f}"` for every numeric
  amount (after `Decimal(str(amount))` normalisation), raw text only when the
  amount is non-numeric; `description[:40]` from the parsed description.
  Occurrence counts are keyed by `(file_key, date_part, description[:40],
  amount_part)` across the whole file. Every row gets an id at prepare,
  including `Cannot post` rows.
- Never recomputed after an edit. For the parsers' 2-decimal amounts the id is
  byte-identical to the old `_attach_statement_ids` form (a source supplying a
  float with more decimals can differ in the second decimal), so rows imported
  before this slice are recognised on re-import. `tx["file_key"]` is set on
  every row. Consequences: re-importing the same PDF yields the same id set, so
  an edited row — including one whose date was unreadable and fixed by hand — is
  recognised as `Already imported` if its original id was posted; two rows that
  become identical after edits keep distinct ids because occurrence was assigned
  at prepare time.
- Editing: the Date field must match `^\d{4}-\d{2}-\d{2}$` and parse with
  `datetime.strptime(text, "%Y-%m-%d").date()`; `2026-1-5`, year-less forms and
  any other text are rejected with `"Enter a date as YYYY-MM-DD."` and
  `tx["date"]` becomes the ISO string. The Amount field holds a positive
  magnitude parsed with `simple_inputs.parse_amount`; its `ValueError` is shown
  as `"Enter an amount like 20.00."`. `worksheet.apply_amount_edit(tx,
  magnitude)` rebuilds a simple two-line row with the same accounts and
  direction (debit line `dr = magnitude`, credit line `cr = magnitude`), sets
  `tx["amount"]` to the signed Decimal (the parsed row's sign; if the parsed
  amount was unreadable, `tx["direction"]`: outflow negative, inflow positive,
  default negative), and removes `tx["balance_check"]`, so the row
  re-validates as `Unverified`. Multi-line rows allow date and description edits
  only; amount stays read-only. Account names are never edited here
  (`preflight_row` re-checks the existing names). The table shows the signed
  amount via `row_signed_amount`, which formats `tx["amount"]` with
  `currency.format_money(..., signed=True)` and never derives a sign from the
  lines.
- `post_worksheet_rows` rebuilds `lines_for_posting` from the current `tx` and
  date before posting, so an edited date or amount is reflected.

### Posting

- `post_worksheet_rows` iterates `data.rows` in `(file_index, row_index)` order
  and posts rows whose key is in `accepted_keys`, whose state is `Ready`,
  `Unverified` or `Needs a check`, and that are not dropped. With
  `allow_possible_match=True` (declined-match path only) a `Possible match` row
  may also be posted.
- Per row: normalise the date (must parse), `lines_for_posting`, then
  `record_transaction(date, description, lines, imported_id=row.imported_id,
  surface="import", persist=True)`. On success: call `merchant_learning(ledger,
  tx, row)` unless it is None (the `pdf_import` callback passes
  `merchant_key`, `merchant_display` and `category_suggested` when the row is a
  declined `Possible match`, and `category_line_index=category_leg_index(tx)`
  always), and record a statement balance checkpoint when the row carries
  `statement_balance` and `contra_account`; rows whose state is `Possible match`
  (declined-match path) use `source="rejected_match"`, normal rows use
  `source=file_name`. When `statement_balance` is present but `contra_account`
  is absent, log the existing warning "PDF Import: '%s' (%s) has a statement
  balance but no contra account; the balance was not recorded." and continue.
- On refusal or an unexpected exception: append `{file, row_key, date,
  description, reason}` to `refused`; continue with other rows.
- `cancelled` is set when `cancel()` returns True between rows; already-posted
  rows stay.
- `merge_summaries(base, declined)` returns one `PostSummary` with `imported =
  base.imported + declined.imported`, `refused` concatenated, `cancelled` ORed,
  `accepted = base.accepted + declined.accepted`, `rejected_match_posts =
  declined.imported`, and `post_ms` summed (Decision 14).
- `build_review_dict(data, post, legacy=False)` derives every count from
  `data.rows`/`files` and `post`:
  - `skipped_lines`, `balance_mismatches` (from data), `unverified_count`
    (rows in state `Unverified`), `suggested_matches` (`[row.match for rows in
    Possible match]`; the legacy wrapper adds `"file": row.file_name` to each),
    `skipped_duplicates` (Already imported count), `accepted`, `cancelled`,
    `error` (first file error), `rejected_by_ledger` (`post.refused` only);
  - `not_posted`: one entry per `Cannot post` row that is not dropped,
    `{"file": row.file_name, "date": row.tx.get("date") or
    row.parsed_tx.get("date") or "", "description":
    row.tx.get("description", ""), "reason": "; ".join(row.reasons)}`, plus one
    per file error `{"file": file_name, "date": "", "description": "file could
    not be read", "reason": file_error}`; dropped rows and `Already imported`
    rows are not in `not_posted`;
  - with `legacy=True`: `rejected_by_ledger` is `post.refused` followed by the
    `not_posted` entries (same dicts, in that order) and there is no `not_posted`
    key.
- The merge path: `_on_pdf_finished` opens `SuggestedMatchesDialog` for
  `suggested_matches`; confirmed merges run through `_process_confirmed_matches`
  (unchanged, edits only); declined matches are mapped from the rejection's
  `imported_id` to the staged row and posted by a second `PdfPostThread`
  (`allow_possible_match=True`). The old `_process_rejected_matches` remains for
  OFX and direct callers without a session. When the worksheet post was
  cancelled, the merge dialog and the declined worker are skipped.

### Run log

- Written by `import_manager` exactly once per terminal outcome, from one of
  **four** places: `_on_pdf_worksheet_ready` (`cancelled_during_parse`, when
  `data.cancelled`), `_complete_pdf_summary` (after the merge dialog, before the
  summary box), `_on_pdf_dialog_closed` (`no_rows`, `parse_failed` for zero rows
  with a file error, `cancelled_at_dialog`), and `_on_pdf_error` (`parse_failed`
  or `post_failed`). Each calls
  `append_import_run(config.IMPORT_RUN_LOG_PATH, record)`. The wrapper never
  writes it.
- Outcomes (ordered per Decision 22, using the merged summary):
  `cancelled_during_post`; `posted` (final posted > 0, not cancelled);
  `post_failed` (accepted > 0 and final posted == 0, not cancelled);
  `duplicates_only` (accepted == 0, possible matches existed, nothing posted);
  `nothing_to_post` (accepted == 0 and no possible matches, including postable
  rows left unchecked); plus `cancelled_at_dialog` (Close/Cancel with rows read),
  `cancelled_during_parse` (cancel during parse), `parse_failed` (unexpected
  prepare error, or zero rows read with at least one file error), `no_rows`
  (zero rows read, no errors).
- `build_run_record(outcome, files, data=None, post=None, merged=0)` returns:
  `schema_version` (1), `timestamp` (UTC ISO 8601), `app_version`, `run_id`
  (uuid4 hex; from `data`/`post` when present, else generated), `files`
  (`[{name, sha256}]`; sha256 null when hashing failed), `rows_parsed` (0 when
  no data), `rows_on_document` (sum when all files known, else null; null when
  no data), `lines_skipped` (0 when no data), `accepted` (`post.accepted` or 0,
  the total intended per Decision 14), `posted` (`post.imported` or 0),
  `rejected` (`Cannot post` count or 0), `already_imported` (count or 0),
  `suggested_matches` (count or 0), `rejected_match_posts`
  (`post.rejected_match_posts` or 0), `merged` (successful merges), `outcome`,
  `prepare_ms` (`data.prepare_ms` or null), `post_ms` (`post.post_ms` or null).
  `posted` includes declined-match posts; `accepted` is the total intended
  (worksheet batch + declined keys). Dropped rows are not counted or logged.
- Consumer: a person reading the file in this slice, and the Slice 2
  measurement harness afterwards; `run_id` will link a line to ledger history
  when that exists.
- No amounts, descriptions or account names in the log. File names and hashes
  are plaintext; the file sits in `STATE_DIR` under the existing owner-only
  permissions and is not part of the encrypted ledger or its backups; it has no
  hash chain and is not tamper-evident.
- `append_import_run(path, record, max_lines=500)` appends and truncates to the
  newest `max_lines` lines. A write failure is logged on `import_run_log` and
  never fails the import.
- Merge-confirm outcomes are recorded only as the successful `merged` count;
  merge errors appear in the summary, not the log.

### Thread lifecycle and cancellation

- One import session at a time. `start_pdf_import` refuses when
  `is_import_running()` is true. The session covers parse → dialog → post →
  merge → summary, and holds `phase`, `thread`, `data`, `post`, `dialog`,
  `files`, `started_at`, `merged`, `merge_errors`. `session["thread"]` is
  assigned every worker the session starts (parse, worksheet post, declined
  post); `session["phase"]` is `"parse"`, then `"review"` while the dialog is
  open, then `"post"` before each post worker. `_finish_pdf_session` is the
  single teardown helper (close progress, clear the session and `import_thread`,
  re-enable the button); callers name it explicitly.
- Progress dialog: shown for parse and each post worker; its Cancel button
  (`canceled`, Qt spelling) connects to the active worker's `request_cancel()`;
  it closes before the worksheet opens and before the summary.
- Cancel during parse: `prepare_worksheet` checks `cancel()` before each file,
  stops and returns `cancelled=True`; `_on_pdf_worksheet_ready` logs
  `cancelled_during_parse` with the session's file names, calls
  `_finish_pdf_session`, opens no dialog, shows no summary and emits no
  `data_imported`.
- Close/Cancel at the worksheet: always rejects; nothing posted; no summary;
  outcome `cancelled_at_dialog` when rows were read, `no_rows`/`parse_failed`
  when zero rows were read; `_finish_pdf_session`; `data_imported` not emitted.
- Primary `"Review {d} possible duplicates"` / `"Done"`: no post worker; the
  empty `PostSummary` is stored on the session; `_on_pdf_finished` runs (merge
  dialog for Review, summary for Done); log `duplicates_only` or
  `nothing_to_post` (a declined match posted by the second worker makes it
  `posted`). Rejecting the merge dialog leaves `duplicates_only` with
  `merged = 0`.
- Cancel during the worksheet post: current row finishes, the loop stops,
  posted rows stay; the merged `cancelled` is True; outcome
  `cancelled_during_post`; the merge dialog and the declined worker are skipped;
  summary reads "Posted X of Y rows before cancelling." (Y = `accepted`).
- Cancel during the declined-match post: current row finishes, the loop stops;
  the merged `cancelled` is True; outcome `cancelled_during_post`; summary reads
  "Posted X of Y rows before cancelling." with X = merged `posted` and Y =
  merged `accepted` (worksheet batch + declined keys), followed by the merge
  result.
- Unexpected error in any PDF worker: `_on_pdf_error` closes progress, rejects
  the dialog if open, logs (`parse_failed` or `post_failed`) with the session's
  `data` and `post` when present (else `None`) and `_log_files`, calls
  `_finish_pdf_session`, shows the existing error box, and emits no
  `data_imported`. `_on_import_error` stays for OFX/CSV.
- `shutdown()`: requests cancel on `session["thread"]` and waits as today (the
  active parse, worksheet-post or declined-post worker); while the session is in
  review, calls `session["dialog"].reject()`; keeps the existing
  `self.import_thread` path for OFX/CSV. The dialog-open and
  shutdown-during-post paths are covered by direct tests.

### Dialog layout and copy strings

- Modal `QDialog`, 900×600-friendly: verdict line, coverage line, census line,
  shortfall checkbox (only when shortfall > 0), table, footer with
  `select_all_checkbox`, Edit, Drop, primary button, Close, and `status_label`.
- Table columns: checkbox, State, Date, Description, Account/Category, Amount.
  Rows ordered exception-first: `Cannot post`, `Needs a check`, `Possible match`,
  `Already imported`, `Unverified`, `Ready`, `Dropped` (dropped rows keep their
  state but are listed with the label "Dropped"); within a state by absolute
  amount descending, then by `(file_index, row_index)` ascending as the
  tie-break. All rows are present; there is no hidden filter.
- Verdict line: parts joined by " · ", zero parts omitted, disjoint:
  `"{n} rows read"`, `"{r} ready"`, `"{u} unverified"`, `"{k} need a check"`,
  `"{c} cannot be posted"`, `"{a} already imported"`, `"{d} possible
  duplicates"`, `"{x} dropped"`. Singular forms: "1 row read", "1 ready",
  "1 unverified", "1 needs a check", "1 cannot be posted", "1 already
  imported", "1 possible duplicate", "1 dropped".
- Coverage line: `"Balance check passed for all {n} rows."` /
  `"Balance check passed for {proven} of {n} rows."` /
  `"No independent balance check for this format; rows are postable but
  unverified."`
- Census line: `"{parsed} of {on_document} rows on the document were read."` /
  `"{parsed} of {on_document} rows on the document were read; {shortfall} row
  could not be read."` (plural: `{n} rows could not be read`) / when
  `parsed > on_document`: `"{parsed} rows were read; the document count is
  {on_document}."` / `"Completeness cannot be checked for this format."` Append
  `" {lines_skipped} line(s) were skipped as non-transactions."` when
  `lines_skipped > 0`.
- Multi-file: after the summary lines, one block per file with a census clause
  and a coverage clause:
  `"{file}: {parsed} of {on_document} rows read"` (singular `"{file}: 1 of 1 row
  read"`; or `"{file}: completeness cannot be checked"`) plus
  `" — {error}"` when the file failed; and `"{file}: balance check passed for all
  {n} rows"` / `"{file}: balance check passed for {proven} of {n} rows"` /
  `"{file}: no independent balance check for this format"`. The aggregate
  coverage line is omitted when the files' oracles differ (the per-file coverage
  clauses carry it); the no-oracle coverage sentence appears only when every file
  has `oracle == "none"`; the aggregate census line is omitted when any file's
  `rows_on_document` is `None`, otherwise it is the sum form; the
  `lines_skipped` append uses the summed count.
- Shortfall checkbox: `"I understand some rows are missing and want to post the
  rows that were read."`
- Primary button, in order: `"Post {N} rows"` (singular `"Post 1 row"`) when
  N > 0, where N is the number of checked postable rows; disabled when the
  shortfall is unacknowledged. When N == 0 and D > 0: `"Review {d} possible
  duplicates"` (singular `"Review 1 possible duplicate"`). When N == 0 and
  D == 0 and rows exist: `"Done"`. Zero rows: disabled. `Close` is always
  enabled.
- `select_all_checkbox` label: `"Select all Ready and Unverified rows"`; it
  checks every Ready and Unverified row (restoring dropped ones) and never a
  `Needs a check` row.
- State labels in the table: `Ready`, `Unverified`, `Needs a check`,
  `Cannot post`, `Already imported`, `Possible match`, `Dropped`.
- Reasons on a `Cannot post` row: the reason strings verbatim — `"Date could not
  be read: '05/01/2026'"`, `"Amount could not be read: 'abc'"`, `"Amount must
  not be zero."`, `"Description is empty."`, `"Row could not be read."`,
  `"Missing account: Not An Account"`, or the ledger's own FX/shape/period-lock
  message. Multiple reasons are joined with `"; "`.
- Zero rows and no errors: `"No readable transactions were found. The PDF may
  be a scan without a text layer."`; only Close is enabled. Zero rows with
  errors: the per-file error lines plus Close.
- Footer notices: when D > 0, `"{d} possible duplicates are decided after
  posting; declining one posts that row."` (singular `"1 possible duplicate is
  decided after posting; declining it posts that row."`); always `"Posting does
  not mark rows as reviewed; posted rows still appear in Review."`
- Edit dialog: title `"Edit row"`; labels `Date (YYYY-MM-DD)`, `Description`,
  `Amount`; errors `"Enter a date as YYYY-MM-DD."`, `"Description cannot be
  empty."`, `"Enter an amount like 20.00."`; buttons `Apply`, `Cancel`. The
  date field must match `^\d{4}-\d{2}-\d{2}$` and parse with `strptime`
  (`2026-1-5` and year-less text are rejected); the amount field is a positive
  magnitude whose sign is preserved (for an unreadable parsed amount, from
  `tx["direction"]`), prefilled from `abs(tx["amount"])` when numeric else empty;
  an amount edit clears `balance_check` so the row becomes `Unverified`. Edit is
  not reachable for `Already imported` or `Possible match` rows.
- Summary copy: the leading sentence per Decision 18 applies to every
  `_on_pdf_finished` call, with or without a session; its precedence is
  cancelled ("Posted X of Y rows before cancelling." with X = merged `posted`,
  Y = merged `accepted`, or "Nothing was posted; the import was cancelled." when
  none) → successful merges → `already_imported > 0` → "Nothing was posted."
  Then the existing "However, ..." sentence when anything needs review: skipped
  lines (`N line(s) could not be parsed as transactions`), balance mismatches,
  unverified rows (`N transaction(s) could not be balance-checked`), `not_posted`
  (`N row(s) were not posted`), `rejected_by_ledger` (existing `N
  transaction(s) were rejected by the ledger` wording), merge errors (`N
  suggested merge(s) could not be applied`). The old `if duplicates: summary +=
  "\n\nSkipped N line(s) already imported ..."` append applies only when the
  final posted count is > 0 (the Decision 18 duplicates sentence already carries
  it when posted is 0). Detail sections: "=== Rows not posted ===", existing
  "=== Lines that could not be parsed ===", "=== Transactions that failed the
  balance check ===", "=== Transactions rejected by the ledger ===",
  "=== Suggested merges that could not be applied ===". Box title per Decision
  18 (cancelled runs never show "Success").

### Tests and seams

- `test/test_worksheet.py` (new, Qt-free): fake row source and a real temporary
  ledger. Assert prepare writes nothing (transaction count unchanged); state
  matrix including `Already imported`, `Possible match`, `Needs a check`,
  `Unverified`, `Ready`, `Cannot post`; classification precedence (a bad-date
  row whose `?raw` id exists is `Already imported`); `cancelled=True` stops
  before the next file; census shortfall from a fake oracle; no-count and
  no-oracle cases; preflight rejections (missing account including a
  case-variant account name that the ledger would refuse, no FX rate, locked
  period, malformed row `"Row could not be read."`); a bad-date foreign-currency
  row on a locked account reports only the date reason (no `TypeError`); bad
  date rejected and has an id with the `?` placeholder; float-amount fixture
  produces the `{:.2f}` id and matches a Decimal fixture; edit keeps
  `imported_id`; bad-date → edit → post → re-prepare the same file gives
  `Already imported`; `apply_amount_edit` rebuilds lines, keeps the sign, clears
  `balance_check` (row becomes `Unverified` when re-validated) and handles an
  unreadable parsed amount via `direction`; posting only accepted rows; declined
  match posts through the same writer (`allow_possible_match=True`) and is
  counted; refusal continues; cancel between rows; `merge_summaries` sums
  `accepted`; `build_review_dict` legacy and split keys and counts (`not_posted`
  vs `rejected_by_ledger`, `unverified_count` from state, the six match keys,
  legacy `"file"`); `validate_after_edit` with `file.oracle`
  `balance_chain`/`none` and `mismatch` × `none` precedence; `tx["file_key"]`
  set on every row; non-finite/`bool` amounts rejected.
- `test/test_import_run_log.py` (new, Qt-free): record fields; append; 500-line
  cap; write failure swallowed and logged; no amounts or descriptions in the
  line; `data=None`/`post=None` defaults; `rows_on_document` null on a
  mixed-oracle run; `posted` includes declined-match posts and `accepted` is the
  total intended; `merged` is successful merges only.
- `test/test_import_worksheet_dialog.py` (new, offscreen): verdict/coverage/
  census copy, including the per-file census + coverage clauses and the
  mixed-oracle aggregate rules; default checks per state; `Cannot post`
  uncheckable; shortfall disables Post until acknowledged; select-all checks
  Ready/Unverified (restoring dropped ones) and excludes `Needs a check`; edit
  round-trip and re-validation (`2026-1-5` and `Jan 5` rejected, `2026-01-05`
  accepted; amount is a magnitude and its sign is preserved; `parse_amount`'s
  error is shown as `"Enter an amount like 20.00."`; the edited row is checked
  only when Ready/Unverified, so a `Needs a check` row stays unchecked;
  an amount edit makes the row `Unverified`); Edit and Drop disabled for
  `Already imported` and `Possible match`; Drop flag and restore; `accepted_keys`;
  Close returns no action; primary action is Post / Review / Done per N and D;
  `set_dark_mode`; exception-first order with the `(file_index, row_index)`
  tie-break; 500-row table constructs; Possible-match footer notice.
- `test/test_parser_census.py` (new): calls
  `_parse_tangerine_bank_statement_full(text)` for `rows_on_document` and
  computes `shortfall = max(0, rows_on_document - len(rows))` itself; a clean
  fixture yields 0; the empty-text early return carries `rows_on_document: 0`; a
  dated footer, an opening/closing-balance line, a zero-amount line and a
  keyword-skipped line are not counted; a candidate lost to a parse failure
  (e.g. empty/`Balance` description) yields a shortfall and appears in
  `skipped_lines`; the `amounts[-2]` non-zero but inferred `amount == 0` case
  raises a shortfall with `lines_skipped == 0`; for `oracle` and the CIBC/credit
  card `None`/`none`, call `parse_statement_to_transactions` with
  `parser_integration.pdfplumber.open` monkeypatched to a stub whose two calls
  return the fixture text, using explicit `bank="tangerine"`/`statement_type=
  "bank"` (opening present, closing absent → `oracle == "balance_chain"`),
  `bank="cibc"`/`"credit_card"`, and `bank="tangerine"`/`"credit_card"`, with a
  ledger double for `apply_category_rules`.
- `test/test_import_manager_pdf_worksheet.py` (new; app path): drives
  `start_pdf_import` with `import_manager.ImportWorksheetDialog`,
  `import_manager.PdfWorksheetThread` and `import_manager.PdfPostThread`
  stubbed/faked: runs prepare → dialog → post in order; a clean post with no suggested
  matches reaches `_complete_pdf_summary` (summary, log `posted`, session
  cleared); Close writes nothing and logs `cancelled_at_dialog`; a parse cancel
  (`data.cancelled`) opens no dialog, logs `cancelled_during_parse` and clears
  the session; an all-`Possible match` re-import opens `SuggestedMatchesDialog`
  with nothing posted beforehand; confirming a merge counts successful merges in
  `merged` (a failed merge is not counted and the "However, … merge(s) could
  not be applied" line appears); declining a match starts the second post
  worker and increases `posted` and `rejected_match_posts` together while
  `accepted` becomes the total intended (worksheet batch + declined keys); a
  declined-post cancel logs `cancelled_during_post` and the summary reads
  "Posted 1 of 3 rows before cancelling." (or "Posted 1 of 2 rows …" for two
  declined keys); a declined-match refusal appears in `rejected_by_ledger`; an
  all-`Already imported` re-import reaches the summary through "Done" and logs
  `nothing_to_post`; all-`Needs a check` gives "Done"; a zero-row Close logs
  `no_rows`; a zero-row run with a file error logs `parse_failed`; a post
  cancelled while a `Possible match` exists skips the merge dialog and logs
  `cancelled_during_post`; accepted > 0 with all refused and D > 0 logs
  `post_failed`; `_on_pdf_error` clears the session and does not block a later
  import; an error in the declined-match worker logs `post_failed` (phase is
  `"post"`); `shutdown()` while the dialog is open rejects it and returns `True`;
  `shutdown()` during a post worker cancels that worker (the session thread
  pointer); a `None` action on an Accepted dialog is treated as rejected; the
  summary for zero posts never says "Imported 0 transactions successfully.";
  the `not_posted` detail case shows "N row(s) were not posted" and "=== Rows
  not posted ==="; an `unverified_count` summary case; a bad-date rejection
  case; CUJ 9 close → create account → re-import posts with the same id.
- Compatibility/regression suites pass through `PDFImportThread` unchanged:
  `test/test_pdf_merge_dedup.py`, `test/test_pdf_import_ids.py` (including
  `len(learning) == 2` via the wrapper's merchant callback),
  `test/test_pdf_import_rejections.py`, `test/test_p1_import_correctness.py`
  (including `exc_info`), `test/test_import_identity_hardening.py` (including
  `parsed_tx["file_key"]`), `test/test_row_source.py` (including
  `error_signal` "not configured") — the wrapper posts all postable rows,
  returns the legacy review dict (`rejected_by_ledger` still carries pre-write
  refusals and file errors, with `post.refused` first then `not_posted`), and
  adds `"file"` to suggestions. `test/test_pdf_rejection_detail.py` keeps its
  `rejected_by_ledger` assertions and its class-patched instance-box capture
  (it patches the `QMessageBox` class and reads the instance box, which is why
  the needs-review branch must keep building `QMessageBox(self.parent)`); the
  static `QMessageBox.information` capture that pins the no-review branch is in
  `test/test_import_identity_hardening.py` (the OFX path's capture in
  `test/test_p1_import_correctness.py` is unrelated).
  The `not_posted` detail case lives in the new app-path file.
  `test/test_p1_7_concurrency_hardening.py` is updated to patch
  `import_manager.PdfWorksheetThread`/`PdfPostThread` and to cover the
  dialog-open session and `shutdown()` during review.
  `test/test_parsers.py` and `test/test_core_finance.py` (by-value
  `normalize_statement_date` imports) and `test/test_parser_integration.py`
  (Tangerine result dict) must pass unchanged. `test/test_pdf.py` is a
  standalone skipped script, not a passing suite.
- `test/test_import_run_log.py` asserts `IMPORT_RUN_LOG_PATH` points inside the
  sandbox; `test/conftest.py` patches `config.IMPORT_RUN_LOG_PATH` only
  (`import_manager` reads `config.IMPORT_RUN_LOG_PATH` at call time).
- No existing assertion is removed or weakened; the bad-date rule gets a new
  explicit rejection test; the `unverified_count` change gets a summary test;
  the `exc_info` requirement is covered by `test/test_p1_import_correctness.py`
  unchanged.

## Alternatives Considered

### Alternative A: Keep posting first and add validation warnings afterwards

-   **Pros**: no flow change; the existing summary already reports skips and
    mismatches.
-   **Cons**: a wrong row is written before the user sees it; correcting it
    needs void or edit against the append-only history.
-   **Reason for Rejection**: the post-write Simple Review queue already covers
    after-the-fact verification; this slice exists to prevent the write.

### Alternative B: A ledger staging table

-   **Pros**: staged rows survive restarts; a run id could be queried later.
-   **Cons**: requires a schema change and a migration in the tightening phase;
    adds a second durable state and cleanup rules.
-   **Reason for Rejection**: the local-AI brief excludes schema changes and
    staging tables; in-memory staging covers one import.

### Alternative C: Reuse the post-write Review queue as the pre-write step

-   **Pros**: one review surface; no new dialog.
-   **Cons**: the queue lists already-posted rows with `tx_id`s; staged rows have
    no ledger id and no census/unreadable concept; using it before posting would
    need a second row model and a second set of actions.
-   **Reason for Rejection**: pre-write and post-write verification are
    different states with different available actions; the worksheet's
    `StagedRow` exists because a staged row has no ledger identity yet.

### Alternative D: Post accepted rows on the GUI thread after the dialog

-   **Pros**: no second worker; simpler signalling.
-   **Cons**: hundreds of rows with per-row merchant learning and statement
    balances block the event loop; the progress dialog would freeze.
-   **Reason for Rejection**: both the worksheet batch and declined matches post
    on `PdfPostThread`; only the merge edits (which can be many but do no new
    row work) stay on the GUI thread as today.

### Alternative E: Keep one worker alive while the dialog is open

-   **Pros**: no hand-off between workers.
-   **Cons**: the worker blocks on GUI input, holding a thread and the import
    session for minutes; cancellation, window close and error paths become a
    cross-thread state machine.
-   **Reason for Rejection**: parse and post are separate operations with
    separate failure handling; the session is owned by `import_manager`, not by
    a blocked worker.

### Alternative F: Reuse the CSV column-mapping dialog as the worksheet

-   **Pros**: existing widget patterns and tests.
-   **Cons**: that dialog maps columns before parsing; it has no per-row
    validation, census or accept/edit/drop contract.
-   **Reason for Rejection**: it solves a different problem and would be
    overloaded past recognition.

### Alternative G: Keep `PDFImportThread` as the application path and add a review callback

-   **Pros**: fewer files changed.
-   **Cons**: the same class would both stage and post; a callback into the GUI
    from the worker risks a second posting path or a blocked thread.
-   **Reason for Rejection**: the split is the safety property; the class stays
    only as a test compatibility composition, not as the application path.

### Alternative H: Move duplicate merge into the worksheet

-   **Pros**: one review surface for every row.
-   **Cons**: merge writes through `void_transaction`, `edit_transaction` and
    `mark_reconciled`; putting it pre-write means the worksheet calls those
    paths or a new merge routine, duplicating the tested merge logic and making
    the worksheet the owner of a reconciliation decision.
-   **Reason for Rejection**: `SuggestedMatchesDialog` already owns merge
    decisions and is tested; the worksheet leaves duplicate merges to it, and
    only the declined-match post moves to the single row writer.

### Alternative I: Ship in two steps (split + confirmation dialog first; census, coverage and run log later)

-   **Pros**: a smaller first step; the safety property (no write before
    confirmation) lands sooner.
-   **Cons**: the first step would ship a dialog whose states and coverage are
    provisional and whose "ready" would again mean two things; the Tangerine
    census is what makes the confirmation honest; the run log is a Slice 1
    commitment in the brief.
-   **Reason for Rejection**: the state model, census, coverage and the
    one-writer rule are one contract; splitting them would require a second
    revision of the same dialog.

## Non-Functional Requirements

- **Security and privacy**: no new storage of amounts, descriptions or account
  names. The run log holds file names and hashes only, under `STATE_DIR`'s
  owner-only permissions; it is plaintext, has no hash chain and is not part of
  the encrypted ledger or its backups. No network call and no model call in the
  slice.
- **Performance**: `prepare_worksheet` is one parse per file plus in-memory
  passes; posting is one `record_transaction` per accepted row, unchanged from
  today. `prepare_worksheet` performs zero ledger writes (asserted by a
  call-count test). The table is one `QTableWidget`; a 500-row case is tested
  for construction, not for wall-clock time.
- **Rollout and rollback**: additive files plus the flow change; reverting the
  touched files returns the previous import path. No schema or data migration.
  The compatibility wrapper keeps the old entry point and review dict working
  during the transition.
- **Accessibility/readability**: state labels and counts in plain words; the
  dialog is keyboard-operable (Tab order: table, shortfall checkbox, select-all,
  Edit, Drop, primary, Close).

## Risks and Limits

- **Tangerine-only census.** Only Tangerine bank statements have a document
  oracle; all other formats say completeness cannot be checked. The oracle
  shares `TANGERINE_BANK_DATE_RE` and `TANGERINE_BANK_AMOUNT_RE` with the parser
  and must change with them. It counts candidates after the skip-keyword filter
  and the opening/closing-balance lines, and uses the parser's `amounts[-2]`
  transaction amount, so a keyword-skipped date-anchored line that looked like a
  row (e.g. a transfer description naming "Tangerine") is not counted and stays
  invisible; a candidate whose `amounts[-2]` is zero or a missing amount is not
  counted either. Candidates that pass the filter and fail to parse (bad
  amount, missing balance, empty/header description) are counted and appear in
  `skipped_lines`. The only counted-but-not-parsed case that can leave
  `lines_skipped == 0` is a candidate whose non-zero `amounts[-2]` is replaced
  by an inferred `amount == 0` (the `amount == 0` drop after sign inference, when
  the balance delta is within tolerance), which still raises a shortfall;
  `parsed > on_document` is rendered without a gate.
- **Edited amounts lose their balance check.** `apply_amount_edit` clears
  `balance_check`, so the edited row becomes `Unverified` and coverage no longer
  counts it as proven; the balance chain verified the parsed amount, not the
  edited one.
- **Id equality is exact for the parsers' 2-decimal amounts.** A source
  supplying a float with more decimals can differ in the second decimal from the
  old `f"{amount:.2f}"` form; the deterministic parsers and CIBC/credit-card
  `clean_amount` output always carry two decimals.
- **Closing balance is not compared.** The balance chain is seeded from the
  opening balance; `closing_balance` is stored but not verified. A file with an
  opening balance and no closing balance still reports `balance_chain`.
- **Edited rows keep the statement id.** A re-import of the same PDF skips an
  edited row as `Already imported`; the posted content differs from the source
  statement. This is intended (the user confirmed the edit) and recorded here.
- **Bad-date rows re-import as Cannot post when the raw date text changes.** A
  row whose date is unreadable gets an id from the raw date text; if the user
  fixed the date and posted it, a re-import shows it as `Already imported` only
  if the raw date text is identical; a changed raw string yields a different id
  and the row must be edited again. The post-time duplicate-id refusal remains
  the last backstop.
- **Year-less dates.** `"Jan 5"` resolves against the current year, so a
  CIBC/credit-card statement re-imported after a calendar-year boundary can
  produce different ids and duplicate rows. The raw statement supplies no year;
  a year-stable rule is a later slice.
- **Merge confirm stays outside the writer and the log.** `_process_confirmed_matches`
  still edits/voids through the ledger on the GUI thread; merge-confirm
  outcomes are recorded only as the `merged` count. The two post-write merge
  helpers keep their old date fallback, which is unreachable for rows whose
  dates parsed.
- **Exact re-import of an unreconciled row may be a `Possible match`** rather
  than `Already imported`, as today; this is the matcher's existing behaviour.
- **Partial post on cancel.** Posting is row-by-row without a ledger batch;
  cancelling mid-post leaves the rows already written. The summary and run log
  record how many.
- **No whole-file credit-card check.** Credit-card formats are `Unverified` in
  this slice; the brief's whole-file total check is a later slice.
- **Run log is plaintext and capped at 500 lines.** File names and hashes are
  recorded; the file is not tamper-evident and can be edited by a local user.
  If hashing a failed file fails, its `sha256` is null.
- **Compatibility wrapper is not a production path.** It accepts all postable
  rows (Ready, Unverified, Needs a check) without a dialog, returns the legacy
  review dict and writes no run log; only `import_manager` is the application
  path.
- **`PDFImportThread` tests.** The wrapper preserves the old review dict; a
  test that checks the new row states, `not_posted` or `unverified_count` must
  drive `prepare_worksheet` or the application path.

## Additional Resources

-   `concepts_brief_local_ai.md` — the brainstorm and Slice 0/1 staging; the
    local model is Slice 3 and is out of scope here.
-   `AGENTS.md` — project pillars, the Simple/Pro contract, and the two gate
    commands.
-   `docs/designs/simple_review_queue.md` — the post-write verification screen
    this design complements.
-   `row_source.py` — the injectable row source and span types from Slice 0.
-   `pdf_import.py`, `import_manager.py`, `parser_integration.py`,
    `reconciliation_matcher.py` — the code this design splits and reuses.

## Future Improvements

-   A credit-card whole-file total/count check (oracle for more formats), and
    comparing the closing balance.
-   A year-stable rule for year-less credit-card dates.
-   Attributing keyword-skipped date-anchored lines to `skipped_lines` so rows
    absorbed by the Tangerine skip-keyword filter can raise a shortfall.
-   A run-log reader and a `run_id` link into the ledger history.
-   Exception-only filter and per-file collapse for very large imports.
-   Moving duplicate merge into the pre-write step if the merge path is
    unified.
-   Account editing in the worksheet row editor.
-   Recording merge-confirm outcomes in the run log.
-   Slice 2 corpus/evaluation harness and the Slice 3 model row source feeding
    this same worksheet.

--------------------------------------------------------------------------------

## Detailed Implementation Plan

### Target Files to Create/Modify

#### 1. `import_rules.py` (Create)

*   **Type / Scope**: Python module, Qt-free, no ledger writes.
*   **Proposed Changes**: Move `normalize_statement_date` and
    `lines_for_posting` from `pdf_import.py` unchanged. Add `normalize_amount`
    (American spelling): `Decimal(str(value))` for int/float/Decimal/numeric
    str; `None` for `None`, non-numeric text, `bool`, `NaN`, `Infinity`. Add
    `attach_statement_ids(rows, file_key, occurrence_counts)` from the old
    `_attach_statement_ids`: `.get`-based reads with `""`/raw fallbacks,
    `Decimal` normalisation, `f"{amount:.2f}"` (raw text only for non-numeric),
    raw-date `?` placeholder, `tx["file_key"] = file_key` on every row, no today
    fallback. Add `preflight_row(tx, ledger, date_str)` returning `(lines, ())`
    or `(None, reasons)`: first the shape check
    (`not isinstance(tx, dict) or not isinstance(tx.get("lines"), (list,
    tuple))` → `"Row could not be read."`); then `lines_for_posting` inside
    `try/except (ValueError, KeyError, TypeError)`; exact account membership
    `if line[0] not in ledger.accounts: reasons.append(f"Missing account:
    {line[0]}")` (no `resolve_account_name`); calls
    `ledger.period_lock_violation(date_str, [line[0] for line in lines])`
    (unpacking with `line[0]` for both 3- and 4-tuples); called only when the
    date parsed, so `date_str` is never None. No Qt imports and no display
    helpers.

#### 2. `worksheet.py` (Create)

*   **Type / Scope**: Qt-free staging, validation, census and posting.
*   **Proposed Changes**: Define the six state constants (`READY`, `UNVERIFIED`,
    `NEEDS_CHECK`, `REJECTED` (renders "Cannot post"), `ALREADY_IMPORTED`,
    `POSSIBLE_MATCH`), `StagedRow` (with `match` carrying all six matcher keys
    and `dropped`), `FileRecord` (no `proven_rows`), `WorksheetData` (with
    `cancelled=False`), `PostSummary` (`accepted` = keys the call was asked to
    post), `prepare_worksheet`, `apply_amount_edit(tx, magnitude)`,
    `validate_after_edit(tx, ledger, file=None)` with the Decision 4 precedence,
    `post_worksheet_rows` (with `allow_possible_match`), `build_review_dict`
    (with `legacy`), `merge_summaries` (sums `accepted`), `default_selected_keys`,
    `postable_keys`, `primary_action`. Implement the pipeline in the normative
    order (read bytes/hash → parse → amounts → validation → ids → matcher →
    `_imported_id_exists` on every remaining row with an id → coverage states),
    the state table, the amount/id contract and the census/coverage rules above.
    `prepare_worksheet` calls `row_source.parse(path, ledger, bank=bank,
    statement_type=statement_type)` for each file (forwarding `bank` and
    `statement_type`, as `test_row_source` pins), checks `cancel()` before each
    file and returns `cancelled=True` on a stop. Its imports come from
    `import_rules` (`normalize_statement_date`, `lines_for_posting`,
    `normalize_amount`, `attach_statement_ids`, `preflight_row`), never from
    `pdf_import` (which imports `worksheet`), so there is no cycle; `pdf_import`
    imports `prepare_worksheet`, `post_worksheet_rows`, `postable_keys` and
    `build_review_dict` from `worksheet`. The per-file parse
    `except Exception as error` in `prepare_worksheet` calls
    `logger.exception("PDF Import: %s failed: %s", file_name, error)` on logger
    `worksheet` at ERROR level before recording `FileRecord.error`. No Qt
    imports; no ledger writes in prepare; no run-log write in post.

#### 3. `import_run_log.py` (Create)

*   **Type / Scope**: Qt-free file writer.
*   **Proposed Changes**: `build_run_record(outcome, files, data=None,
    post=None, merged=0)` (`files` is `[{"name", "sha256"}]`; no hashing here)
    and `append_import_run(path, record, max_lines=500)`. JSON lines; truncate
    to the newest `max_lines` lines; catch `OSError`, log on `import_run_log`,
    return False.

#### 4. `import_worksheet_dialog.py` (Create)

*   **Type / Scope**: PySide6 dialog and row editor; display helpers.
*   **Proposed Changes**: `ImportWorksheetDialog(data, ledger, parent=None,
    is_dark=False)` and `WorksheetRowEditDialog(parent, row, ledger,
    file=None, is_dark=False)` as in Components item 4 and "Dialog layout and
    copy strings": verdict/coverage/census lines (per-file blocks carry census
    and coverage clauses), shortfall checkbox, exception-first table, Edit/Drop
    (Edit and Drop disabled for `Already imported`/`Possible match`), select-all
    (Ready + Unverified, restoring dropped ones; never `Needs a check`), primary
    action (`Post {N} rows` / `Review {d} possible duplicates` / `Done`), Close,
    `accepted_keys()`, `action()`, `set_dark_mode`. Date field must match
    `^\d{4}-\d{2}-\d{2}$` and parse with `strptime` — not
    `normalize_statement_date`; amount is a positive magnitude via
    `simple_inputs.parse_amount`, whose `ValueError` is replaced by the fixed
    `"Enter an amount like 20.00."`; Apply calls `worksheet.apply_amount_edit`
    when the amount changed. After an edit the dialog calls
    `validate_after_edit(tx, ledger, file)`, assigns `row.tx`/`row.state`/
    `row.reasons`/`row.edited`, checks the row only when its new state is `Ready`
    or `Unverified` and it is not dropped, recomputes coverage from the rows'
    current states, and updates the labels/primary button. Reuse
    `currency.format_money`; `row_account_label` and `row_signed_amount` live
    here.

#### 5. `pdf_import.py` (Modify)

*   **Type / Scope**: Workers and compatibility composition.
*   **Proposed Changes**: Import and re-export `normalize_statement_date` and
    `lines_for_posting` from `import_rules`.
    - `PdfWorksheetThread(files, ledger, bank=None, statement_type="auto",
      row_source=None, parent=None)` with `progress_signal(int, str)`,
      `finished_signal(object)`, `error_signal(str)`, `request_cancel()`; builds
      the late-bound `DeterministicRowSource` when no source is given and runs
      `prepare_worksheet` with `cancel=lambda: self._cancelled` and the progress
      wrapper; `run()` wraps its body in `try/except Exception as error` and
      emits `error_signal(str(error))`.
    - `PdfPostThread(data, accepted_keys, ledger, allow_possible_match=False,
      parent=None)` with the same signals (carrying a `PostSummary`), the
      `pdf_import` merchant-learning callback and the same cancel/progress
      wrappers; same `run()` exception wrapper.
    - Define `_merchant_learning(ledger, tx, row)` in `pdf_import`: looks up
      `record_merchant_learning_for_last_transaction` and `category_leg_index`
      at call time; passes `merchant_key`/`merchant_display`/
      `category_suggested` when the row's state is `Possible match`, and
      `category_line_index=category_leg_index(tx)` always.
    - Rewrite `PDFImportThread` as a composition: prepare, accept
      `postable_keys(data)` (Ready, Unverified, Needs a check), call
      `post_worksheet_rows(data, keys, self.gl, progress=..., cancel=lambda:
      self._cancelled, merchant_learning=self._merchant_learning)`, build
      `build_review_dict(data, post, legacy=True)` (legacy folds `not_posted`
      into `rejected_by_ledger`, `post.refused` first then `not_posted`, and adds
      `"file"` to suggestions), and emit `error_signal(first_file_error)` when
      `imported == 0` and a file error exists, else
      `finished_signal(imported, review)` with `review["error"]` set when a file
      error exists. An unexpected exception in `run()` is caught: if
      `imported == 0` emit `error_signal(str(error))`, else emit
      `finished_signal(imported, review)` with `review["error"]` and a
      `rejected_by_ledger` entry. No run-log write; retain `files`, `bank`,
      `statement_type`, `row_source`, `_cancelled`, `request_cancel()`, the
      constructor `TypeError`, and the late-bound default source; also keep the
      existing `check_duplicates=True`, `auto_skip_green=True` and
      `auto_skip_yellow=False` keyword parameters for signature compatibility
      (stored and ignored, as they are today). Per-file
      failures are logged once in `prepare_worksheet` (not again in the wrapper).
      Remove the old posting loop and old helpers.

#### 6. `import_manager.py` (Modify)

*   **Type / Scope**: Import flow, session state, merge-decline routing, summary
    copy.
*   **Proposed Changes**: Module-level imports: `import config`;
    `from pdf_import import PdfWorksheetThread, PdfPostThread,
    normalize_statement_date`; `from import_worksheet_dialog import
    ImportWorksheetDialog`; `from worksheet import PostSummary,
    build_review_dict, merge_summaries`; `from import_run_log import
    build_run_record, append_import_run`. Read `config.IMPORT_RUN_LOG_PATH` at
    each write site (no by-value import). The tests patch
    `import_manager.ImportWorksheetDialog`, `import_manager.PdfWorksheetThread`
    and `import_manager.PdfPostThread`. Add `_pdf_session` (fields `phase`,
    `thread`, `data`, `post`, `dialog`, `files`, `started_at`, `merged`,
    `merge_errors`; no `outcome`), `_finish_pdf_session`, `_log_files`,
    `_on_pdf_worksheet_ready`, `_on_pdf_dialog_closed`, `_on_pdf_posted`,
    `_on_pdf_declined_finished`, `_complete_pdf_summary`, `_on_pdf_error`.
    - `start_pdf_import`: keep the refuse check, file picker, seed-account
      bootstrap (`Credit Card`, `Uncategorized Expense`, `Checking Account`) and
      `btn_import_pdf` disable; create the session with `files` = selected paths;
      start `PdfWorksheetThread(files, self.gl, bank=bank,
      statement_type=statement_type)`; store `session["thread"] = thread`,
      `session["phase"] = "parse"`; connect `progress_signal`, `canceled` →
      `request_cancel()`, `finished_signal` → `_on_pdf_worksheet_ready`,
      `error_signal` → `_on_pdf_error`.
    - `_on_pdf_worksheet_ready(data)`: close progress; if `data.cancelled`, write
      `build_run_record("cancelled_during_parse", self._log_files(session),
      data=None)` and call `_finish_pdf_session()`; no dialog, no summary, no
      `data_imported`; return. Else set `session["data"] = data`, phase
      `"review"`; open `ImportWorksheetDialog(data, self.gl, self.parent,
      is_dark=getattr(self.parent, "is_dark_mode", False))`; store as
      `session["dialog"]`; `exec()`; clear `dialog`. Rejected →
      `_on_pdf_dialog_closed(data)`. Accepted → `action, action_keys =
      dialog.action()`; a `None` action is treated as rejected →
      `_on_pdf_dialog_closed(data)`; `"post"` sets `session["phase"] = "post"`,
      starts `PdfPostThread(data, action_keys, self.gl)`, stores
      `session["thread"] = thread`, connects `progress_signal`, `canceled` →
      `request_cancel()`, `finished_signal` → `_on_pdf_posted`, `error_signal` →
      `_on_pdf_error`; `"review"`/`"done"` build the empty
      `PostSummary(data.run_id, 0, 0, [], 0, False, 0)`, set `session["post"] =
      empty` and
      call `_on_pdf_finished(0, build_review_dict(data, empty))` (no worker, no
      progress dialog).
    - `_on_pdf_dialog_closed(data)`: outcome = `parse_failed` if zero rows and any
      file error, `no_rows` if zero rows and no errors, else `cancelled_at_dialog`;
      write the log (`build_run_record(outcome, self._log_files(session, data),
      data=data)`); `_finish_pdf_session()`; no summary, no `data_imported`.
    - `_on_pdf_posted(post)`: close progress; set `session["post"] = post`; call
      `_on_pdf_finished(post.imported, build_review_dict(session["data"], post))`.
    - `_on_pdf_finished(imported_count, review)`: existing summary /
      `SuggestedMatchesDialog` logic; when a PDF session is active, let
      `data = session["data"]` and `post = session["post"]` at the start of the
      session branch and use those local names below. If
      `post.cancelled`, skip the merge dialog and declined worker and call
      `_complete_pdf_summary(data, post, declined=None, merged=0,
      merge_errors=[])`. Else if `review["suggested_matches"]`, open
      `SuggestedMatchesDialog`; on Accepted run `_process_confirmed_matches`
      (edits only); `merge_errors` is its return; `merged = len(confirmations) -
      len(merge_errors)`; map rejections' `imported_id`s to `Possible match` row
      keys; if any keys, store `session["merged"] = merged`,
      `session["merge_errors"] = merge_errors`, `session["phase"] = "post"`,
      start the second `PdfPostThread(data, keys, self.gl,
      allow_possible_match=True)` (progress dialog, `canceled` →
      `request_cancel()`, `finished_signal` → `_on_pdf_declined_finished`,
      `error_signal` → `_on_pdf_error`), and store `session["thread"] = thread`;
      otherwise call `_complete_pdf_summary(data, post, declined=None,
      merged=merged, merge_errors=merge_errors)`. If the user rejects the merge
      dialog, call `_complete_pdf_summary(data, post, declined=None, merged=0,
      merge_errors=[])`. **Else** (session active, not cancelled, no suggested
      matches) call `_complete_pdf_summary(data, post, declined=None, merged=0,
      merge_errors=[])`. Direct callers without a session keep the existing
      summary path and `_process_rejected_matches` fallback; no log; Decision
      18's leading sentence and box title apply to them too; the no-review branch
      keeps the static `QMessageBox.information(self.parent, title, summary)`
      call (only the title changes); the old
      `if duplicates: summary += "\n\nSkipped …"` append applies only when the
      final posted count is > 0.
    - `_on_pdf_declined_finished(declined_post)`: close progress; read
      `session["merged"]`, `session["merge_errors"]`; call
      `_complete_pdf_summary(session["data"], session["post"],
      declined=declined_post, merged=..., merge_errors=...)` (the only layer that
      calls `merge_summaries`).
    - `_complete_pdf_summary(data, post, declined, merged, merge_errors)`:
      `merged_post = merge_summaries(post, declined)` when declined is present,
      else `post`; outcome per Decision 22 using `merged_post`; write the log
      (`build_run_record(outcome, self._log_files(session, data), data=data,
      post=merged_post, merged=merged)`); show the summary built from
      `build_review_dict(data, merged_post)` per Decision 18 and the Summary copy
      rules; `_finish_pdf_session()`; emit `data_imported`.
    - `_on_pdf_error(message)`: close progress, reject the dialog if open,
      outcome = `post_failed` when phase is `"post"` else `parse_failed`, write
      the log with `data=session.get("data")`, `post=session.get("post")`,
      `files=self._log_files(session, session.get("data"))`, call
      `_finish_pdf_session()`, show the existing error box; no `data_imported`.
      OFX/CSV keep `_on_import_error`.
    - `is_import_running()` = session or active thread; `_refuse_second_import`
      uses it; `shutdown()` cancels/waits on `session["thread"]` (parse,
      worksheet-post or declined-post worker), calls `session["dialog"].reject()`
      in review and returns `True` after rejecting, and keeps the
      `self.import_thread` path for OFX/CSV. Keep OFX/CSV/investment imports
      untouched.

#### 7. `parser_integration.py` (Modify)

*   **Type / Scope**: Diagnostics and the Tangerine bank count helper.
*   **Proposed Changes**: Add a pure `count_tangerine_bank_rows(text)` helper
    with the Decision 23 predicate: not blank, not an opening/closing-balance
    line (`"opening balance"`/`"closing balance"`), not keyword-skipped,
    `TANGERINE_BANK_DATE_RE.match(line.strip())`, at least two
    `TANGERINE_BANK_AMOUNT_RE` matches after the date, `amounts[-2]` non-zero.
    `_parse_tangerine_bank_statement_full` returns `rows_on_document` in
    **both** result dicts (the empty-text early return carries 0).
    `parse_statement_to_transactions` copies `rows_on_document` into diagnostics
    and sets `oracle = "balance_chain" if opening_balance is not None else
    "none"`; CIBC and Tangerine credit card get `None`/`"none"`; update the
    diagnostics docstring. No other parser logic changes.

#### 8. `config.py` (Modify)

*   **Type / Scope**: Path constant.
*   **Proposed Changes**: Add `IMPORT_RUN_LOG_PATH = STATE_DIR /
    "import_runs.jsonl"`.

#### 9. `test/conftest.py` (Modify)

*   **Type / Scope**: Test sandbox.
*   **Proposed Changes**: Add
    `monkeypatch.setattr(config, "IMPORT_RUN_LOG_PATH", d / "import_runs.jsonl")`
    inside the existing sandbox fixture. No `STATE_DIR` patch (it is computed at
    import and does not redirect the constant); `import_manager` reads
    `config.IMPORT_RUN_LOG_PATH` at call time, so no consumer-module patch is
    needed.

#### 10. `AGENTS.md` (Modify)

*   **Type / Scope**: Project documentation.
*   **Proposed Changes**: Correct both "PyQt6" occurrences to "PySide6": line 2
    (Project Overview) and line 16 (Presentation pillar).

#### 11. `tour_steps.py` (Modify)

*   **Type / Scope**: User-facing tour copy.
*   **Proposed Changes**: In the Simple tour step `id="money.import"`
    (`screen="Simple Money"`, around line 412), replace "Bank files are checked
    and previewed before anything is posted." with "PDF bank statements are
    checked and previewed before anything is posted."; leave the following
    OFX/QFX/CSV sentence unchanged.

#### 12. `Changelog.md` (Modify)

*   **Type / Scope**: Release notes.
*   **Proposed Changes**: Add a bold `**Pre-write import worksheet**` subsection
    after the `**Simple Review queue**` subsection under the existing
    `[Unreleased]` heading (the heading line itself is unchanged and carries no
    version digits). Note the date rule, the pre-write preflight, the
    declined-match routing, the `unverified_count` change and the run log. No
    `APP_VERSION` bump; new modules carry the current version header
    `For CogniFinance ver 0.9.73`.

#### 13. `test/test_worksheet.py` (Create)

*   **Type / Scope**: Qt-free tests.
*   **Proposed Changes**: All cases listed under "Tests and seams": no-writes
    assertion; state matrix including classification precedence (bad-date row
    whose `?raw` id exists → `Already imported`); `validate_after_edit` with
    `file.oracle` `balance_chain`/`none` and `mismatch` × `none` precedence;
    census/coverage; preflight rejections (missing account including a
    case-variant name, no FX rate, locked period, malformed row `"Row could not
    be read."`); a bad-date foreign-currency row on a locked account reports the
    date reason only; bad date rejected and has an id with `?`; float/Decimal id
    equivalence; `tx["file_key"]` on every row; non-finite/`bool` amounts
    rejected; edit keeps `imported_id`; bad-date → edit (`2026-01-05`) → post →
    re-prepare gives `Already imported`; `apply_amount_edit` rebuilds lines,
    keeps the sign, clears `balance_check`, handles an unreadable parsed amount
    via `direction`; posting selection; declined-match post
    (`allow_possible_match=True`) and count; refusal continues; cancel between
    rows; `cancelled=True` stops before the next file; `merge_summaries` sums
    `accepted`; legacy and split review-dict keys and counts (six match keys,
    legacy `"file"`, `not_posted` vs `rejected_by_ledger`, `unverified_count`
    from state).

#### 14. `test/test_import_run_log.py` (Create)

*   **Type / Scope**: Qt-free tests.
*   **Proposed Changes**: Record fields; append; 500-line cap; swallowed failure;
    no amounts or descriptions; `data=None`/`post=None` defaults; `rows_on_document`
    null on a mixed-oracle run; `posted` includes declined-match posts with
    `accepted` as the total intended; `merged` is successful merges only.

#### 15. `test/test_import_worksheet_dialog.py` (Create)

*   **Type / Scope**: Offscreen PySide6 tests.
*   **Proposed Changes**: Copy (verdict, coverage, census, per-file census +
    coverage clauses, mixed-oracle aggregate rules, footer notices); default
    selection; shortfall gate; select-all scope (restores dropped Ready/
    Unverified; never `Needs a check`); edit round-trip (`2026-1-5` and `Jan 5`
    rejected, `2026-01-05` accepted; magnitude; sign preserved; fixed error
    string; `Needs a check` stays unchecked after an edit; an amount edit makes
    the row `Unverified`); Edit and Drop disabled for `Already imported`/
    `Possible match`; Drop and restore; `accepted_keys`; Close; primary action
    per N and D; `set_dark_mode`; exception-first order with the `(file_index,
    row_index)` tie-break; 500 rows.

#### 16. `test/test_parser_census.py` (Create)

*   **Type / Scope**: Parser diagnostics tests.
*   **Proposed Changes**: `_parse_tangerine_bank_statement_full(text)` returns
    `rows_on_document` in both return dicts (including the empty-text early
    return → 0); clean fixture `shortfall = max(0, rows_on_document -
    len(rows)) == 0`; a dated footer, an opening/closing-balance line, a
    zero-amount line and a keyword-skipped line are not counted; a candidate row
    lost to a parse failure yields a shortfall and appears in `skipped_lines`;
    the `amounts[-2]` non-zero but inferred `amount == 0` case yields a shortfall
    with `lines_skipped == 0`. For `oracle` and CIBC/credit-card `None`/`none`,
    call `parse_statement_to_transactions` with `parser_integration.pdfplumber.open`
    monkeypatched to a stub whose two calls return fixture text: Tangerine bank
    (`bank="tangerine"`, `statement_type="bank"`, opening present, closing
    absent) → `oracle == "balance_chain"`; `bank="cibc"`/`"credit_card"` and
    `bank="tangerine"`/`"credit_card"` → `rows_on_document is None`,
    `oracle == "none"`; pass a ledger double for `apply_category_rules`.

#### 17. `test/test_import_manager_pdf_worksheet.py` (Create)

*   **Type / Scope**: App-path tests (offscreen Qt) and the remaining detail
    cases.
*   **Proposed Changes**: All cases listed under "Tests and seams" for the
    application path: prepare → dialog → post order; a clean post with no
    suggested matches reaches the summary and log; Close writes nothing and logs
    `cancelled_at_dialog`; a parse cancel opens no dialog and logs
    `cancelled_during_parse`; all-`Possible match` re-import opens
    `SuggestedMatchesDialog` with nothing posted beforehand; confirming a merge
    counts successful `merged` only (a failed merge is not counted and shows the
    merge-error line); declining a match starts the second post worker and
    increases `posted` and `rejected_match_posts` while `accepted` becomes the
    total intended; an all-`Possible match` declined-post cancel logs
    `cancelled_during_post` and the summary reads "Posted 1 of 3 rows before
    cancelling."; a declined-match refusal appears in `rejected_by_ledger`; an
    all-`Already imported` re-import reaches the summary through "Done" and logs
    `nothing_to_post`; all-`Needs a check` gives "Done"; zero-row Close logs
    `no_rows`; zero-row with a file error logs `parse_failed`; a post cancelled
    while a `Possible match` exists skips the merge dialog and logs
    `cancelled_during_post`; accepted > 0, all refused, D > 0 logs `post_failed`;
    `_on_pdf_error` clears the session and does not block a later import; an
    error in the declined-match worker logs `post_failed`; `shutdown()` while the
    dialog is open rejects it and returns `True`, and `shutdown()` during a post
    worker cancels that worker; a `None` action on an Accepted dialog is treated
    as rejected (`cancelled_at_dialog`); zero-post summary copy never says "Imported 0 transactions
    successfully." and the box title is never "Success" for a cancelled run; the
    `not_posted` detail shows "N row(s) were not posted" and "=== Rows not
    posted ==="; `unverified_count` summary case; bad-date rejection case; CUJ 9
    close → create account → re-import posts with the same id.

#### 18. Existing tests (Modify or unchanged)

*   **Type / Scope**: Regression, concurrency and parser tests.
*   **Proposed Changes**:
    - `test/test_p1_7_concurrency_hardening.py` (Modify): patch
      `import_manager.PdfWorksheetThread`/`PdfPostThread`; cover the dialog-open
      session state and `shutdown()` during review.
    - `test/test_pdf_merge_dedup.py`, `test/test_pdf_import_ids.py`,
      `test/test_pdf_import_rejections.py`, `test/test_p1_import_correctness.py`
      (including the `exc_info` assertion), `test/test_import_identity_hardening.py`,
      `test/test_row_source.py`, `test/test_pdf_rejection_detail.py`,
      `test/test_parsers.py`, `test/test_core_finance.py`,
      `test/test_parser_integration.py`, `test/test_version.py`,
      `test/test_code_shape_guards.py`, `test/test_gate_integrity.py`,
      `test/test_p4_display_money.py`, `test/test_tour_steps.py`: unchanged; they
      pass through the wrapper's legacy review dict or the existing imports. The
      `not_posted` detail case lives in item 17, so
      `test_pdf_rejection_detail.py` stays unchanged.
    - `test/test_pdf.py` is a standalone skipped script, not a passing suite.

### Verification Plan

*   **Interpreter**: `python` below means
    `C:\Users\Jeremy\Project\.venv\Scripts\python.exe` (Python 3.14; the system
    Python has no pytest), with `QT_QPA_PLATFORM=offscreen` and `QT_API=pyside6`.
*   **Phasing and checkpoints**: implement items 1–7 first; checkpoint the
    pinned suites (`test_pdf_merge_dedup`, `test_pdf_import_ids`,
    `test_pdf_import_rejections`, `test_p1_import_correctness`,
    `test_import_identity_hardening`, `test_row_source`,
    `test_p1_7_concurrency_hardening`, `test_pdf_rejection_detail`,
    `test_parser_integration`, `test_parsers`, `test_core_finance`) green after
    item 6, including the item-18 `test_p1_7` patch-target update; then add items
    13–18 and the docs/config edits (items 8–12), and run the focused command
    and both gates.
*   **Focused tests**: `python -m pytest test/test_worksheet.py
    test/test_import_run_log.py test/test_import_worksheet_dialog.py
    test/test_parser_census.py test/test_import_manager_pdf_worksheet.py
    test/test_pdf_merge_dedup.py test/test_pdf_import_ids.py
    test/test_pdf_import_rejections.py test/test_p1_import_correctness.py
    test/test_import_identity_hardening.py test/test_p1_7_concurrency_hardening.py
    test/test_row_source.py test/test_pdf_rejection_detail.py
    test/test_parsers.py test/test_core_finance.py
    test/test_parser_integration.py test/test_version.py
    test/test_code_shape_guards.py test/test_gate_integrity.py
    test/test_p4_display_money.py test/test_tour_steps.py -q`
*   **Gate 1**: `python -m pytest test -q --ignore=test/ui` (green, exit 0).
*   **Gate 2**: `python -m pytest test/ui -q` (green, exit 0).
*   **Manual checks at 900×600** (one bullet per CUJ):
    - CUJ 1: clean Tangerine statement: verdict, coverage, census, "Post 12 rows",
      summary 12, log `posted: 12`; no "However" line.
    - CUJ 2: shortfall blocks Post until the checkbox is ticked; log records
      `rows_on_document: 12`, `rows_parsed: 11`; use a fixture with a date +
      two amounts + `Balance`/`Brought forward`/empty description (the
      `skipped_lines` case) or the zero-delta `amount == 0` case.
    - CUJ 3: CIBC credit card shows Unverified and the summary reports "N
      transaction(s) could not be balance-checked".
    - CUJ 4: bad date is Cannot post; editing to `2026-01-05` makes it Ready (or
      Unverified, by the file's coverage) without changing its id; a re-import
      shows it as Already imported; editing the amount makes it Unverified.
      The deterministic parsers only emit dates the normaliser accepts, so this
      check is stub/fixture-driven (covered by the item 13/17 tests with a fake
      row source); a real UI run cannot produce the bad-date row.
    - CUJ 5: all-`Already imported` reaches the summary through Done; an
      all-`Possible match` re-import opens the merge dialog with nothing posted
      before the decision; declining a match posts it in the second worker and
      increases `posted` and `rejected_match_posts` while `accepted` is the total
      intended; a failed merge is not counted in `merged`.
    - CUJ 6: Close leaves the ledger unchanged and logs `cancelled_at_dialog`;
      cancel during the worksheet post reports "Posted 3 of 5 rows before
      cancelling."; cancel during a declined post reports "Posted 1 of 3 rows
      before cancelling." for three declined keys; the title is not "Success".
    - CUJ 7: a multi-file run with one bad file posts the good file and reports
      the bad file under rows not posted.
    - CUJ 8: a zero-row PDF with a bank/statement type selected (or a
      text-bearing zero-row fixture) logs `no_rows`; a scan under Auto Detect
      shows the bank-detection error and logs `parse_failed`.
    - CUJ 9: missing-account row is Cannot post and reported under rows not
      posted; after creating the account and re-importing, it posts with the same
      id.
    - Cancel during parse: the progress dialog's Cancel opens no worksheet and
      logs `cancelled_during_parse`.
    - The run log has one line per outcome; `IMPORT_RUN_LOG_PATH` resolves inside
      the sandbox during tests.
*   **Rollback**: revert the touched files; no schema or data migration.
