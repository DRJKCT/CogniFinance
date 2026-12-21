# Stage 7 — Critic Review (Consolidated)

**Target:** `docs/designs/prewrite_import_worksheet.md`, feature half (lines 1–293)
**Reviewers:** design critic, structural, style
**Standard:** `resources/document_standards/feature-spec-standard.md`; project
record (`AGENTS.md`, `concepts_brief_local_ai.md`, `simple_review_queue.md`) and
the code the design reuses.

**Verdict: fails as written.** The problem framing and the parse/post seam are
right, and the census language is honest when the total is unknown. But the
slice's central claims — "one posting path", "a shortfall blocks post all", and
"`ready` means validated" — do not survive contact with the code and the brief.
Duplicate ownership is split, the state model drops the existing idempotent
re-import outcome, and the required Risks/CUJ/NFR sections are missing.

---

## Blockers

### B1 — Duplicate ownership is split and the state model conflates three different things

**Reviewers:** design, structural, style.

The design maps everything to one state — "`duplicate`: a suggested match
exists; default unselected, user may include it" — while also claiming
`post_worksheet_rows` is "the only writer", reusing `SuggestedMatchesDialog`
afterwards, and keeping the ledger's write/void/edit rules unchanged. Both
cannot hold while merging exists.

What the code actually has:

- `extract_suggested_matches` returns merge candidates with
  `match_type: "mobile_to_bank" | "bank_to_bank"`, `pending_id`, `tier`
  (`reconciliation_matcher.py:225–314`).
- Confirm merges through `_process_confirmed_matches` → `void_transaction` +
  `edit_transaction` + `mark_reconciled`; reject re-posts through
  `_process_rejected_matches` → `record_transaction` with a `rejected::` id
  (`import_manager.py:903–1010`).
- A row whose `imported_id` already exists and is reconciled is **not** a
  suggested match (pass 2 excludes reconciled rows); today it is silently
  skipped and counted as `skipped_duplicates` (`pdf_import.py:267–269`).

Consequences: "unselected" skips the row and the merge (a `mobile_to_bank`
pending row stays unmerged); "include" posts a new row, double-booking the
money for `mobile_to_bank` and guaranteed rejection for `bank_to_bank`; the
already-imported case has no state at all, so re-importing a reviewed statement
shows every row as "rejected by the ledger". Pinned tests:
`test/test_import_identity_hardening.py:197–204`, `test/test_pdf_merge_dedup.py:101`,
`test/test_pdf_import_ids.py:58–66`.

