# Stage 6 — Comprehension Report

**Target:** `docs/designs/prewrite_import_worksheet.md` (lines 1–447, read alone, no other files).

## Paraphrase of Feature Specification

### What this proposes

The document proposes splitting the PDF-import flow at a new seam called the **pre-write worksheet**. Today one worker parses a PDF statement and posts its rows to the ledger in the same pass; the change would run parsing first in a worker that writes nothing, produce an in-memory `WorksheetData` object (staged rows with fingerprint ids, validation states, duplicate suggestions, parser diagnostics, and a line census), show that data in a modal review dialog, and only then post the user-accepted rows through a single posting function and worker. The dialog would show counts (found / rejected / need-a-check / duplicates), a census line, and a table with checkbox, date, description, account/category, amount and state, with per-row Edit and Drop actions and Accept selected / Accept all ready / Cancel buttons. Alongside it, the design adds an append-only JSON-lines run log under the owner-only state directory, and explicitly excludes schema changes, model calls, new dependencies, and changes to OFX/QFX or CSV imports. The one intentional behaviour change is that a date the parser cannot normalise becomes a rejected row instead of silently becoming today. Seven alternatives are rejected (post-write warnings, a staging table, reusing the post-write Review queue, posting on the GUI thread, keeping one worker alive across the dialog, reusing the CSV column-mapping dialog, and keeping `PDFImportThread` as the application path with a review callback).

### How the existing system works, per this document

`PDFImportThread.run()` parses a PDF statement, attaches fingerprint ids, partitions duplicate suggestions, and calls `record_transaction` in one pass, while the user sees a progress dialog and afterwards a summary of what was skipped or merged; edit and void therefore operate after the fact against an append-only history. The parser already collects diagnostics named `skipped_lines`, `balance_mismatches` and `unverified_count`, but these are only displayed in the post-import summary and cannot prevent a row from posting. A prior change referred to only as "Slice 0" introduced an injectable row source and span types, and the document says the seam is ready but PDF import still posts from inside the worker. The application also has a post-write "Simple Review queue", and runs in "Pro" and "Simple" presentations, neither of which is otherwise described.

The document's own description of the current state is: "CogniFinance currently parses a PDF statement and posts its rows in the same worker loop." (lines 11–12) and "`skipped_lines`, `balance_mismatches` and `unverified_count` are collected but shown only in a summary after the import; they cannot stop a row from posting." (lines 34–36).

## Paraphrase of Detailed Implementation Plan

### What this proposes

