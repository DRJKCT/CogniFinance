# Slice 2 Handoff Summary — FINAL (2026-12-23)

Local AI Slice 2 (statement measurement and positional extraction) of
CogniFinance: **implementation complete** — all three cards are done and
approved. Remaining work is owner-side (commit, manual visual checks) and the
real-corpus hand-off, then Slice 3.

Portable package: `Slice2_handoff_2026-12-23.zip` in the workspace root (supersedes
the 2026-12-21 2a-only zip). Hindsight page id: `kp-7ca29a334b644d3da01242418a0ac28d`
(bank `coding-agent::CogniFinance_working`).

## Status at a glance

| Item | State |
|---|---|
| Design (EGM review Stages 5–9) | **Finalised** — `docs/designs/measurement_and_positional_extraction.md`, 1,223 lines, SHA-256 `1A8A25EA968AB0B4563F603097B5CC074DC4D49030F8D72D155A8D6E92184F5A` |
| Card **2a** — measurement substrate + structured failure fields | **DONE** — `t_jfzd1kec`, approval handoff #210, 8/8 criteria, attempt 1 |
| Card **2b-1** — positional engine, 7 templates, row sources, worksheet `statement_total` + base-currency guard, config/packaging | **DONE** — `t_fm6i0or9`, approval handoff #212, 10/10 criteria, attempt 1 |
| Card **2b-2** — `PdfWorksheetThread` default flip to the automatic chain | **DONE** — `t_ksa0u1st`, approval handoff #214, 6/6 criteria, attempt 1 |
| Owner manual checks | **PENDING** — 900×600 visual copy pass for CUJ 4/5; manual re-import UI behaviour; manual CUJ 3–11 walkthrough in the real app |
| Commit | **OWNER** — workspace `.git` is an empty stub (only `hooks/`); the agent made no commits; commit from your repo checkout |
| Real-corpus hand-off (D15) | **PENDING** — owner labels ≥20 real statements per `docs/statement_corpus.md`; `--validate-corpus` then `--corpus`; record report/decision; a miss triggers a follow-up card |
| Slice 3 (local model) | **NOT STARTED** — the harness takes a model `RowSource` as another producer |

Board: `cognifinance-bug-remediation` at `http://127.0.0.1:4777`. Interpreter:
`C:\Users\Jeremy\Project\.venv\Scripts\python.exe` (Python 3.14);
`QT_QPA_PLATFORM=offscreen`, `QT_API=pyside6`. The only other ready card on the
board is the paused packaging card `t_m6z884au`.

## Final evidence

| Check | Result |
|---|---|
| 2a focused command (10 files) | 378 passed, exit 0 |
| 2b-1 focused command (11 files) | 673 passed, exit 0 |
| 2b-2 focused command (5 files) | 136 passed, exit 0 |
| Gate 1 `pytest test -q --ignore=test/ui` | 1931 passed, 35 skipped, 4 subtests passed, exit 0 |
| Gate 2 `pytest test/ui -q` | 569 passed, exit 0 |

