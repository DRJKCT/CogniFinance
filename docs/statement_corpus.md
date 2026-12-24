# Statement Corpus and Labelling Guide

This guide is the contract for the labelled statement corpus used by the
statement measurement harness (Local AI Slice 2a). It covers the corpus
directory layout, the manifest and label fields, how to label a row, the
privacy rules, the `statement_eval.py` commands, the known limits, and the
real-corpus hand-off (Decision D15 of
`docs/designs/measurement_and_positional_extraction.md`).

The same schema serves two corpora:

- **Synthetic** — sixteen statements generated from code by
  `statement_corpus.generate_synthetic_corpus` (`SYNTHETIC_SPECS`). It is
  written into a temporary directory and **never committed**; it is a
  regression and self-consistency gate, not a quality claim about real bank
  PDFs.
- **Private real** — the owner's real statements, with hand-written labels,
  stored **outside the repository** and passed with `--corpus DIR`.

## Corpus layout

```text
<corpus dir>/
  manifest.json          # schema_version, corpus_id, documents[...]
  documents/<id>.pdf     # the statement PDFs (synthetic: 16; real: >= 20)
  labels/<id>.json       # one label file per document
```

A generated or private corpus must not be committed or copied into the
repository. `statement_eval.py` refuses a non-synthetic corpus (or a report
for one) inside the project root, and refuses a user-supplied synthetic corpus
directory or `--write-fixtures` target inside the project root; the repository
guard test in `test/test_statement_corpus.py` fails if a `manifest.json` with
a `corpus_id` or a `labels/*.json` file appears in the repository.

## Manifest (`manifest.json`)

| Field | Rule |
|---|---|
| `schema_version` | `1` |
| `corpus_id` | non-empty string; identifying (e.g. `cognifinance_statements_synthetic_v1` for the synthetic corpus or `owner_private_2026_12`) |
| `documents` | non-empty list of document objects (below) |

Per document:

