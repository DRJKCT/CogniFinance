# Stage 9 — Implementation Readiness Test (Consolidated)

**Target:** `docs/designs/prewrite_import_worksheet.md`, lines 1100–1288
(Detailed Implementation Plan), read against the feature half (1–1099), the
implementation-readiness standard, and the repository.
**Reviewers:** implementation readiness, codebase details, style.
**Mode:** read-only.

**Verdict: not ready.** The plan is directionally accurate about the files and
symbols it names, and the feature half's contracts are mostly carried through.
It is not yet executable on the first attempt: the file boundary is incomplete,
the edit-field contract contradicts itself, the parser census test asserts a
field the parser never produces, the outcome ordering contradicts the outcome
definitions, and three pinned gate tests depend on behaviours the plan never
specifies (`exc_info` logging, wrapper cancel wiring, `tx["file_key"]`).

---

## Blockers

### B1 — Test file boundary: item 17 names no paths for ~15 new tests
**Reviewers:** all three.

Item 17 is a heading ("Existing tests (Modify where named)"), not a path. No
repository-relative path is given for the app-path tests (prepare → dialog →
post order, Close writes nothing, all-`Possible match` re-import, declined-match
counts and second worker, all-`Already imported` Done, all-`Needs a check` Done,
zero-row Close outcomes, `_on_pdf_error`, `shutdown()` during review, zero-post
summary copy, declined-match refusal), the `not_posted` detail test, the bad-date
rejection test, the `unverified_count` summary test, or the run-log sandbox
assertion. `test/test_pdf_rejection_detail.py` is named as a suite whose
assertions must hold but is absent from item 17 and the focused command. The
focused command also omits `test_parsers.py`, `test_core_finance.py`,
`test_parser_integration.py` (they touch `normalize_statement_date` and the
Tangerine result dict).

**Required change:** add explicit path entries: `test/test_import_manager_pdf_worksheet.py`
(Create — app-path tests, `not_posted` detail, bad-date/`unverified_count`
summary tests, zero-row/outcome tests), `test/test_p1_7_concurrency_hardening.py`
(Modify — patch `import_manager.PdfWorksheetThread`/`PdfPostThread`, dialog-open
session, `shutdown()`), `test/test_pdf_rejection_detail.py` (keep its
`rejected_by_ledger` assertions; add the `not_posted` case), and add the four
missing suites to the focused command.

### B2 — Per-file parse failure must still log a traceback (pinned `exc_info` assertion)
**Reviewers:** implementation readiness (M9), codebase details (B1).

`test/test_p1_import_correctness.py:250–258` runs with
`caplog.at_level(logging.ERROR, logger="pdf_import")` and asserts
`any(record.exc_info for record in caplog.records)`. Today the traceback comes
from the outer `except` in the old posting loop (`pdf_import.py:311–313`,
`logger.exception(...)`). The new design catches the per-file failure inside
`prepare_worksheet`, records `FileRecord.error`, and says nothing about logging;
an implementation following the plan produces no `exc_info` record and Gate 1
goes red.

**Required change:** state in `worksheet.prepare_worksheet` (item 2, and item 5
for the wrapper) that the per-file `except` calls `logger.exception("PDF Import:
%s failed: %s", file_name, error)` at ERROR level before recording
`FileRecord.error`; the wrapper does not log a second time. Name the logger
(`worksheet` or `pdf_import`; both reach `caplog`).

### B3 — `validate_after_edit` cannot apply the coverage rules; `mismatch` × `oracle == "none"` precedence unstated
**Reviewer:** implementation readiness (B2).

`validate_after_edit(tx, ledger) -> (state, reasons)` and
`WorksheetRowEditDialog(parent, row, ledger, ...)` receive no file, but the
state depends on `FileRecord.oracle` (on `WorksheetData.files`). A Tangerine bank
file with `opening_balance is None` has rows 2+ with `balance_check == "ok"` or
`"mismatch"`; prepare would call the `ok` row `Unverified` (no oracle), while
`validate_after_edit` without the file would call it `Ready`. A `mismatch` row in
an `oracle == "none"` file matches both `Needs a check` and `Unverified`.