The plan creates a new Qt-free `worksheet.py` containing `StagedRow`, `WorksheetData`, `prepare_worksheet` (read each file's bytes for the hash, call the row source, attach ids, run `extract_suggested_matches`, classify rows, build the census, write nothing), `validate_row` (rejected / needs_check / duplicate / ready rules), and `post_worksheet_rows` as the only writer, which posts accepted rows in file order, recomputes fingerprints for edited rows, calls `record_transaction`, records statement balances, runs merchant learning, appends the run-log line, and returns a `PostSummary`. It also creates a PyQt6 `import_worksheet_dialog.py` with `WorksheetRowEditDialog` and `ImportWorksheetDialog` (header, census line, table, Edit/Drop, Accept selected / Accept all ready / Cancel, `accepted_keys()`, an acknowledgement checkbox for census shortfall, and `set_dark_mode`). `pdf_import.py` gains `PdfWorksheetThread` and `PdfPostThread` and keeps `PDFImportThread` as a compatibility composition, `import_manager.start_pdf_import` orchestrates parse → dialog → post and reuses `_on_pdf_finished`, `parser_integration.parse_statement_to_transactions` gains optional census keys, `config.py` gains `IMPORT_RUN_LOG_PATH`, and `Changelog.md` gets an entry. Two new test files are specified, six named existing PDF/import test suites must still pass, and verification is a start-up check, a focused pytest command, two full-suite gates, manual checks and a revert-only rollback.

### How the existing system works, per this document

The detailed half treats the existing codebase as a set of named touch points rather than describing it: `PDFImportThread`, `record_transaction`, `extract_suggested_matches`, `lines_for_posting`, `normalize_statement_date`, `_on_pdf_finished`, `_refuse_second_import`, `STATE_DIR` with its `ensure_directories`-created owner-only permissions, and existing suites such as `test_pdf_merge_dedup.py` and `test_import_identity_hardening.py`. No signatures or locations are given for these; the plan assumes their behaviour. It also says `rows_on_document` is `None` for the current parsers, so in this slice the census shortfall cannot arise from a real parser, only from a fake row source in tests.

## Findings

### Blockers

**B1 — The row-source seam is never defined, although everything new is built on it.**
- **Severity:** Blocker
- **Affected scope:** `worksheet.py`, `import_manager.py` wiring, both new test files; lines 42–43, 118–124, 217–218, 304–307, 402.
- **Evidence:** "Slice 0 introduced the injectable row source and span types" (42–43); "`prepare_worksheet(files, ledger, bank, statement_type, row_source) -> WorksheetData`" (122); "for each file, read the bytes for the file hash, call `row_source.parse(...)`" (305–306); "prepare on a fake row source produces no ledger writes" (218).
- **Discrepancy / rationale:** A fresh reader cannot tell what a row source is (class, callable, module), what arguments `parse` takes (the literal `...` elides them), what "rows + diagnostics" means as objects, what `bank` and `statement_type` are, what `SourceSpan` contains or is used for (no dialog column, action, or posting step consumes it), or how `start_pdf_import` obtains a row source in production. "Slice 0" is named but not linked and appears nowhere else. The central seam of the feature and of the new tests is therefore undiscoverable from the document alone; the implementer must read other code or invent an interface.
- **Required clarification:** Inline the row-source protocol: method name, parameter list, return type, the shape of rows and diagnostics, how census keys reach `prepare_worksheet`, who constructs the production row source and with which arguments, and the definition/purpose of `SourceSpan`, `bank` and `statement_type`, or link to a document defining them.

**B2 — Accepted-row identity, `row_key`, and the path by which edits reach the poster are undefined.**
- **Severity:** Blocker
- **Affected scope:** `StagedRow`, `accepted_keys`, `post_worksheet_rows`, `ImportWorksheetDialog.accepted_keys()`; lines 118, 190–192, 315–317, 336–339.
- **Evidence:** "`StagedRow`: file, stable `row_key`, the existing import-line dict, the computed `imported_id`, `state`, `reasons`, and an optional `SourceSpan`" (118–119); "Accepted keys are content-stable within the run; the dialog cannot rename a key. If a row is edited, its fingerprint is recomputed from the edited values before posting, and the old suggestion is discarded." (190–192); "`post_worksheet_rows(data, accepted_keys, ledger, progress=None, cancel=None) -> PostSummary` … recomputes the fingerprint if a row was edited" (315–317).
- **Discrepancy / rationale:** The document never says how `row_key` is derived or that it is unique when a file contains two identical rows (same date, description and amount), nor whether `accepted_keys` are `row_key` values or `imported_id` values. More seriously, it never says how edited values travel from the dialog to `post_worksheet_rows`: the signature passes only `data` and keys, so either the dialog mutates `WorksheetData.rows` in place or an alternative transport is implied, and "if a row was edited" presupposes an edit indicator that no type declares. Two new modules and their tests must agree on this contract, and the document does not state it.
- **Required clarification:** Define `row_key` derivation and uniqueness (including duplicate rows), the element type of `accepted_keys`, whether the dialog mutates `WorksheetData.rows` in place (keeping `row_key` fixed while replacing `tx`), and how `post_worksheet_rows` detects that a row was edited.

### Majors

**M1 — The run log's fields cannot be derived from the documented `PostSummary`.**
- **Severity:** Major
- **Affected scope:** `post_worksheet_rows`, run-log format; lines 173–181, 318–321, 407–409.
- **Evidence:** "returns `PostSummary(imported, rejected, suggested_matches, errors, cancelled)`" (320); the log line must contain "`timestamp`, `app_version`, `source` (`deterministic` or a future producer id), `files` (file name and SHA-256), `rows_parsed`, `rows_unreadable`, `rows_on_document`, `accepted`, `posted`, `rejected`, `skipped`, `suggested_matches`, `cancelled`, `duration_ms`, and `ledger_counts` before/after" (175–179).
- **Discrepancy / rationale:** `PostSummary` has no `skipped`, `accepted`, `posted`, `ledger_counts`, `duration_ms`, `source`, or file hashes. No definition is given for `skipped` or `ledger_counts` (counts of what, measured around what operation), no parameter supplies `source` to any function, and "duration" has no defined start or end (parse only? post only? including time the dialog was open?). It is also not stated whether `PostSummary` is new in `worksheet.py` or existing in `pdf_import.py`.
- **Required clarification:** Define every log field's value and source, state what `duration_ms` spans and where `source` comes from, and declare where `PostSummary` is defined and whether the log is assembled from `PostSummary` plus `WorksheetData`.

**M2 — "One line per import", "after a post finishes", and "per completed post" are three different triggers.**
- **Severity:** Major
- **Affected scope:** Run log trigger; lines 62, 173, 210–212, 357–359, 407.
- **Evidence:** "one JSON line per import" (62); "After a post finishes, append one JSON line" (173); "exactly one run-log line per completed post" (407); "Cancel during parse: thread stops between files; no dialog, no writes." (210).
- **Discrepancy / rationale:** A parse-cancelled import emits no log if the trigger is "after a post finishes", contradicting "one JSON line per import"; a cancelled post is not a completed post, yet the log has a `cancelled` field suggesting cancelled posts are logged; and the compatibility `PDFImportThread` also calls `post_worksheet_rows`, so direct-call tests/imports would append to the real user-data log unless deliberately handled. The implementer must guess which outcomes log and whether the wrapper logs.
- **Required clarification:** Enumerate the outcomes that write a log line (completed, post cancelled/partial, parse cancelled, parse error) and state whether posts made through the compatibility wrapper write the log.

**M3 — Validation contract leaves where inputs live, precedence, and reason format undefined.**
- **Severity:** Major
- **Affected scope:** `validate_row`, `StagedRow`, `PdfPostThread` re-check; lines 131–134, 309–314, 321.
- **Evidence:** "`rejected`: unparseable date or amount, or a missing required field." (131); "`needs_check`: the parser's `balance_check` is `unverified` or `mismatch`" (133–134); "`validate_row(tx, ledger, diagnostics) -> (state, reasons)`" (309) with "needs_check when `balance_check` is `unverified` or `mismatch`" (312).
- **Discrepancy / rationale:** The reader cannot tell whether `balance_check` is a key inside the "existing import-line dict" or a field of `diagnostics`, nor how it relates to the statement-level diagnostics `balance_mismatches` / `unverified_count` mentioned earlier. The ordered list implies precedence but never states what happens when a row is both a suggested duplicate and `needs_check`/rejected; the plural `reasons` has no element type (enum codes or display strings); "missing required field" narrows to "a missing description" in the detailed plan, leaving category/account and amount-format/zero/negative amounts unspecified; and "a `lines_for_posting` ValueError (for example no FX rate)" names an unlocated helper. Finally, "re-checks each accepted row is still valid before writing" (321) does not say whether a failed re-check counts as `rejected`, becomes an `error`, or aborts the post.
- **Required clarification:** Define the relevant `tx` fields and where `balance_check` lives, state precedence and whether multiple reasons can coexist and in what representation, specify required fields and amount/date acceptance rules, and state the poster's behaviour on re-check failure.

**M4 — "Skipped" is used for three different things, and "dropped" is not a defined state.**
- **Severity:** Major
- **Affected scope:** Goals, dialog summary, validation states, Drop action, run log; lines 52–53, 130, 141–142, 147, 177, 343.
- **Evidence:** "counts for rows found, rows rejected, rows skipped, and duplicate suggestions" (52–53); "Validation states: `ready`, `needs_check`, `rejected`, `duplicate`." (130); "header summary (`N rows found · M rejected · K need a check · D duplicates`)" (141–142); "Drop unchecks and marks the row dropped for this import only." (147).
- **Discrepancy / rationale:** The goal promises a "rows skipped" count; the dialog header that the detailed plan specifies has no skipped count (it counts "need a check" instead) while the run log has a `skipped` field. Parser-skipped lines are separately described as "unreadable", and the only row-level skip is Drop, whose `dropped` marker is not one of the four validation states and is not mentioned in the detailed plan at all. It is also unclear whether the header's "D duplicates" counts rows or suggested-match pairs.
- **Required clarification:** Define each count in the goal, dialog header, census and log, state whether Drop is a fifth state or an exclusion flag on a row, whether dropped rows remain visible and counted, and the unit of the duplicate count.

**M5 — Checkbox defaults, the rejected-row rule, "Accept all ready" scope, and the acknowledgement checkbox are inconsistent or unstated.**
- **Severity:** Major
- **Affected scope:** `ImportWorksheetDialog`; lines 76, 144, 148–149, 198–199, 340–342.
- **Evidence:** "Accept is disabled while any included row is rejected." (148); "Rejected rows cannot be checked" (340); "Duplicate rows are unchecked by default" (343, feature line 136); "“Accept all ready” is disabled when the census has a known shortfall until an explicit acknowledgement checkbox is ticked" (340–342); "no bulk apply without a count" (76).
- **Discrepancy / rationale:** Default selection for `ready` and `needs_check` rows is never stated (only duplicates are said to be unchecked). The two halves give conflicting mechanisms for rejected rows: if rejected rows cannot be checked, no "included row" can ever be rejected, so the feature half's "Accept is disabled while any included row is rejected" is dead. The label "Accept all ready" collides with the state name `ready`, leaving it unclear whether it includes `needs_check` rows and user-checked duplicates. It is unclear whether the acknowledgement checkbox gates only "Accept all ready" or also "Accept selected", and "no bulk apply without a count" could mean either "the count must be displayed" or "the user must confirm a count", which the dialog description does not resolve.
- **Required clarification:** State default-checked rows per state, which rows each accept button includes, which of the rejected-row rules is authoritative, what the acknowledgement unblocks, and what "without a count" means concretely.

**M6 — Drop has no defined data representation.**
- **Severity:** Major
- **Affected scope:** `StagedRow`, `ImportWorksheetDialog`, `accepted_keys()`, staging/identity; lines 130, 147, 200–202, 336–339.
- **Evidence:** "Drop unchecks and marks the row dropped for this import only." (147); the state list contains only "`ready`, `needs_check`, `rejected`, `duplicate`" (130); "`accepted_keys()`" is listed with no further semantics (339).
- **Discrepancy / rationale:** There is no `dropped` state, flag, or reason in `StagedRow`, and no statement of whether dropped rows stay visible, can be re-checked/undone, or are omitted from `accepted_keys()`. Since unchecking already excludes a row, the reader cannot tell what extra observable behaviour "marks the row dropped" produces (a label, a count, a reason, persistence into the run log's `skipped`?).
- **Required clarification:** Specify how a drop is recorded on `StagedRow`, how it is displayed, whether it can be undone, whether dropped rows appear in any count or log field, and that `accepted_keys()` excludes them.

**M7 — The feature half leaves the `PDFImportThread` decision open as a condition, while the detailed plan mandates one side and the test plan says "or".**
- **Severity:** Major
- **Affected scope:** `pdf_import.py`, existing test suites; lines 111–113, 157–161, 223–225, 357–362, 424–426.
- **Evidence:** "Keep `PDFImportThread` as a compatibility wrapper that runs prepare + post-all-ready for tests/existing callers, or update the existing tests to the new split and delete the old class. The design chooses the second if the wrapper would duplicate the posting path; the implementer must not introduce a second writer." (157–161); "Keep `PDFImportThread` only as a compatibility composition: it runs `prepare_worksheet` then `post_worksheet_rows` for all ready rows, so existing direct-call tests keep their assertions" (357–360); "must still pass through the compatibility wrapper or the new split" (424–426).
- **Discrepancy / rationale:** The feature half's condition ("if the wrapper would duplicate the posting path") has no answer stated in the document, so a reader cannot tell whether the old class survives or is deleted. The detailed plan resolves it one way (keep as composition), but the test section still offers "or the new split", so the implementer cannot tell whether six existing suites are to be edited or left untouched. The two halves also differ on whether `PDFImportThread`'s posting loop is removed (361–362) or whether the tests are updated to a new split.
- **Required clarification:** Choose one outcome and state it once: either keep the composition wrapper (and specify exactly which existing tests remain unchanged) or delete the class and list every existing test to migrate, plus confirm that "remove the now-duplicated posting loop" is consistent with whichever choice is made.

**M8 — The census-shortfall feature is unreachable in production, and the census producer is ambiguous.**
- **Severity:** Major
- **Affected scope:** Goals, census and honesty, `prepare_worksheet`, `parser_integration.py`, dialog, tests; lines 54–55, 169–171, 196–200, 322–324, 381–383, 402–409.
- **Evidence:** "Require a **line census** when the parser can supply it: rows on the document, rows parsed, rows unreadable. A shortfall is visible and blocks "post all" until acknowledged." (54–55); "The deterministic parsers set `rows_parsed` and `rows_unreadable` from what they know; `rows_on_document` is None when the document does not expose a trustworthy total." (169–170); "`rows_on_document` None for the current parsers" (383); "prepare on a fake row source produces no ledger writes; states/reasons; date rejection; census shortfall" (217–218).
- **Discrepancy / rationale:** If `parser_integration` always sets `rows_on_document` to `None`, no production path can compute a shortfall, so the feature's central safety property is dormant and the dialog will always report "unknown". Yet the goals and tests treat shortfall as built behaviour, and the test plan expects a shortfall from a fake row source even though the document says the census comes from parser diagnostics, not from the row source. The reader also cannot tell who computes `rows_on_document` in `WorksheetData.census` (does `prepare_worksheet` copy it from diagnostics, or does the row source return it?), how the dialog distinguishes "unknown" from a known zero, or what happens if `rows_parsed + rows_unreadable` exceeds `rows_on_document` (the only rule given is "is short").
- **Required clarification:** State whether any current parser is expected to set a trustworthy `rows_on_document` in this slice or whether the shortfall is explicitly dormant; state which component produces the census dict and how a fake row source supplies a total in tests; define the unknown/zero/excess cases.

**M9 — Project-specific terms are used without definition or link.**
- **Severity:** Major
- **Affected scope:** Throughout; lines 65, 80, 150, 187–189, 213, 250, 270, 344, 396–397, 432.
- **Evidence:** "Keep the import flow working for both Pro and Simple presentations." (65); "No change to the Simple Review queue; it remains the post-write verification surface." (80); "The model-independent identity rule from the local AI brief continues to hold: the model never touches the fingerprint." (187–189); "The ledger batch owner is the posting thread; parsing opens no write batch." (213); "`set_dark_mode` applies the Simple/Pro theme passed by the caller" (344).
- **Discrepancy / rationale:** A reader new to the project cannot tell what Pro and Simple are (modes? tiers? separate windows?), what the "Simple Review queue" is, where the "local AI brief" lives, or what a "ledger batch owner" or "write batch" is and what mechanism enforces the claimed single-writer property. "APP_VERSION" and "version header" (396–397) are likewise assumed. These are project-specific and none is defined inline or linked.
- **Required clarification:** Add a one-line definition or a link for each: Pro/Simple presentation, Simple Review queue, local AI brief, ledger batch owner/write batch, and the version-header convention.

**M10 — Existing helpers and side-effects are named but not located or described.**
- **Severity:** Major
- **Affected scope:** `worksheet.py`, `import_manager.py`, `parser_integration.py`; lines 118, 122–123, 126–129, 132, 166, 304–306, 325, 361, 371, 374.
- **Evidence:** "the existing import-line dict" (118); "attaches ids with the existing helper" (122–123); "`record_transaction`" (106, 127, 318); "`extract_suggested_matches`" (307); "a `lines_for_posting` ValueError" (311); "`normalize_statement_date` returning None" (325); "reuse the existing `_on_pdf_finished` summary and suggested-matches dialog" (370–371); "Keep `_refuse_second_import`" (374).
- **Discrepancy / rationale:** None of these is given a module location, signature, return shape, or semantics; "statement balances" and "merchant learning" are also named without describing what they write or read. The document states requirements that depend on their behaviour (e.g. "the existing fingerprint ids"), which a fresh reader cannot verify. The implementer must open unrelated files to fill in every call site of two new modules.
- **Required clarification:** For each helper the new code calls, give a one-line contract (module, inputs, outputs/side effects, exceptions), especially `record_transaction`, `extract_suggested_matches`, `lines_for_posting`, `normalize_statement_date`, the id-attaching helper, and `_on_pdf_finished`; describe what "records statement balances" and "runs merchant learning" actually do.

**M11 — Multi-file behaviour, including census aggregation and per-file failure, is unspecified.**
- **Severity:** Major
- **Affected scope:** `prepare_worksheet`, census contract, `PdfWorksheetThread`, error handling; lines 88–95, 206–212, 304–307, 322–324.
- **Evidence:** "files" (88–96, 303); "for each file, read the bytes for the file hash, call `row_source.parse(...)`" (305–306); "`census` contract: `rows_parsed`, `rows_unreadable`, `rows_on_document` (None when unknown), and `shortfall`" (322–324); "Parse failure: `PdfWorksheetThread.error_signal` reaches the existing import error handler; no dialog, no writes." (206–207).
- **Discrepancy / rationale:** The census is a single dict but is built from plural files; the document does not say whether counts sum across files, are per file, or whether a shortfall is judged per file or on the total. It also does not say what happens when one file fails while others parse (abort the whole import, or mark that file's rows unreadable?), whether duplicate matching runs within a file or across files, or how per-file rows appear in the dialog ordering.
- **Required clarification:** State census aggregation across files, per-file error semantics, cross-file duplicate detection, and how files are ordered/presented.

**M12 — Duplicate handling after an edit, and what posting an included duplicate actually does, are left open.**
- **Severity:** Major
- **Affected scope:** Staging and identity, `post_worksheet_rows`, `PostSummary`; lines 135–136, 190–192, 315–320.
- **Evidence:** "`duplicate`: a suggested match exists; default unselected, user may include it." (135–136); "If a row is edited, its fingerprint is recomputed from the edited values before posting, and the old suggestion is discarded." (190–192); `PostSummary(..., suggested_matches, ...)` (320).
- **Discrepancy / rationale:** "The old suggestion is discarded" does not say whether an edited row is re-checked against the ledger (so editing a row into a match bypasses the duplicate warning) or whether it simply becomes `ready`. Separately, the design lets the user include a duplicate, yet never says what the unchanged `record_transaction` / fingerprint rule does when an incoming fingerprint matches an existing ledger row (write a second row, reject it, or merge) — so the reader cannot tell whether "user may include it" can succeed. It is also unclear why suggested matches remain in `PostSummary` after rows are posted and whether the existing suggested-matches dialog still means anything then.
- **Required clarification:** State whether edits trigger re-validation for duplicates, describe the ledger's behaviour for a fingerprint that already exists when a duplicate is deliberately included, and define the meaning of `PostSummary.suggested_matches` after posting.

### Nits

**N1 — Run-log path is stated two ways, and "logged" has no sink.**
- **Severity:** Nit
- **Evidence:** "append one JSON line to `config.STATE_DIR / "import_runs.jsonl"`" (173–174) versus "Add `IMPORT_RUN_LOG_PATH = STATE_DIR / "import_runs.jsonl"`" (388–389); "A log write failure is caught and logged" (180).
- **Required clarification:** State that `worksheet.py` appends to `config.IMPORT_RUN_LOG_PATH` and name the logger used for swallowed failures.

**N2 — Zero-row dialog wording differs between halves ("offers Cancel" vs "only Cancel").**
- **Severity:** Nit
- **Evidence:** "it shows the unreadable count and offers Cancel" (201–202) versus "zero parsed rows show the unreadable count and only Cancel" (342).
- **Required clarification:** Specify the zero-row path end to end (controls shown/disabled, whether the dialog opens at all, what `import_manager` does next).

**N3 — `progress` and `cancel` callback contract for the Qt-free functions is unspecified.**
- **Severity:** Nit
- **Evidence:** "`prepare_worksheet(files, ledger, bank, statement_type, row_source, progress=None, cancel=None)`" (304); "with `progress_signal`, `finished_signal` (carrying `WorksheetData`), `error_signal`, and cancellation" (351–356).
- **Required clarification:** Define the callback signatures and the cancelled-thread signalling.

**N4 — `set_dark_mode` is introduced only in passing.**
- **Severity:** Nit
- **Evidence:** "`set_dark_mode` applies the Simple/Pro theme passed by the caller; the dialog is presentation-neutral." (344–345).
- **Required clarification:** Say whether it is a method on `ImportWorksheetDialog`, its parameter type, and that it is new or existing.

**N5 — "account/category" may be one field or two, and "category account" is a third name.**
- **Severity:** Nit
- **Evidence:** table columns "(checkbox, date, description, account/category, amount, state)" (337–338); "`WorksheetRowEditDialog(parent, row, ledger)`: date text, description, amount text, category account" (333–334); goals say "account/category" (52).
- **Required clarification:** Name the actual fields, their relationship, and which are editable in the row editor.

**N6 — `rows_unreadable` is defined as the count of skipped lines, though skipped lines may not be rows.**
- **Severity:** Nit
- **Evidence:** "`rows_unreadable` from skipped lines" (382–383); existing diagnostics are "`skipped_lines`" (34–35).
- **Required clarification:** Define which skipped lines count as unreadable rows, or state that the two are intentionally identical and how non-row lines are excluded.

**N7 — Verification coverage omits several behaviours the design treats as central.**
- **Severity:** Nit
- **Evidence:** manual checks list "a good statement posts only accepted rows; a rejected date cannot be posted; cancel leaves the ledger unchanged; a known shortfall blocks “Accept all ready”; duplicate rows are unchecked; the summary still reports what was posted" (440–443); focused suite list (434–437) omits `test_p1_7_concurrency_hardening.py` though it is listed as needing to pass (422–425).
- **Required clarification:** Add those checks and name where the `parser_integration` census keys are tested.
