# Stage 8 — Re-audit (post-resolution)

**Target:** `docs/designs/prewrite_import_worksheet.md` (revised, 1137 lines; plan
from 960)
**Findings resolved:** `worksheet_intermediate_zoom_out_report.md`
**Standard:** the zoom-out persona's own standard, the project record, and the
code the design reuses. Read-only.

**Verdict: not ready.** The three blockers are partly resolved: the mechanisms
exist, but the counts contract is still arithmetically false, the `not_posted`
split breaks pinned tests the design says stay unchanged, and the id/amount
contract contradicts the parsers it reuses. The fixes introduced new
contradictions around the N=0 primary action vs Cancel, the zero-row outcome
path, the summary copy and the declined-match post.

## Resolution status of earlier findings

| Finding | Status |
|---|---|
| B1 N=0 dead end | Partly. Review/Done primary and app-path tests exist. Holes: zero-row outcomes unreachable (M1); Cancel predicate contradicts itself (M2); all-`Needs a check` / uncheck-all has no primary label (M2); `Done` with nothing posted shows "Imported 0 transactions successfully." (M3). |
| B2 merge-reject outside the writer | Partly. Routing through `post_worksheet_rows(..., allow_possible_match=True)` is stated. But the counts claim is false (Blocker 1), the all-Possible-match outcome is stale (M4), the post runs on the GUI thread against Alternative D (M4), and the two `PostSummary` objects are never reconciled (M4). |
| B3 id for invalid rows | Mechanism resolved. Residue: placeholder literal disagrees between sections (N1); the amount-type contract contradicts the parser (Blocker 3). |
| M1 `is_import_running` scope | Resolved. |
| M2 error/shutdown clearing session | Resolved. |
| M3 oracle from `opening_balance` | Resolved. |
| M4 oracle overcount | Mostly resolved; over-count direction missing from Risks; no `parsed >= on_document` guard (N2). |
| M5 verdict disjoint | Resolved. |
| M6 select-all | Resolved. |
| M7 `prepare_ms`/`post_ms` | Resolved. |
| M8 run-log consumer/fields | Resolved. |
| M9 `not_posted` split | Resolved in design, breaks pinned tests (Blocker 2). |
| M10 wrapper contract | Resolved on paper; the review-dict claim is false (Blocker 2). |
| M11 row-source seam | Resolved. |
| M12 DIAG fixtures | Resolved. |
| `AGENTS.md` / `tour_steps.py` | Verified still stale; both are in target files. |

## Blockers

### Blocker 1 — The counts claim is arithmetically false: the button says N, the run writes N + declined matches, and Decision 14 says all three agree

**Scope:** Decision 14, Behaviour Deltas, Goals, CUJ 5, Run log, Copy "Post
outcomes".

- Decision 14: "the Post button count, the summary's 'Imported X' and the run
  log's `posted` agree because a declined `Possible match` is posted through
  `post_worksheet_rows` before the log is written".
- Behaviour Deltas: "so the button count, summary and run log agree."
- Copy: `"Post {N} rows"` where N is the number of checked postable rows.
- Run log: `posted` = worksheet post + declined-match posts.
- CUJ 5: all-`Possible match` run: the button count is 0 and `posted` is 2.

These cannot all be true. In the mixed run the button says "Post 12 rows" and
the run writes 14; the summary says 14 and the log says 14. No dialog copy warns
that declining a possible match also writes rows; `Possible match` rows are
explicitly not postable in the worksheet, so "agreement" is impossible by
construction.