**Required change:** give the edit path the file context and state one
precedence: `validate_after_edit(tx, ledger, file=None)`: row rules first (date,
amount, description, preflight) → `Cannot post`; else `Needs a check` if
`tx["balance_check"] == "mismatch"`; else `Ready` iff `file.oracle ==
"balance_chain"` and `tx["balance_check"] == "ok"`; else `Unverified`. Mirror it
in prepare and add both cases to the `test_worksheet.py` state matrix.

### B4 — Parser census test asserts `shortfall`, which the parser never produces; the oracle seam is unspecified
**Reviewers:** implementation readiness (B3), codebase details (M5), style (N8).

Item 16 says `test_parser_census.py` asserts "clean fixture `shortfall == 0`" and
"shortfall from a lost date-anchored row", but the parser diagnostics gain only
`rows_on_document` and `oracle`; `shortfall` is a `FileRecord` field computed in
`prepare_worksheet` (`max(0, on_document - rows_parsed)`). No test in the tree
calls `parse_statement_to_transactions` (it opens a real PDF with
`pdfplumber.open`); existing parser tests drive the pure
`_parse_tangerine_bank_statement_full(text)` with strings.

**Required change:** state (a) `_parse_tangerine_bank_statement_full` returns
`rows_on_document` in its result dict; (b) `parse_statement_to_transactions`
copies it into diagnostics and sets `oracle = "balance_chain" if opening_balance
is not None else "none"`, and its docstring is updated; (c) `test_parser_census.py`
calls the pure parser (and a monkeypatched `pdfplumber.open` stub, or a
diagnostics-assembly helper) and computes `shortfall = max(0, rows_on_document -
len(rows))` itself, or drives `prepare_worksheet` with a fake source for
`FileRecord.shortfall`.

### B5 — `_complete_pdf_summary` outcome ordering contradicts the outcome definitions
**Reviewer:** implementation readiness (B4).

The plan's order is `cancelled → cancelled_during_post; final posted > 0 →
posted; D > 0 → duplicates_only; accepted == 0 → nothing_to_post; else
post_failed`. A run with accepted > 0, all refused at post time, and D > 0
matches the D > 0 branch and logs `duplicates_only` although `accepted > 0`.
The definition says `post_failed` is accepted > 0 and final posted == 0.

**Required change:** order as: cancelled → `cancelled_during_post`; final
posted > 0 → `posted`; accepted > 0 → `post_failed`; D > 0 → `duplicates_only`;
else `nothing_to_post` (accepted is the merged summary's `accepted` = worksheet
batch count). Add an app-path test for the refused + D > 0 case.

### B6 — Edit-field contract contradicts itself (date formats; amount sign/messages)
**Reviewers:** style (B2), codebase details (M7).

- Date: the copy says `Date (YYYY-MM-DD)` and `"Enter a date as YYYY-MM-DD."`,
  while the plan reuses `normalize_statement_date`, which also accepts
  `Jan 5` (resolved to the current year), `05-Jan-2026`, etc. A year-less edit
  would post a different date than typed while the id stays frozen at prepare.
- Amount: rows are signed (`parser_integration.py:481`), `simple_inputs.parse_amount`
  is positive-only and raises its own messages (`"Amount must be a number."`,
  `"Amount must be more than zero."`), and the mandated copy is `"Enter an
  amount like 20.00."` with a `row_signed_amount` display helper. Nothing says
  whether the field holds the magnitude or the signed value, or that
  `parse_amount`'s message is replaced.

**Required change:** decide in item 4 and "Identity and edits": (a) date field is
strict `%Y-%m-%d` via `datetime.strptime`, or accepts `normalize_statement_date`
with matching label/error copy and the year-less consequence recorded; (b) the
Amount field holds a positive magnitude, the row's sign/direction is preserved
when lines are rebuilt, `parse_amount`'s `ValueError` is shown as `"Enter an
amount like 20.00."`; cover both in the dialog test.

### B7 — Wrapper must wire `_cancelled` and progress into the new functions; otherwise a pinned cancel test posts all rows
**Reviewer:** codebase details (M1).

