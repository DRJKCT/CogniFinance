# Stage 7 — Critic Review (Consolidated)

**Target:** `docs/designs/measurement_and_positional_extraction.md`, feature half
(lines 1–408)
**Reviewers:** design critic (two runs), structural, style
**Standard:** `resources/document_standards/feature-spec-standard.md`; project
record (`concepts_brief_local_ai.md`, `AGENTS.md`, the Slice 1 design) and the
code the design reuses.

**Verdict: not ready.** The staging (2a before 2b), the abstention posture, the
alternatives section and the no-model/no-schema constraints are sound. The
measurement substrate does not yet run against the Slice 1 code it claims to
measure; the headline metric is zero by construction as written; several label
conventions collide with what the shipped parsers actually emit; the "measured
decision" rests on a corpus generated from the same geometry the engine assumes
and has no mechanism for its negative branch; and the required Risks/CUJs/
Decisions/NFR sections are missing.

---

## Blockers

### B1 — `EvaluationLedger` cannot run `prepare_worksheet`; every document would record `PARSE_ERROR`
**Reviewers:** all three.

The design enumerates the ledger surface as `base_currency`, `accounts`,
`apply_category_rules`, `period_lock_violation`, `convert_to_base` and claims
(Alternative J) it "exposes only the read-only surface the parsers and
`preflight_row` use". `prepare_worksheet` also calls
`extract_suggested_matches(valid_rows, ledger)` (`worksheet.py:375`), which
iterates `ledger.transactions` (`reconciliation_matcher.py:234, 274`), and
`ledger._imported_id_exists(imported_id)` (`worksheet.py:402`) for every row
with an id. A literal `EvaluationLedger` raises `AttributeError`, caught by the
per-file `except Exception` (`worksheet.py:427–439`) and recorded as a file
error; the harness maps it to `PARSE_ERROR`, so all ten documents report zero
extracted rows and `silent_wrong == 0` — a vacuous pass. The planned "ledger
surface" test is circular.

**Required change:** add `transactions = ()` and `_imported_id_exists(id) ->
False` (and any other attribute the parser/preflight/matcher touch), state that
the harness can never produce `Possible match`/`Already imported`, drop
`Already imported`/`Possible match` from `state_counts` or mark them
structurally zero, and replace the stub test with one that runs
`prepare_worksheet` end-to-end with the evaluation ledger and asserts
`FileRecord.error is None`.

### B2 — The headline metric is zero by construction: `{"ready", "unverified"}` vs `"Ready"`/`"Unverified"`
**Reviewers:** design, structural, style.

`default_postable = state in {"ready", "unverified"} and not dropped`, but the
real state constants are `READY = "Ready"`, `UNVERIFIED = "Unverified"`
(`worksheet.py:43–49`), and the design itself lists `state_counts` in title case.
`state` is taken from `row.state`. As written no row is ever default-postable,
so `silent_wrong_rows` is always 0 and the "zero silent-wrong" bar passes
trivially — the exact failure class the slice exists to prevent.

**Required change:** state the canonical case once (use `worksheet.READY`/
`worksheet.UNVERIFIED` constants or one normalisation), use the same casing in
`state_counts`, and add a test that a real `Ready` row and a real `Unverified`
row are default-postable while `Needs a check`/`Cannot post`/dropped rows are
not (not merely a synthetic lowercase fixture).

### B3 — `statement_total` is a whole-file equation forced into Slice 1's per-row `Ready`
**Reviewers:** all three.

The design maps a matching whole-file total to per-row
`balance_check="ok"` + `oracle="statement_total"` → every row `Ready`, and adds
"Statement total matched for all {n} rows." / "… for {proven} of {n} rows."
The brief says "a whole-file total proves only the sum" and "that difference must
be visible in the review, not hidden". Consequences left undefined:

- **Edits/drops break the check while rows stay `Ready`.** Editing one amount
  clears only that row's `balance_check` (`worksheet.py` `apply_amount_edit`);
  the other N−1 rows keep `ok` and `oracle=statement_total`, so the user posts
  rows validated by a sum that no longer holds, and the copy reads "Statement
  total matched for N−1 of N rows" — a sentence asserting a check that is false.
  Dropping a row reads "all N−1 rows".
- **Compensating errors pass.** Two offsetting wrong rows (or transposed amounts)
  sum to the total, every row is `Ready` and default-selected; no synthetic
  cancelling-error fixture exists to expose it.