**Required change:** state once and honestly: "Post N rows" is the worksheet
batch count; the merge dialog can add up to D further rows later. Add a dialog
line (e.g. "D possible duplicates are decided after posting; declining one posts
that row."). Rewrite Decision 14 / Behaviour Deltas to say the summary and the
log *include* declined-match posts (`posted = N + rejected_match_posts`) and
never claim the button count equals them.

### Blocker 2 — The `not_posted` split makes five pinned assertions fail in two suites the design lists as passing unchanged, while saying no assertion is weakened

**Scope:** `build_review_dict`, tests list, `PDFImportThread` wrapper claim.

- Design: `rejected_by_ledger` = `post.refused` only; `not_posted` = `Cannot
  post` rows + file errors.
- Design: `test_pdf_import_rejections.py`, `test_p1_import_correctness.py` and
  others "pass through `PDFImportThread` unchanged".
- Design: "No existing assertion is removed or weakened".

Pinned tests read `rejected_by_ledger` for exactly the reasons that move:

- `test/test_pdf_import_rejections.py:74–75`: "No USD->CAD rate" is now a
  preflight `Cannot post` → `not_posted`.
- `test/test_pdf_import_rejections.py:85–86`: "two-line" is a preflight
  `lines_for_posting` refusal → `not_posted`.
- `test/test_p1_import_correctness.py:255–257`: "Missing account" is a preflight
  refusal and "statement parser exploded" is a file error → both `not_posted`.

Also the design says `test_pdf_import_rejections.py` "keeps the wrapper's
ledger-refusal reasons and adds a pre-write rejection assertion" — a pre-write
refusal is not a ledger refusal. Gate 1 cannot be green without editing those
assertions, which the design forbids.

**Required change:** pick one: (a) the compatibility wrapper (no session) folds
`not_posted` into `rejected_by_ledger` to preserve the old review dict exactly;
or (b) name `test_pdf_import_rejections.py` and `test_p1_import_correctness.py`
as changed (assertions move to `not_posted`), remove them from the "unchanged"
list, and drop the "no existing assertion is removed or weakened" claim.

### Blocker 3 — The id/amount contract contradicts the parsers it reuses: real rows carry `float` amounts, not `Decimal`

**Scope:** Decision 5, Validation and preflight, Identity and edits,
`import_rules.attach_statement_ids`.

- Design: row rule "amount is a non-zero `Decimal`"; "when the parsed amount is
  not a `Decimal`, the amount part is the raw text"; `amount_part` =
  `f"{amount:.2f}"` for a `Decimal`, else raw text.
- Code: `parser_integration.py:481` `tx["amount"] = float(delta)`; `clean_amount`
  returns `float` for CIBC and Tangerine credit card; `raw_rows_to_import_lines`
  passes it straight through. The current id uses `f"{amount:.2f}"`
  unconditionally (`pdf_import.py:124,127`); `test_pdf_merge_dedup.py:84` pins
  `f"{file_key}::2026-01-05::COFFEE SHOP::45.20::0"`.

If implemented literally: every real Tangerine/CIBC/credit-card row is "not a
`Decimal`" → every row `Cannot post`, PDF import stops working; and if the raw
text branch is used for floats, `str(-20.0)` → `"20.0"` where existing ledger
rows hold `"20.00"`, so a statement imported before this slice re-imports with
different ids and duplicates its rows — contradicting "re-importing the same PDF
reproduces the same ids" and "No schema or data migration".

**Required change:** state that `prepare_worksheet` normalises
`amount = Decimal(str(amount))` before validation, id construction and counting
(accepting the parser's float), keep `f"{amount:.2f}"` as the amount part for
every numeric amount so ids stay byte-identical to `_attach_statement_ids`, and
reserve the raw-text placeholder strictly for a missing/non-numeric amount. Add
a test using a float fixture asserting the id equals the `{:.2f}` form.

## Majors

- **Major 1 — Zero-row outcomes are unreachable through the dialog.** CUJ 8 says
  the only exit is Close/Cancel and the log records `no_rows`; the outcome table
  says `_on_pdf_posted` sets `no_rows`/`parse_failed` for zero rows. With the
  primary disabled there is no action, so the post never runs and the only exit
  is Cancel → `cancelled_at_dialog`. Define the zero-row reject path: closing
  the zero-row dialog logs `no_rows` (no file errors) or `parse_failed` (errors
  present) and skips the summary; or give it a Close primary that proceeds.
- **Major 2 — Cancel predicate contradicts itself; primary label undefined when
  postable rows exist but none is checked.** Decision 13: Cancel "skips the
  summary only when postable rows exist"; Lifecycle: Cancel "with postable rows
  checked" rejects, and "Review"/"Done" are not Cancel. In an all-Possible-match
  re-import no postable rows exist, so Cancel would show the merge dialog under
  Decision 13. An all-`Needs a check` statement, or a user who unchecks every
  Ready row, gives N = 0, D = 0, rows exist, rows can be posted: none of the
  four primary-label rules fires and no outcome name covers "postable rows
  existed, none accepted". State one rule: Close/Cancel always rejects and logs
  `cancelled_at_dialog`; only the primary proceeds. Base the primary on N and D:
  N > 0 → "Post N rows"; else D > 0 → "Review D"; else (rows exist) → "Done".
  Add `nothing_selected` (or make `nothing_to_post` cover accepted == 0).
- **Major 3 — A zero-post outcome can still show "Imported 0 transactions
  successfully."** The new `Done` paths (all Cannot post/Dropped; all unchecked)
  and an all-confirmed merge run reach `posted == 0` with neither cancellation
  nor duplicates. State one rule: when `posted == 0`, the leading sentence is
  "Nothing was posted." (plus the skipped-duplicates sentence when present);
  define each no-post outcome's copy and the box title (today
  `QMessageBox.information(..., "Success", ...)` would show "Success").
- **Major 4 — Declined-match post runs synchronously on the GUI thread; the two
  `PostSummary` objects are never reconciled; the outcome is computed before
  the post that changes it.** `_on_pdf_finished` is a GUI slot; posting declined
  matches there does per-row `record_transaction` + merchant learning with no
  progress, no cancel and no worker — the pattern Alternative D rejected. The
  second `post_worksheet_rows` returns a new `PostSummary`; the design never
  says which summary feeds the log/summary or where a declined-match refusal is
  reported; an all-Possible-match run logs `outcome: "duplicates_only"` with
  `posted: 2`, an outcome saying nothing was posted on a line that posted two
  rows. Decide: (a) route declined matches through a second `PdfPostThread`, or
  explicitly accept and bound GUI-thread posting for D rows; (b) name the
  authoritative summary; (c) recompute the outcome after the merge dialog
  (`posted` when posted > 0; `duplicates_only` only when D > 0 and nothing
  posted); say where a declined-match refusal is reported.
- **Major 5 — `build_run_record(data, post, …)` needs `data` and `post`, but
  half the outcomes occur when one or both do not exist.** `cancelled_during_parse`,
  `parse_failed` from a prepare error, and `cancelled_at_dialog` have no
  `WorksheetData`; `cancelled_at_dialog` has no `PostSummary`. Make the builder
  accept `data=None`/`post=None` with defined defaults (`files` from the
  manager's selected paths, `rows_parsed: 0`, `prepare_ms: null`, `post_ms:
  null`), or state the manager synthesises an empty record; and state who
  writes the line for each outcome (the Run log bullet says `_on_pdf_finished`,
  while `_on_pdf_error` and the dialog cancel assign other outcomes elsewhere).

## Nits

- **N1** — Placeholder literal disagrees: Decision 5/CUJ 4 `?:05/01/2026` vs
  Identity "`?` + the stripped raw date" = `?05/01/2026`. Pick one.
- **N2** — Census copy has no guard for `parsed > on_document`; Risks records
  only under-counting, not the over-count direction (a dated non-transaction
  line carrying two amounts that the parser skips by keyword). Add a rule for
  `parsed >= on_document`.
- **N3** — `Dropped` is both a state and a checkbox condition; restoring requires
  the prior state, but `postable_keys` excludes Dropped. Make Drop a flag on the
  row or define the restore transition.
- **N4** — `unverified_count` in the review dict counts `balance_check ==
  "unverified"`, not the dialog's Unverified state; a CIBC file shows 12
  unverified in the dialog and 0 in the summary. State which definition the
  summary uses.
- **N5** — `PostSummary.errors` is never surfaced in a review key, log field or
  summary; fold it into `not_posted` or state the outcome.
- **N6** — `accepted` and `rejected_match_posts` are `PostSummary` fields and
  also parameters of `build_run_record`; pass the summary only.
- **N7** — Zero-row / Review / Done still start `PdfPostThread` with 0 keys and
  flash a post progress dialog; call `_on_pdf_finished` directly with an empty
  summary.
- **N8** — `self._pdf_data` vs the session dict's `data`/`post`; use one name.
- **N9** — Year-less credit-card dates (`"Jan 5"`) resolve against
  `datetime.now()`, so ids depend on the current year; re-importing after a
  calendar-year boundary yields different ids. Record next to the bad-date risk.

## What regressed or was lost

- Compatibility contract: with `not_posted` split out, the wrapper's review dict
  no longer carries pre-write refusals or file errors under `rejected_by_ledger`;
  two named suites break.
- Summary honesty at zero posts: new Done and all-confirmed-merge paths have no
  copy and inherit "Imported 0 transactions successfully."
- Off-GUI-thread posting: maintained for the worksheet batch but abandoned for
  the declined-match post, without the trade-off recorded.
- Run-log reachability: `no_rows` and zero-row `parse_failed` were added but no
  UI path emits them.
- Nothing central dropped; the M1–M12 structural answers, the Qt-free split, the
  row-source protocol and the target-file list are sound.

*Read-only review; no files were modified.*
