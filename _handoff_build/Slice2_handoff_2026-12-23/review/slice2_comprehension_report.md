# Stage 6 — Comprehension Report

**Target:** `docs/designs/measurement_and_positional_extraction.md` (lines 1–576,
read alone, no other files).

## Paraphrase of Feature Specification

### What this proposes

The document is a design for **Slice 2** of a "local-AI plan" for CogniFinance's
PDF statement import. Its premise: "Slice 1" added a pre-write review worksheet
for PDF imports (every parsed row staged, validated, reviewed, then posted), but
nothing measures how good extraction is, and the only producers are the CIBC and
Tangerine parsers, tested on hand-written text. A previous generic deterministic
PDF importer failed, and the document lists why (regex over flat text with no
coordinates, one assumed column order per bank, wrapped descriptions lost,
`float` amounts with no locale handling, English-only dates, sign from a balance
trail only, no "cannot validate" state, no refusal).

The work has two stages:

- **2a, measurement substrate.** A versioned labelled-corpus directory format
  (`manifest.json`, `documents/*.pdf`, `labels/*.json`), a labelling guide, a
  schema validator, and a deterministic synthetic-corpus generator (reportlab
  PDFs with known ground truth). Ten documents: clean CIBC credit-card and
  Tangerine bank shapes, wrapped-description variants, a generic bank layout
  with Debit/Credit/running balance, a generic credit-card layout with
  parentheses negatives and a `Total`, a European comma-decimal/`DD.MM.YYYY`/EUR
  layout, a CR/DR-suffix layout, a headerless/ambiguous layout, and a text-less
  "scanned" PDF. Real statements are never committed; the same schema is pointed
  at a private directory later via `--corpus <dir>`. An evaluation harness runs
  any `RowSource` producer through Slice 1's `prepare_worksheet` with an
  in-memory `EvaluationLedger` (no database, no writes), compares rows with
  labels and reports per producer and per document: row recall, precision, F1;
  date/amount/description field accuracy; a **silent-wrong rate** (wrong rows
  that land in a default-postable state); validation coverage; abstention;
  census results; failure-taxonomy counts; latency percentiles and Python peak
  memory; and a JSON plus Markdown report keyed by a corpus digest. A closed
  failure taxonomy with automatic assignment rules is specified, and baseline
  numbers for the current deterministic parsers are produced before anything new
  is enabled.
- **2b, positional extraction and first templates.** A deterministic positional
  engine over pdfplumber word coordinates: cluster words into lines, find a
  header line and derive column spans, anchor rows on parseable dates, join
  wrapped continuation lines into the description, parse amounts and dates per
  style/locale, apply sign rules, validate against a running balance or a
  credit-card whole-file total (or explicitly "cannot validate"), count candidate
  rows (a "census"), and refuse (abstain) with one clear file error when the
  layout cannot be resolved. Declarative JSON statement templates carry
  per-layout hints. An automatic row-source chain — bank parsers first, then a
  matching template, then the bare positional engine, else abort — becomes the
  default producer for the worksheet thread, while the CIBC/Tangerine parsers
  and the compatibility import thread stay unchanged. The worksheet's `oracle`
  gains `statement_total` so a credit-card row whose whole-file total matches
  can become `Ready` (instead of always `Unverified`), and the coverage
  sentences gain "Statement total matched for all N rows." / "… for P of N
  rows." The four unsupported/undetectable errors become
  `UnsupportedStatementError(ValueError)` with unchanged messages; only the auto
  chain catches it.

A "measured decision" gate is described: the harness numbers the new producers
and the chain against the baseline, and a "written bar" (recall and silent-wrong
rate, "including zero silent-wrong on the synthetic corpus") decides whether the
generic producer is enabled beyond template-covered layouts or stays behind an
"explicit selection". Non-goals: no model or OCR, no real statements or network,
no replacement of the CIBC/Tangerine parsers, no ledger/schema change, no
auto-posting, no new dependencies, no new screen. A behaviour-delta table
states what changes today → tomorrow for unsupported banks, text-less PDFs,
wrapped descriptions, credit-card validation and the exception type; the rest is
the technical plan (two flow diagrams, nine components, corpus/labels JSON
examples, taxonomy table, tests and manual checks) and twelve rejected
alternatives.

### How the existing system works, per this document

