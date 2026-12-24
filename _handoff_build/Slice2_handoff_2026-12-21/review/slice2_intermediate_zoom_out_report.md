# Stage 8 — Intermediate Zoom Out

**Target:** `docs/designs/measurement_and_positional_extraction.md` (full file,
1,048 lines at Stage 8 time, after the Stage 7 re-audit revision).
**Standard:** zoom-out persona's own standard; brief, `AGENTS.md`, Slice 1
design, Stage 5/6/7/re-audit reports and resolution records, and the code the
design reuses.

**Verdict: the architecture holds after the rework, but the second revision
wrote engine rules in enough detail that two contradict the numbers the gate
depends on, one shipped format is missing from the corpus and regresses, and the
deterministic baseline was arithmetically impossible. The bar gate is operable
as a mechanism but not yet as a set of numbers.**

Confirmed holding: the `statement_total` state model in prepare and in the post
guard; the auto chain's escalation against the real parsers (the CIBC-payee
decoy really returns zero rows + skipped lines; the clean CIBC file really has
zero skipped lines under the one-line header; the clean Tangerine file has zero
skipped lines under its keywords); the currency guard is needed and correctly
placed (`import_rules.py` returns untouched when `foreign` is empty); the
run-log transport by position would have been sound; template packaging follows
the tax precedent.

## Blockers

### B1 — Positional could not produce its numbers: default `credit` token bound to "Credit Card" in the CIBC header; `debit_credit` outranked `credit_card_charges` (design + structural)
The default vocabulary's `credit` token matched the word "Credit" in the CIBC
title+header line, creating a `credit` column; sign inference then chose
`debit_credit` over `credit_card_charges`, so `positional` could not parse the
two CIBC documents correctly (0 rows or wrong signs). `debit_credit` was also
unexercised by any template or fixture, as was `locale_order`.

**Fix applied:** removed `debit_credit`, the `debit`/`credit` default and
logical columns, and `locale_order`; sign rules are `balance_chain`, `cr_dr`
and `credit_card_charges`; the CIBC title word "Credit" no longer detects a
column; a positional test asserts `sign_rule == credit_card_charges` on
`cibc_credit_clean`.

### B2 — `header.forbidden: [balance]` could not be validated or evaluated as specified (design + structural)
Three of seven shipped templates listed `balance` in `forbidden` without a
`balance` key in `columns`; validation ("forbidden ⊆ columns") would have
rejected them, and, read charitably, `match_template` had no detector for a
forbidden column the template did not map, so `cr_dr_bank` (sorted before
`generic_bank_columns`) could match every generic bank fixture.

**Fix applied:** logical-column vocabulary is stated (`date, description, amount,
balance, post_date, category, ignored`); `header.required`/`forbidden` must be in
that vocabulary and disjoint; `required` entries must be keys of `columns`;
`forbidden` entries are detected through the union of the template's `columns`
tokens and the default vocabulary; a test asserts `cr_dr_bank` does not match a
`Date Description Amount Balance` header and that all seven shipped templates
validate.

## Majors

- **M1 — deterministic state counts impossible** (Ready 6 + Unverified 9 = 15
  rows but only 12 existed): corrected to `Ready` 6, `Unverified` 6 (12 extracted
  rows) before the Tangerine credit-card fixture was added; with that fixture the
  baseline is 6 attempted, 18 label rows, 15 extracted rows, 15 paired, 13
  correct, `Ready` 6, `Unverified` 9, `Cannot post` 0; `extracted_rows`,
  `state_counts`, `recall`, `precision` added to baseline assertions.
- **M2 — Tangerine credit-card regression after 2b-2** (no fixture, no template,
  `%d-%b-%Y` absent from defaults): added `tangerine_credit_total` (16th
  document: Tangerine credit-card statement with a `Total purchases` line; the
  deterministic parser skips the total line, so the chain escalates), a
  `tangerine_credit_card` template (`%d-%b-%Y`, `credit_card_charges`), and
  `%d-%b-%Y` plus a hyphenated-month date shape in the positional defaults. R10
  records that Tangerine credit-card continuations without an amount are
  silently ignored by the existing parser, so such rows stay truncated in both
  paths until the parser reports them.
