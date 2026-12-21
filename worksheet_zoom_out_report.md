# Stage 5 — Initial Zoom Out

**Target:** `docs/designs/prewrite_import_worksheet.md` (full file, 1–447)
**Standard applied:** the persona's own zoom-out standard (no
`resources/document_standards/zoom-out-standard.md` ships in this package), plus
the project record: `concepts_brief_local_ai.md`, `AGENTS.md`, and the code the
design says it will reuse.

**Verdict: the root problem is stated correctly and the seam is in the right
place, but the document is not ready to implement as written.**

Two blockers:

1. Duplicate rows are decided in two places, and "include a duplicate" has no
   defined write.
2. A parse failure in one file now discards rows from files already parsed,
   silently superseding a pinned partial-failure contract.

Beyond those, two headline claims are ahead of what the only shipped row source
can supply — a line census that catches missing rows, and an exception-style
review — and the document understates how many user-visible behaviours it
changes.

---

## Blockers

### F1 — Duplicate rows are decided twice, and "include a duplicate" has no defined write

**Where:** Components 1–2, lines 130–136, 315–320; `import_manager.py` change,
lines 364–375.

- The design says `duplicate` rows are "default unselected, user may include
  it", and `post_worksheet_rows` "posts accepted rows in order … calls
  `record_transaction`".
- It also says to "reuse the existing `_on_pdf_finished` summary and
  suggested-matches dialog".
- `reconciliation_matcher.extract_suggested_matches` removes matched rows from
  the posting list (`unique_txs, suggested_matches`). Today a confirmed
  suggestion is **merged** through `_process_confirmed_matches` →
  `edit_transaction`, not posted; only a rejected suggestion is posted. An exact
  re-import is skipped by `gl._imported_id_exists(imp_id)` and counted as
  `skipped_duplicates`.

There are three distinct facts today — same fingerprint already in the ledger
(skip, no decision), fuzzy match with a specific ledger row (merge), and a
suggestion declined (post as new). The design collapses them into one
`duplicate` state whose "include" has no write. If "include" posts, the attached
`imported_id` is a new fingerprint, so `record_transaction` writes a second live
row for the same money — the double-count `test_pdf_merge_dedup.py` exists to
prevent. Keeping `SuggestedMatchesDialog` afterwards means the same row is
reviewed twice with two different actions.

**Required change:** either (a) make the worksheet the single owner of
duplicates — add `already_imported` (not postable, no decision) and
`suggested_match` (action is Merge into a named ledger row using the existing
merge path; decline = drop or explicit "post anyway"), and do not show
`SuggestedMatchesDialog` for PDF afterwards; or (b) keep duplicates post-write,
remove them from the worksheet states, and say so in Non-Goals. Add a test that
accepting a duplicate leaves exactly one live row carrying the money and never
reaches `record_transaction` as a new post.

### F2 — Any parse failure now aborts before any write, contradicting the pinned partial-failure contract

**Where:** "Error handling and cancellation" lines 206–207; "Tests and seams"
lines 419–428.

The design says a parse failure emits `error_signal`, with **no dialog and no
writes**. The pinned contract in `test_p1_import_correctness.py:225-258` (c3)
drives two files where the second raises `RuntimeError`, and asserts
`out["n"] == 1` — "not a total-failure report" — with the parser reason in
`rejected_by_ledger`. `pdf_import.py:311-328` deliberately keeps
already-committed rows and reports `review["error"]`. The design also states no
assertion may be removed or weakened.

A wrong bank, a scanned PDF or an unsupported statement in a multi-file
selection would now throw away every row from the files that parsed cleanly,
with no worksheet and no path forward. That may be the right abstention policy,
but it is a second intentional behaviour change the document does not declare
(it claims the date rule is "the one intentional behaviour change").

**Required change:** decide and record. Preferred: `prepare_worksheet` collects
per-file failures in `WorksheetData` (file, reason) and the worksheet shows them
beside the parsed files' rows, so good files still post on confirmation and the
c3 guarantee survives. If abstention-all is chosen, name
`test_p1_import_correctness.py:225-258` and `test_pdf_rejection_detail.py` as
intentionally superseded and list it in the changelog.

---

## Majors

### F3 — The census cannot fire in this slice, and `rows_unreadable` overstates

`rows_on_document` is explicitly "None for the current parsers". With "when the
total is unknown, the dialog says so", every real Slice 1 import can only say
*total unknown*: no shortfall is computed, no missing row is detected. Yet the
design still specifies a shortfall value, an acknowledgement checkbox that
disables "Accept all ready", a fake-source test and a manual check for a state
no shipped producer can reach.

