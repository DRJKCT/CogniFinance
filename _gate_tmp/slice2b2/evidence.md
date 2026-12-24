# Local AI Slice 2b-2 — implementer evidence

Card: `t_ksa0u1st` (board `cognifinance-bug-remediation`), actor `impl-slice2b2`.
Date: 2026-12-23 (America/Toronto). No commit was made; `.git` is the empty stub.

## Changed files (hash-verified)

| File | Change |
|---|---|
| `pdf_import.py` | `from positional_extract import AutoRowSource`; `PdfWorksheetThread.__init__` builds `AutoRowSource(parser=lambda path, ledger, bank=None, statement_type="auto": parse_statement_to_transactions(path, ledger, bank=bank, statement_type=statement_type))` when `row_source is None`. `_default_row_source()` and `PDFImportThread` untouched. |
| `test/test_auto_row_source.py` | 2b-1 default-source assertion flipped to `AutoRowSource`; `PDFImportThread`/`_default_row_source()` deterministic assertions kept; late-bound parser-seam test now expects `AutoRowSource`'s copied diagnostics with `producer == "deterministic"`; 11 app-default tests added (CUJ 3–9, CUJ 11, parser `RuntimeError`). |
| `Changelog.md` | `[Unreleased]` subsection **Automatic statement layout fallback** added after the 2b-1 subsection. No `[x.y.z]` heading, no `APP_VERSION` bump (`0.9.73` unchanged). |

Before/after SHA-256 comparison (`before_*_hashes.txt` vs `after_*_hashes.txt`):

- root `*.py` + `Changelog.md`: only `pdf_import.py` and `Changelog.md` differ.
- `test/*.py`: only `test_auto_row_source.py` differs (`test_row_source.py`,
  `test_import_manager_pdf_worksheet.py`, `test_p1_import_correctness.py`,
  `test_pdf_import_ids.py` unchanged).
- `docs/designs/**`: no differences.
- `dist/` does not exist, so no rebuild / `verify_dist.py` was expected or run.
- No model, OCR, new dependency, run-log change (v1) or ledger-schema change.

## Red/green timeline

1. Red (`red_focused.log`): `pytest test/test_auto_row_source.py -q` before the
   default flip — **11 failed, 45 passed, exit 1**. Failures: the default-source
   assertion, the late-bound seam producer stamp, and the app-default cases
   (generic bank, wrapped CIBC ×2, Tangerine credit total, total mismatch,
   headerless ×2, scanned, EUR-on-CAD) because the default was still the
   deterministic parser.
2. Green (`green_auto_row_source.log`): after the two-line `pdf_import.py`
   change — **56 passed, exit 0**.
3. Focused command (`focused.log`):
   `pytest test/test_auto_row_source.py test/test_row_source.py test/test_import_manager_pdf_worksheet.py test/test_p1_import_correctness.py test/test_pdf_import_ids.py -q`
   → **136 passed, exit 0** (14.48s).
4. Gate 1 (`gate1.log`): `pytest test -q --ignore=test/ui`
   → **1931 passed, 35 skipped, 4 subtests passed, exit 0** (381.42s / 6:21).
5. Gate 2 (`gate2.log`): `pytest test/ui -q`
   → **569 passed, exit 0** (413.89s / 6:53).
6. CUJ 10 harness re-run (`cuj10_harness.log`):
   `python statement_eval.py --synthetic --producer deterministic,template,positional,auto`
   → **Bar: pass=true, exit 0**; `auto` 14 attempted / 397 rows / recall,
   precision, row_accuracy 1.0 / states Ready 376, Unverified 18, Cannot post 3
   / census 13 ok + 1 unknown / oracle 14 checked, 0 mismatch; `template` and
   `positional` 14 attempted / 397 rows / 1.0 / census 14 ok; deterministic
   baseline unchanged (6 attempted, 18 label rows, 15 extracted, 13 correct,
   2 silent-wrong, 2 silent-wrong docs). Matches the owner-approved 2b-1 report.

Sandbox workaround used for all pytest runs: `TMP`/`TEMP` under
`_gate_tmp/s1tmp`, `PYTHONPATH` including `_gate_tmp/compat`,
`QT_QPA_PLATFORM=offscreen`, `QT_API=pyside6`, production
`C:\Users\Jeremy\Project\.venv\Scripts\python.exe`. No test/source workaround.

## Acceptance criterion → evidence

