# Stage 9 — Resolution Report

**Target:** `docs/designs/prewrite_import_worksheet.md`
**Findings resolved:** `worksheet_implementation_readiness_report.md`
**Decision:** apply the blockers, majors and nits, then run the one allowed
Stage 9 re-audit.

## Blockers

| Finding | Resolution |
|---|---|
| B1 test file boundary | New `test/test_import_manager_pdf_worksheet.py` (Create) owns the app-path tests, the `not_posted` detail case, the `unverified_count` summary case and the bad-date rejection case; item 18 names `test_p1_7_concurrency_hardening.py` (Modify) and lists the unchanged suites including `test_pdf_rejection_detail.py`, `test_parsers.py`, `test_core_finance.py`, `test_parser_integration.py`. The focused command includes all of them and the new file. |
| B2 `exc_info` logging | `prepare_worksheet`'s per-file `except` calls `logger.exception("PDF Import: %s failed: %s", file_name, error)` on logger `worksheet` at ERROR before recording `FileRecord.error`; the wrapper does not log a second time. `test_p1_import_correctness.py` stays unchanged. |
| B3 `validate_after_edit` / precedence | `validate_after_edit(tx, ledger, file=None)`; row rules → `Cannot post`; else `mismatch` → `Needs a check`; else `Ready` iff `file.oracle == "balance_chain"` and `balance_check == "ok"`; else `Unverified`. The dialog passes the row's `FileRecord`; prepare uses the same precedence; state-matrix tests added. |
| B4 parser census test / seam | `count_tangerine_bank_rows(text)` is a pure helper; `_parse_tangerine_bank_statement_full` returns `rows_on_document`; `parse_statement_to_transactions` copies it into diagnostics and sets `oracle` from `opening_balance`. `test_parser_census.py` drives the pure parser and computes `shortfall` itself, and uses a monkeypatched `parser_integration.pdfplumber.open` stub for the CIBC/credit-card diagnostics. |
| B5 outcome ordering | Decision 22 and all copies: `cancelled → cancelled_during_post; final posted > 0 → posted; accepted > 0 → post_failed; D > 0 → duplicates_only; else nothing_to_post`. App-path test for accepted > 0, all refused, D > 0. |
| B6 edit-field contract | Decision 21: Date accepts exactly `YYYY-MM-DD` via `datetime.strptime` (year-less rejected with the copy); Amount is a positive magnitude via `simple_inputs.parse_amount`, whose `ValueError` is replaced by `"Enter an amount like 20.00."`; sign/direction preserved; `row_signed_amount` shows the signed value. Covered in item 4, Identity, copy and dialog tests. |
| B7 wrapper cancel wiring | Item 5 and Decision 12: the wrapper passes `cancel=lambda: self._cancelled` and the progress wrapper into `prepare_worksheet` and `post_worksheet_rows`, so the 30-row cancel test stops between rows. |
| B8 `tx["file_key"]` | Decision 5 and item 1: `attach_statement_ids` sets `tx["file_key"] = file_key` on every row, including `Cannot post`; tests assert it. |
| B9 match keys | Decision 5 and Components item 2: `match` carries all six matcher keys; the legacy wrapper adds `"file"` to each suggestion; tests assert the six keys and the legacy `"file"`. |
| B10 oracle seam and predicate | Decision 23, Components 7, Census, item 7, Risks: count after the skip-keyword filter; start-anchored date; ≥2 amount matches after the date; `amounts[-2]` non-zero; keyword-skipped lines not counted and recorded in Risks/Future Improvements; candidates that pass the filter and fail to parse appear in `skipped_lines`. Tests cover footer, zero-amount, keyword-skipped and lost-row cases. |

## Majors

- **M1 cancelled post skips merge dialog** — Components 6 and Thread lifecycle:
  `_on_pdf_finished` checks `session["post"].cancelled` and calls
  `_complete_pdf_summary(..., declined=None, merged=0, merge_errors=[])`; test
  added.
- **M2 thread signatures** — `PdfWorksheetThread(files, ledger, bank=None,
  statement_type="auto", row_source=None, parent=None)` and
  `PdfPostThread(data, accepted_keys, ledger, allow_possible_match=False,
  parent=None)`; call sites updated.
- **M3 run-log files/sha256** — `_log_files(session, data=None)` helper; from
  `data.files` when present, else basenames with `sha256: None`; no hashing in
  the manager; `build_run_record` takes the list.
- **M4 log path import style / conftest** — `import_manager` does `import
  config` and reads `config.IMPORT_RUN_LOG_PATH` at each write site; conftest
  patches `config.IMPORT_RUN_LOG_PATH` only; `STATE_DIR` clause dropped.
- **M5 `_finish_pdf_session`** — defined in Components item 6 (close progress,
  clear session and `import_thread`, re-enable button) and named in Thread
  lifecycle.
