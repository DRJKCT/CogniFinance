# Pre-write Import Worksheet

*   **Author:** DRJKCT
*   **Status:** Draft
*   **Date:** 2026-12-20

--------------------------------------------------------------------------------

## Overview

CogniFinance currently parses a PDF statement and posts its rows in the same
worker loop. The user sees a progress dialog and, afterwards, a summary of what
was skipped or merged. Nothing exists between "the parser produced rows" and
"the ledger was written", so a bad parse is discovered only after the money is
in the books.

This design adds a **pre-write worksheet** for PDF imports: the parser runs
first and returns rows plus diagnostics; a review dialog shows what was found,
what could not be read, and what needs a decision; the user confirms; only then
does a posting step write the ledger. The worksheet is deterministic and
offline. The local model is not part of this slice; when it arrives it will be
another row source feeding the same worksheet.

The worksheet is the missing seam between parsing and writing. It does not add
a table or a schema change: staged rows live in memory for the duration of one
import.

## The Problem

- **Review happens after the write.** `PDFImportThread.run()` parses, attaches
  fingerprint ids, partitions duplicate suggestions, and calls
  `record_transaction` in one pass. A rejected or corrected row must be voided
  or edited after the fact.
- **The parser's diagnostics are under-used.** `skipped_lines`,
  `balance_mismatches` and `unverified_count` are collected but shown only in a
  summary after the import; they cannot stop a row from posting.
- **There is no row census.** A statement that yields 40 rows when the document
  contained 45 looks identical to a complete 40-row import. Missing rows are
  invisible.
- **The user cannot correct before posting.** Edit and void exist after the
  fact, against an append-only history, instead of a confirmation step.
- **The seam is ready but unused.** Slice 0 introduced the injectable row
  source and span types; PDF import still posts from inside the same worker.
- **A model cannot be added safely yet.** A model row source needs a staging
  surface that validates and confirms its output; without one, model output
  would post directly.

## Goals

- Parse PDF statements into **staged rows** without writing the ledger.
- Show a **worksheet dialog** before posting: every parsed row with date,
  description, account/category, amount and a row state; counts for rows found,
  rows rejected, rows skipped, and duplicate suggestions.
- Require a **line census** when the parser can supply it: rows on the document,
  rows parsed, rows unreadable. A shortfall is visible and blocks "post all"
  until acknowledged.
- Validate each row deterministically: parseable date (never fall back to
  today), amount, balance-chain outcome where available, currency, duplicate
  fingerprint.
- Let the user **accept, edit or drop** staged rows, then post the accepted rows
  through one posting path with the existing fingerprint ids.
- Write a **run log**: one JSON line per import with the file hashes, row source,
  counts, outcomes, duration and app version, under the owner-only user data
  directory. No staging table, no schema change.
- Keep the import flow working for both Pro and Simple presentations.
- No schema change; staged rows are in memory for one import.
- No model call, no new dependency, no change to OFX/QFX or CSV imports.

## Non-Goals

- No model extraction and no local runtime in this slice.
- No pre-write worksheet for OFX/QFX or CSV; those keep their current paths.
- No ledger table, migration, or persisted staged rows.
- No new top-level screen; the worksheet is a dialog inside the existing import
  flow.
- No automatic posting of unconfirmed rows, no bulk apply without a count.
- No change to the ledger's write, fingerprint, void, edit or reconciliation
  rules.
- No invoice/SMB extraction, no statement-template system.
- No change to the Simple Review queue; it remains the post-write verification
  surface.

## Technical Plan (Architecture)

### Flow

```text
files
  |
  v
PdfWorksheetThread (worker, no writes)
  |  row_source.parse(...) -> rows + diagnostics
  |  attach fingerprint ids
  |  classify duplicates, validate rows, build census
  v
WorksheetData (in memory)
  |
  v
ImportWorksheetDialog (GUI, pre-write)
  |  accept / edit / drop / cancel
  v
accepted rows + fingerprint ids
  |
  v
PdfPostThread (worker)
  |  one posting path: record_transaction + statement balances + merchant learning
  v
ledger; existing post-import summary/dialog
```

`PDFImportThread` is replaced in the import flow by two workers and a dialog.
The old class can stay as a thin compatibility wrapper for existing tests and
direct callers, but the application path uses the new flow.