- **c1**: `pdf_import.py` changed exactly as above; `_default_row_source()` and
  `PDFImportThread` unchanged (root hash comparison; focused/gate1 pass
  `test_row_source.py`, `test_p1_import_correctness.py`,
  `test_pdf_import_ids.py`); no other product file changed.
- **c2**: `test/test_auto_row_source.py` default assertion flipped; compatibility
  and `_default_row_source()` deterministic assertions kept; `test_row_source.py`
  unchanged; `test_import_manager_pdf_worksheet.py` and
  `test_p1_import_correctness.py` green (focused 136 passed; gate 1).
- **c3** (all through `PdfWorksheetThread` default → `prepare_worksheet`):
  - `test_app_default_generic_bank_is_template_ready_and_posts_cuj3`:
    `generic_bank_columns` → `template:generic_bank_columns`, oracle
    `balance_chain`, 4 × `Ready`, `"Balance check passed for all 4 rows."`,
    `"4 of 4 rows on the document were read."`, all rows checked by default;
    posts 4 transactions; reconciled re-import → 4 × `Already imported`,
    nothing checked/posted.
  - `test_app_default_clean_cibc_and_tangerine_stay_deterministic_cuj9`:
    clean CIBC → `deterministic`, `none`, 3 × `Unverified`, none sentence,
    `"Completeness cannot be checked for this format."`; clean Tangerine bank
    → `deterministic`, `balance_chain`, 3 × `Ready`,
    `"Balance check passed for all 3 rows."`, `"3 of 3 rows on the document
    were read."`.
  - `test_app_default_wrapped_cibc_joins_the_continuation_cuj8[auto_detect]`
    (`bank=None, statement_type="auto"`) and `[cibc_preselected]`
    (`bank="cibc", statement_type="auto"`): `template:cibc_credit_card`, no
    skipped lines, descriptions `COFFEE / AMAZON ORDER 5678 / TRANSIT`, 3 ×
    `Unverified`, none sentence.
  - `test_app_default_tangerine_credit_total_matches_and_posts_cuj4`:
    `template:tangerine_credit_card`, `statement_total`, declared 120.00,
    rows total 120.00, `statement_total_ok=True`, 3 × `Unverified` (never
    `Ready`), matched coverage sentence, checked by default; posts 3 outflows
    (debit `Uncategorized Expense`, credit `Credit Card`).
  - `test_app_default_credit_card_total_mismatch_blocks_the_file_cuj5`:
    `generic_credit_card_mismatch` → 3 × `Cannot post`, each with
    `"Statement total does not match the rows read: printed 121.00, rows sum
    to 120.00."`, `total_rejected=True`, mismatch coverage sentence, nothing
    checked, `primary_action == ("done", [])`, posts nothing; editing the
    mis-read row with `apply_amount_edit` + `validate_after_edit` +
    `recompute_statement_total` (what the dialog does) → rows `Unverified`,
    matched coverage sentence, checked by default, and posting succeeds with
    the edited 71.00 amount.
  - `test_app_default_headerless_abstains_with_one_file_error_cuj6`: one file
    error `"Unrecognised statement layout. The PDF was not imported."`
    (`LAYOUT_UNRESOLVED`), zero rows, no coverage/census, primary `None`.
  - `test_app_default_headerless_does_not_block_the_other_files_cuj6`:
    `[headerless_ambiguous, generic_bank_columns]` → file 0 error with zero
    rows; file 1 staged as 4 × `Ready`; mixed per-file coverage/census clauses;
    only the 4 good rows post.
  - `test_app_default_scanned_pdf_reports_no_text_layer_cuj7`:
    `"This PDF has no readable text; it may be a scanned image. Nothing was
    imported."` (`NO_TEXT_LAYER`), zero rows.
- **c4**:
  - `test_app_default_cad_ledger_eur_statement_refused_by_currency_guard_cuj11`:
    CAD-base ledger + `european_comma_bank` (Auto Detect) →
    `template:european_comma_bank`, 4 × `Cannot post` with
    `"This statement is in EUR, but the ledger's base currency is CAD. Posting
    would label the amounts with the wrong currency."`, coverage
    `"Balance check passed for 0 of 4 rows."`, census `"4 of 4 rows on the
    document were read."`, nothing checked/postable, posts nothing; EUR-base
    ledger → 4 × `Ready`, `"Balance check passed for all 4 rows."`.
  - `test_app_default_parser_runtime_error_fails_the_file_without_fallback`:
    monkeypatched `pdf_import.parse_statement_to_transactions` raises
    `RuntimeError("statement parser exploded")` → file error
    `"statement parser exploded"`, `failure_code="PARSE_ERROR"`, zero rows
    (the generic-bank template would have produced 4 rows if the chain fell
    back), no coverage/census, posts nothing.
  - No wrong-format file reaches the worksheet: all abstain/error cases above
    assert `data.rows == []`; the mixed-file run stages rows only for the good
    file.