| Field | Rule |
|---|---|
| `id` | slug (`[a-z0-9][a-z0-9_-]*`), unique; also names the PDF and label file |
| `file` | relative path inside the corpus (e.g. `documents/<id>.pdf`), must exist and end in `.pdf` |
| `labels` | relative path inside the corpus (e.g. `labels/<id>.json`), must exist |
| `bank` | `"cibc"`, `"tangerine"` or `null` for Auto Detect (a generic layout) |
| `statement_type` | `"bank"` or `"credit_card"` |
| `layout` | non-empty string naming the layout (synthetic: `cibc_credit_card`, `tangerine_bank`, `tangerine_credit_card`, `generic_bank_columns`, `european_comma_bank`, `cr_dr_bank`, `generic_credit_card_columns`, `headerless`, `scanned`) |
| `locale` | non-empty string (synthetic: `en-CA`, except the EUR document `de-DE`) |
| `currency` | three uppercase letters (`CAD`, `EUR`, ...) |
| `pages` | integer >= 1 (the PDF's page count) |
| `truth_rows` | integer >= 0; must equal the number of rows in the label file |
| `expected_outcome` | `"rows"` (default) or `"abstain"` — what a complete producer should do |
| `tags` | list of strings; descriptive labels only |
| `synthetic` | boolean, default `true`; any `false` makes the whole corpus non-synthetic for the privacy refusals |
| `sha256` | optional; when present it must equal the PDF's SHA-256 |

## Label file (`labels/<id>.json`)

| Field | Rule |
|---|---|
| `schema_version` | `1` |
| `document_id` | must equal the manifest document `id` |
| `rows` | list of label rows (below), in statement order |
| `opening_balance` | `null` or a two-decimal string; the printed opening balance when the statement has one |
| `closing_balance` | `null` or a two-decimal string; the printed closing balance when the statement has one |
| `expected_candidates` | integer >= 0; the number of transaction rows on the document (continuation and boilerplate lines are not candidates); equals `len(rows)` for every synthetic document |
| `oracle` | `"balance_chain"` (a running-balance chain proves rows), `"statement_total"` (a printed total checks the whole file's sum only) or `"none"` (no independent check) |

Per label row:

| Field | Rule |
|---|---|
| `index` | integer equal to the row's position in `rows` (0-based) |
| `date` | `YYYY-MM-DD`, or `MM-DD` when the statement prints no year (e.g. CIBC `Nov 05`); year-less dates are compared by month and day |
| `description` | non-empty, at most 80 characters; see the labelling rules below |
| `amount` | two-decimal string, signed; see below |
| `balance` | `null` or a two-decimal string; the running balance printed after the row, when there is one |
| `direction` | `"inflow"` or `"outflow"` |
| `contra_account` | `"Checking Account"` or `"Credit Card"` |

`validate_corpus` collects **every** error (missing keys, bad types/enums,
unknown oracle/direction, a description over 80 characters, a `truth_rows`
mismatch, duplicate ids, a SHA-256 mismatch, a missing/escaping path, ...);
`load_corpus` raises `CorpusError` with all of them joined by newlines.

## How to label a row

Label what the **product** would post, not the raw PDF text:

- **Date** — as printed. Print `YYYY-MM-DD` when the statement prints a year;
  print `MM-DD` when it prints no year (CIBC `Nov 05` -> `11-05`). The app's
  year resolution for year-less dates is not scored; only the month and day
  are compared.
- **Description** — the description as posted by the line builder
  (`raw_rows_to_import_lines`), which caps descriptions at **80 characters**.
  Join a wrapped description's continuation lines to the first line with
  single spaces (`AMAZON` + `ORDER 5678` -> `AMAZON ORDER 5678`), then cap at
  80 characters. For a real statement whose printed description is longer than
  80 characters, label the capped text as posted (the engine's truncation and
  the posting-layer cap cannot be distinguished at that length).
- **Amount** — the app's statement amount: **signed** for bank rows (inflow
  positive, outflow negative, by the balance effect or the CR/DR marker) and a
  **positive charge magnitude** for credit-card rows (the existing
  `raw_rows_to_import_lines` convention). Never include a currency symbol.
- **Direction** — `"inflow"` or `"outflow"`; compared, so the posting effect
  is measured.
- **Contra account** — `"Checking Account"` for bank rows, `"Credit Card"` for
  credit-card rows; compared.
- **Balance** — the running balance printed after the row when the statement
  prints one (`null` otherwise). It is the evidence for the balance-chain
  oracle.
- **`expected_candidates`** — the number of transaction rows the document
  carries; continuation lines, titles, headers, footers, opening/closing
  balances and totals are not candidates. It is the independent completeness
  count used by the census check; producers that do not report a count are
  `census_unknown`, not a mismatch.
- **`oracle`** — `"balance_chain"` when the statement prints an opening balance
  and running balances (a clean chain can make rows `Ready`);
  `"statement_total"` when it prints an unambiguous total of the rows (the
  total checks the sum only; rows stay `Unverified`); otherwise `"none"`.
- **`expected_outcome`** — `"rows"` when a complete producer should extract
  rows; `"abstain"` when the document cannot be extracted (a headerless or
  ambiguous layout, or a scanned/text-less PDF). An attempted-but-empty result
  is not an abstention.

For a real corpus, label a row once, from the printed statement, before looking
at any producer's output.

### Parser-attempted row rules for the synthetic corpus

The synthetic documents are drawn so the deterministic parsers behave
predictably:

- CIBC rows carry **one-word** descriptions (`COFFEE`, `GROCERY`, `TRANSIT`,
  `AMAZON`) because the CIBC regex splits description/category lazily and puts
  the category word in the Category column; the only multi-word truth
  description on a CIBC document is the wrapped row's joined text
  (`AMAZON ORDER 5678`), which the template/positional engine reads.
- A row that reaches a deterministic parser (the CIBC/Tangerine documents and
  the `generic_credit_card_cibc_payee` decoy) avoids the parsers' substring
  filters: no Tangerine-bank skip keyword case-insensitively (`Tangerine`,
  `Statement`, `Page`, `Total`, `Balance`, `Transaction`, `Amount`,
  `Account Number`, `Closing Balance`, `Balance brought forward`,
  `Interest Rate Change`), no Tangerine credit-card header keyword
  case-sensitively (`Posted`, `Description`, `Category`, `Amount`,
  `Transaction`, `Date`, `Page`, `of`, `THANK YOU`), and no CIBC header/footer
  pair (`Trans`+`date`, `Post`+`date`, `Description`+`Amount`,
  `Card number`, `Page`+`of`). A description that trips a filter would be
  swallowed as boilerplate and would not be a parser failure.

The synthetic corpus has 400 truth rows; the fourteen expected-rows documents
carry 397 label rows (`headerless_ambiguous` has 3 truth rows and expects
abstention; `scanned_empty` has 0). Descriptions are at most 80 characters,
balances and totals are consistent with the labels, and `expected_candidates`
equals `len(rows)` on every synthetic document.

## Privacy rules

- The private real corpus, its labels and its reports are sensitive; file names
  appear in parser-failure logs (use non-identifying names). Labels contain
  descriptions and amounts; the corpus digest is identifying.
- Keep the corpus and its reports **outside the repository**.
  `statement_eval.py` refuses, with resolved paths:
  - `Refusing to read a non-synthetic corpus from inside the project root: {path}. Move it outside the repository.`
  - `Refusing to write a report for a non-synthetic corpus inside the project root: {path}.`
  - `Refusing to use a synthetic corpus directory inside the project root: {path}.`
  - `Refusing to write synthetic fixtures inside the project root: {path}.`
- Reports for the **synthetic** corpus may be written anywhere; reports are
  attached to the review/approval cards, not committed.
- Reports omit row text unless `--show-examples` is given; `--show-examples` is
  opt-in and prints row descriptions/dates only for your own terminal/report.
- The harness makes no network call and never writes a user ledger: each
  document is evaluated against a fresh throwaway `GeneralLedger` in a
  temporary directory that is removed afterwards.
- The synthetic corpus is generated into a temporary directory and removed in
  a `finally`; it is never committed.

## Validating and running

```powershell
# Validate the generated synthetic corpus (also the default with no --corpus).
python statement_eval.py --synthetic --validate-corpus

# Validate a private real corpus outside the repository.
python statement_eval.py --corpus C:\Users\me\statements\validated --validate-corpus

# Baseline: evaluate the deterministic parser on the synthetic corpus.
python statement_eval.py --synthetic

# Write the synthetic corpus outside the repository, then run the same numbers
# from the written fixtures; write JSON and Markdown reports.
python statement_eval.py --write-fixtures C:\Users\me\statements\synthetic
python statement_eval.py --corpus C:\Users\me\statements\synthetic `
    --json C:\Users\me\statements\report.json `
    --md C:\Users\me\statements\report.md

# Measure a private real corpus (2b-1 adds template, positional and auto; 2a
# registers deterministic only).
python statement_eval.py --corpus C:\Users\me\statements\validated
python statement_eval.py --corpus C:\Users\me\statements\validated `
    --producer deterministic,template,positional,auto `
    --json C:\Users\me\statements\real_report.json `
    --md C:\Users\me\statements\real_report.md
```

Options: `--synthetic` (default), `--corpus DIR`, `--producer NAME[,NAME]`
(default all registered; 2a registers `deterministic`), `--json PATH`,
`--md PATH`, `--show-examples`, `--validate-corpus`, `--write-fixtures DIR`.
Exit codes: `0` ok, `2` corpus/schema/path error (including a refused path),
`3` unknown or empty producer. `--write-fixtures DIR` writes the synthetic
corpus to `DIR` and exits 0; nothing is written without it.

A report is keyed by the corpus digest, the template digest and the tool
versions; it has no timestamps and no row text by default. `latency_ms` and
`peak_python_mb` are the only per-run values. The bar block evaluates the 2b-2
decision bar for `template`, `positional` and `auto`; in 2a none of them is
registered, so `bar.pass` is `null`. The recorded deterministic baseline on the
synthetic corpus is asserted in `test/test_statement_eval.py`: 6 attempted
documents, 18 label rows, 15 extracted rows, 15 paired, 13 correct (recall
0.833, precision 1.0, row_accuracy 0.722), 2 silent-wrong rows
(`DESCRIPTION_TRUNCATED` on `cibc_credit_wrapped` and `tangerine_bank_wrapped`),
2 abstentions expected and 8 unexpected, 10 `UNSUPPORTED_FORMAT`, 3 `MISSED_ROW`
with cause `UNMATCHED_LINES` on `generic_credit_card_cibc_payee`, 5 oracle
checks with 1 mismatch (`tangerine_credit_total`), 2 census-ok and 4
census-unknown, states Ready 6 / Unverified 9 / Cannot post 0.

## Bar for 2b-2 (evaluated on the 2b-1 report)

For `template`, `positional` and `auto` on the sixteen-document synthetic
corpus: `abstention_unexpected == 0`, `abstention_missing == 0`,
`abstention_ok == 2`; `silent_wrong_rows == 0` and `silent_wrong_docs == 0`;
`row_accuracy_min_doc >= 0.95`; `recall >= 0.98` and `precision >= 0.98`;
`state_counts == {Ready: 376, Unverified: 18, Cannot post: 3}`; no
`CENSUS_MISMATCH`, `ORACLE_MISMATCH`, `CURRENCY_MISMATCH` or `PARSE_ERROR`.
The overall `pass` is true only when all three pass; `--synthetic` with no
producer in `applies_to` registered gives `pass: null` (2a).

## Known limits

- **No OCR.** A scanned/text-less PDF abstains (`NO_TEXT_LAYER`); nothing is
  extracted and no image is read.
- **Credit-card credits/payments are unsupported.** A non-positive amount on a
  credit-card layout cannot be posted; the engine records it as
  `UNSUPPORTED_CREDIT_ROW` and the row is not posted. No synthetic document
  contains such a row.
- **No FX conversion.** A statement whose currency differs from the ledger's
  base currency is refused row-by-row when no foreign account converts it
  (`Cannot post` with the currency-guard message); the foreign-account rule is
  unchanged. A `$`-only statement is inferred as CAD (`$` does not distinguish
  CAD from USD), and generic layouts without a marker default to CAD; a real
  USD layout needs a template with `currency: "USD"` or an explicit `USD`/`US$`
  marker.
- **Candidate count is a producer heuristic.** `rows_on_document` is the
  parser's census (Tangerine bank) or the positional predicate (a date-shaped
  date cell or two money-shaped tokens); CIBC and Tangerine credit card report
  none. The label count is the only independent completeness check.
- **Tangerine credit-card continuations without an amount** are silently
  ignored by the existing parser (no skipped line, no census); such a row
  stays truncated until the parser reports it.
- **80-character description cap.** `raw_rows_to_import_lines` caps
  descriptions at 80 characters (existing product behaviour); a real
  description longer than 80 is labelled as posted, so the report cannot
  distinguish engine truncation from the posting-layer cap.
- **Synthetic layout limits** (positional engine, 2b-1): header detection
  covers the first 15 non-empty lines; line clustering uses a 2.0 pt tolerance
  anchored on the first word; column boundaries are midpoints of header spans;
  a continuation line is a non-boilerplate line with no date-shaped date cell
  and words in the description column; boilerplate does not clear the pending
  row, so a continuation may cross a page break. Rotated or skewed text,
  multi-column pages, ligatures, overlaid graphics, a second header style
  mid-document, or a row split with its amount on another page can defeat the
  engine; the result is an abstention or a shortfall, not a silent partial
  post.
- **Template tampering.** Shipped templates are read-only data inside the app
  bundle; a user with write access to the install directory can edit them. A
  user-editable template tier is a Future Improvement.
- **Determinism depends on the pinned tool versions.** Two generations of the
  synthetic corpus are byte-identical with reportlab 5.0.1; bumping reportlab
  changes the corpus digest and regenerates the baseline.

## Real-corpus hand-off (D15)

Labelling the real corpus is the owner's hand-off after the three cards; the
brief's "labelled corpus of real statements" is served here by the schema,
this guide, the harness and the decision rule. Until the real corpus is
measured, the synthetic report is the gate for 2b-2 with risks R1/R2/R15
recorded (the corpus is written by the same team that writes the engine and
contains no real bank PDF).

- **Who:** the owner, or a delegate the owner names.
- **What:** at least **20 real statements** covering CIBC credit card,
  Tangerine bank and Tangerine credit card, plus any other bank/layout the
  owner wants claimed; including at least one wrapped description, one
  credit-card statement with a printed total, one multi-page statement and one
  scanned statement (the scanned one is labelled with
  `expected_outcome: "abstain"`, `truth_rows: 0`, `expected_candidates: 0`).
- **Where:** stored outside the repository (the corpus directory and its
  reports); labels and reports are sensitive (see Privacy above). Use
  non-identifying file names.
- **Validation:** `python statement_eval.py --corpus <dir> --validate-corpus`
  must pass.
- **Measurement:** `python statement_eval.py --corpus <dir> --producer
  deterministic,template,positional,auto --json <outside>/report.json --md
  <outside>/report.md`; the `--producer` list applies once 2b-1 registers the
  producers (2a: `deterministic`).
- **Record:** the report and the decision are recorded in this document (or an
  attached report referenced from here) and attached to the `impl-slice2b1` /
  `impl-slice2b2` cards; the summary goes into `slice2_delivery_report.md`.
  Reports are attached to the cards, not committed.

**Decision rule.** If the real-corpus report misses the bar, a follow-up card
removes the failing template(s) and/or reverts the 2b-2 default (the
`PdfWorksheetThread.__init__` change); the producers remain available only
through `--producer` in the harness, and the app default stays the
deterministic parser. If it meets the bar, the owner approves the report and
2b-2 proceeds.

## Synthetic regression policy

The deterministic baseline is asserted by the gate tests
(`test/test_statement_eval.py`), not only by a card comment. A change to a
parser, a template, the positional engine or the corpus generator changes the
measured numbers; the report's corpus digest, template digest and tool versions
identify the run, and a report that misses the bar triggers a fix or removal
before 2b-2 is written. The corpus generator lives in `statement_corpus.py`
(`SYNTHETIC_SPECS`); do not commit generated PDFs or labels.