### Components

1. **`worksheet.py` (new, Qt-free).** Pure data and rules:
   - `StagedRow`: file, stable `row_key`, the existing import-line dict, the
     computed `imported_id`, `state`, `reasons`, and an optional `SourceSpan`.
   - `WorksheetData`: files, `rows`, `duplicates` (suggested matches),
     `diagnostics`, and `census`.
   - `prepare_worksheet(files, ledger, bank, statement_type, row_source) -> WorksheetData`:
     reads files, calls the row source, attaches ids with the existing helper,
     runs duplicate matching, validates rows, computes the census. It never
     writes.
   - `post_worksheet_rows(data, accepted_keys, ledger, progress=None, cancel=None) -> PostSummary`:
     the only writer. It posts accepted rows in order, records statement
     balances for rows that have one, runs merchant learning, and returns
     imported/rejected counts and messages.
   - Validation states: `ready`, `needs_check`, `rejected`, `duplicate`.
     - `rejected`: unparseable date or amount, or a missing required field.
       Rejected rows cannot be posted until the user fixes or drops them.
     - `needs_check`: the parser's `balance_check` is `unverified` or
       `mismatch`; the row is postable but flagged and counted.
     - `duplicate`: a suggested match exists; default unselected, user may
       include it.
   - **Date rule change:** an unparseable date becomes a rejection. It no longer
     falls back to today. This is the one intentional behaviour change in the
     slice.
2. **`import_worksheet_dialog.py` (new, PyQt6).**
   - Modal `QDialog` with a header summary (`N rows found · M rejected ·
     K need a check · D duplicates`), a census line, a table (checkbox, date,
     description, account/category, amount, state), and a footer with
     Accept selected / Accept all ready / Cancel.
   - Per-row Edit opens a small `WorksheetRowEditDialog` for date, description,
     amount and category account; values are re-validated before the row returns
     to the table. Drop unchecks and marks the row dropped for this import only.
   - Accept is disabled while any included row is rejected. Cancel closes the
     dialog and nothing is posted.
   - The dialog is modal to the main window and works identically from Pro and
     Simple; no new screen, sidebar entry or registry change.
3. **`pdf_import.py` (modify).**
   - Add `PdfWorksheetThread(QThread)` producing `WorksheetData` with progress
     and cancellation.
   - Add `PdfPostThread(QThread)` consuming accepted keys and calling
     `post_worksheet_rows`, with progress and cancellation.
   - Keep `PDFImportThread` as a compatibility wrapper that runs prepare +
     post-all-ready for tests/existing callers, or update the existing tests to
     the new split and delete the old class. The design chooses the second if
     the wrapper would duplicate the posting path; the implementer must not
     introduce a second writer.
4. **`import_manager.py` (modify).** `start_pdf_import` runs
   `PdfWorksheetThread`, then on success opens `ImportWorksheetDialog`, then
   runs `PdfPostThread` with the accepted keys. It keeps the progress dialog,
   cancel and error paths. OFX, CSV and investment imports are untouched.
5. **`parser_integration.py` (modify only if needed for the census).** Add an
   optional `census` dict to the diagnostics contract:
   `rows_on_document` (int or None), `rows_parsed` (int), `rows_unreadable`
   (int). The deterministic parsers set `rows_parsed` and `rows_unreadable`
   from what they know; `rows_on_document` is None when the document does not
   expose a trustworthy total. No parser logic otherwise changes.

6. **Run log (part of `worksheet.py`).** After a post finishes, append one JSON
   line to `config.STATE_DIR / "import_runs.jsonl"`:
   `timestamp`, `app_version`, `source` (`deterministic` or a future producer
   id), `files` (file name and SHA-256), `rows_parsed`, `rows_unreadable`,
   `rows_on_document`, `accepted`, `posted`, `rejected`, `skipped`,
   `suggested_matches`, `cancelled`, `duration_ms`, and `ledger_counts`
   before/after. The file is append-only and owner-only via the existing
   `STATE_DIR` permissions. A log write failure is caught and logged; it never
   fails the import.

### Staging and identity