Reviewer `rev-slice2` independently re-ran each card's focused command and both
gates and approved (handoffs #210, #212, #214); post-approval confirmation runs
with identical counts are recorded in card comments #110, #112, #113.

**Harness bar report (2b-1, reproduced by reviewer for CUJ 10)**
`_gate_tmp/slice2b/report.{md,json}` + `_gate_tmp/rev_slice2c_harness/report.{md,json}`;
`Bar: pass=true`; every bar line passes for `template`, `positional`, `auto`:

| Producer | Attempted | Correct | Silent-wrong rows/docs | `row_accuracy_min_doc` | Recall / Precision | Abstention ok/unexp/missing | Census ok/unknown/mismatch | Oracle checked/mismatch | States Ready/Unverified/Cannot post |
|---|---|---|---|---|---|---|---|---|---|
| `template` | 14 | 397/397 | 0 / 0 | 1.0 | 1.0 / 1.0 | 2 / 0 / 0 | 14 / 0 / 0 | 14 / 0 | 376 / 18 / 3 |
| `positional` | 14 | 397/397 | 0 / 0 | 1.0 | 1.0 / 1.0 | 2 / 0 / 0 | 14 / 0 / 0 | 14 / 0 | 376 / 18 / 3 |
| `auto` | 14 | 397/397 | 0 / 0 | 1.0 | 1.0 / 1.0 | 2 / 0 / 0 | 13 / 1 / 0 | 14 / 0 | 376 / 18 / 3 |

- `deterministic` baseline (recorded, not gated): attempted 6, 18 label rows,
  15 extracted/paired, 13 correct (`recall 0.833`, `precision 1.0`,
  `row_accuracy 0.722`), 2 silent-wrong rows/docs (`DESCRIPTION_TRUNCATED` on
  `cibc_credit_wrapped` and `tangerine_bank_wrapped`), abstention 2 ok / 8
  unexpected, `UNSUPPORTED_FORMAT` 10, `MISSED_ROW` 3 cause `UNMATCHED_LINES`
  on `generic_credit_card_cibc_payee`, `oracle_checked` 5 / `oracle_mismatch` 1
  (`tangerine_credit_total`), census 2 ok / 4 unknown, states `Ready` 6 /
  `Unverified` 9 / `Cannot post` 0.
- `auto` uses the deterministic parser for `cibc_credit_clean` and
  `tangerine_bank_clean`, the template for the other twelve expected-rows
  documents.
- `templates_digest` = `fb60415d7833a73d69d7e90a9e43c966d5cedf8bfdb533dff70a3c83ba065fb1`.
- No forbidden codes (`CENSUS_MISMATCH`, `ORACLE_MISMATCH`, `CURRENCY_MISMATCH`,
  `PARSE_ERROR`) for the three bar producers.
- CAD-ledger EUR check: EUR rows against a CAD-base throwaway ledger → all 4
  `Cannot post` with `This statement is in EUR, but the ledger's base currency
  is CAD. Posting would label the amounts with the wrong currency.`; EUR-base
  run → 4 `Ready` with `statement_currency="EUR"`.
- `extract_table` probe: default `pdfplumber.extract_table()` returned `None`
  on both borderless generic layouts (`generic_bank_columns`,
  `generic_credit_card_columns`), so the positional engine was built per design
  (Alternative M; `_gate_tmp/slice2b/probe_extract_table.json`).
- `verify_dist`: no `dist/` exists in this workspace, so no bundle rebuild; the
  seven-name/JSON check was exercised against a fake `_internal` tree
  (`problems=[]`; six files → missing-file problem; malformed JSON → problem).

## What was delivered

### 2a — measurement substrate (`t_jfzd1kec`)

- `statement_corpus.py` — schema/validation/digest + deterministic reportlab
  generator of the 16 documents (400 truth rows; 397 label rows on 14
  expected-rows docs; 350-row 10-page doc; jitter; scanned rectangle-only page;
  wrapped/page-turn; repeated header/footer; byte-identical generations).
- `statement_eval.py` — throwaway real `GeneralLedger(str(db), "00"*32)` +
  `set_base_currency` per document in a temp dir; four-pass matching; metrics
  (`recall`, `precision`, `row_accuracy`, `silent_wrong_rows`/`_docs`/rate,
  flagged, abstention ok/unexpected/missing, census, oracle, states, latency,
  memory); structured taxonomy; JSON + Markdown report; `bar` block; CLI with
  `PROJECT_ROOT` refusals and logger save/restore; Qt-free.
- `docs/statement_corpus.md` — labelling guide, privacy rules, D15 hand-off
  composition and decision record.
- `parser_integration.py` — `UnsupportedStatementError(ValueError)` with `.code`
  at the four unsupported sites (messages unchanged); `"code"` on all ten
  `skipped.append` sites.
- `worksheet.py` — `FileRecord.failure_code` appended after `oracle` (success
  `None`; `UnsupportedStatementError` → its code; other exceptions →
  `PARSE_ERROR`); imports the exception.
- `test/test_statement_corpus.py`, `test/test_statement_eval.py`,
  `test/test_parser_integration.py`, `Changelog.md`.

### 2b-1 — positional extraction, templates, chain, worksheet total and currency (`t_fm6i0or9`)

- `statement_templates.py` + seven templates under
  `statement_template_data/shipped/` (`cibc_credit_card`, `tangerine_bank`,
  `tangerine_credit_card`, `cr_dr_bank`, `european_comma_bank`,
  `generic_bank_columns`, `generic_credit_card_columns`); fail-safe shipped load
  (missing dir → `[]`; invalid shipped file skipped; explicit dir →
  `TemplateError`); `match_template` with `bank=None` no filter, bank/type
  filters, forbidden via columns ∪ default vocabulary, longest-token-first,
  date-format condition.
- `positional_extract.py` — `read_text_sample`, anchored line clustering
  (2.0 pt), boilerplate/title/page-turn continuation, midpoint column spans,
  date-column-cell candidate predicate + ≥2 money tokens, `%d-%b-%Y` and
  year-less raw dates, locale amounts, three sign rules (`balance_chain`,
  `cr_dr`, `credit_card_charges`), account/sign/currency inference +
  abstention, unambiguous-only `statement_total`,
  `extract_statement(pdf_path, ledger, template=None, statement_type="auto", bank=None)`,
  `PositionalRowSource` / `TemplateRowSource` / `AutoRowSource`, canonical
  messages.
- `parser_integration.py` — per-row `statement_currency` passthrough (default
  `STATEMENT_CURRENCY`); inline `[RULE ENGINE DEBUG]` `.info` → `.debug` (line
  618, outflow rows only). `import_rules.py` — base-currency guard in
  `lines_for_posting` (foreign-account rule unchanged). `row_source.py` —
  `DeterministicRowSource.producer_name`; `AutoRowSource` copies diagnostics.
- `worksheet.py` — `FileRecord` gains `producer`, `declared_total`, `rows_total`,
  `statement_total_ok` after `failure_code`; `StagedRow.total_rejected` after
  `match`; `prepare_worksheet` oracle/declared-total/producer handling + total
  override; `recompute_statement_total`; post guard in `post_worksheet_rows`;
  `_coverage_state` unchanged.
- `import_worksheet_dialog.py` — coverage branches and exact strings (matched /
  mismatch / incomplete; new `none` sentence; per-file clauses); `_apply_total_recompute()`
  over all `statement_total` files from `_on_edit`, `_on_drop`,
  `_on_item_changed` restore (before `state_item.setText`) and
  `_on_select_all_toggled`; `_checked` assignment formula.
- `config.py` (`APP_ROOT`, `statement_templates_dir`, `SHIPPED_STATEMENT_TEMPLATES_DIR`),
  `packaging/cognifinance.spec` (`datas` + resource-path note),
  `packaging/tools/verify_dist.py` (exact seven names + JSON parse).
- `statement_eval.py` — `template`/`positional`/`auto` producers,
  `templates_digest`, `bar` block with `state_counts`; compensating-error
  producer test.
- `test/test_positional_extract.py`, `test/test_auto_row_source.py`,
  `test/test_statement_templates.py`, `test/test_import_rules_base_currency.py`;
  modified `test_statement_eval.py`, `test_worksheet.py`,
  `test_import_worksheet_dialog.py`, `test_parser_integration.py`; `Changelog.md`.

### 2b-2 — automatic chain as the default (`t_ksa0u1st`)

- `pdf_import.py` only: `from positional_extract import AutoRowSource`;
  `PdfWorksheetThread.__init__` builds `AutoRowSource(parser=lambda path, ledger,
  bank=None, statement_type="auto": parse_statement_to_transactions(...))` when
  `row_source is None`; `_default_row_source()` and `PDFImportThread` untouched.
- `test/test_auto_row_source.py`: 2b-1 default-source assertion flipped to
  `AutoRowSource`; compatibility deterministic assertions kept; 11 app-default
  tests (generic template → `Ready`/coverage/census; clean CIBC/Tangerine →
  deterministic; wrapped CIBC under Auto Detect → template joined rows;
  `tangerine_credit_total` → `statement_total` matched; mismatch → `Cannot post`;
  headerless → canonical error; scanned → `NO_TEXT_LAYER`; CAD ledger + EUR →
  `Cannot post` guard; parser RuntimeError propagates; mixed-file run;
  `Already imported` re-import).
- `Changelog.md` `[Unreleased]` subsection "Automatic statement layout fallback";
  no `APP_VERSION` bump.

### Review and handoff artifacts (repo root)

`slice2_zoom_out_report.md`, `slice2_comprehension_report.md`,
`slice2_critic_report.md`, `slice2_critic_reaudit_report.md`,
`slice2_intermediate_zoom_out_report.md`,
`slice2_implementation_readiness_report.md`, `slice2_stage7_resolution.md`,
`slice2_stage7_reaudit_resolution.md`, `slice2_stage8_resolution.md`,
`slice2_stage9_resolution.md`, `slice2_delivery_report.md`,
`slice2_handoff_summary.md` (this file), plus `_gate_tmp/slice2b/` and
`_gate_tmp/slice2b2/` evidence.

## Accepted deviations / notes

- 2a: `test_worksheet.py` untouched (failure-code cases in
  `test_statement_eval.py`); `row_accuracy_min_doc = 0.0` by definition for the
  deterministic baseline (0-row attempted document); currency-mismatch rows are
  five-field-correct for `row_accuracy` but wrong for silent/flagged.
- 2b-1: a 2a test `test_currency_mismatch_is_a_row_and_document_code` updated
  because the base-currency guard now makes that EUR row `Cannot post` (flagged,
  not silent: `silent_wrong_rows 0/flagged 1`, `CURRENCY_MISMATCH` ×2);
  `_on_edit` clears `total_rejected` before recompute so own-rule failures keep
  their own reason; CR-suffixed credit row tested via the credit-card template
  (no-template CR/DR inference picks `cr_dr` first per Component 6);
  `find_date_shapes` non-overlapping leftmost-longest; `total` only with
  `cr_dr`/`credit_card_charges`; category/ignored default-vocabulary binding.
- 2b-2: the 2b-1 late-bound seam test now expects `AutoRowSource`'s copied
  diagnostics with `producer == "deterministic"` (the default is now
  `AutoRowSource`); the identity/no-copy contract remains pinned by
  `test_deterministic_row_source_producer_name_and_identity` and
  `test_auto_row_source_copies_the_deterministic_diagnostics_before_stamping`.
- Sandbox workaround (DSH workspace-write on Windows, Python 3.14 `0o700` temp
  dirs): pytest runs use `TMP/TEMP=_gate_tmp/s1tmp`, `PYTHONPATH=_gate_tmp/compat`,
  `QT_QPA_PLATFORM=offscreen`, `QT_API=pyside6`. No app/test code changed for it.
  Harness CLI runs with TMP/TEMP unset (OS temp outside the repo) — the auto
  `--synthetic` temp dir is exempt from the in-repo refusal; user-supplied
  in-repo `--corpus`/`--write-fixtures` are refused.
- `_gate_tmp` is scratch; evidence logs there are referenced by the cards and
  copied into the zip. `_handoff_build/` is the zip staging folder.
- Stray probe dirs from the 2b-1 probe and a 12-21 temp dir were removed from the
  repo root; four empty `0o700` probe dirs under `_gate_tmp/s1tmp` could not be
  deleted under the sandbox DACL (scratch only).

## What is left (in order)

1. **Owner manual checks** (2b-2, not claimed done): 900×600 visual copy pass for
   CUJ 4 (`Statement total matched all N rows. The total checks the sum only;
   rows are unverified.`) and CUJ 5 (mismatch sentence; `Cannot post` reason);
   manual re-import UI behaviour (unreconciled re-import may show
   `Possible match` — existing Slice 1 behaviour); a manual CUJ 3–11 walkthrough
   in the real app. A quick way to get fixtures:
   `python statement_eval.py --write-fixtures <outside-repo dir>` then import
   chosen PDFs from that dir.
2. **Commit** the Slice 2 files (no usable `.git` in the workspace; commit from
   your repo checkout). Deliverables are listed in `deliverables/MANIFEST.md` in
   the zip.
3. **Real-corpus hand-off (D15):** label at least 20 real statements per
   `docs/statement_corpus.md` — CIBC credit card, Tangerine bank, Tangerine
   credit card plus any other bank/layout you want claimed; include at least one
   wrapped description, one credit-card statement with a printed total, one
   multi-page statement and one scanned statement; keep the corpus outside the
   repo. Run `python statement_eval.py --corpus <dir> --validate-corpus`, then
   `--corpus <dir> --md/--json <outside paths>` for all four producers. Record
   the report and decision in `docs/statement_corpus.md`. If the bar is missed
   on real documents, a follow-up card removes the failing template(s) and/or
   reverts the 2b-2 default; this hand-off is the step that lifts R1/R2/R15.
4. **Slice 3** (local model): add a model `RowSource` as another harness producer
   and measure it against the same corpus and bar. Not started.

## How to verify on another machine

Copy the zip's `deliverables/files/` over the project root (preserving paths),
then from the project root with the production venv and the sandbox env above:

```
# 2a baseline sanity
python statement_eval.py --synthetic
# 2b-1 bar report (TMP/TEMP unset; reports into an outside-repo temp dir)
python statement_eval.py --synthetic --producer deterministic,template,positional,auto --md <tmp>/report.md --json <tmp>/report.json
# focused suites (2b-1 + 2b-2)
python -m pytest test/test_positional_extract.py test/test_auto_row_source.py test/test_statement_templates.py test/test_import_rules_base_currency.py test/test_statement_eval.py test/test_worksheet.py test/test_import_worksheet_dialog.py test/test_import_run_log.py test/test_row_source.py test/test_parser_integration.py test/test_parser_census.py -q
python -m pytest test/test_auto_row_source.py test/test_row_source.py test/test_import_manager_pdf_worksheet.py test/test_p1_import_correctness.py test/test_pdf_import_ids.py -q
# both gates
python -m pytest test -q --ignore=test/ui
python -m pytest test/ui -q
```

Expected: 2b-1 focused 673 passed; 2b-2 focused 136 passed; Gate 1 1931 passed /
35 skipped / 4 subtests; Gate 2 569 passed; harness `Bar: pass=true` with the
numbers in the table above; `--synthetic` deterministic baseline as listed.

Kanban: the three card ids live in the primary machine's
`%USERPROFILE%\.agent-kanban\kanban.db`, which is not in the zip; the card JSON
exports under `kanban/` are the reference record. The board is only needed if
you want to continue the card workflow on the other machine's own board.
