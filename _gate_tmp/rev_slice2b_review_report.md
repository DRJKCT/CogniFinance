# Review report — t_fm6i0or9 (Local AI Slice 2b-1), reviewer `rev-slice2`

Verdict: **PASS / approved** (2026-12-23, reviewer actor `rev-slice2`; independent of `impl-slice2b`).
Card status after action: `done`; review handoff #212, `verdict=approved`, 10/10 criteria verified, 3 test records; claim cleared.

## Independent runs (current tree)

| Run | Result |
|---|---|
| 2b-1 focused (11 files) | **673 passed**, 38 warnings, 168.92 s, **exit 0** (`rev_slice2b_focused.log`) |
| Gate 1 `pytest test -q --ignore=test/ui` | **1920 passed, 35 skipped, 367 warnings, 4 subtests passed**, 402.62 s, **exit 0** (`rev_slice2b_gate1.log`) |
| Gate 2 `pytest test/ui -q` | **569 passed**, 3 warnings, 419.24 s, **exit 0** (`rev_slice2b_gate2.log`) |

Counts match the handoff exactly. Gate 1 grew 1574 → 1920 (+346 = 290 new-file tests + 56 new tests in the modified files); Gate 2 unchanged at 569.

## Harness CLI (my run, TMP/TEMP at OS temp outside the repo, exit 0)

Report: `_gate_tmp/rev_slice2b_harness/report.{json,md}`; console: `rev_slice2b_harness.log`.
Normalised for `latency_ms`/`peak_python_mb`, my report equals the implementer's `_gate_tmp/slice2b/report.json`.

- `template` and `positional`: 14 attempted, 397 label/extracted/paired/correct; recall=precision=row_accuracy=row_accuracy_min_doc=1.0; silent_wrong_rows 0 / silent_wrong_docs 0 / flagged 0; abstention 2 ok / 0 unexpected / 0 missing; census 14 ok / 0 unknown / 0 mismatch; oracle 14 checked / 0 mismatch; failure_counts `LAYOUT_UNRESOLVED` 1 + `NO_TEXT_LAYER` 1; states Ready 376 / Unverified 18 / Cannot post 3 (others 0).
- `auto`: identical aggregates with census 13 ok / 1 unknown (`cibc_credit_clean` deterministic, no count); producers deterministic for `cibc_credit_clean` and `tangerine_bank_clean`, `template:<id>` for the other twelve expected-rows documents.
- `deterministic` baseline recorded unchanged: 6 attempted, 18 label, 15 extracted/paired, 13 correct, recall 0.833, precision 1.0, row_accuracy 0.722, silent 2/2, abstention 2 ok / 8 unexpected, `ORACLE_MISMATCH` 1, census 2 ok / 4 unknown, `UNSUPPORTED_FORMAT` 10, `MISSED_ROW` 3 cause `UNMATCHED_LINES`, Ready 6 / Unverified 9.
- `bar.pass` true; all three producers pass every check incl. `state_counts` and `forbidden_codes` = []; `templates_digest` `fb60415d7833a73d69d7e90a9e43c966d5cedf8bfdb533dff70a3c83ba065fb1`; no `CENSUS_MISMATCH`/`ORACLE_MISMATCH`/`CURRENCY_MISMATCH`/`PARSE_ERROR` for template/positional/auto.
- Per-document rows/states/producer/oracle/census for all 15 named documents match the expected table; `generic_credit_card_mismatch` is Cannot post ×3; `headerless_ambiguous` → `LAYOUT_UNRESOLVED`; `scanned_empty` → `NO_TEXT_LAYER`.

## CAD-ledger EUR check (my run, `_gate_tmp/rev_slice2b_cad.py`)

`european_comma_bank` via `TemplateRowSource` through `prepare_worksheet`:
- CAD base: 4 rows `Cannot post`, each with `"This statement is in EUR, but the ledger's base currency is CAD. Posting would label the amounts with the wrong currency."`; `balance_check` stays `ok`; postable [].
- EUR base: 4 rows `Ready`, `statement_currency="EUR"`, reasons (); postable 4.

## Probe, verify_dist, baseline diff, scope

- Probe: default `extract_table()` returned `None` on both `generic_bank_columns` and `generic_credit_card_columns`; tuned text-strategy only recovers cells; Alternative M not adopted; recorded in `probe_extract_table.json`/`evidence.txt`.
- verify_dist: no `dist/` exists (CLI exits 1 "bundle directory does not exist"); `verify_statement_templates` on the real seven in a fake `_internal` → `[]`; six files → missing-file problem.
- 2a-baseline diff (handoff bundle): `statement_corpus.py` byte-identical; `parser_integration.py` only `statement_currency` passthrough + `.info`→`.debug`; `worksheet.py` only 2b-1 fields/override/recompute/post guard (`_coverage_state` untouched); `statement_eval.py` only producer registration + `templates_digest`; `test_statement_eval.py` removals limited to contract-forced baseline/CLI/registry updates + the currency test, which is strengthened (silent 0 / flagged 1, codes `CURRENCY_MISMATCH` ×2, state Cannot post).
- Scope: only the listed source/packaging/Changelog files and the 4 new + 4 listed modified tests changed; `docs/designs` untouched (mtime 12-21); `import_run_log.py` v1, `import_manager.py`, `pdf_import.py` (PdfWorksheetThread deterministic; `_default_row_source`/`PDFImportThread` untouched), `ledger.py`, requirements unchanged; no model/OCR/new dependency; APP_VERSION 0.9.73 unbumped.

## Deviations (all accepted)

1. 2a currency test update — contract-forced by D13/R7; strengthened, not weakened.
2. `_on_edit` clears `total_rejected` — verified directly: editing a total-rejected row to an unreadable amount keeps its own reason (`total_rejected=False`) while the other rows get the uncheckable reason; fixing the amount restores all Unverified.
3. CR-suffixed credit row via the credit-card template — design inference order (CR/DR before `CREDIT_CARD`).
4. `find_date_shapes` non-overlapping leftmost-longest — `Nov 05 Nov 06` → two tokens; `05 Nov 2025` → one.
5. `total` only with `cr_dr`/`credit_card_charges` — all seven shipped comply.
6. `category`/`ignored` default-vocabulary binding — template columns ∪ default vocabulary; template's own binding wins same-length tie; both detected.

## Non-blocking notes (do not block c1–c10 or the 2b-2 bar)

- Exactly-zero credit-card amount is not skipped as `UNSUPPORTED_CREDIT_ROW` (Component 6 line 628 says negative/parenthesised/CR; R4 says non-positive); the line builder drops `amount == 0`, so it becomes a census shortfall and is never posted; unexercised.
- Default `total` token is substring-matched, so a real row whose description contains "total" is treated as boilerplate; synthetic corpus excludes it by construction; D15 real-corpus hand-off is the guard.
- `_valid_date_format` accepts directive-free literal formats (e.g. "foo"); invalid directives like `%Q` are rejected.
- Header line needs ≥2 detected columns; all shipped templates require ≥3.

## Stray artifacts / repo hygiene

No `probe_*` or `cf_2b1_*` dirs remain; only pre-existing `tmpyn4k6v3c` (2026-12-21 08:58, owner-only DACL, unrelated to this card). No generated PDFs/labels/manifests at repo root; no `dist/`; OS temp clean. The snapshot has no git HEAD/objects (`.git` only `hooks`), so no commit could be or was made. Scratch/log files only under `_gate_tmp/rev_slice2b_*`.
