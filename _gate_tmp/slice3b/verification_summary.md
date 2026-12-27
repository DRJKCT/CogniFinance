# Slice 3b verification summary (card `t_q93ntajp`, implementer `impl-slice3b`)

Environment for every pytest run (the Slice 2/3a sandbox workaround):
`TMP/TEMP=C:\Users\Jeremy\Project\CogniFinance_working\_gate_tmp\s1tmp`,
`PYTHONPATH=C:\Users\Jeremy\Project\CogniFinance_working\_gate_tmp\compat`,
`QT_QPA_PLATFORM=offscreen`, `QT_API=pyside6`,
interpreter `C:\Users\Jeremy\Project\.venv\Scripts\python.exe`, cwd the workspace.
Harness CLI runs used the DSH sandbox temp
`C:\Users\Jeremy\AppData\Local\Temp\dsh-Lvo0vO` (outside the repo, writable) for
the fake environment (`slice3b_fake_env`) and the harness's auto temp dir.

## Commands and results

| Command | Result | Log |
|---|---|---|
| model focused (10 files: `test_model_extract.py`, `test_model_runtime.py`, `test_statement_challenge.py`, `test_auto_row_source.py`, `test_statement_eval.py`, `test_statement_corpus.py`, `test_row_source.py`, `test_worksheet.py`, `test_import_worksheet_dialog.py`, `test_import_manager_pdf_worksheet.py`) | **657 passed**, 45 warnings, 321.71 s, **exit 0** | `focused_model.log` |
| 2b-1 focused (11 files: `test_positional_extract.py`, `test_auto_row_source.py`, `test_statement_templates.py`, `test_import_rules_base_currency.py`, `test_statement_eval.py`, `test_worksheet.py`, `test_import_worksheet_dialog.py`, `test_import_run_log.py`, `test_row_source.py`, `test_parser_integration.py`, `test_parser_census.py`) | **746 passed**, 48 warnings, 211.74 s, **exit 0** | `focused_2b1.log` |
| 2b-2 focused (5 files: `test_auto_row_source.py`, `test_row_source.py`, `test_import_manager_pdf_worksheet.py`, `test_p1_import_correctness.py`, `test_pdf_import_ids.py`) | **184 passed**, 28 warnings, 49.01 s, **exit 0** | `focused_2b2.log` |
| gate 1 `python -m pytest test -q --ignore=test/ui` | **2173 passed, 35 skipped, 4 subtests passed**, 381 warnings, 555.93 s, **exit 0** | `gate1.log` |
| gate 2 `python -m pytest test/ui -q` | **569 passed**, 3 warnings, 392.23 s, **exit 0** | `gate2.log` |
| 3b test file (25 new + 71 existing) `pytest test/test_auto_row_source.py -q` | **96 passed**, 12 warnings, 41.99 s, **exit 0** | `dev_auto_row_source.log` |
| 16-document app-path regression `pytest test/test_auto_row_source.py::test_app_path_16_document_regression_with_the_model_enabled -q` | **1 passed**, 2 warnings, 5.24 s, **exit 0** | `app_path_16.log` |
| `python statement_eval.py --synthetic --validate-corpus` | **exit 0**, `Corpus valid: ... 16 documents`, `census 16/16 ok` | `validate_16.log` |
| `python statement_eval.py --synthetic --producer deterministic,template,positional,auto,model --local-ai-config <fake cfg> --md _gate_tmp/slice3b/regression_report.md --json _gate_tmp/slice3b/regression_report.json` | **exit 0**; see below | `regression_run.log`, `regression_report.json`, `regression_report.md`, `harness_summary.txt` |

Baseline before this card (3a, same tree): model focused 632, 2b-1 focused 721,
2b-2 focused 159, gate 1 2148 + 35 skipped + 4 subtests, gate 2 569. The deltas
are exactly the 25 new tests in `test/test_auto_row_source.py` (632+25=657,
721+25=746, 159+25=184, 2148+25=2173); no existing test changed and gate 2 is
unchanged.

## Post-change full-suite re-run (green-gate evidence)

After the card was submitted (no source/test file changed after
`test/test_auto_row_source.py` at 20:34:37; `pdf_import.py` 20:30:07,
`test/conftest.py` 20:30:12), both full gates were re-run on the unchanged tree
on 2026-12-26 21:06–21:22:

| Command | Result | Log |
|---|---|---|
| `pytest test -q --ignore=test/ui` | **2173 passed, 35 skipped, 4 subtests passed**, 381 warnings, 555.16 s, **exit 0** | `gate1_recheck.log` |
| `pytest test/ui -q` | **569 passed**, 3 warnings, 405.01 s, **exit 0** | `gate2_recheck.log` |

(RUN start 21:06:06; gate1 exit 0 at 21:15:25; gate2 exit 0 at 21:22:16 —
`status.txt`.) Same counts as the first gate run.

## 16-document harness regression (harness side unchanged)

- `bar`: exactly four keys (`applies_to`, `thresholds`, `producers`, `pass`);
  `bar.pass=true`; `reason` absent.