- **M6 three log write sites** — named in item 6 and Components 6:
  `_complete_pdf_summary`, `_on_pdf_dialog_closed`, `_on_pdf_error`; required
  imports named.
- **M7 `start_pdf_import` prelude** — keeps refuse check, file picker,
  seed-account bootstrap and button disable; only worker wiring replaced.
- **M8 `not_posted` dict shape** — `{file, date, description, reason:
  "; ".join(reasons)}`; file-error entry as written; legacy order `post.refused`
  then `not_posted`.
- **M9 amount/description reason copy** — `"Amount could not be read: {raw!r}"`,
  `"Amount must not be zero."`, `"Description is empty."`; `normalize_amount`
  None rules for `None`, non-numeric text, `bool`, non-finite.
- **M10 mixed-oracle aggregate copy** — aggregate coverage omitted when oracles
  differ; no-oracle sentence only when every file is `none`; aggregate census
  omitted when any `rows_on_document` is `None`, else the sum; `lines_skipped`
  uses the summed count.
- **M11 zero-post copy for direct callers** — Decision 18 applies to every
  `_on_pdf_finished` call; the old duplicates append only when final posted > 0;
  box title in both paths; existing "However, … rejected by the ledger" wording
  kept.
- **M12 Review/Done session storage + dark mode** — empty `PostSummary` stored on
  the session before `_on_pdf_finished`; manager passes
  `is_dark=getattr(self.parent, "is_dark_mode", False)`.
- **M13 edit handoff** — Item 4 states who calls `validate_after_edit` and
  assigns `row.tx`/`state`/`reasons`/`edited`, checks postable rows, and
  recomputes labels; amount magnitude with fixed error.
- **M14 ordering tie-break** — `(file_index, row_index)` ascending.
- **M15 pipeline order** — stated once: read bytes/hash → parse → normalise
  amounts → validate → attach ids → matcher on valid rows → states.
- **M16 drop semantics** — Decision 25: Drop enabled except for `Already
  imported` and `Possible match`; postable dropped rows restorable by checking;
  dropped `Cannot post` rows need no restore.
- **M17 declined-worker argument plumbing** — `merged`/`merge_errors` stored on
  the session before the second thread starts; `_on_pdf_declined_finished`
  reads them.
- **M18 `preflight_row` specifics** — `period_lock_violation(date_str,
  [line[0] for line in lines])`; `line[0]` unpacking; `try/except ValueError`;
  malformed `tx` returns a reason.
- **M19 `build_run_record` files type** — `[{"name", "sha256"}]`; hashing owner
  is the manager's `_log_files`.

## Nits

- Focused command includes `test_pdf_rejection_detail.py`, `test_parsers.py`,
  `test_core_finance.py`, `test_parser_integration.py`, and the new app-path
  file; interpreter note added.
- `AGENTS.md`: both occurrences (lines 2 and 16).
- `tour_steps.py`: step `id="money.import"`, old sentence quoted, following
  sentence untouched.
- "as in Components item 4 and 'Dialog layout and copy strings'"; multi-line
  scoped to coverage/census; primary label `"Review {d} possible duplicates"`
  (singular `"Review 1 possible duplicate"`); CUJ 5 already matches.
- Item 5 splits the workers and gives `finished_signal(imported, review)` and
  `review["error"]` semantics.
- Item 2 lists the six constants and the `REJECTED` → "Cannot post" mapping.
- Item 3 uses `max_lines`; `build_run_record` signature final.
- Item 6 restores the conditional and the `imported_id` → row-key mapping.
- `normalize_amount` spelling everywhere (Decision 5, items 1–2, validation);
  progress dialog's `canceled` signal noted as Qt spelling.
- `test_parser_census.py` restores "lost to a skip" wording.
- Items 13–18 restore qualifiers or point to "Tests and seams".
- Manual checks: per-CUJ bullets, Ready-or-Unverified wording, 900×600.
- Changelog: bold `**Pre-write import worksheet**` subsection after
  `**Simple Review queue**`; heading unchanged, no version digits; header literal
  `For CogniFinance ver 0.9.73`.
- 2-decimal id equality qualified in Decision 5 and Risks.
- `normalise`/`normalize` resolved to `normalize_amount`.

## Residual risks

- Tangerine-only census; keyword-skipped date-anchored rows invisible;
  `amounts[-2]` candidate can raise a shortfall with `lines_skipped == 0` when
  the parser drops for an empty description.
- Closing balance not compared; year-less parsed dates not year-stable; edited
  rows keep the statement id; bad-date rows need the same raw text on re-import.
- Merge confirm stays on the GUI thread and outside the log; no whole-file
  credit-card check; run log plaintext/capped.
- Wrapper is a non-production compatibility path with the legacy review dict.
