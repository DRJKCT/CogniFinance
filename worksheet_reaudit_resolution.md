# Stage 8 Re-audit — Resolution Report

**Target:** `docs/designs/prewrite_import_worksheet.md` (1288 lines; plan from
1100)
**Findings resolved:** `worksheet_stage8_reaudit_report.md`
**Decision:** apply the three blockers, five majors and nits, then advance to
Stage 9 (the Stage 8 re-audit allowance is used).

## Blockers

| Finding | Resolution |
|---|---|
| 1 — counts claim false | Decision 14 rewritten: "Post N rows" is the worksheet batch; the merge dialog can add up to D rows by declining matches, and the dialog footer says so (`"{d} possible duplicate(s) are decided after posting; declining one posts that row."`). Summary "Imported X" and log `posted` = worksheet post + declined-match posts; `accepted` stays the worksheet count; `rejected_match_posts` and `merged` are separate. No claim that the button count equals `posted`. |
| 2 — `not_posted` breaks pinned tests | `build_review_dict(..., legacy=False)`; the compatibility wrapper calls `legacy=True`, folding `not_posted` into `rejected_by_ledger` and omitting the key, so `test_pdf_import_rejections.py`, `test_p1_import_correctness.py` and the others pass unchanged. The application path uses the split keys; new `not_posted` detail test. |
| 3 — amount type contradicts parser | `normalise_amount` (`Decimal(str(value))`) runs before validation, id and counting; `amount_part = f"{amount:.2f}"` for every numeric amount (float accepted), byte-identical to the old id form; raw text only when non-numeric. Float fixture test added; pre-existing ledger rows re-import as the same ids. |

## Majors

| Finding | Resolution |
|---|---|
| 1 — zero-row outcomes unreachable | Close on the zero-row dialog (primary disabled) writes the log from `_on_pdf_dialog_closed`: `parse_failed` if a file error was recorded, else `no_rows`; no summary. `_on_pdf_posted` no longer handles zero rows. CUJ 8 updated. |
| 2 — Cancel predicate / undefined primary | One rule: Close/Cancel always rejects, posts nothing, shows no summary, logs `cancelled_at_dialog` (or `no_rows`/`parse_failed` when zero rows). Only the primary proceeds. Primary depends only on N and D: N > 0 → "Post N rows"; else D > 0 → "Review D possible duplicates"; else rows exist → "Done". All-`Needs a check` and uncheck-all give "Done"; outcome `nothing_to_post` covers "no rows accepted and no possible matches". |
| 3 — zero-post summary copy | Decision 18: final posted 0 never says "Imported 0 transactions successfully."; copy covers cancelled (some/zero posted), merges only, duplicates only, otherwise "Nothing was posted."; box title "Success" only when rows were posted and nothing needs review, else "Import Complete"/"Import Complete - Review Needed". |
| 4 — declined match on GUI thread / summary reconciliation / stale outcome | Declined matches post in a second `PdfPostThread` (progress, cancel), merged with `merge_summaries`; `_complete_pdf_summary` computes the outcome after the merge dialog (`posted` when final posted > 0, `duplicates_only` only when D > 0 and nothing posted, `cancelled_during_post`, `nothing_to_post`, `post_failed`); declined-match refusals appear in `rejected_by_ledger`; `merged` count recorded. |
| 5 — builder needs data/post for pre-post outcomes | `build_run_record(outcome, files, data=None, post=None, merged=0)`; `files` always passed by the manager (`sha256` null when hashing fails); counts zero/null when data/post absent. Write sites named: `_complete_pdf_summary`, `_on_pdf_dialog_closed`, `_on_pdf_error`. |

## Nits

- Placeholder literal unified: `?` + stripped raw date → `?05/01/2026`.
- Census over-count direction recorded in Risks; `parsed > on_document` renders
  `"{parsed} rows were read; the document count is {on_document}."` with no gate.
- `Dropped` is a flag on the row (keeps its state; restorable by checking when
  postable), not a state; Drop disabled for `Possible match`.
- `unverified_count` now counts the `Unverified` state; listed as a behaviour
  delta and a summary test.
- `PostSummary.errors` removed; unexpected per-row exceptions go into `refused`.
- `build_run_record` takes `post` only for counts (no duplicated `accepted`
  args).
- Review/Done paths call `_on_pdf_finished` directly with an empty `PostSummary`;
  no zero-work worker or progress flash.
- Session dict is the single name (`data`/`post`); `_pdf_data` removed.
- Year-less credit-card dates recorded in Risks and Future Improvements.

## Residual risks carried to Stage 9

- Tangerine-only census with under- and over-count directions; closing balance
  not compared.
- Edited rows keep the statement id; bad-date rows need the same raw text on
  re-import; year-less dates are not year-stable.
- Merge confirm stays on the GUI thread and outside the log (only `merged`
  count); merge helpers keep their date fallback.
- No whole-file credit-card check; all credit-card rows Unverified.
- Run log plaintext, capped, no hash chain.
- Wrapper is a non-production compatibility path using the legacy review dict.
