# Local AI Slice 2b-1 — implementer report (`t_fm6i0or9`, actor `impl-slice2b`)

Date: 2026-12-23. Workspace: `C:\Users\Jeremy\Project\CogniFinance_working`.
Interpreters/tools: production venv Python 3.14 (`C:\Users\Jeremy\Project\.venv\Scripts\python.exe`),
`QT_QPA_PLATFORM=offscreen`, `QT_API=pyside6`, reportlab 5.0.1, pdfplumber 0.11.10.
Nothing committed or pushed; `docs/designs/**` untouched; 2b-2 (default flip) not implemented.

## What was built (2b-1 scope only)

- **Templates + data:** `statement_templates.py` (schema validation, fail-safe
  shipped load, strict explicit-directory load, longest-token-first header
  binding, `match_template` with bank/type/forbidden/date-format rules) and the
  seven shipped files under `statement_template_data/shipped/` exactly per the
  Component 5 table.
- **Positional engine + row sources:** `positional_extract.py`: `read_text_sample`,
  anchored line clustering (2.0 pt), boilerplate/title-area/repeated-header/page-footer/
  balance-line recognition, header-range column spans with midpoint boundaries,
  page-turn continuation, date-column candidate predicate + ≥2 money tokens,
  `parse_date` (incl. `%d-%b-%Y`, year-less raw `Nov 05`), `parse_amount`
  (comma decimal, dot thousands, parens, symbols, CR/DR), three sign rules only
  (`balance_chain`, `cr_dr`, `credit_card_charges`), account/sign/currency
  inference + abstention, unambiguous-only `statement_total`, `extract_statement`,
  `PositionalRowSource`, `TemplateRowSource`, `AutoRowSource` and the canonical
  messages (`LAYOUT_UNRESOLVED`, `NO_TEXT_LAYER`, internal layout/template messages).
- **Worksheet:** `FileRecord.producer/declared_total/rows_total/statement_total_ok`
  after `failure_code`; `StagedRow.total_rejected` after `match`; `prepare_worksheet`
  oracle/declared-total/producer handling + total override; `recompute_statement_total`
  (matched branch via `_coverage_state` incl. dropped rows; not-matched flips every
  postable row; own-rule failures and Already imported/Possible match untouched);
  `post_worksheet_rows` guard (build `to_post`, recompute per `statement_total`
  file with accepted rows, one `_refusal` per accepted row with the total reason,
  skip that file, others proceed); `_coverage_state` unchanged.
- **Dialog:** `coverage_text` matched/mismatch/uncheckable/none sentences and
  per-file clauses (`declared_total`/`rows_total`); `_apply_total_recompute()`
  for every `statement_total` file with the `_checked` formula, wired into
  `_on_edit`, `_on_drop`, `_on_item_changed` restore branch (recompute before the
  State-cell write and checked sync, then an immediate uncheck + reason) and
  `_on_select_all_toggled`.
- **Currency:** `raw_rows_to_import_lines` honours `statement_currency` (default
  `STATEMENT_CURRENCY`); `import_rules.lines_for_posting` base-currency guard
  (foreign-account rule and message unchanged); `[RULE ENGINE DEBUG]` inline
  `.info` → `.debug` (outflow rows only; message text unchanged).
- **Producer identity/packaging/harness:** `DeterministicRowSource.producer_name =
  "deterministic"`, parser's `(rows, diagnostics)` object returned unchanged,
  `AutoRowSource` copies diagnostics before stamping `producer`; `config.APP_ROOT`,
  `statement_templates_dir()`, `SHIPPED_STATEMENT_TEMPLATES_DIR`; spec `datas`
  entry + updated resource-path note; `verify_dist.py` `import json` + exact
  seven-name/JSON check (`verify_statement_templates(internal)`); `statement_eval.py`
  registers `template`, `positional`, `auto`, fills `templates_digest`, bar block
  already implemented in 2a now evaluates the three producers.
