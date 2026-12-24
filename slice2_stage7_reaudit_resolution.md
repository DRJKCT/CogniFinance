# Slice 2 — Stage 7 Re-Audit Resolution Record

**Findings source:** `slice2_critic_reaudit_report.md` (three fresh reviewers:
design critic, structural, style).
**Action:** all blockers, majors and nits from the re-audit were evaluated as
valid and applied to `docs/designs/measurement_and_positional_extraction.md`
(second revision); the document proceeds to Stage 8 with the changed sections
re-read by the Stage 8 reviewer.

## Blockers

| Re-audit finding | Fix applied |
|---|---|
| **B-1** currency refusal claim false; EUR posts as base (design + structural) | `import_rules.lines_for_posting` gains the base-currency guard: `statement_currency` set, different from `ledger.base_currency`, no foreign account → `ValueError("This statement is in {stmt}, but the ledger's base currency is {base}. Posting would label the amounts with the wrong currency.")`; `preflight_row` turns it into a `Cannot post` reason. D13, Behaviour Deltas, Component 7/14, R7, Verification and tests updated; CAD-ledger EUR check added; foreign-account rule unchanged; `test_import_rules_base_currency.py` created. |
| **B-2** deterministic baseline and `MISSED_ROW` cause impossible (all three) | Decoy renamed `generic_credit_card_cibc_payee` (generic credit-card layout, 3 rows, `CIBC VISA PAYMENT`, total 120.00): `_parse_cibc_full` returns 0 rows + skipped lines without raising. Baseline: 5 attempted, 15 label rows, 12 paired, 10 correct, `row_accuracy = 0.667`, silent-wrong 2, `abstention_unexpected` 8, `UNSUPPORTED_FORMAT` 10, `MISSED_ROW` 3 cause `UNMATCHED_LINES`; auto zero-row test uses this fixture; fake-parser zero-row and shortfall cases added; Tangerine-preselected ISO case covered. |
| **B-3** clean CIBC escalates because the parser flags its own title (design + structural) | CIBC documents draw one header line carrying title and columns (`CIBC Credit Card Statement  Trans date  Post date  Description  Category  Amount`), skipped by the parser's `Trans`+`date` pattern → clean CIBC has zero skipped lines; Tangerine footer is `Tangerine Bank - Page 1 of 1` (keyword-skipped). Corpus table, CUJ 9, R10 and auto numbers updated. |

## Majors