**Required change:** enumerate the duplicate classes — (a) fingerprint already
imported and non-voided, (b) mobile pending match, (c) unreconciled bank-row
match, (d) identical rows in one run — with default selection, action (skip /
post / merge) and writer for each. Either move duplicate decisions pre-write
(and say how merge calls void/edit/mark_reconciled, carving that out of "no
change to void/edit/reconciliation rules"), or keep `SuggestedMatchesDialog` as
the single post-write decision point and make the worksheet's duplicate rows
informational. Add `already_imported`, carry `skipped_duplicates` in
`PostSummary`, and keep the `_imported_id_exists` pre-check.

### B2 — The census cannot fire against any shipped parser, and `rows_unreadable` undercounts

**Reviewers:** design, structural, style.

`rows_on_document` is `None` for every current parser (the design says so), so
the shortfall gate — the slice's flagship honesty claim — can never occur in
production. `rows_unreadable` is defined as `len(skipped_lines)`, which is a
line count: wrapped-description continuation lines are flagged, headers are
silently swallowed, and zero-amount rows are dropped by `raw_rows_to_import_lines`
without appearing in `skipped_lines`. A scanned/image PDF yields zero rows, zero
skipped lines and zero "unreadable", and the zero-row dialog would report 0
unreadable with no explanation.

**Required change:** name at least one concrete independent document-side count
per format (e.g. date-anchored candidate row starts) and prove a forced shortfall
with a fixture; otherwise state plainly that Slice 1 ships no census oracle, keep
the diagnostics keys, rename the count to `lines_skipped`, and drop the blocking
shortfall UI until the slice that ships a producer. Add a "no extractable text"
state. Define per-file census records and the aggregation rule.

### B3 — `ready` is asserted without an oracle; validation coverage and "no oracle" are missing

**Reviewers:** design, style, structural.

`needs_check` covers only `balance_check` in `{unverified, mismatch}`. Only the
Tangerine bank parser sets `balance_check`; CIBC and both credit-card parsers
leave it `None`, so every one of those rows becomes `ready` with no validation
and no visible indication. The brief requires per-file validation coverage and a
visible "no oracle available" state, and says the credit-card whole-file
difference must be visible in the review.

**Required change:** add a file-level validation-coverage line ("18 of 18 rows
proven by the balance chain" / "no running balance — whole-file total checked /
not checkable"), make "no oracle" a first-class state, map `None` to unvalidated
rather than `ready`, and decide whether `mismatch` blocks the accept-all path.

### B4 — Mandatory sections and the house template are missing

**Reviewer:** style, structural.

No `## Critical User Journeys (CUJs)`, no `## Risks and Limits`, no
`## Non-Functional Requirements`, no `## Decisions Carried from Review`, no
`## Additional Resources`. The sibling `simple_review_queue.md` carries all of
them. The substantive risks — date-rule change, duplicate double decision,
already-imported regression, run-log truthfulness, inert census, unbounded
plaintext log, two date policies — are nowhere recorded.

**Required change:** add the sections in the sibling's shape before the Detailed
Implementation Plan. Minimum CUJs: clean statement, shortfall/zero-row parse,
bad date, edit a row, cancel mid-parse and mid-post, one file fails in a
multi-file run.

### B5 — A parse failure now discards rows from files already parsed

**Reviewer:** design (also Stage 5 F2).

The design says "Parse failure … no dialog, no writes"; the pinned contract in
`test_p1_import_correctness.py:225–258` drives two files where the second raises
and asserts `out["n"] == 1`, with the parser reason in `rejected_by_ledger`.
Today already-posted rows are kept and the error is reported. The design also
claims the date rule is "the one intentional behaviour change".

**Required change:** collect per-file failures in `WorksheetData` so good files
still post on confirmation, or name the superseded tests and record the change;
in either case withdraw the "one intentional behaviour change" sentence and add
a behaviour-deltas table.

---

## Majors

- **M1 — Duplicate classification is now minutes stale.** The phone sync server
  can post rows while the modal dialog is open. Re-run `_imported_id_exists` and
  `extract_suggested_matches` at post start, or state why the race is accepted.
- **M2 — Pre-write edits rotate the fingerprint.** The id includes date,
  description and amount; an edited row re-imports as a new row. Decide edit
  identity (keep the original id through an edit, or specify a re-import guard)
  and stop claiming the model-independent identity rule "continues to hold"
  while description still feeds the id.
- **M3 — The worksheet does not pre-flight ledger refusals.** Rows that will be
  refused (no FX rate, missing account, locked period, duplicate id, unbalanced
  lines) show as `ready` and fail after acceptance. Add a pure preflight in
  prepare, keep post-time refusal as the backstop.
- **M4 — Date fallback lives in four places.** `_attach_statement_ids`,
  `PDFImportThread.run`, `_process_confirmed_matches` and
  `_process_rejected_matches` all substitute today; the design changes one and
  calls it a single behaviour change. Name the one owner and every call site.
- **M5 — `worksheet.py` cannot be Qt-free while its rules live in
  `pdf_import.py`.** The date normaliser, `lines_for_posting` and
  `_attach_statement_ids` sit in a PySide6 module; merchant learning sits in
  `ofx_import`. Move the pure helpers to a Qt-free owner and re-export.
- **M6 — Thread lifecycle across parse → dialog → post is unowned.** Every
  guard keys on a live `self.import_thread`, which is not running while the
  dialog is open: `is_import_running()`, `_refuse_second_import()` and
  `shutdown()` stop seeing the import. Define the session state.
- **M7 — `PostSummary` and the existing `review` dict are two shapes.** The
  summary reads `skipped_lines`, `balance_mismatches`, `unverified_count`,
  `skipped_duplicates`, `suggested_matches`, `rejected_by_ledger`; `PostSummary`
  has none of the first four. Own one shape or specify the adapter.
- **M8 — The run log sits inside the ledger writer.** No consumer in this slice,
  unbounded, plaintext file names/hashes beside an encrypted ledger, no
  `run_id`, and `STATE_DIR` is not sandboxed in `test/conftest.py`. Move the
  write to a named step, take the path as a parameter, cap it, and add it to
  conftest.
- **M9 — The dialog is per-row confirmation, not the brief's exception review.**
  At 300–500 rows the brief asks for a batch verdict and an exception list
  sorted by money; the design has every row, no ready count, no coverage
  count, no ordering and no size bound.
- **M10 — Batch-owner and cancel statements contradict the code.** PDF import
  opens no ledger batch today (row-by-row `persist=True`); the progress
  dialog's Cancel is not connected to `request_cancel()`; `record_merchant_learning`
  requires a non-batched post. Correct the statements or wire the plumbing.
- **M11 — Compatibility-wrapper decision is a condition, not a decision.**
  The feature half says "keep or delete, choose the second if…", the plan keeps
  it, the tests say "or". Eight suites drive `PDFImportThread` directly, and
  `test_p1_7_concurrency_hardening.py` patches it in a way that becomes
  vacuous once the new threads are used.
- **M12 — Multi-file census/coverage aggregation.** One census dict over many
  files mixes a credit card with no oracle and a chequing account with a balance
  chain; per-file records are needed.
- **M13 — Simple Review double review is undisclosed.** Accepted rows post
  `reconciled=False` and immediately appear in the Review queue; the design is
  silent.
- **M14 — Alternatives attribute "Rejected by author" seven times** with no
  link; the standard forbids that. One citation of an "approved scope" is
  unlinked.
- **M15 — "PyQt6" at line 140 contradicts the tree (PySide6).** Root cause:
  `AGENTS.md:16` still says PyQt6; fix the design and flag the doc.
- **M16 — "Missing rows are invisible" is uncalibrated:** skipped lines are
  already reported after the import; the claim is true only for lines absorbed
  by header/keyword filters.
- **M17 — "Append-only" overclaims for a plaintext log**; the project's
  tamper-evidence claim belongs to the hash-chained history.
- **M18 — Header copy and counts:** "rejected" / "need a check" / "duplicates"
  mix registers, the buttons say "Accept" while Goals say "post", and the same
  four counts are enumerated three different ways. Pin one table of counts and
  one copy set.

## Nits (consolidated)

- Staging/schema point repeated five times; four names for one surface
  ("review dialog", "worksheet dialog", "confirmation step",
  `ImportWorksheetDialog`); Goals contains non-goals and has no measurable
  pass/fail criterion or statement-size bound.
- "Census and honesty" editorial tone; "implying completeness"; "bad parse";
  "safely"; "small" dialog; "seam" / "the split is the safety property".
- Unnamed helpers (`_attach_statement_ids`, `_on_import_error`,
  `normalize_statement_date`); "user data directory" instead of `STATE_DIR`.
- No test for deterministic repeat-run identical ids or the no-network guard.
- `unverified_count` is worker-side, not a parser diagnostic.
- `SourceSpan` has no producer and no consumer in this slice.

---

## What holds (keep)

The parse/post split matches the seam already shipped; `row_source.py` is
write-free and Qt-free; `record_transaction` is the single ledger entry point;
the no-schema/no-model scope is consistent; the "unknown total is said out loud"
and zero-row rules are the right posture; seven alternatives is the right
format.

## Recommended disposition

**Return for revision.** B1–B5 change the data model and the guarantees and must
be resolved in the feature half before the implementation half is finalised: the
state model, census source and validation-coverage rules determine the dialog
and the posting contract. The structural reviewer's list of what drifts first:
the date fallback, the two-owner census, `review` vs `PostSummary`, the duplicate
decision, the run log, and the Qt-free boundary.
