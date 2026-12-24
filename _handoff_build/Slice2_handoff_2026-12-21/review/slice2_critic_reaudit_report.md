# Stage 7 — Critic Re-Audit (Consolidated)

**Target:** `docs/designs/measurement_and_positional_extraction.md` (revised
after Stage 7; 950 lines at re-audit time, feature half 1–734 and the
verification numbers 869–931).
**Reviewers:** design critic, structural, style (fresh contexts; each verified
the claimed dispositions against the code and `slice2_critic_report.md`).
**One re-audit permitted.**

**Verdict: not ready at re-audit time.** The measurement substrate (real
ledger, state constants, structured codes, file-level total, `MM-DD` labels,
template packaging, bar and negative branch) was confirmed resolved. One
blocker and several contract/fixture defects remained and are resolved in the
second pass (`slice2_stage7_reaudit_resolution.md`); the document was revised
again after this report and proceeds to Stage 8 with a fresh read of the
changed sections.

## Earlier findings confirmed resolved

- **B1** `EvaluationLedger` stub → real throwaway `GeneralLedger` per document
  (D3, Component 2); verified against `ledger.py` (constructor, base currency,
  account resolution) and `worksheet.py`.
- **B2** state-case silent-wrong → `worksheet.READY`/`UNVERIFIED` constants,
  title-case states, real-row tests.
- **B3** `statement_total` → rows `Unverified`, mismatch refusal, recompute,
  no `{proven} of {n}` form; residual recompute scope in M-4 below.
- **B4** synthetic-corpus claim / negative branch → "what the corpus can and
  cannot prove", 15 documents, one bar with owner/artefact, 2b-2 not written if
  missed; numbers were wrong (B-2/M-1).
- **B5** chain falling back only on exceptions → acceptance rule and tests;
  fixtures/numbers did not realise it (B-2, B-3).
- **B6** year-less dates and credit-card sign → `MM-DD` labels, positive
  charge magnitudes, `direction`/`contra_account`, `statement_currency`.
- **B7** template delivery → data dir rename, `config` constant, `datas`,
  `verify_dist`; failure policy still contradictory (M-7/M-9).
- **M1–M18** of the first critic report: sections, structured taxonomy,
  baseline shape (`DESCRIPTION_TRUNCATED` ×2), `row_accuracy`/abstention,
  direction/contra, producer field, multi-page/350-row fixtures, `default_outflow`
  removal, privacy/logging, per-row currency, census, baseline durability, card
  split, bar field names, copy, `cr_dr`/signatures, oracle/`expected_candidates`,
  temp-dir generation: all confirmed resolved in substance; the remaining
  defects are the ones below.

## Blockers at re-audit time

### B-1 — The currency-refusal claim was false; a non-CAD statement posted as base currency (design + structural)

The design relied on "the existing `lines_for_posting` message" to refuse a
statement in a currency different from the accounts. `import_rules.py:96–112`
checks `statement_currency` only when exactly one line posts to a foreign
(non-base) account; with the normal CAD-base ledger, `foreign` is empty and a
row stamped `EUR` was returned untouched. The EUR fixture ran with a EUR-based
ledger, so nothing exercised the refusal.

**Fix applied:** `import_rules.lines_for_posting` gains a base-currency guard
(Component 7): when `statement_currency` is set, differs from
`ledger.base_currency`, and no foreign account applies, raise the clear
message; `preflight_row` turns it into a `Cannot post` reason. D13, Behaviour
Deltas, R7 and Component 14 updated; a CAD-ledger EUR check is added to
Verification and the tests; the existing foreign-account rule is unchanged.

### B-2 — Deterministic baseline and `MISSED_ROW` cause impossible against the shipped parser (design + structural + style)

`generic_bank_cibc_payee` was declared a `bank` statement; the harness passes
`statement_type="bank"`; `parse_statement_to_transactions` detects `"cibc"` and
raises `"CIBC bank statement parser not implemented yet."` (`UNSUPPORTED_FORMAT`)
instead of returning zero rows. The asserted `MISSED_ROW ×4 / UNMATCHED_LINES`
could not occur.

**Fix applied:** the decoy becomes `generic_credit_card_cibc_payee` (a generic
credit-card layout, `statement_type="credit_card"`, 3 rows, one description
`CIBC VISA PAYMENT`, total 120.00). The deterministic parser then dispatches to
`_parse_cibc_full`, returns zero rows with skipped lines and no exception; the
baseline is 5 attempted, 15 label rows, 12 paired, 10 correct,
`row_accuracy = 0.667`, silent-wrong 2, `abstention_unexpected` 8,
`UNSUPPORTED_FORMAT` 10, `MISSED_ROW` 3 cause `UNMATCHED_LINES`; the auto
zero-row escalation test uses this fixture; the Tangerine-preselected ISO case
is covered by the zero-row/skip tests and a fake parser.

### B-3 — Clean CIBC escalated because the CIBC parser flagged its own title line (design + structural)

`cibc_credit_clean` drew `title "CIBC Credit Card Statement"`; the parser's
boilerplate patterns (`Trans`+`date`, `Post`+`date`, `Description`+`Amount`,
`Card number`, `Page`+`of`) do not match it, so the title line went to
`skipped_lines` and the acceptance rule escalated every CIBC file. The clean
deterministic path, the auto census numbers and CUJ 9 could not hold.