- **Mismatch policy contradicts the brief.** The brief says "refuse a file whose
  totals do not reconcile"; the design makes mismatch `Needs a check` (postable
  after a tick).
- **Copy is false on mismatch/partial.** `{proven}` counts `Ready` rows and `{n}`
  counts non-dropped rows, so a mismatched total renders "Statement total
  matched for 0 of 12 rows." — the opposite of what happened.
- The `statement_total` rows should not carry Slice 1's per-row meaning of
  `Ready` ("individually proven"); this amends Slice 1's contract and is not
  recorded as a decision.

**Required change:** pick one and specify it fully: (a) a file-level proof on
`FileRecord` recomputed from the current non-dropped rows (any edit/drop
invalidates the file's rows to `Unverified` and the copy says the total is no
longer checked); or (b) rows stay `Unverified` with a distinct whole-file badge/
copy ("the rows sum to the printed total; each row is still unverified"). Define
the mismatch outcome against the brief (refuse the file / `Cannot post` rows),
add mismatch and partial copy forms, add edit-in-total-file / drop-in-total-file
/ cancelling-error tests, and record the Slice 1 amendment as a decision.

### B4 — The synthetic corpus cannot make the decision the design says it makes, and the "measured decision" has no negative-branch mechanism
**Reviewers:** all three.

The corpus is generated from the same `SYNTHETIC_SPECS` geometry and vocabulary
the templates/engine are written against; CIBC/Tangerine fixtures are built to
the parsers' regex shapes. `silent_wrong == 0` and `recall >= 0.95` over ten
three-row single-page documents are self-consistency, not evidence of quality:
no multi-page, no 300–500-row statement, no page-break/wrapped-across-page case,
no adversarial geometry (split words, overlapping columns, repeated headers,
date-less rows), and no real statements. Zero failures out of ~30 rows has a
wide upper bound. The Goals promise the producer "stays behind an explicit
selection" when the bar fails, but no such selection exists: `PdfWorksheetThread`
unconditionally builds `AutoRowSource` when `row_source is None`, and the only
described contingency is a post-approval scope edit ("excluded from `shipped/`,
or the auto chain keeps only the template step" — no mechanism). The "measured
decision" is stated three different ways (Goals, Overview, Verification Plan) and
names no owner, artefact, or comparison rule for `auto`.

**Required change:** add an explicit "what the synthetic corpus proves / does
not prove" paragraph (plumbing, metric definitions, determinism, regression on
the ten shapes; not generalisation, real recall, or real abstention); add
adversarial/perturbation fixtures, a multi-page document, a large document, and
a cancelling-error document; state one enablement rule with numbers, an owner
and an artefact, and implement the negative branch (a config switch or
"excluded from shipped/chain = template → abstain"); add "harness only, enable
nothing" as an explicit alternative; and stop claiming the earlier failure is
answered by substrate alone until real-document numbers exist.

### B5 — The auto chain falls back only on an exception; non-raising partial/zero-row deterministic results stop it
**Reviewers:** design, structural, style.

The chain returns deterministic rows whenever the parser does not raise. But the
shipped parsers return zero rows **without raising** in exactly the cases the
design claims to fix: a statement from another bank that mentions "CIBC" or
"TANGERINE" as a payee is dispatched to that parser and returns `([], [])`; a
scanned PDF with a bank preselected returns `[]`; a generic ISO-date statement
with "Tangerine" still selected returns `[]`; wrapped descriptions parse the
main row and only skip the continuation. So the auto chain never reaches the
template/positional steps for the wrapped CIBC/Tangerine documents, a zero-row
"success" reports success, and the scanned-PDF delta is unreachable when a bank
is selected.

**Required change:** define "the deterministic producer resolved this file" as
more than "did not raise" — escalate when the result is zero rows on a PDF with
a text layer, when diagnostics show a census shortfall, or when `skipped_lines`
contains transaction-shaped lines; add tests for the CIBC-keyword decoy, scan
with bank preselected, and Tangerine-preselected ISO-date statement; state the
expected `auto` outcome on `cibc_credit_wrapped`/`tangerine_bank_wrapped` and
either fix or record the wrapped-CIBC/Tangerine loss in the delta table and
Risks.

### B6 — Label conventions collide with what the shipped parsers emit: year-less dates and credit-card sign are wall-clock/sign-dependent
**Reviewers:** design (two runs), structural.