A PDF import runs through a `RowSource` seam into `prepare_worksheet`, which
stages rows and assigns states (`Ready`, `Unverified`, `Needs a check`, `Cannot
post`); a worksheet dialog shows coverage sentences and posting is a separate
step. Today the only producers wrap `parse_statement_to_transactions`, which
dispatches to CIBC or Tangerine and raises `Unsupported bank` otherwise. A
per-file "oracle" (`balance_chain` or `none`) decides whether a row with
`balance_check == "ok"` is `Ready` or `Unverified`; credit-card rows have no
whole-file validation and are always `Unverified`. `PdfWorksheetThread` and a
compatibility `PDFImportThread` are the thread entry points, and
`parser_integration` provides raw-row-to-import-line conversion plus the four
plain `ValueError` sites. Slice 1 already has `Auto`/`Deterministic` adapters
behind the seam but "nothing generic sits behind them". There is no corpus,
harness, baseline, or generic producer.

## Paraphrase of Detailed Implementation Plan

Work is split into **two cards**, 2a then 2b, with 2b starting only after 2a is
approved because 2b's acceptance evidence comes from the 2a harness.

**2a (items 1–6).** Create `statement_corpus.py` (Qt-free): `SCHEMA_VERSION = 1`,
`CorpusError(ValueError)`, four dataclasses (`CorpusDocument`, `LabelRow`,
`DocLabels`, `Corpus`), a `validate_corpus(root) -> list[str]` accumulating
every error, `load_corpus`, `corpus_digest` (sorted `(relative path, sha256)`
pairs) and `generate_synthetic_corpus` (manifest, labels, reportlab PDFs with
`invariant=1`, fixed geometry, rectangle-only "scanned" page), plus
`SYNTHETIC_SPECS` for the ten documents. Create `statement_eval.py`:
`EvaluationLedger` (base currency, accounts with `.currency`,
`apply_category_rules -> None`, `period_lock_violation -> None`,
`convert_to_base` raising), a `PRODUCERS` registry (2a: only `deterministic`);
2b registers `positional`, `template`, `auto`), `ExtractedRow`/`Pair`, a
four-pass greedy `match_rows`, `normalize_description`, `classify_failures`
(including a document-failure classifier that reads PDF text for `NO_TEXT_LAYER`
and otherwise maps `FileRecord.error` strings to codes), `evaluate_document`
(fresh ledger, `prepare_worksheet([pdf], ledger, row_source=...,
bank=..., statement_type=...)`, `perf_counter` timing and `tracemalloc` peak),
`evaluate_corpus`, `render_markdown`, and `main(argv)` with the listed flags and
exit codes 0/2/3. Create `docs/statement_corpus.md`, add the 2a changelog
subsection, and create `test_statement_corpus.py` and `test_statement_eval.py`.

**2b (items 7–16).** Create `statement_templates.py` plus
`statement_templates/shipped/*.json`: `TemplateError`, a `Template` object,
`load_templates` (validates keys/types/enums, rejects unknown keys, sorted),
`match_template` (bank/type filters, generic matches any bank, title markers
any-of plus required header tokens, first match), six shipped templates.
Create `positional_extract.py`: constants, `_lines` (extract_words, cluster by
`top`), `_find_header`, `_parse_amount`, `_parse_date`, `_build_rows`
(date-anchored starts, wrapped continuations, non-rows, skipped lines),
`_sign_and_validate` (five sign rules + credit-card total + bank chain),
`extract_statement(pdf_path, ledger, template=None)` via
`raw_rows_to_import_lines`, and the three row sources with the
no-`pdf_import`-import rule. Modify `parser_integration.py` (add
`UnsupportedStatementError(ValueError)` at four sites, messages unchanged),
`pdf_import.py` (`PdfWorksheetThread` builds `AutoRowSource` with a lambda over
`parse_statement_to_transactions`; `PDFImportThread` unchanged) and
`worksheet.py`/`import_worksheet_dialog.py` (`READY_ORACLES`, `Ready` when
`balance_check == "ok"` and oracle is `balance_chain` or `statement_total`;
coverage strings per oracle and per-file clauses; aggregate only when all files
share an oracle). Add/modify the 2b tests, the 2b changelog entry, and finalise
the design.

**Verification.** Windows interpreter path, environment variables, focused
pytest commands for 2a and 2b, CLI invocations (`--synthetic`,
`--validate-corpus`, `--write-fixtures`, `--corpus`, `--producer ... --md --json`),
two gates, a per-producer acceptance bar, manual app checks, and rollback by
reverting files.

## Findings

### Blockers