- **M3 — recompute matched branch vs dropped rows / tick-to-restore:** matched
  branch resets every `total_rejected` row including dropped ones (still dropped
  and unchecked, so they can be ticked back on, which triggers another
  recompute); "dropped rows untouched" applies only to the not-matched branch;
  `{n}` in the coverage line excludes dropped rows.
- **M4 — Select all is worksheet-wide, helper was per-file:** `_apply_total_recompute()`
  takes no file index and recomputes every `statement_total` file; two-file
  Select-all test added.
- **M5 — real-corpus hand-off was an unaccepted deferral:** D15 records the
  owner's decision (synthetic only for this slice; real corpus is the first
  post-slice item), the hand-off composition (≥20 statements, formats, edge
  cases, who labels, where stored, validation, where the report and decision are
  recorded), and the approval record for 2b-1/2b-2; R15 and Verification state
  the limit.
- **M6 — `$`→CAD misreads USD statements; conflict rule contradicted itself:**
  currency markers are collected and resolved: one distinct currency → use it;
  more than one → abstain; none → CAD. `$`→CAD and the `US$`/`C$` markers are
  stated; R7 records the `$`-only US statement limit and the worksheet's lack of
  a currency field; a positional currency test covers the conflict.
- **M7 — run-log v2 with no consumer:** dropped from 2b-1; `FileRecord.producer`
  stays for the report; the run log keeps schema v1 and its `files` shape;
  Slice 1 Decision 17's "Slice 2 harness reads the log" is explicitly superseded;
  a per-file `producer` log field is a Future Improvement when a consumer exists.
- **N1 — "in every path" for the no-text message:** scoped to the automatic
  chain; the worksheet's zero-row fallback sentence is unchanged and reachable
  only from a producer that returns no rows and no failure code.
- **N2 — compensating-error test placed in 2a where `statement_total` does not
  exist:** moved to 2b-1 (`test_statement_eval.py` additions: producer reporting
  `statement_total` + matching `declared_total`, two wrong pairs → `Unverified`,
  silent-wrong 2, no `Ready`); 2a keeps the default-postable wrong-row test.
- **N3 — candidate predicate could read a continuation's leftmost cell:** the
  predicate reads the **date-column cell**, not the leftmost non-empty cell;
  month names in the date-shape regexes are a real month alternation with a
  word boundary, so "ORDER 5678" is not date-shaped; `cibc_credit_wrapped`
  candidate assertion (3 candidates, 3 rows) added.
- **N4 — jitter "wide gap" undefined:** the generator keeps every word inside
  its column span and never closer than 12 pt to a boundary; the wide gap is
  12 pt inside the description column (split-word gap 6 pt).
- **N5 — wrapped CIBC/Tangerine description omitted the positional step:** the
  delta and R10 now say template → positional → abstain.
- **N6 — `attempted` never defined:** `attempted = outcome in {rows, empty}`;
  an `empty` result on an expected-rows document is attempted, not an
  abstention, not counted in `abstention_unexpected`, and its missed labels get
  `NO_ROWS` when there are no skipped lines.
- **N7 — currency guard changes deterministic imports with no CUJ:** CUJ 11
  added (EUR statement on a CAD ledger; CAD statement on a USD-base ledger is
  tested in `test_import_rules_base_currency.py`); D13 states why a row-level
  reason is used instead of the ledger's file-level message.
- **N8 — "matched all N rows" with an unpostable row:** `{n}` is the non-dropped
  row count; the sentence is about the rows read, not postable rows.
- **N9 — field-name slip:** expected numbers use `oracle_checked`/`oracle_mismatch`.
- **N10 — bar gate wording:** stated that the overall `pass` is true only when
  `template`, `positional` and `auto` all pass (a `positional` miss blocks 2b-2
  even if `auto` passes).
- **N11–N12, other nits:** `_coverage_state` unchanged; `docs/statement_corpus.md`
  / Stage 9 records marked as planned.

*Read-only review; no files were modified by the reviewer.*