- **Changelog:** `[Unreleased]` subsection "Positional extraction, statement
  templates and statement-total validation"; no `APP_VERSION` bump.

## Files

Created:
`statement_templates.py`; `statement_template_data/shipped/{cibc_credit_card,tangerine_bank,tangerine_credit_card,cr_dr_bank,european_comma_bank,generic_bank_columns,generic_credit_card_columns}.json`;
`positional_extract.py`; `test/test_positional_extract.py`,
`test/test_auto_row_source.py`, `test/test_statement_templates.py`,
`test/test_import_rules_base_currency.py`.

Modified:
`config.py`, `parser_integration.py`, `import_rules.py`, `row_source.py`,
`worksheet.py`, `import_worksheet_dialog.py`, `statement_eval.py`,
`packaging/cognifinance.spec`, `packaging/tools/verify_dist.py`, `Changelog.md`,
`test/test_statement_eval.py`, `test/test_worksheet.py`,
`test/test_import_worksheet_dialog.py`, `test/test_parser_integration.py`.

Unchanged and green: `import_run_log.py` (v1), `import_manager.py`, `pdf_import.py`
(`PdfWorksheetThread` default stays deterministic; `_default_row_source` and
`PDFImportThread` untouched), `test_row_source.py`, `test_import_run_log.py`,
`test_p1_import_correctness.py`, `test_pdf_import_ids.py`,
`test_import_manager_pdf_worksheet.py`, `test_parser_census.py`.

## Evidence (all run in this session)

| Run | Command | Result |
|---|---|---|
| 2b-1 focused | `python -m pytest test/test_positional_extract.py test/test_auto_row_source.py test/test_statement_templates.py test/test_import_rules_base_currency.py test/test_statement_eval.py test/test_worksheet.py test/test_import_worksheet_dialog.py test/test_import_run_log.py test/test_row_source.py test/test_parser_integration.py test/test_parser_census.py -q` | **673 passed**, exit 0, 176.60 s (`focused.log`) |
| Gate 1 | `python -m pytest test -q --ignore=test/ui` | **1920 passed, 35 skipped, 4 subtests passed**, exit 0, 387.43 s (`gate1.log`) |
| Gate 2 | `python -m pytest test/ui -q` | **569 passed**, exit 0, 420.98 s (`gate2.log`) |
| Harness CLI | `python statement_eval.py --synthetic --producer deterministic,template,positional,auto --md <tmp>/report.md --json <tmp>/report.json` | exit 0, `Bar: pass=true`; report copied to `report.json` / `report.md`; summary in `evidence.txt` |
| CAD-ledger EUR check | `evidence.py` (and `test_positional_extract.py`) | CAD base: all 4 EUR rows `Cannot post` with the guard message; EUR base: 4 `Ready` with `statement_currency="EUR"` (`evidence.txt`) |
| verify_dist | no `dist/` in this workspace | not run against a bundle; `verify_statement_templates()` on the real seven shipped files in a fake `_internal`: `problems=[]`; six files → missing-file problem; malformed JSON → invalid-JSON problem (`evidence.txt`; tests) |

Test environment: `TMP=TEMP=<repo>/_gate_tmp/s1tmp`, `PYTHONPATH=<repo>/_gate_tmp/compat`,
`QT_QPA_PLATFORM=offscreen`, `QT_API=pyside6` (the provided sandbox workaround; no test
or source was changed for the environment). Harness CLI and `evidence.py` ran with
TMP/TEMP at the OS temp outside the repo (`C:\Users\Jeremy\AppData\Local\Temp\dsh-…`)
and `PYTHONPATH=<repo>/_gate_tmp/compat`; the synthetic corpus and throwaway ledgers
were created there and removed.

## Harness numbers (reproduced from `report.json`; `evidence.txt`)