`test/test_p1_7_concurrency_hardening.py:602–626` drives a real
`PDFImportThread` with 30 rows and a slow `record_transaction`, calls
`manager.shutdown()`, and asserts `1 <= len(transactions) < 30` and
`thread._cancelled is True`. All 30 rows finish in ~0.6 s, so only the loop
observing `_cancelled` between rows makes the test pass. The new writer takes
`cancel` as an injected callable; "retain `_cancelled`" is surface only.

**Required change:** state in item 5 that the wrapper passes
`cancel=lambda: self._cancelled` (and `progress=` mapped to
`progress_signal.emit(int(fraction * 100), message)`) to both
`prepare_worksheet` and `post_worksheet_rows`; session/post workers connect their
own cancel flags the same way.

### B8 — `tx["file_key"]` must survive in `attach_statement_ids` (pinned identity test and legacy fallback)
**Reviewer:** codebase details (M2).

`_attach_statement_ids` sets `tx["file_key"] = file_key` (`pdf_import.py:128–132`);
`test/test_import_identity_hardening.py:124–125` asserts
`matches[0]["parsed_tx"]["file_key"] == sha256[:16]`, and
`_process_rejected_matches` reads `tx.get("file_key")` for the `rejected::` id.
The plan's item 1 and the design's identity recipe never mention `file_key`.

**Required change:** add to item 1: `attach_statement_ids` also sets
`tx["file_key"] = file_key` (kept verbatim) for every row, including
`Cannot post` rows.

### B9 — `StagedRow.match` / `suggested_matches` lose `date_diff_days`, `merchant_similarity` and the legacy `file` key
**Reviewer:** codebase details (M3).

The matcher returns six keys: `parsed_tx`, `pending_id`, `tier`,
`date_diff_days`, `merchant_similarity`, `match_type`. The design describes
`match` as four of them; `SuggestedMatchesDialog` reads `tier`, `date_diff_days`
and `merchant_similarity` for its tooltips (missing keys silently show "0 days"
and "0%"). The old wrapper adds `"file": file_name` to each suggestion.

**Required change:** state that `StagedRow.match` and
`build_review_dict`'s `suggested_matches` carry the matcher entry as returned
(all six keys); the legacy wrapper adds `"file": row.file_name` to each
suggestion.

### B10 — `rows_on_document` and `oracle` computation seam, plus the oracle count predicate
**Reviewers:** codebase details (M4), implementation readiness (M5).

The oracle's transaction amount must be selected the way the parser does:
`amounts[-2]` (the second-to-last match; the last is the balance), then
`clean_amount(...) != 0`; the parser's `amounts` come from the text after the
date, and skip keywords are checked before the date anchor
(`parser_integration.py:413–414`). The design says "first amount", so a line with
three amount-shaped tokens can be counted while the parser drops it → phantom
shortfall with `lines_skipped == 0`; and a real row whose description contains a
skip keyword (e.g. "Tangerine", "Total") is dropped silently while the oracle
counts it.

**Required change:** pin the count predicate (start-anchored date match, ≥2
amount matches in the rest, `amounts[-2]` non-zero) and decide the skip-keyword
interaction: either count after the keyword filter (no phantom shortfall;
silently dropped rows stay invisible) or count before it **and** append
keyword-skipped date-anchored lines to `skipped_lines` so the shortfall is
attributable. Record the choice in item 7, the census section, Risks and the
census test.

---

## Majors

- **M1 — Cancelled worksheet post must skip the merge dialog.** Feature half
  says the merge dialog is skipped when the post is cancelled; the plan's
  `_on_pdf_finished` runs merges/declined post unconditionally. State the gate
  and `session["outcome"]` consumption; add the test.
- **M2 — Thread constructor signatures and call sites.** Give
  `PdfWorksheetThread(files, ledger, bank=None, statement_type="auto",
  row_source=None, parent=None)` and `PdfPostThread(data, accepted_keys, ledger,
  allow_possible_match=False, parent=None)`; fix the call sites
  (`PdfPostThread(data, accepted_keys, self.gl, ...)`).
- **M3 — Run-log `files`/`sha256` source.** Define `_log_files(session,
  data=None)`: from `data.files` when present, else `[{name: basename(path),
  sha256: None}]` from the session's selected paths; no hashing in the manager
  (or hash at log time with `sha256=None` on `OSError`). Use it at all three
  write sites.