`rows_unreadable = len(skipped_lines)`: for Tangerine bank, every line not in
the skip-keyword list and not starting with a date is appended; for CIBC, every
non-boilerplate non-matching line. The current copy is honest ("N line(s) could
not be parsed as transactions"); calling that count "rows unreadable" claims
rows are missing when many are prose.

**Required change:** either derive a real oracle for at least the Tangerine bank
parser (opening/closing balance and the chain), or state plainly that Slice 1
ships **no** census oracle: keep the diagnostics keys, rename the count to
`lines_skipped`, and defer the shortfall UI to the slice that ships a producer.

### F4 — Validation coverage and "no oracle available" are dropped; `mismatch` rows post freely

The brief requires validation coverage per file and a visible "no oracle
available" state; the product correction says a credit-card statement's
whole-file total difference must be visible in the review, not hidden. The
design makes `mismatch` rows postable-flagged. Only the Tangerine bank parser
sets `balance_check` at all; CIBC and Tangerine credit-card rows carry no key,
so a CIBC statement with no independent check shows every row as `ready` — the
"second meaning for green" the brief forbids.

**Required change:** add a per-file validation state derived from existing data
(`{oracle: 'balance_chain'|'none', proven_rows, parsed_rows}`), show it in the
header/census line ("balance-checked 37 of 37" vs "no independent balance check
— completeness not verified"), and decide whether `mismatch` blocks "Accept
all" or requires explicit acknowledgement.

### F5 — The dialog is a per-row confirm table where the brief specifies an exception review, and "Accept all ready" is undefined

The brief says at 300–500 rows per-row confirmation is not review: the shape is
a batch verdict, a closed set of row states, and an exception list sorted by
money. The design has a table of every row, no batch-verdict sentence, no
exception ordering or filter, no row-count/layout budget, and never says what
"Accept all ready" includes when `needs_check` rows are "postable but flagged".

**Required change:** state the state→default-selection table (ready = checked;
needs_check = ?; duplicate/unprocessed = unchecked; rejected = unchecked and
uncheckable). Make the default view exception-first (rejected/needs_check first,
sorted by amount; full list available) and put the one-line verdict in the
header. State the 500-row behaviour at 900×600.

### F6 — `PostSummary` is a new contract while its only consumer expects the old `review` dict

`_on_pdf_finished` reads `skipped_lines`, `balance_mismatches`,
`unverified_count`, `suggested_matches`, `rejected_by_ledger`,
`skipped_duplicates`, `error`; `test_pdf_rejection_detail.py` pins that shape,
and `test_pdf_import_ids.py` asserts `skipped_duplicates`. `PostSummary` has no
`skipped_duplicates`, and the FX `lines_for_posting` ValueError moves from
`rejected_by_ledger` at post time to the worksheet `rejected` state during
prepare, so `test_pdf_import_rejections.py` and `test_p1_import_correctness.py`
change where they read.

**Required change:** specify the post-return shape explicitly: either
`PostSummary` carries the full review dict or `_on_pdf_finished` is refactored
with its tests. List the FX-rejection reporting move among the intentional
behaviour changes. (No existing test asserts a bad date becomes today, so that
line is not actionable — add a new rejection test instead.)

### F7 — The compatibility-wrapper decision is left to the implementer, leaving a third path and a vacuous concurrency guard

The design says the old class "can stay as a thin compatibility wrapper … or
update the existing tests … The design chooses the second if the wrapper would
duplicate the posting path". A wrapper that runs prepare then post-all-ready is
a second posting policy that bypasses the dialog and census. Nine test call
sites drive `PDFImportThread` directly; `test_p1_7_concurrency_hardening.py`
monkeypatches `import_manager.PDFImportThread` with a class that must never be
constructed. Once `start_pdf_import` creates the new threads, that guard can
never fire and the test passes vacuously.

**Required change:** decide in the design. Recommended: delete `PDFImportThread`,
migrate the call sites to prepare/post, repoint the concurrency guard at the new
threads, and add one test that `start_pdf_import` runs prepare → dialog → post
in order and writes nothing when the dialog is cancelled. State which object
`self.import_thread` is in each phase, what `is_import_running()`/`shutdown()`/
`_refuse_second_import` return while the modal worksheet is open, and how the
progress dialog survives two threads.

### F8 — `worksheet.py` cannot be "Qt-free" while reusing helpers that live in Qt modules

`worksheet.py` must reuse `normalize_statement_date`, `lines_for_posting` and
`_attach_statement_ids` from `pdf_import.py` (which imports PySide6) and
`record_merchant_learning_for_last_transaction` / `category_leg_index` from
`ofx_import.py` (PySide6). Importing any of them drags Qt into `worksheet.py`.
`_attach_statement_ids` is private and still contains the today fallback;
`import_manager.py` has another.

**Required change:** name the owner of the pure helpers: move them to a Qt-free
module (or make `worksheet.py` their new home), have `pdf_import`/`ofx_import`
re-import them, keep the `from pdf_import import normalize_statement_date`
re-export, and say exactly where the today fallback is removed and where it
deliberately remains.

### F9 — Run log: no consumer, unbounded, cleartext statement hashes/filenames, written from inside the ledger poster

Fifteen fields including `source` (one possible value today), file SHA-256,
`ledger_counts`, `duration_ms`; nothing reads it; it grows without cap; the
only other durable per-import record is the encrypted, hash-chained audit trail.
`post_worksheet_rows` is "the only writer", so a non-ledger side effect is
bundled into the function whose purity is the safety property.

**Required change:** name the Slice 1 consumer or reduce the line to what a
reader uses now, and move the rest to Slice 2 measurement; define a cap or
rotation; either drop the filename/hash or state why cleartext is acceptable;
write the line from the import manager (or a separate named step), not from the
ledger-writing function.

### F10 — `IMPORT_RUN_LOG_PATH` is not sandboxed in `test/conftest.py`

`test/conftest.py` redirects every path constant that writes (`UI_CONFIG_PATH`
is there) but never `STATE_DIR`. Every existing PDF posting test would append
JSON lines to the real `~/CogniSuite/SystemState/import_runs.jsonl` on every
gate run. The design's file list omits `test/conftest.py`.

**Required change:** add `IMPORT_RUN_LOG_PATH` (and any by-value import) to the
conftest sandbox, and name `test/conftest.py` in the target files.

### F11 — Accepted rows still land in Simple Review: double review is neither decided nor disclosed, and the doc lacks CUJ/Risks/NFR sections

`simple_review_queue.md` calls itself "a post-write cleanup queue for rows
already in the ledger" and `money_data.is_reviewable` includes every
unreconciled, non-voided import row. A Simple user accepts rows in the
worksheet and is immediately told "N transactions need review". The design says
nothing, and it has no Critical User Journeys, Risks and Limits, or
Non-Functional Requirements section, while both sibling designs carry all three.

**Required change:** record the double-review decision (accept as-is, with copy
that accepted rows still count as unreviewed, or scope a follow-up); add Risks
(census with no oracle, date rejection stranding previously importable rows,
duplicate handling, run log size/privacy, two-thread lifecycle) and CUJs (clean
statement, bad date, re-import of the same PDF, 500-row statement, cancel
mid-post, one file fails to parse).

---

## Nits

- **F12 — Reuse map omits the closest existing components.** The design never
  mentions `money_edit_dialog.py`; `WorksheetRowEditDialog` cannot reuse it (a
  staged row is a dict, has no id, and edits must recompute the fingerprint),
  but the amount parser and formatter should not be reinvented. Cite
  `simple_inputs.parse_amount`, `currency.format_money`,
  `normalize_statement_date`, and the theme wiring from `simple_review_tab` /
  `money_edit_dialog`; specify the date field for a row whose date was
  unparseable (a `QDateEdit` cannot represent "no date").
- **F13 — A smaller first slice exists.** The slice bundles the seam split,
  dialog + row editor, four validation states, census + shortfall
  acknowledgement, run log, duplicate review, the date rule change, and a
  compatibility wrapper — while the only producer is two bank-specific parsers
  the brief says are not the commercial path. Consider two steps: (1) split
  parse/post, remove the today fallback, show a confirmation dialog over
  ready/needs_check/rejected with the existing post-write summary and the
  existing duplicate dialog untouched; (2) census/shortfall, validation
  coverage, duplicate review and run log once an oracle and a consumer exist.
- **F14 — Smaller points:** no run id on `WorksheetData`/`PostSummary`; the
  always-`None` `StagedRow.span` has no producer or consumer; four `QThread`
  classes for two worksheet functions; the tour copy says "Bank files are
  checked and previewed before anything is posted", which becomes true for PDF
  only.

---

**Strongest single fix:** F1 and F2 both turn on one question per row — *what is
the write?* (post, merge, skip, or reject) — and *what happens when one file of
several fails to parse?*. F3 and F4 must be resolved before the feature is
described as "a line census and honest review": as written the census cannot
fire and a statement with no balance oracle shows all green.

*Read-only review; no files were modified.*