`corpus` digest `36c40f7e8409e44e04c6e49f35ff7953e6a8357688167c41e178c2c2fc4fcf12`;
`templates_digest` `fb60415d7833a73d69d7e90a9e43c966d5cedf8bfdb533dff70a3c83ba065fb1`;
tools reportlab 5.0.1 / pdfplumber 0.11.10.

- `template` and `positional`: 14 attempted, 397 label / extracted / paired / correct,
  recall = precision = row_accuracy = row_accuracy_min_doc = 1.0, f1 1.0,
  `silent_wrong_rows` 0, `silent_wrong_docs` 0, `flagged_wrong_rows` 0,
  abstention 2 ok / 0 unexpected / 0 missing, census 14 ok / 0 unknown / 0 mismatch,
  oracle 14 checked / 0 mismatch, failure counts `LAYOUT_UNRESOLVED` 1 +
  `NO_TEXT_LAYER` 1, cause counts {}, states `Ready` 376 / `Unverified` 18 /
  `Cannot post` 3 (others 0).
- `auto`: 14 attempted, 397 label/extracted/paired/correct, same 1.0 / 0 / 2 values,
  census 13 ok / 1 unknown (`cibc_credit_clean` deterministic, no count) / 0 mismatch,
  oracle 14 checked / 0 mismatch, same states and failure counts; producers:
  `deterministic` for `cibc_credit_clean` and `tangerine_bank_clean`, `template:<id>`
  for the other twelve expected-rows documents.
- `deterministic` baseline recorded unchanged: 6 attempted, 18 label rows,
  15 extracted / paired, 13 correct (recall 0.833, precision 1.0, row_accuracy 0.722),
  `silent_wrong_rows` 2 / docs 2, abstention 2 ok / 8 unexpected, `UNSUPPORTED_FORMAT`
  10, `MISSED_ROW` 3 cause `UNMATCHED_LINES`, oracle 5 checked / 1 mismatch,
  census 2 ok / 4 unknown, states `Ready` 6 / `Unverified` 9 / `Cannot post` 0.
- `bar`: `pass: true`; `template`, `positional`, `auto` each `pass: true`; every check
  passes (`silent_wrong_rows` 0, `silent_wrong_docs` 0, `row_accuracy_min_doc` 1.0,
  `recall` 1.0, `precision` 1.0, `abstention_ok` 2 of 2, `abstention_unexpected` 0,
  `abstention_missing` 0, `state_counts` == `{Ready: 376, Unverified: 18, Cannot post: 3}`,
  forbidden codes `[]`). `bar.pass` is null when only non-applicable producers are
  registered (`--producer deterministic`, and the scripted-producer test).

Per-document outcomes (`template`/`positional`/`auto`; the first two agree on rows,
amounts, descriptions, dates and states; `auto` differs only in producer/census):