- `model`: `evaluated=false`, `decisive=false`, `status="not_evaluated"`,
  `pass=null`, `reason="the 16-document corpus is the geometry bar corpus; the
  model decision is not evaluated"`, `census={checked:16, ok:16, mismatched:0}`,
  `value={14,14,0,0,0}`.
- `auto`: 14 attempted, 397 label/extracted rows, `Ready 376 / Unverified 18 /
  Cannot post 3`, failures `LAYOUT_UNRESOLVED=1, NO_TEXT_LAYER=1`.
- `deterministic` baseline unchanged: 6 attempted, 18 label, 15 extracted, 13
  correct, 2 silent-wrong, `ORACLE_MISMATCH=1`, `Ready 6 / Unverified 9`.
- model rows identical to `auto` for all 14 auto-resolved documents (producer,
  rows and state counts); `scanned_empty` -> `NO_TEXT_LAYER`;
  `headerless_ambiguous` -> model rows 3, `Unverified 3` (reported, not gated).

## 16-document app-path regression (item 15 / CUJ 12)

`test_app_path_16_document_regression_with_the_model_enabled` runs all 16
synthetic PDFs through the default `PdfWorksheetThread` with the fake runtime
configured (per-document ledger in the document's currency, as the 2b-2
app-default tests do):

- 14 auto-resolved documents: same producer, oracle, rows and states as the
  harness `auto` producer — **397 rows, Ready 376 / Unverified 18 / Cannot
  post 3**.
- `scanned_empty`: `NO_TEXT_LAYER`, zero rows, no child.
- `headerless_ambiguous`: reported as model rows (3 rows, `Unverified` x3,
  producer `model`, oracle `none`, 3/3 census); the harness reports the same 3
  rows with 2 silent-wrong `AMOUNT_SIGN`/`DIRECTION_MISMATCH` for its `model`
  producer (not gated on the 16-document corpus).
- Exactly one child / one chat event (`lines == 4`) for the whole run; the
  child is dead after the run (no orphan); the clean/scanned/template files
  never spawned a child.

## Files changed

- `pdf_import.py` (product wiring only): `build_model_row_source` imported;
  `PdfWorksheetThread.__init__` sets `_cancelled` / `_last_fraction` and, when
  `row_source is None`, builds `build_model_row_source(cancel=lambda:
  self._cancelled, notify=self._activity)` and passes it to `AutoRowSource`;
  `_progress` records `_last_fraction`; new `_activity(message)` emits
  `progress_signal` with `int(self._last_fraction * 100)`; `run()` has a
  `finally` that calls `close()` on the row source when present.
  `request_cancel`, `_default_row_source()` and `PDFImportThread` unchanged.
- `test/conftest.py`: new autouse `isolate_local_ai_config` fixture pointing
  `config.LOCAL_AI_CONFIG_PATH` at a non-existent `local_ai.json` in a per-test
  temp directory (restored by `monkeypatch`).
- `test/test_auto_row_source.py`: 25 new tests (thread wiring, stage messages,
  cancel/close, clean/scanned no-spawn, CUJ 4–11 app path, 16-document app-path
  regression, config isolation); the 71 existing tests are unchanged.

No other product/test/doc file was modified (see `scope_check.txt`; mtimes).
No dependency added; no commit (this workspace has no usable git repo); no
real model run; no `pdf_import`/`worksheet`/dialog/manager/run-log/parser/
import-rules/templates/config/model modules were changed.

## Notes / deviations

1. **Stage-message order on the first model file**: the pinned emission points
   are `Checking local model…` in `ModelRowSource.parse`, `Reading <file> with
   the local model…` in `extract_with_model` before the request, and `Loading
   local model…` in `ModelRuntime.start()` when a start runs. Because the child
   is started lazily inside the first `chat()` call, the observed order on the
   first model file is Checking -> Reading -> Loading (all at the thread's
   per-file fraction); a second model file emits only Reading. The tests pin
   this exact sequence; no product behaviour was changed for it.
2. **Single-file cancel nuance (existing worksheet behaviour, unchanged per
   D14)**: `prepare_worksheet` sets `cancelled=True` when it sees the cancel
   flag before the next file; when the cancel arrives during the only file's
   model read, that file gets `MODEL_CANCELLED` (one message, zero rows, child
   killed, nothing posted) and the run ends, but `WorksheetData.cancelled` is
   False because no next-file check runs. The app-path cancel test therefore
   uses two files and asserts `cancelled=True`, the second file never parsed,
   and the run stopping; a single-file cancel still gets the one
   `MODEL_CANCELLED` file error, zero rows and nothing posted. `worksheet.py`
   was not changed (out of 3b scope).
3. No contract conflict was found; no out-of-scope change was needed.
4. Pre-existing (from before 3b) empty stray dirs `statement_corpus_ccqge080`
   and `statement_corpus_mu5wdqpa` remain in the repo root (mtime 19:01); no
   new stray dirs were created by 3b (root dirs modified after 20:20 are only
   `test`, `_gate_tmp`, `__pycache__`).