- **c5**: Changelog subsection present; `APP_VERSION` still `0.9.73`; no
  commit; no model/OCR/new dependency; no run-log or ledger-schema change;
  `docs/designs/**` hash-unchanged.
- **c6**: focused + both gates green with counts/exit codes above; CUJ 3–11
  app-path checks recorded here and in the tests; manual 900×600 visual pass
  is **pending user check** (not claimed done).

## CUJ coverage notes / user checks

- **CUJ 3**: app-default rows/coverage/census/checks/posting/re-import are
  automated. `Already imported` is asserted after reconciling the posted rows
  (the duplicate matcher runs before the statement-id check, as documented in
  `test/test_pdf_import_ids.py`; an unreconciled re-import may show `Possible
  match` instead — existing Slice 1 behaviour, covered by existing tests and
  the manual re-import check).
- **CUJ 4**: app-default rows/coverage/checks/posting automated. The 900×600
  visual copy check is **pending user check**.
- **CUJ 5**: app-default mismatch blocking + edit-recovery automated. Drop /
  tick-back / Select-all recompute and the stale-accept post guard are covered
  by the existing 2b-1 tests in `test/test_import_worksheet_dialog.py` and
  `test/test_worksheet.py` (green in gate 1); the 900×600 visual pass is
  **pending user check**.
- **CUJ 6**: single-file error and mixed-file isolation automated.
- **CUJ 7**: scanned message + zero rows automated.
- **CUJ 8**: Auto Detect and CIBC-preselected wrapped descriptions automated.
- **CUJ 9**: clean CIBC/Tangerine deterministic states/census/coverage
  automated.
- **CUJ 10**: 2b-1 owner-approved harness bar report; re-run in
  `cuj10_harness.log` → `Bar: pass=true`.
- **CUJ 11**: CAD-base refusal + EUR-base Ready automated.
- Remaining manual/user checks: the owner-facing 900×600 worksheet visual pass
  for CUJ 4/5; manual re-import UI behaviour; manual CUJ 3–11 walkthrough in
  the real app (offscreen tests cover the engine/worksheet path, not rendered
  pixels).

## Deviations / notes

- None from the product contract: `pdf_import.py` is the two-line default
  change; `_default_row_source()` and `PDFImportThread` are untouched.
- Test-only adjustment beyond the literal flip: the 2b-1 late-bound seam test
  (`test_default_row_source_keeps_the_late_bound_parser_seam`, renamed
  `test_auto_default_keeps_the_late_bound_parser_seam`) previously asserted
  `"producer" not in diagnostics` (a `DeterministicRowSource` identity
  property). With `AutoRowSource` as the default the same monkeypatch seam
  still holds, but `AutoRowSource` copies the diagnostics and stamps
  `producer == "deterministic"`; the test now asserts that. The identity /
  no-copy contract remains pinned by
  `test_deterministic_row_source_producer_name_and_identity` and
  `test_auto_row_source_copies_the_deterministic_diagnostics_before_stamping`.
- The probe script `probe_app_default.py` / `probe_app_default.log` was a
  read-only pre-test check of the expected Auto Detect outcomes; its temp
  corpus/DB directory was removed.

## Green-gate confirmation re-run (after card submission; tree unchanged)

Re-ran the suites on the unchanged tree to confirm the green gate. The
changed-file SHA-256 values at confirmation time were identical to the tested
values: `pdf_import.py` `0002D0E6…`, `Changelog.md` `4D0A58BF…`,
`test_auto_row_source.py` `399F9C5B…`; the first gate logs already post-dated
the last edit (9:27 PM files vs 9:28/9:34/9:41 PM logs).

- `focused_confirm.log`: focused command → **136 passed, exit 0** (14.32s).
- `gate1_confirm.log`: `pytest test -q --ignore=test/ui` → **1931 passed,
  35 skipped, 4 subtests passed, exit 0** (384.33s / 6:24).
- `gate2_confirm.log`: `pytest test/ui -q` → **569 passed, exit 0**
  (415.25s / 6:55).