**B1 — The auto chain's outcome on the wrapped CIBC/Tangerine documents contradicts the acceptance bar.**
- **Evidence:** Goals L102–106 ("zero silent-wrong on the synthetic corpus" decides enablement); Behaviour Delta L139 ("the CIBC/Tangerine deterministic path is unchanged"); Tests L328 ("the baseline `deterministic` run … records the expected failures (e.g. wrapped descriptions missed …)"); Bar L560–561 ("the CIBC/Tangerine clean and wrapped documents must keep the deterministic path as the first producer").
- **Why:** the wrapped fixtures are only `cibc_credit_wrapped` and `tangerine_bank_wrapped` (L199, L201), so "wrapped descriptions missed" can only refer to those two. Because the auto chain returns deterministic rows whenever the parser does not raise (L179–180, L250–252), `auto` returns default-postable rows with lost/truncated wrapped text on those documents → `silent_wrong_rows > 0`, which the bar forbids for the producer that feeds the app. The bar (L555–564) never names `auto`, so the reader cannot tell whether this is a documented limitation or a gate failure.
- **Required clarification:** state the expected harness result for `cibc_credit_wrapped`/`tangerine_bank_wrapped` under `deterministic`, `template`, `positional`, `auto`; either exempt `auto`/those documents from the zero-silent-wrong bar and say how the product handles wrapped CIBC/Tangerine this slice, or specify the rule that stops deterministic rows from posting silently for wrapped statements and where it lives.

**B2 — Nothing specifies how the bare positional engine (no template) derives sign rules, account type and opening/closing/total validation lines — yet the bar requires it to hit 0.95 recall and zero silent-wrong on four documents that depend on those derivations.**
- **Evidence:** templates carry `sign_rule`, `account_type`, opening/closing/total tokens (L233). Engine: "opening/closing/total lines are recognised by the template/header tokens" (L243); "header … from the template when present or the default vocabulary" (L242); "`account_type` (`BANK`/`CREDIT_CARD` from the template or from a balance column/credit-card title)" (L247). Bar L558–559: "the bare positional producer must show `silent_wrong == 0` and `recall >= 0.95` on every clean generic/European/CR-DR document".
- **Why:** the four documents include `generic_credit_card_columns` (needs `Total` detection for `statement_total`), `european_comma_bank` (needs `Opening Balance`/`Closing Balance` detection), `cr_dr_bank` (needs sign from CR/DR). Only the header vocabulary is enumerated; default non-row tokens, the precedence rules for inferring `sign_rule`, `account_type` and the oracle when `template=None`, and a definition of "credit-card title" are absent.
- **Required clarification:** list the default non-row tokens, the precedence rules for inferring `sign_rule`, `account_type` and the oracle when `template=None`, and define "credit-card title".

### Majors