- Staged rows live only in `WorksheetData` for the duration of one import.
- `imported_id` is still computed by the existing fingerprint helper from the
  file hash, date, description, amount and occurrence, before the dialog opens.
  The model-independent identity rule from the local AI brief continues to hold:
  the model never touches the fingerprint.
- Accepted keys are content-stable within the run; the dialog cannot rename a
  key. If a row is edited, its fingerprint is recomputed from the edited values
  before posting, and the old suggestion is discarded.

### Census and honesty

- The dialog always shows `rows_parsed` and `rows_unreadable`. When
  `rows_on_document` is known and parsed + unreadable is short, the dialog shows
  a shortfall and disables "Accept all ready" until the user explicitly
  acknowledges it. When the total is unknown, the dialog says so instead of
  implying completeness.
- The dialog never presents a zero-row parse as a successful import; it shows
  the unreadable count and offers Cancel.

### Error handling and cancellation

- Parse failure: `PdfWorksheetThread.error_signal` reaches the existing import
  error handler; no dialog, no writes.
- Posting failure per row: returned in `PostSummary`, shown in the final
  summary; other rows are still attempted, as today.
- Cancel during parse: thread stops between files; no dialog, no writes.
- Cancel during post: stops between rows; already posted rows stay posted and
  are reported. The summary says how many were written.
- The ledger batch owner is the posting thread; parsing opens no write batch.

### Tests and seams

- `test/test_worksheet.py` (new): prepare on a fake row source produces no
  ledger writes; states/reasons; date rejection; census shortfall; duplicate
  classification; edited row gets a new fingerprint.
- `test/test_import_worksheet_dialog.py` (new): table and counts; accept
  selected; rejected row cannot be accepted; edit re-validates; cancel posts
  nothing; both Pro and Simple parents construct it.
- Existing PDF tests: update the ones that drive `PDFImportThread` directly to
  the new prepare/post split where they assert posting, or keep the compatibility
  wrapper and leave them unchanged. No test may be weakened.
- `test/test_import_identity_hardening.py` and the PDF merge/dedup suites must
  still prove the fingerprint and duplicate rules.

## Alternatives Considered

### Alternative A: Keep posting first and add validation warnings afterward

-   **Pros**: No flow change; smallest diff; the existing summary already
    reports skips and mismatches.
-   **Cons**: A bad row is still written before the user sees it; correcting it
    requires void or edit against the append-only history. The feature's purpose
    is to prevent the write, not warn after it.
-   **Reason for Rejection**: Rejected by author: the post-write Simple Review
    queue already covers after-the-fact verification; this slice exists to add
    the pre-write step.

### Alternative B: A ledger staging table

-   **Pros**: Staged rows survive restarts; a run id could be queried later.
-   **Cons**: Requires a schema change and a migration in a tightening phase;
    adds a second durable state and cleanup rules.
-   **Reason for Rejection**: Rejected by author: the approved scope excludes
    schema changes; in-memory staging covers one import.

### Alternative C: Reuse the post-write Review queue as the pre-write step

-   **Pros**: One review surface; no new dialog.
-   **Cons**: The queue lists rows already posted; it cannot prevent the write
    and has no census or unreadable-row concept. Using it before posting would
    require a second row model and a second set of actions.
-   **Reason for Rejection**: Rejected by author: pre-write and post-write
    verification are different states with different available actions.

### Alternative D: Post accepted rows on the GUI thread after the dialog

-   **Pros**: No second worker; simpler signalling.
-   **Cons**: Hundreds of rows with per-row merchant learning and statement
    balances block the event loop; the progress dialog would freeze.
-   **Reason for Rejection**: Rejected by author: posting must stay off the GUI
    thread, matching the current import behaviour.

### Alternative E: Keep one worker alive while the dialog is open

-   **Pros**: No re-parse or handoff between workers.
-   **Cons**: The ledger batch owner would remain a worker blocked on GUI input;
    cancellation, close and error paths become a state machine across threads.
-   **Reason for Rejection**: Rejected by author: parse and post are separate
    operations with separate failure handling.

### Alternative F: Reuse the CSV column-mapping dialog as the worksheet

-   **Pros**: Existing widget patterns and tests.
-   **Cons**: That dialog maps columns before parsing; it has no per-row
    validation, census or accept/edit/drop contract.