| doc | rows | states | oracle | producer (`auto`) | census (`auto`) |
|---|---|---|---|---|---|
| `cibc_credit_clean` | 3 | Unverified×3 | none | deterministic | unknown |
| `cibc_credit_wrapped` | 3 (desc `AMAZON ORDER 5678`) | Unverified×3 | none | template:cibc_credit_card | ok |
| `tangerine_bank_clean` | 3 | Ready×3 | balance_chain | deterministic | 3/3 ok |
| `tangerine_bank_wrapped` | 3 (desc `AMAZON MARKETPLACE ORDER 5678`) | Ready×3 | balance_chain | template:tangerine_bank | ok |
| `tangerine_credit_total` | 3 | Unverified×3 | statement_total (printed 120.00, matched) | template:tangerine_credit_card | ok |
| `generic_bank_columns` | 4 | Ready×4 | balance_chain | template:generic_bank_columns | ok |
| `generic_bank_multipage` | 8 (page-turn continuation joined) | Ready×8 | balance_chain | template:generic_bank_columns | ok |
| `generic_bank_large` | 350 | Ready×350 | balance_chain | template:generic_bank_columns | ok |
| `generic_bank_jitter` | 4 | Ready×4 | balance_chain | template:generic_bank_columns | ok |
| `european_comma_bank` | 4 | Ready×4, currency EUR | balance_chain | template:european_comma_bank | ok |
| `cr_dr_bank` | 3 (amounts −20.00/+45.00/−15.00) | Unverified×3 | none | template:cr_dr_bank | ok |
| `generic_credit_card_columns` | 3 | Unverified×3 | statement_total (120.00, matched) | template:generic_credit_card_columns | ok |
| `generic_credit_card_mismatch` | 3 | **Cannot post×3** with `"Statement total does not match the rows read: printed 121.00, rows sum to 120.00."` | statement_total (121.00, rows 120.00) | template:generic_credit_card_columns | ok |
| `generic_credit_card_cibc_payee` | 3 | Unverified×3 | statement_total (120.00, matched) | template:generic_credit_card_columns | ok |
| `headerless_ambiguous` | 0 | — | — | auto (abstain) | failure `LAYOUT_UNRESOLVED`, message `Unrecognised statement layout. The PDF was not imported.` |
| `scanned_empty` | 0 | — | — | auto (abstain) | failure `NO_TEXT_LAYER`, message `This PDF has no readable text; it may be a scanned image. Nothing was imported.` |

## Alternative M probe (before building the engine)

Raw output: `probe_extract_table.json`; summary in `evidence.txt`.

- `pdfplumber.extract_table()` with the default (lines) strategy returned **`None`**
  on both `generic_bank_columns` and `generic_credit_card_columns` (the synthetic
  layouts are borderless), so the default probe does not extract either clean
  generic layout.
- A tuned `extract_table({"vertical_strategy": "text", "horizontal_strategy": "text"})`
  variant does recover the cells (7 rows for the bank layout incl. opening/closing;
  5 rows for the credit-card layout incl. the total).
- **Verdict: not adopted / no conflict.** The default call fails both layouts; the
  tuned variant is itself header/column heuristics that still gives no candidate
  count, no page-turn continuation or wrapped-description join, no CR/DR or
  balance-chain sign rule, no validation/oracle and no abstention, so it is not
  "less code" for the contract. The positional engine was built per the design.

## CAD-ledger EUR check

`european_comma_bank` via `TemplateRowSource`:
- CAD-based throwaway `GeneralLedger`: 4 rows `Cannot post`, each with
  `"This statement is in EUR, but the ledger's base currency is CAD. Posting would label the amounts with the wrong currency."`; `balance_check` stays `ok`; `oracle=balance_chain`; nothing postable.
- EUR-based throwaway ledger: 4 rows `Ready`, `statement_currency="EUR"`, no reasons.
Also covered by `test_positional_extract.py::test_cad_ledger_eur_rows_are_all_cannot_post_with_the_currency_guard` and `…_eur_based_run_keeps_the_eur_rows_ready_with_statement_currency_eur`; worksheet-level equivalents in `test_worksheet.py`; the row-level guard in `test_import_rules_base_currency.py`.

## Deviations / notes (all deliberate, none weakening a test)

1. **2a harness currency test updated (contract-forced):**
   `test_statement_eval.py::TestMetricFormulas::test_currency_mismatch_is_a_row_and_document_code`
   previously expected the EUR row against the CAD ledger to be default-postable
   (`silent_wrong_rows` 1). With the 2b-1 base-currency guard the row is `Cannot post`
   (flagged, not silent): the test now asserts `correct_rows` 1, `silent_wrong_rows` 0,
   `flagged_wrong_rows` 1, `codes == {"CURRENCY_MISMATCH": 2}` (row + document),
   mismatch `silent False`, state `Cannot post`. The `CURRENCY_MISMATCH` taxonomy is
   unchanged. (R7/D13 explicitly change this behaviour: a CAD-base ledger importing a
   EUR statement was previously posted as CAD; now refused.)