- **M1 — `extract_statement` has two incompatible signatures.** Feature L239 says `extract_statement(pdf_path, template=None)` yet step 8 calls `raw_rows_to_import_lines(raw, ledger)` (L247); implementation L492 has `extract_statement(pdf_path, ledger, template=None)`. Confirm the three-argument form and fix L239.
- **M2 — `RowSource.parse` and diagnostics transport are never specified.** L178/L186/L493 show `parse` and "rows + diagnostics" without stating the return type, the diagnostics dict schema for Slice 1 and new producers, or how `prepare_worksheet`/`FileRecord` receive `oracle`, `rows_on_document`, `skipped_lines`, `balance_mismatches`, `producer`.
- **M3 — The template JSON contract is not defined; the halves name fields differently** (`header` required/optional vs `header_required`/`header_optional`; no example template; logical column keys not enumerated; `amount_style` composition unclear; no locale/date-order field; validation enum omits `amount_style`).
- **M4 — Default date lists disagree** (feature list has `%m/%d/%Y`, implementation has `%d %b %y`; different order; "layout locale ordering" has no source — `locale` is a corpus field, not passed to `extract_statement`); "locale-aware dates" appears to mean DMY/MDY only, while `%b` still matches English month names.
- **M5 — `cr_dr_bank` layout is ambiguous.** "`Date | Description | Amount | Balance` absent" (L205) reads as either "header absent" (a second headerless doc, contradicting the positional bar) or "Balance column absent"; it determines the template's required header tokens, whether a balance-chain oracle exists, whether `rows_on_document` is null, and whether the positional fallback can produce `Ready` rows.
- **M6 — `template` on `headerless_ambiguous` contradicts the failure mapping.** L206 expects `LAYOUT_UNRESOLVED` for positional/template, but `TemplateRowSource` raises "No template matched this statement" which L443 maps to `UNSUPPORTED_FORMAT`; the PDF has text so the `NO_TEXT_LAYER` shortcut does not apply.
- **M7 — Census terminology/metric names do not line up.** Goals say "census shortfall/unknown" (L88); metrics list only `census_checked`, `census_mismatch`; L246 has `rows_parsed`/`lines_skipped` while the diagnostics dict L247 has `skipped_lines` and no `rows_parsed`; "known shortfall is not reported" is undefined; `rows_on_document` is tied to the oracle; nothing says whether the user sees a shortfall or only the report does.
- **M8 — Label `oracle` semantics are undefined and oracle disagreement is unpenalised.** Is the label oracle ground truth, a prediction, or an expectation compared against diagnostics? No oracle code in the taxonomy; 2a labels admit `statement_total` before 2b introduces it; "oracle" is never formally defined.
- **M9 — Metric definitions are incomplete.** Denominators for `date_accuracy`, `amount_accuracy`, `description_accuracy`, `description_close_rate`, `abstention_rate` are unspecified; `abstained_documents` undefined; latency/memory aggregation scope (per document vs per producer) unstated; zero-label division (`scanned_empty`) unhandled; `dropped` undefined; lower-case `ready`/`unverified` vs title-case states not reconciled.
- **M10 — Greedy matcher iteration order is not determined.** "Greedy" does not say whether the loop runs over label rows, extracted rows, or globally over candidate pairs; "lower index" does not say which side; two conforming implementations can match differently while the tests assert specific outcomes.
- **M11 — Default parser wiring for `AutoRowSource`/`DeterministicRowSource` is unspecified**; "else the default" is not named, so the harness's `auto` may not measure the shipped chain; unclear how the new `AutoRowSource` relates to the `Auto` adapter said to exist from Slice 1 (L69).
- **M12 — `cause` assignment depends on a `skipped_lines` reason vocabulary that is never enumerated** (free text, substring matching); unstated whether Slice 1 parsers populate it, so wrapped misses may have no cause; `PARSE_ERROR`/`CENSUS_MISMATCH` absent from the cause list.
- **M13 — Core terms and interfaces are referenced but neither defined nor linked:** "the brief" (never named/linked though it carries acceptance requirements), "pinned suites"/"the whole existing list", `prepare_worksheet`, `FileRecord`, `StagedRow`, `WorksheetData`, `preflight_row`, `raw_rows_to_import_lines` and the raw-row dict keys.
- **M14 — `EvaluationLedger`'s required surface is described by reference only**, and the halves disagree on one error message ("No exchange rate for evaluation" L212 vs "in evaluation" L437) and on whether accounts include "any category names in the synthetic corpus" or a fixed list.
- **M15 — The balance-chain sign convention is underspecified.** "delta" undefined (current minus previous, or reverse), "signed by the delta" does not say inflow/outflow, tolerance "within 0.01 of the magnitude" is not a formula, closing balance participation unstated, `balance_check_detail` content undefined.
- **M16 — The acceptance bar names report fields and mechanisms that do not exist.** Metrics are `silent_wrong_rows`/`silent_wrong_rate`, not `silent_wrong`; per-document fields do not list `producer`, so "keep the deterministic path as the first producer" cannot be read from the report; "the auto chain keeps only the template step"/"explicit selection" has no configuration mechanism described.

### Nits

- **N1** `--producer NAME` (comma list) L228 vs `--producer NAME[,NAME]` L447.
- **N2** `CorpusDocument` field list differs (L193 vs L423 adds `synthetic`).
- **N3** `tx.balance_check` (L261) vs `tx.get("balance_check")` (L512) — dict or object?
- **N4** `Template` dataclass "or validated dict" (L476); `DeterministicRowSource(parser=self._parser)` attribute name/type left open.
- **N5** "read the text sample" (which pages/how much?) and "header-like line" undefined; they affect empty-text and template-match decisions.
- **N6** `--synthetic` materialisation unclear (temp dir? cleanup?); how `--validate-corpus` behaves with `--synthetic` vs `--corpus`.
- **N7** `account_type` heuristic vague ("credit-card title" undefined); drives contra-account selection and the statement-total path.
- **N8** Wrapped-line and overflow rules loose ("words in the description column" — all or any? what about a description past the right midpoint?).
- **N9** `rows_expected` vs `rows_on_document` distinction thin (both 3 in the example).
- **N10** "at least eight documents" (L77) vs ten (L197).
- **N11** `MISSED_ROW` cause list omits `PARSE_ERROR`/`CENSUS_MISMATCH`.
- **N12** "as contra accounts" and the `For CogniFinance ver 0.9.73` convention used without definition.
- **N13** `cibc_credit_*` oracle implied, not stated; the example labels never show a credit-card file.