-   **Reason for Rejection**: Rejected by author: it solves a different problem
    and would be overloaded past recognition.

### Alternative G: Keep `PDFImportThread` as the application path and add a review callback

-   **Pros**: Fewer files changed.
-   **Cons**: The same class would both stage and post, and a callback into the
    GUI from the worker risks a second posting path or a blocked thread.
-   **Reason for Rejection**: Rejected by author: the split is the safety
    property; a compatibility wrapper may remain for tests, but not as the
    application path.

--------------------------------------------------------------------------------

## Detailed Implementation Plan

### Target Files to Create/Modify

#### 1. `worksheet.py` (Create)

*   **Type / Scope**: Qt-free staging, validation and posting.
*   **Proposed Changes**:
    - `StagedRow(file, row_key, tx, imported_id, state, reasons, span=None)`.
    - `WorksheetData(files, rows, duplicates, diagnostics, census)`.
    - `prepare_worksheet(files, ledger, bank, statement_type, row_source, progress=None, cancel=None) -> WorksheetData`:
      for each file, read the bytes for the file hash, call
      `row_source.parse(...)`, attach ids with the existing helper, run
      `extract_suggested_matches`, classify each row, and build the census. No
      ledger writes.
    - `validate_row(tx, ledger, diagnostics) -> (state, reasons)`:
      - rejected for an unparseable date or amount, a missing description, or a
        `lines_for_posting` ValueError (for example no FX rate);
      - `needs_check` when `balance_check` is `unverified` or `mismatch`;
      - `duplicate` when the row is in the suggested matches;
      - otherwise `ready`.
    - `post_worksheet_rows(data, accepted_keys, ledger, progress=None, cancel=None) -> PostSummary`:
      the only writer. It posts accepted rows in file order, recomputes the
      fingerprint if a row was edited, calls `record_transaction`, records
      statement balances, runs merchant learning, appends the run log line and
      returns
      `PostSummary(imported, rejected, suggested_matches, errors, cancelled)`.
      It re-checks each accepted row is still valid before writing.
    - `census` contract: `rows_parsed`, `rows_unreadable`,
      `rows_on_document` (None when unknown), and `shortfall` (None when
      unknown or zero).
    - Date policy: `normalize_statement_date` returning None is a rejection;
      no fallback to today.
    - No Qt imports, no model imports, no schema.

#### 2. `import_worksheet_dialog.py` (Create)

*   **Type / Scope**: PyQt6 dialog and row editor.
*   **Proposed Changes**:
    - `WorksheetRowEditDialog(parent, row, ledger)`: date text, description,
      amount text, category account; validates with the same rules; returns the
      edited row or None.
    - `ImportWorksheetDialog(data, ledger, parent=None)`: modal dialog with a
      summary header, census line, `QTableWidget` (checkbox, date, description,
      account/category, amount, state), row actions Edit/Drop, footer
      Accept selected / Accept all ready / Cancel, and `accepted_keys()`.
    - Rejected rows cannot be checked; “Accept all ready” is disabled when the
      census has a known shortfall until an explicit acknowledgement checkbox is
      ticked; zero parsed rows show the unreadable count and only Cancel.
    - Duplicate rows are unchecked by default and labelled as duplicates.
    - `set_dark_mode` applies the Simple/Pro theme passed by the caller; the
      dialog is presentation-neutral.

#### 3. `pdf_import.py` (Modify)

*   **Type / Scope**: Workers and compatibility.
*   **Proposed Changes**:
    - Add `PdfWorksheetThread(QThread)` with `progress_signal`, `finished_signal`
      (carrying `WorksheetData`), `error_signal`, and cancellation; it calls
      `prepare_worksheet`.
    - Add `PdfPostThread(QThread)` with `progress_signal`, `finished_signal`
      (carrying `PostSummary`), `error_signal`, and cancellation; it calls
      `post_worksheet_rows`.
    - Keep `PDFImportThread` only as a compatibility composition: it runs
      `prepare_worksheet` then `post_worksheet_rows` for all ready rows, so
      existing direct-call tests keep their assertions without creating a second
      writer. The application path does not use it.
    - Remove the now-duplicated posting loop from `PDFImportThread`; it delegates
      to the worksheet functions.