| Re-audit finding | Fix applied |
|---|---|
| M-1 (structural) / M3 (style): baseline numbers | Fixed with B-2; totals consistent: 15 documents, 397 truth rows, 394 label rows on 13 expected-rows documents, 15 deterministic label rows; states `Ready` 376 / `Unverified` 15 / `Cannot post` 3 for template/positional/auto; deterministic `Ready` 6 / `Unverified` 9. |
| M-2 (structural): clean CIBC deterministic path | Fixed with B-3; CUJ 9 and R10 restated. |
| M-3 (structural) / N-3 (style): run-log producer transport | `build_run_record` reads `producer` from `data.files` by position; `files[*] = {name, sha256, producer}`; null when `data is None`; `import_manager.py` untouched; exact-equality run-log assertions listed; D11 and Component 11 updated. |
| M-4 (structural) / M-4 (design): recompute scope and un-drop paths | `recompute_statement_total`: unmatched → every currently postable row `Cannot post` with `total_rejected = True` (including a row an edit just fixed and every row of a previously matched file); matched → `total_rejected` rows clear to `Unverified`; dropped rows keep state and are excluded from the sum; own-rule failures untouched. Dialog helper `_apply_total_recompute` called from `_on_edit`, `_on_drop`, `_on_item_changed` restore branch and `_on_select_all_toggled`; tests for tick-to-restore and Select all. |
| M-5 (structural): page-turn continuation unreachable | Pending row survives boilerplate (page footer, next page's title/header) and clears only at a new row start; continuation attaches across the page break; R5 records that description-column non-row lines join the pending row; multi-page test. |
| M-6 (structural): jitter vs 2.0 pt cluster | Line anchor = first word's `top`; join while `abs(top − anchor) <= 2.0`; fixture vertical offset within 0.8 pt (spread ≤ 1.6 pt); date-shape and money-shape candidate regexes written out. |
| M-7 (structural) / M-6 (style): invalid shipped template policy | Shipped load (`directory=None`) is fail-safe: missing dir → warning + `[]`; invalid file → warning + skip (returns valid ones); nothing raises. Explicit `directory` → `TemplateError` on invalid file. Both branches tested; D9/R9/Component 5 aligned. |
| M-8 (structural) / M-4 (style): `template` on scanned PDF | `read_text_sample` defined; empty sample ⇔ no words on any page; `TemplateRowSource`, `AutoRowSource` and the engine raise `NO_TEXT_LAYER`; bar expects `LAYOUT_UNRESOLVED` 1, `NO_TEXT_LAYER` 1. |
| M-9 (structural) / M-7 (style): `bank=None` (Auto Detect) | No bank filter when `bank is None`: named templates compete on title/header/date formats (named by id then generic by id); with a bank given, named templates of other banks are skipped and generic stay eligible. CUJ 8 holds under Auto Detect and with the bank preselected; `auto` test with `bank=None, statement_type="auto"` added. |
| M-10 (structural) / M-7 (design): corrupted validation sentence | Rewritten: `balance_chain` ok/mismatch/unverified with oracle `balance_chain` when an opening balance exists; `debit_credit`/`cr_dr`/`credit_card_charges` → `balance_check="unverified"`, no balance mismatches; oracle `statement_total` only with an unambiguous `declared_total`, else `none`; no shipped total layout produces a mismatch/`Needs a check`; oracle summary stated. |
| M-5 (style): bar artefact | Report gains a `bar` block (`applies_to`, `thresholds`, per-producer `checks` and `pass`, overall `pass`; `null` in 2a); Markdown "Bar check" table; CUJ 10 names it; harness tests assert it. |
| M-8 (style): zero-row template/positional results | A template/positional result with rows is returned (shortfall carried to the worksheet); zero rows → next step → canonical `LAYOUT_UNRESOLVED`; tested. |
| M-1 (style) / N-8: corpus row counts | NFR: 394 label rows on the 13 attempted documents, 397 truth rows; D2: fifteen; all sections agree. |
| M-2 (style): CUJ 9 and `none` sentence staging | The `none` sentence change is 2b-1; CUJ 9: same states and census lines, new `none` sentence for a clean CIBC credit-card file, balance-chain coverage unchanged. |

## Nits applied

D2 count; two-line 2b-2 change with `_default_row_source()` named; `verify_dist.py`
exact six-name + JSON parse with `import json`; skipped-site → code table;
frozen-path template tests (`config.statement_templates_dir`, `sys._MEIPASS`,
config-dir load, invalid degrade); Review Record pending markers; D11 Decision 17
reconciliation and v1 `files` shape supersession; run-log `rows_on_document`
semantics; `recompute_statement_total` scope/complete/uncheckable text; mismatch
reason numeric format; D12 wording; `--write-fixtures` in-repo refusal; NFR
cross-references and row count; R12 reportlab dependency; R3/R6/Future "oracle"
wording; Component 14 user/internal lists and no-next-step note; Alternative M
wording; register wording ("one clear file error", "green", "trivial",
"promising", "useful"); CUJ 5 "postable row"/"Done"; CUJ 1 wording and named
codes; `_coverage_state` unchanged; real-corpus hand-off named in
Verification/Future/R15; brief line citations.

## Remaining limits (recorded in Risks, not fixed)

R1/R2/R15 synthetic validity and the unmeasured real corpus; R3 whole-file sum
and no per-row check for credit cards; R4 credit-card credits unsupported; R5
layout/join limits and no OCR; R6 heuristic candidate count; R7 no FX
conversion and the new refusal for currency mismatches; R8 privacy limits; R9
bundle tamperability; R10 escalation changes for CIBC/Tangerine with odd skipped
lines; R11 ambiguous totals; R12 baseline drift; R13 synthetic-only performance;
R14 `statement_total` Slice 1 change.

## Next

Stage 8 (Intermediate Zoom Out) on the revised full document, then Stage 9
(Implementation Readiness) on the Detailed Implementation Plan.