2. **`_on_edit` clears `row.total_rejected`** before `_apply_total_recompute()` so an
   edited row that now fails its own rules keeps its own reason and is not misread as
   a total rejection; the recompute re-applies total rejection when the sum still
   does not match (and the matched branch restores rows that were total-rejected).
3. **Credit-row test for `"10.00 CR"` uses the template path:** with no template the
   Component 6 inference order checks CR/DR suffixes in the amount column before the
   `CREDIT_CARD` fallback, so a CR-suffixed credit-card row infers `cr_dr`; the
   `UNSUPPORTED_CREDIT_ROW` classification is exercised through the credit-card
   template, and for `-10.00` / `(10.00)` (no CR suffix) through the no-template
   `credit_card_charges` inference. This is the design's inference order, not a
   deviation from it.
4. **`find_date_shapes` is non-overlapping leftmost-longest** so `"Nov 05 Nov 06"`
   yields two tokens and `"05 Nov 2025"` one token rather than a cross-boundary
   `"05 Nov 06"`; the four date-shape regexes themselves are exactly the design's.
5. **`total` validation:** a non-empty `total` is accepted only with `cr_dr` or
   `credit_card_charges`; a `balance_chain` template declaring a total raises
   `TemplateError` (my reading of "`total` only with a sign rule that can compare
   sums"; all seven shipped templates comply).
6. **Header detection/forbidden:** binding uses the template's `columns` ∪ the default
   vocabulary; the template's own column wins same-length token ties
   (`category` vs `ignored`); both logical names count as detected when the category
   tokens matched. Seven shipped templates validate.
7. **Changelog:** the 2a block is followed by the new 2b-1 subsection; `[Unreleased]`
   heading and `APP_VERSION` unchanged.

## Open items

- **No `dist/` exists** in this workspace, so `packaging/tools/verify_dist.py` was not
  run against a real bundle (it would exit 1 with "bundle directory does not exist").
  Its new statement-template check was verified on the real seven shipped files in a
  fake `_internal` layout (pass) plus six-file / malformed / extra / missing-dir
  negatives; spec `datas` entry and note are text-checked in
  `test_statement_templates.py`.
- **Two empty stray directories from the first probe attempt** (before the compat
  shim was used): `C:\Users\Jeremy\Project\CogniFinance_working\probe_o6lsz1a_` and
  `C:\Users\Jeremy\Project\CogniFinance_working\cf_2b1_probe_vvmartzy`. Python 3.14
  created them with owner-only DACLs under the confined token; confined tools get
  WinError 5 even to list/remove them (the documented sandbox/0o700 issue). They are
  empty, untracked and not part of the change; remove them from a full-access shell
  (or as the owner). The compat shim was used for every later temp dir.
- **2b-2 is not implemented** (as required): `PdfWorksheetThread` still uses the
  deterministic parser; `_default_row_source()`/`PDFImportThread` unchanged.
  The card is left `review` for `rev-slice2`; not marked done.

## Green re-run after the submission gate check (2026-12-23 ~20:43–20:57 local)

No source or test file changed after the first green runs (latest code/test mtime
20:22:26, before the 20:25 focused run); the re-run below puts a fresh passing run on
record for the unchanged tree. Same interpreter and environment as above.

| Run | Result |
|---|---|
| 2b-1 focused (same 11-file command) | **673 passed**, exit 0, 163.97 s (`focused_green2.log`) |
| Gate 1 `python -m pytest test -q --ignore=test/ui` | **1920 passed, 35 skipped, 367 warnings, 4 subtests passed**, exit 0, 377.30 s (`gate1_green2.log`) |
| Gate 2 `python -m pytest test/ui -q` | **569 passed**, exit 0, 403.76 s (`gate2_green2.log`) |

No code, test, config, packaging or Changelog change was made between the first
green runs and this re-run; the card stays in `review` for `rev-slice2`.