#### 4. `import_manager.py` (Modify)

*   **Type / Scope**: Import flow.
*   **Proposed Changes**:
    - `start_pdf_import`: create the progress dialog as today, run
      `PdfWorksheetThread`; on finish, open `ImportWorksheetDialog`; if the user
      accepts, run `PdfPostThread`; on its finish, reuse the existing
      `_on_pdf_finished` summary and suggested-matches dialog.
    - Cancel/close/error paths: stop the active thread, close the dialog, and
      leave no partial write beyond rows already posted (reported).
    - Keep `_refuse_second_import` and the button-disable behaviour.
    - OFX/QFX, CSV and investment imports untouched.

#### 5. `parser_integration.py` (Modify)

*   **Type / Scope**: Diagnostics only.
*   **Proposed Changes**: Add the optional census keys to the diagnostics
    returned by `parse_statement_to_transactions`: `rows_parsed` from the parsed
    row list, `rows_unreadable` from skipped lines, `rows_on_document` None for
    the current parsers. No parsing logic changes; no new dependency.

#### 5b. `config.py` (Modify)

*   **Type / Scope**: Path constant.
*   **Proposed Changes**: Add `IMPORT_RUN_LOG_PATH = STATE_DIR /
    "import_runs.jsonl"`. `STATE_DIR` is already created with owner-only
    permissions and Windows ACLs by `ensure_directories`; no new directory.

#### 6. `Changelog.md` (Modify)

*   **Type / Scope**: Release notes.
*   **Proposed Changes**: Add a “Pre-write import worksheet” subsection under the
    existing `[Unreleased]` entry, including the run log. No `APP_VERSION` bump;
    the new modules carry the current version header.

#### 7. `test/test_worksheet.py` (Create)

*   **Type / Scope**: Qt-free staging/validation/posting tests.
*   **Proposed Changes**: A fake row source produces rows with good dates,
    bad dates, unverified balances, duplicates and an FX failure. Assert:
    prepare writes nothing; states and reasons; date rejection; census
    shortfall; duplicate default; edited row gets a new fingerprint; post writes
    only accepted rows; post re-checks validity; cancel stops between rows;
    summary counts; exactly one run-log line per completed post with the
    expected counts and file hash; a log-write failure is swallowed and the
    import still succeeds.

#### 8. `test/test_import_worksheet_dialog.py` (Create)

*   **Type / Scope**: Offscreen PyQt6 tests.
*   **Proposed Changes**: Table and counts; rejected row cannot be checked;
    accept selected; accept all ready; census shortfall requires
    acknowledgement; edit re-validates and updates the row; cancel returns no
    keys; the dialog constructs under both Pro and Simple parents; dark mode.

#### 9. Existing PDF tests (Modify where needed)

*   **Type / Scope**: Regression suites.
*   **Proposed Changes**: `test_pdf_merge_dedup.py`, `test_pdf_import_ids.py`,
    `test_pdf_import_rejections.py`, `test_p1_import_correctness.py`,
    `test_import_identity_hardening.py` and
    `test_p1_7_concurrency_hardening.py` must still pass through the
    compatibility wrapper or the new split. No assertion may be removed or
    weakened. Update any test that assumes a bad date becomes today to expect a
    rejection instead.

### Verification Plan

*   **Build/Startup**: `python main.py` starts; import a PDF from Simple Money
  and from Pro; the worksheet appears before any row is written.
*   **Focused tests**: `python -m pytest test/test_worksheet.py
    test/test_import_worksheet_dialog.py test/test_pdf_merge_dedup.py
    test/test_pdf_import_ids.py test/test_pdf_import_rejections.py
    test/test_p1_import_correctness.py test/test_import_identity_hardening.py -q`
*   **Gate 1**: `python -m pytest test -q --ignore=test/ui` (green, exit 0).
*   **Gate 2**: `python -m pytest test/ui -q` (green, exit 0).
*   **Manual checks**: a good statement posts only accepted rows; a rejected
    date cannot be posted; cancel leaves the ledger unchanged; a known shortfall
    blocks “Accept all ready”; duplicate rows are unchecked; the summary still
    reports what was posted.
*   **Rollback**: revert the touched files; no schema or data migration.