- **M4 — Log-path import style and conftest targets.** `import_manager` currently
  imports no `config`. State `import config` + read `config.IMPORT_RUN_LOG_PATH`
  at write time, conftest patches `config.IMPORT_RUN_LOG_PATH` only; or by-value
  import with both `config.IMPORT_RUN_LOG_PATH` and
  `import_manager.IMPORT_RUN_LOG_PATH` patched. Drop the `STATE_DIR` clause
  (computed at import, not patched).
- **M5 — `_finish_pdf_session` is a plan-only method.** Define it in Components
  item 6 with its callers, or drop the name and say "extract the repeated
  clear-session/re-enable steps into a private helper".
- **M6 — Item 6 drops two of the three run-log write sites.** Name all three
  (`_complete_pdf_summary`, `_on_pdf_dialog_closed`, `_on_pdf_error`), the
  outcome each writes, and the imports (`build_run_record`,
  `append_import_run`, path constant).
- **M7 — `start_pdf_import` rewrite scope.** Keep the refuse check, file picker,
  seed-account creation (`Credit Card`, `Uncategorized Expense`, `Checking
  Account`) and button disable; replace only the worker/progress wiring.
- **M8 — `not_posted` dict shape and reason join.** State
  `{"file": file_name, "date": date_str or raw_date_text or "", "description":
  desc, "reason": "; ".join(reasons)}` for `Cannot post` rows; file-error entry
  as written; `legacy=True` appends `post.refused` first, then `not_posted`,
  unchanged.
- **M9 — Reason copy for amount/description failures.** Add exact strings, e.g.
  `f"Amount could not be read: {raw!r}"`, `"Amount must not be zero."`,
  `"Description is empty."`; state `normalize_amount` returns None for `None`,
  non-numeric text, `bool`, and non-finite values.
- **M10 — Mixed-oracle aggregate copy.** Define: aggregate coverage omitted when
  oracles differ (per-file blocks carry it) or the no-oracle sentence only when
  every file is `none`; aggregate census omitted when any `rows_on_document` is
  `None`, else the sum form; `lines_skipped` append uses the summed count.
- **M11 — Zero-post summary copy for direct callers and duplicates.** Decision
  18's leading sentence applies to every `_on_pdf_finished` call (session or
  not); the old `if duplicates: summary += "\n\nSkipped …"` append applies only
  when final posted > 0 (so CUJ 5 does not print the sentence twice); the box
  title follows Decision 18 in both paths; keep the existing "However, … N
  transaction(s) were rejected by the ledger" wording.
- **M12 — Review/Done must store the empty `PostSummary` in the session** before
  calling `_on_pdf_finished`; manager passes `is_dark=getattr(self.parent,
  "is_dark_mode", False)` to the dialog.
- **M13 — Edit handoff ownership.** State who calls `validate_after_edit`,
  assigns `row.tx`, `row.state`, `row.reasons`, `row.edited=True`, and recomputes
  the verdict/coverage/census labels; whether a `Cannot post` row edited to
  Ready becomes checked (CUJ 4 says "can be posted"); Amount field is magnitude
  with `parse_amount`'s error replaced.
- **M14 — Deterministic ordering tie-break** `(file_index, row_index)`.
- **M15 — Pipeline order stated once:** hash → normalise amounts → validate rows
  → attach ids to all rows → matcher on valid rows → states.
- **M16 — Drop semantics for non-postable states.** Disable Drop for every
  non-postable state, or state the restore path (dropping a `Cannot post` row is
  otherwise a one-way trip).
- **M17 — `_on_pdf_declined_finished` argument plumbing.** `finished_signal`
  carries only `PostSummary`; store `merged`/`merge_errors` on the session when
  the second thread starts.
- **M18 — `preflight_row` specifics.** Use
  `ledger.period_lock_violation(date_str, [line[0] for line in lines])`; unpack
  accounts with `line[0]` (3- and 4-tuples); catch `ValueError` from
  `lines_for_posting`; reason is the ledger message verbatim; a malformed `tx`
  cannot abort the whole prepare.
- **M19 — `build_run_record` `files` type/hashing owner** (see M3); state
  `[{name, sha256}]`.

## Nits