- **Year-less CIBC dates.** `cibc_credit_clean`/`cibc_credit_wrapped` labels say
  `2025-11-05`; the CIBC parser emits `"Nov 05"` and the normaliser resolves it
  against the wall clock (`import_rules.py:60–65`), so on the design's date
  (2026-12-21) it resolves to 2026-11-05 → rows pair by amount and are scored
  `DATE_MISMATCH`; CIBC rows are `Unverified`/default-postable → every CIBC row
  becomes silent-wrong. The result flips with the calendar, contradicting "two
  runs are comparable" keyed by digest. `parse_date` names no year-less format,
  so the parity template has no defined way to produce the label year.
- **Credit-card sign** is undefined: labels say "signed amount"; the parser keeps
  unsigned magnitudes and expresses direction in `direction`/`lines`; the
  harness compares `StagedRow.tx["amount"]` while the ledger posts from
  `tx["lines"]` (`worksheet.py:603`). With negative labels every correctly posted
  purchase is `AMOUNT_SIGN`/silent-wrong; with positive labels a payment booked
  as an expense is scored correct.

**Required change:** inject a fixed reference date (a seam in
`prepare_worksheet`/`normalize_statement_date`, or labels as `MM-DD` with the
comparison ignoring the year for those documents) and state that comparability
depends on it; specify per-statement-type sign semantics in labels and `tx`, and
compare the posting effect (direction, contra account, magnitude) alongside the
signed amount; add `parse_date` year-less rules and state the reference-year
rule in the labelling guide.

### B7 — Shipped templates cannot reach the frozen app while Non-Goals forbid packaging changes; governance does not follow the tax-template pattern
**Reviewers:** design, structural, style.

`statement_templates/shipped/*.json` resolves in the dev tree only: the
PyInstaller spec bundles data files explicitly (`datas` has only `icon.png`,
`icons`, `tax_templates`), and `packaging/cognifinance.spec` does not read app
source at runtime. In the frozen one-directory build `load_templates()` either
returns empty (template step silently disabled) or raises (and because the auto
chain only swallows `UnsupportedStatementError`, every generic statement fails).
There is no `config` constant (unlike `TAX_TEMPLATES_DIR`), no `verify_dist`
count/hash check, no hash manifest/`shipped_modified` tier, and the data
directory shares a name with the loader module (`statement_templates.py` vs
`statement_templates/`).

**Required change:** add packaging to scope and state the mechanism: a
`STATEMENT_TEMPLATES_DIR` resolved in dev and frozen layouts, a `datas` entry in
`packaging/cognifinance.spec`, a `verify_dist.py` count/hash check, a test that
loads the shipped directory from the packaged layout, and a failure policy for a
missing/invalid shipped directory (degrade to "no templates", never an exception
that kills the fallback). Follow the tax-template governance (hash manifest /
`shipped_modified`) or make templates build-embedded read-only data; rename the
data directory to avoid the module/dir collision; decide the fate of the
parity templates for layouts the deterministic parsers already own.

---

## Majors

- **M1 — Required sections are missing.** No `Risks & Limits` (mandatory in the
  standard; the sibling has 13 items), no `Critical User Journeys`, no
  `Decisions` (the design amends Slice 1's oracle/state contract without
  recording a decision), no `Non-Functional Requirements`, no
  `Additional Resources`/`Future Improvements`; "the brief" and "Slice 1" are
  never named or linked; section order differs from the sibling. Add them.
- **M2 — Taxonomy is assigned from user-facing prose.** `FileRecord.error`
  substrings and `skipped_lines` reason text ("wrapped"/"continuation") drive
  codes; rewording any message silently changes counts; the planned tests pin
  current wording and keep passing. `headerless_ambiguous` expectations
  contradict the mapping ("No template matched" → `UNSUPPORTED_FORMAT`, not
  `LAYOUT_UNRESOLVED`). Make producers emit a structured failure code /
  reason code and classify on that; keep message matching only as a tested
  fallback.
- **M3 — Expected baseline outcomes are wrong.** Wrapped rows are parsed with a
  truncated description (`DESCRIPTION_TRUNCATED`, and they are default-postable →
  silent-wrong), not `MISSED_ROW` with `WRAPPED_DESCRIPTION`; CIBC's skip reason
  never says "wrapped". Rewrite the expected codes; note the baseline's
  non-zero silent-wrong as the accepted starting defect; add a fixture where the
  amount/balance is on the continuation line if a `MISSED_ROW` cause is wanted.