**Fix applied:** the CIBC documents draw one header line carrying the title and
columns (`CIBC Credit Card Statement  Trans date  Post date  Description
Category  Amount`), which the `Trans`+`date` pattern skips; the clean file has
zero skipped lines. The Tangerine footer is `Tangerine Bank - Page 1 of 1`
(keyword-skipped). Corpus table, R10, CUJ 9 and the auto numbers updated.

## Majors at re-audit time

- **M-1** (structural) / **M3** (style) — baseline numbers: fixed with B-2; the
  395/394/397 totals are now consistent (394 label rows on the 13 expected-rows
  documents; 397 truth rows; deterministic 15 label rows).
- **M-2** (structural) — "clean CIBC takes the deterministic path": fixed with
  B-3.
- **M-3** (structural) / **N-3** (style) — run-log producer transport:
  `build_run_record` reads `producer` from `data.files` by position;
  `import_manager.py` untouched; null when `data is None`; exact-equality
  run-log assertions listed for update. D11 and Component 11 updated.
- **M-4** (structural) / **M-4** (design) — recompute scope: `recompute_statement_total`
  now flips every currently postable row when unmatched (including a row an
  edit just fixed and every row of a previously matched file) and is wired into
  `_on_edit`, `_on_drop`, `_on_item_changed`'s restore branch and
  `_on_select_all_toggled`; dropped rows keep their state and are excluded from
  the sum; tests for tick-to-restore and Select all added.
- **M-5** (structural) — page-turn continuation: the rule now keeps a pending
  row across boilerplate (footer, next page's title/header) and clears it only
  at a new row start; the multi-page fixture is reachable; risk R5 records the
  join behaviour for description-column non-row lines.
- **M-6** (structural) — jitter vs clustering: the line anchor is the first
  word's `top` with a 2.0 pt tolerance; the fixture's vertical offset is within
  0.8 pt (within-row spread at most 1.6 pt); the candidate predicate's
  date-shape and money-shape regexes are written out.
- **M-7** (structural) / **M-6** (style) — invalid shipped template policy:
  shipped-directory load is fail-safe (invalid file logged and skipped, missing
  dir → `[]`, never raises); only an explicitly passed directory raises
  `TemplateError`; both branches tested.
- **M-8** (structural) / **M-4** (style) — `TemplateRowSource` on scanned PDF:
  empty sample → `NO_TEXT_LAYER` (shared `read_text_sample`); bar expectations
  unchanged (`NO_TEXT_LAYER` 1, `LAYOUT_UNRESOLVED` 1).
- **M-9** (structural) / **M-7** (style) — `bank=None` (Auto Detect): no bank
  filter; named templates compete on title/header/date formats; CUJ 8 holds
  under Auto Detect and with the bank preselected; an `auto` test with
  `bank=None, statement_type="auto"` added.
- **M-10** (structural) / **M-7** (design) — corrupted validation sentence:
  rewritten for `balance_chain`, `debit_credit`/`cr_dr`/`credit_card_charges`
  and `statement_total`; oracle summary stated.
- **M-5** (style) — bar artefact: the report now carries a `bar` block (JSON and
  Markdown "Bar check" table) with per-line checks for the three producers; CUJ 10
  names it.
- **M-8** (style) — chain rule for zero-row template/positional results: a
  template/positional result with rows is returned (shortfall carried to the
  worksheet); zero rows → next step → canonical `LAYOUT_UNRESOLVED`; tested.
- **M-1** (style) — corpus row count: 394 label rows on 13 attempted documents,
  397 truth rows; D2 says fifteen; NFR and Verification agree.
- **M-2** (style) — CUJ 9 / `none` sentence staging: the `none` sentence change
  is 2b-1; CUJ 9 states same states and census lines, with the new `none`
  sentence for a clean CIBC credit-card file; balance-chain coverage unchanged.

## Nits applied in the second pass

D2 "ten-to-fifteen" → fifteen; "one-line" default flip → two lines with
`_default_row_source()` named and left untouched; `verify_dist.py` exact
six-name check plus JSON parse (`import json`, not the tax count style);
explicit skipped-site → code table; frozen-path template tests
(`config.statement_templates_dir`, `_MEIPASS`, config-dir load, invalid
degrade); Review Record marked pending; D11 reconciles Slice 1 Decision 17 and
supersedes the v1 `files` shape; run-log `rows_on_document` semantics stated
(producer's candidate count; label count is the independent check);
`recompute_statement_total` complete/uncheckable/scope text; mismatch reason
formatting (2-decimal Decimals, no symbol); D12 wording (non-synthetic corpus
or its report path inside the repo; synthetic reports anywhere);
`--write-fixtures` in-repo refusal; NFR row count and cross-references; R12
reportlab dependency; "oracle" wording in R3/R6/Future ("independent per-row
check"/"independent count"); Component 14 user/internal lists and no-next-step
note; Alternative M wording; "one clear file error"/"green"/"trivial"/
"promising"/"useful" wording; CUJ 5 "postable row"/"Done"; `_coverage_state`
unchanged; real-corpus hand-off named in Verification/Future/R15; brief line
citations corrected; CUJ 1 console vs report wording and named codes; CUJ 10
`bar` block.

*Read-only review; no files were modified by the reviewers.*