- Focused command: add `test/test_parsers.py`, `test/test_core_finance.py`,
  `test/test_parser_integration.py`, `test/test_pdf_rejection_detail.py`.
- `AGENTS.md`: two occurrences (lines 2 and 16).
- `tour_steps.py`: name the step `money.import` (Simple Money), quote the old
  sentence, do not touch the following OFX/QFX/CSV sentence.
- Item 4: "as in Components item 4 and 'Dialog layout and copy strings'"; scope
  "multi-line" to coverage/census labels; use the literal template or mark
  shorthand; fix CUJ 5's rendered example ("Review 2 possible duplicates").
- Item 5: split the two workers' sentences; add `finished_signal(imported,
  review)` and `review["error"]` semantics.
- Item 2: list the six constants; note `REJECTED` renders as "Cannot post".
- Item 3: "truncate to the newest `max_lines` lines".
- Item 6: restore the conditional and the `imported_id` → row-key mapping; split
  the bullet per method.
- `test_parser_census.py`: restore "lost to a skip".
- Items 13–17: restore qualifiers (`posted` includes declined-match posts;
  `accepted` stays 0; Drop disabled for `Possible match`; legacy and split keys
  and counts; mixed-oracle null).
- Spelling: `normalize_amount` (match the tree's `normalize_*`), or note the
  deliberate deviation; write "the progress dialog's `canceled` signal (Qt
  spelling)".
- Manual checks: per-CUJ bullets; "Ready (or Unverified, by the file's coverage)";
  name 900×600; add the interpreter note
  (`C:\Users\Jeremy\Project\.venv\Scripts\python.exe`).
- Changelog: say whether the `[Unreleased]` heading line changes or only a
  `**Pre-write import worksheet**` bold subsection is added; header literal
  `For CogniFinance ver 0.9.73`; `[Unreleased]` carries no version digits.
- `normalize_statement_date` re-export and `preflight` account unpacking are
  verified; keep.
- `normalise`/`normalize`: pick `normalize_amount`.

## Verified consistent (no change needed)

- Wrapper contract matches pinned suites: `rejected_by_ledger = refused +
  not_posted` reproduces `test_pdf_import_rejections.py:74–86`,
  `test_p1_import_correctness.py:255–257`,
  `test_pdf_rejection_detail.py:86–93`; `error_signal` only when `imported == 0`
  and a file error exists matches `test_row_source.py:277–280`.
- Id form is byte-identical to `pdf_import.py:124–127` for the parsers'
  2-decimal amounts (floats included); `attach_statement_ids` must keep
  `tx["file_key"]` (B8); `file_key` is still set on `parsed_tx` for
  `test_import_identity_hardening.py:125`.
- `preflight_row` messages match `ledger.py:2016`, `ledger.py:4696–4699`,
  `pdf_import.py:83–94`; `period_lock_violation` is the ledger's own check;
  `convert_to_base` is read-only, so "prepare never writes" holds.
- `extract_suggested_matches` returns six keys; `SuggestedMatchesDialog` and
  `_process_confirmed_matches` only need `pending_id`, `parsed_tx`, `match_type`
  (plus the tooltip keys, B9); `get_rejections()` returns `parsed_tx` dicts
  carrying `imported_id`.
- `test_p1_7_concurrency_hardening.py:483–526` (refusal and `shutdown` with
  `manager.import_thread`) stays satisfiable while `shutdown()` keeps the
  `self.import_thread` path when no session exists.
- `test_pdf.py` is a self-skipping script; `AGENTS.md` gate commands match;
  `[Unreleased]` exists and `test_version.py` only matches `[x.y.z]`;
  `simple_inputs.parse_amount` and `currency.format_money` exist; `tour_steps.py`
  copy is as quoted; DIAG fixtures omit the new keys and load unchanged;
  `ui_main.py`'s `pdf_import` import is unused.
- Style: tone is declarative and objective; no hyperbole or filler in scope.

**Strongest single fix:** pin the file boundary and the test contracts first
(new `test/test_import_manager_pdf_worksheet.py`, `exc_info` logging, wrapper
cancel wiring, `file_key`, match keys, census predicate/seam, edit-field
contract), then the outcome ordering and log/ summary copy. Those decide every
remaining test assertion.