- **M4 — Recall/precision count wrong pairs; abstentions sit in the recall
  denominator; zero denominators unhandled.** A producer pairing rows with wrong
  date and amount can report recall 1.0; designed abstentions
  (`headerless_ambiguous`, `scanned_empty`) are scored as misses;
  `silent_wrong_rate` can exceed 1; `0/0` on `scanned_empty`. Add `correct_rows`
  / `row_accuracy` (all fields exact), define the abstention denominator and a
  zero-denominator rule (`null`), and put field accuracy in the bar.
- **M5 — Wrong account/direction posting is invisible.** The harness compares
  parsed fields, the ledger posts from `tx["lines"]`; `account_type` drives the
  contra account; a bank statement classified as `CREDIT_CARD` posts to the
  wrong account with a perfect score. Compare direction and contra account
  (add `direction`/`contra_account` to labels or derive) and add
  `CONTRA_MISMATCH`/`DIRECTION_MISMATCH` codes.
- **M6 — Producer identity is deliberately not recorded.** The run log has no
  producer field, so a wrong fallback import cannot be attributed to the parser
  or the new engine; Slice 1 Decision 17 says the log is a measurement input that
  this design bypasses. Record `producer` per file (run-log field with a schema
  version bump, or a worksheet per-file line) or state why attribution is not
  required and reconcile Decision 17.
- **M7 — Multi-page and real-scale statements are neither designed nor
  measured.** Every document is one page / three rows; the continuation rule
  would fold a repeated page-2 header into the previous row's description; the
  brief targets 15 pages / 300–500 rows. Add multi-page and large documents,
  bound continuation joins to the row's vertical band and recognise headers per
  page, state a latency/memory budget or stop reporting p95.
- **M8 — `default_outflow` re-introduces sign guessing on default-posted rows.**
  The brief names "defaults to treating unmatched rows as outflows" as an earlier
  defect; `balance_check="unverified"` is default-postable, so an assumed sign
  posts by default with only the file-level sentence. Give sign-assumed rows a
  visible row-level reason or non-default state, or remove `default_outflow`
  from the schema for this slice and record it as a limit.
- **M9 — Privacy: "out of logs" has no rule, and the parser logs every
  description.** `raw_rows_to_import_lines` logs the merchant description at INFO
  (`parser_integration.py:617–618`); the harness would write real descriptions to
  the app log. No `.gitignore`/path guard on `--corpus`/report paths, the report
  digest is an identifying fingerprint of private files, and redaction covers
  account numbers/names/addresses but not the labelled descriptions. Suppress or
  filter logging for harness runs, refuse in-repo corpus/report paths unless
  `--allow-private`, add a repo test for stray PDF/label files, and state that
  labels are sensitive.
- **M10 — Multi-currency: `statement_currency` is hardcoded `CAD` and the harness
  cannot notice.** `raw_rows_to_import_lines` stamps
  `statement_currency = STATEMENT_CURRENCY` (`"CAD"`), and the corpus makes the
  ledger's base currency equal to the document currency, so no conversion path
  runs; the EUR fixture cannot measure what the app posts. Define where
  `statement_currency` comes from for positional/template rows and exercise the
  FX path (base CAD with EUR or assert the stamped currency).
- **M11 — Census is self-reported yet reuses the independent-oracle field and
  log field.** `rows_on_document = date-anchored candidates` counted by the same
  engine that may miss a date-anchored row; a lost row drops both numbers and
  the dialog says "11 of 11"; the run log cannot distinguish it from a real
  census. Rename/flag the producer-reported count, give the worksheet a distinct
  sentence, never populate the log's `rows_on_document` from it, and state that
  the brief's "whole-file total and row count" has no independent row count in
  production.
- **M12 — Baseline is not durable and the digest ignores templates/engine.** A
  template change does not change `corpus_digest`, so the comparison the slice
  exists for cannot be keyed; the baseline lives in a card comment and no gate
  runs the harness. Add template/engine/app version to the report header, check
  in a baseline/thresholds file, and add a gate test asserting the bounds.
- **M13 — 2b bundles additive code with the default-path and trust-state
  changes.** Split 2b into 2b-1 (templates + positional + harness producers;
  product path untouched), 2b-2 (auto chain as `PdfWorksheetThread` default,
  gated on the 2b-1 report), 2b-3 (`statement_total` + Slice 1 changes with the
  edit/drop semantics from B3); keep the 2a → 2b order.
- **M14 — `silent_wrong` naming and the bar's fields/mechanisms do not match the
  report.** The bar says `silent_wrong == 0` and `recall >= 0.95`; the report
  defines `silent_wrong_rows`/`silent_wrong_rate`; the per-document record does
  not list `producer`, so "the deterministic path as the first producer" cannot
  be read; "explicit selection"/"keeps only the template step" has no mechanism.
  Use exact field names, add producer/template identity per document, and name
  the configuration.
- **M15 — Copy strings are not reviewable yet.** Three different strings for the
  unresolved layout ("Unrecognised statement layout",
  "Unrecognised statement layout — the PDF was not imported.", "Layout could not
  be resolved"); the scanned message "No extractable text found in the PDF." is
  jargon with no next step; the `none`-oracle sentence "for this format" becomes
  inaccurate once a credit-card file can be checked by its total; the
  statement-total partial/mismatch forms are false; the per-file clauses should
  follow the sibling's lowercase form. Fix one canonical string per case, mark
  internal strings as diagnostic-only, and write plain messages with a next step.
- **M16 — `cr_dr_bank` layout is ambiguous** ("`Date | Description | Amount |
  Balance` absent" reads as header absent or Balance absent) and the
  `template` producer's code for `headerless_ambiguous` contradicts the mapping;
  the `extract_statement` signature differs between halves (two vs three
  arguments); the `EvaluationLedger` message/account list differs between halves;
  `RowSource.parse` return/diagnostics transport is unspecified. Fix each once.
- **M17 — `Rows_on_document`/`rows_expected` vs oracle**: labels' `rows_on_document`
  is described as null when the layout has no oracle (it is a count, not a
  validation oracle), `rows_expected` and `rows_on_document` are near-identical
  names, and oracle disagreement is never scored. Rename, define the label
  oracle as ground truth vs diagnostics, and say what happens on disagreement.
- **M18 — `--corpus`/`--write-fixtures`/`--synthetic` materialisation is
  unspecified** and Alternative H ("synthetic fixtures stay in the repo")
  contradicts the temp-dir/tests story; `invariant=1` byte-stability depends on
  the pinned reportlab version. State where the synthetic corpus lives, version
  the determinism claim, and reconcile Alternative H.

## Nits (selected)

- `default_postable`/`state_counts` casing; `state_counts` unreachable states;
  "clean" undefined; "at least eight documents" vs ten; `OTHER` missing from
  `FAILED_CODES`; "oracle" overloaded vs the Slice 1 "document oracle";
  `silent_wrong_rate` "headline" register; evaluative phrases ("prove a point",
  "needless risk", "years of pinned behaviour", "easy to review per layout");
  "refusal" for abstention vs Slice 1's ledger refusal; repeated
  earlier-failure argument; section order vs the sibling; internal error
  strings not marked diagnostic-only; unlinked owner attribution in
  Alternative B and a misstated Alternative C precedent; `--producer` syntax;
  `CorpusDocument` field list; `tx` access style; `Template` shape; "text
  sample"/"header-like line" undefined; `account_type` heuristic; wrapped/overflow
  rules; `rows_expected` vs `rows_on_document`; `MISSED_ROW` cause list omits
  `PARSE_ERROR`/`CENSUS_MISMATCH`; `cibc_credit_*` oracle implied only.
- No `CENSUS_MISMATCH`/oracle-disagreement scoring; no `CONTRA_MISMATCH`/
  `DIRECTION_MISMATCH`; no `default_postable` pipeline test; no zero-denominator
  rule; no multi-page/scale tests; no privacy/logging test; no packaged-layout
  template-load test; no edit/drop-in-total-file test; no cancelling-error test;
  no CIBC-keyword decoy test.

## What holds (keep)

The alternatives section is strong (twelve options with concrete trade-offs);
2a before 2b is the right dependency order; the abstention posture (one file
error, zero rows, no partial posting) is the right answer to the earlier
failure; no model, no schema change, no auto-apply, worksheet-only posting,
no new dependency (`reportlab==5.0.1`, `pdfplumber==0.11.10` pinned); the
`UnsupportedStatementError(ValueError)` subclass with unchanged messages; the
compatibility wrapper keeping `DeterministicRowSource`; the four
`parser_integration` sites verified.

**Recommended order of fixes:** B1, B2, B6 (make the harness and numbers
meaningful) → B3, B4/B5 (oracle contract, chain trigger, enablement mechanism)
→ B7/M13 (packaging and card split) → M1/M2/M3/M4/M5/M11 (sections, taxonomy,
metrics, census) → the rest and the nits.
