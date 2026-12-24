# Stage 5 — Initial Zoom Out

**Target:** `docs/designs/measurement_and_positional_extraction.md` (full file,
1–576)
**Standard applied:** the zoom-out persona's own standard (no shipped
`zoom-out-standard.md` in this package), plus `concepts_brief_local_ai.md`,
`AGENTS.md`, `docs/designs/prewrite_import_worksheet.md`, and the code the
design says it will reuse.

**Verdict: the root problem is stated correctly and 2a is the right first move,
but four claims in 2b are ahead of the evidence the slice can produce, and
three of them would break in the app rather than in tests.**

What holds: the Problem names the real bottleneck (no measurement, silent-wrong
rows, the structural causes of the earlier failure, only two banks, PII, no
producer beyond two parsers); alternatives A–L are honest; no model, no OCR,
no new dependency, abstention and worksheet-only posting match the brief; the
`AutoRowSource` seam and `UnsupportedStatementError` subclass are additive; 2a
before 2b is the correct order.

---

## Blockers

### B1 — A whole-file total is turned into per-row `Ready`, and the harness cannot see the difference

**Where:** Behaviour Deltas L140; Component 7 L260–263 and L512–513;
Alternative I L385–389; acceptance bar L555–564.

The design says a matching `statement_total` makes every row `Ready`.
In Slice 1 `Ready` means a row is individually proven (`prewrite_import_worksheet.md`
L171–179). A sum proves only the sum — the brief says so explicitly ("a
whole-file total proves only the sum", `concepts_brief_local_ai.md` L54). Two
cancelling errors (a mis-read amount plus a lost row of equal value, or two
transposed amounts) reconcile and turn every row green — exactly the
silent-wrong failure this slice exists to measure. The ten synthetic documents
contain no cancelling-error case, so the headline bar `silent_wrong == 0`
cannot detect it.

Second defect in the same copy: `{proven} of {n}` is carried over from the
balance chain, where partial proof is meaningful. For an aggregate oracle it is
not: editing one row clears `balance_check`, so the dialog would read "Statement
total matched for 11 of 12 rows" — a whole-file total described as partly
matching.

**Required change:** do not map aggregate evidence into the per-row `Ready`
state. Either keep the rows `Unverified` and surface the total as a file-level
check with its own copy ("the rows sum to the printed total; each row is still
unverified"), or introduce a distinct state/meaning so green keeps one meaning.
For `statement_total`, coverage must be whole-file only — no `{proven} of {n}`
form. Add an equal-and-opposite-error fixture to the synthetic corpus and count
aggregate-consistent wrong rows as `silent_wrong`.

### B2 — The synthetic corpus cannot make the decision the design says it makes, and the auto chain enables more than the design claims

**Where:** Overview L35–41; Goals "Measured decision" L102–106; extraction flow
L172–187; `AutoRowSource` L248–253; `PdfWorksheetThread` L506; acceptance bar
L555–564; Alternative B L343–347.

The corpus is generated from the same `SYNTHETIC_SPECS` that the templates and
header vocabulary are written against ("each with the exact header tokens, date
formats, amount style, sign rule … matching the synthetic corpus", L479), and
the CIBC/Tangerine fixtures are built to the parsers' regex shapes (L430).
`recall >= 0.95` and `silent_wrong == 0` on documents generated from the spec the
engine targets is a self-consistency check, not evidence of quality — the same
objection the design raises against hand-written text fragments in Alternative A
applies to generated "hand-written" PDFs.

More concretely, the Overview promises a gate the 2b changes do not implement:
"before the automatic chain enables them for anything beyond the layouts the
corpus covers" (L39–40). In 2b, `PdfWorksheetThread` builds `AutoRowSource`
whenever `row_source is None` (L506), and step 3 runs `extract_statement(template=None)`
for every statement whose deterministic parser raised — there is no layout
allow-list, config switch or flag. The only described contingency is after the
fact and manual: "excluded from `shipped/`, or the auto chain keeps only the
template step" — with no mechanism for "keeps only the template step".

**Required change:** state plainly that synthetic numbers are a
regression/self-consistency gate, not a quality claim, and that the enablement
decision belongs to the real corpus. Then match the mechanism to the claim: keep
the positional/template producers as harness-measured `RowSource`s in 2b, and put
the app-path enablement (auto-chain default + `statement_total`) behind an
explicit opt-in (config flag or explicit bank selection) until real-corpus
numbers exist; pre-register the bar and kill criterion in the design or a named
doc with an owner.

### B3 — The `EvaluationLedger` as specified cannot run `prepare_worksheet`

**Where:** Component 2 L212 and L437; Alternative J L391–395; Tests L328.

The design enumerates the stub's surface: `base_currency`, `accounts` (objects
with `.currency`), `apply_category_rules`, `period_lock_violation`,
`convert_to_base`. `prepare_worksheet` needs two more things: it calls
`reconciliation_matcher.extract_suggested_matches(valid_rows, ledger)`
(`worksheet.py:375`), which iterates `ledger.transactions`
(`reconciliation_matcher.py:234`), and it calls
`ledger._imported_id_exists(imported_id)` for every row with an id
(`worksheet.py:402`). A stub without these raises `AttributeError` inside
prepare's per-file `except Exception` (`worksheet.py:427–439`), so every document
would be recorded as a file error: recall 0, every mismatch `PARSE_ERROR`. The
2a test "`EvaluationLedger` exposes the read-only surface and never writes"
would pass while the harness measured nothing.

This is also a reuse miss: a fresh `GeneralLedger` on a `tmp_path` file is the
existing pattern (`test/test_worksheet.py:56–59`,
`test/test_import_manager_pdf_worksheet.py:51–54`: `GeneralLedger(str(path),
"00"*32)` + `set_base_currency`, seeding exactly `Checking Account`,
`Salary Income`, `Groceries`, `Uncategorized Expense`, `Uncategorized Income`,
`Credit Card`). Alternative J rejects that for cost, but the Slice 1 suite
already pays that cost in the same run; the design adds a third hand-rolled fake
to the tree and it has already drifted.

**Required change:** drop `EvaluationLedger` or base it on the real
`GeneralLedger` in a temp directory per document (what Slice 1 tests do); or, if
a stub is kept, enumerate the complete read surface (`transactions`,
`_imported_id_exists`, `accounts[name].currency`, `base_currency`,
`apply_category_rules`, `period_lock_violation`, `convert_to_base`) and add a
test that asserts the stub satisfies every attribute `prepare_worksheet` touches.

### B4 — Shipped templates cannot reach the packaged app, and the proposed module/directory names collide

**Where:** Component 3 L232–236 and L472–479; Constraints L107–109; Non-Goals
L126–127.

The design ships `statement_templates/shipped/*.json` in the repo and says "no
change to the ledger, audit, Simple Review, OFX/CSV or packaging code" (L126–127).
But `packaging/cognifinance.spec:9–11` says the spec does not read app source at
runtime and every data file opened by filesystem path is listed; the tax-template
precedent collects repo `tax_templates/` via `datas` (spec:72–78), with live
templates under `config.TAX_TEMPLATES_DIR / {shipped,user,community}` and a seed
at install. A new repo-root data directory that `load_templates(dir=None)` finds
in the dev tree will be absent from `dist/CogniFinance/_internal/`, so the
template step silently never matches in the frozen app — tests and harness pass,
the shipped product loses the feature. Second hazard: `statement_templates.py`
plus a same-named `statement_templates/` directory works only because a regular
module beats a namespace package; adding `__init__.py` later silently shadows
the module.

**Required change:** follow the existing governance pattern: resolve the shipped
directory through `config` (a `STATEMENT_TEMPLATES_DIR` next to
`TAX_TEMPLATES_DIR`), add the repo copy to `packaging/cognifinance.spec` `datas`,
and drop the "no packaging change" constraint; keep the data directory name
distinct from the loader module (or make the loader a package). Note the future
`user/` directory so templates can later update without an app release.

---

## Majors

### M1 — The generic census is self-referential, and its row-start rule contradicts itself

**Where:** Component 4 L243–246; `_build_rows` L490; census L246; `CENSUS_MISMATCH`
L320; Slice 1 Decision 23 for contrast.

L246: "`rows_on_document` = number of date-anchored candidate lines (including
those that fail to parse → shortfall)". L243: "a line whose date-column text
parses under the layout's date formats starts a row". If parsing the date is
what makes a line a row, a line with an unparseable date is never a candidate
and never a shortfall; the predicate that would count unparseable-date
candidates is never defined. On a real statement with an unlisted date format or
a header the vocabulary misses, the engine recognises nothing, counts nothing,
and the worksheet can report "0 of 0 rows on the document were read" for a
40-row statement — the opposite of the Slice 1 census intent. `CENSUS_MISMATCH`
then only checks the generator's own number.

**Required change:** define the generic candidate predicate independently of
`parse_date` (e.g. a first-column token matching a date-shape regex, or any line
with ≥2 numeric cells), state the residual blindness (rows whose leading
date-like token is missed altogether), and add a synthetic document whose date
format is outside the template/engine list so the shortfall path is exercised.

### M2 — Taxonomy assignment is coupled to human-readable error prose, and the stated baseline outcomes do not match the parsers

**Where:** failure taxonomy L309; assignment rules L226 and L442–443; baseline
expectations L328 and L468; wrapped fixtures L199, L201; test list L329.

L443 maps `FileRecord.error` message substrings to codes, and L226/L309 make
`cause` depend on whether a skipped-lines reason "mentions a wrapped/continuation
line"; rewording one error message silently changes taxonomy counts, and the
harness re-opens the PDF with pdfplumber to infer `NO_TEXT_LAYER`. The producer
should report a machine-readable failure code in diagnostics.

The expectations also contradict the parsers. The wrapped fixtures are "one row
whose description wraps to a second line" (L199, L201). In
`parser_integration.py:466–476`, the Tangerine parser parses the main row
(date/amount/balance present) and skips only the continuation line, so the row
is present with a truncated description → `DESCRIPTION_TRUNCATED`, not
`MISSED_ROW`. For CIBC the continuation is skipped with "did not match the
expected CIBC transaction line format" (`parser_integration.py:159`), which
mentions neither "wrapped" nor "continuation", so the `WRAPPED_DESCRIPTION` cause
never fires. L328's "the baseline … records the expected failures (e.g. wrapped
descriptions missed)" and L329's "missed with `WRAPPED_DESCRIPTION` cause" are
mis-specified. Also L206 expects `LAYOUT_UNRESOLVED` for "positional/template" on
`headerless_ambiguous`, but `TemplateRowSource` raises "No template matched this
statement" which L443 maps to `UNSUPPORTED_FORMAT`.

**Required change:** producers emit a typed failure code
(`diagnostics["failure"] = "LAYOUT_UNRESOLVED" | "NO_TEXT_LAYER" |
"UNSUPPORTED_FORMAT"`), and the harness classifies from that rather than message
substrings or a second PDF read. Rewrite the baseline expectations against what
the parsers actually do (`DESCRIPTION_TRUNCATED` on the wrapped pairs;
`UNSUPPORTED_FORMAT` for the deterministic producer on generic/headerless;
`NO_TEXT_LAYER` for scanned), and add the missing decoy fixtures the bar depends
on: a bank keyword in a payee position, reversed column order with the same
header words, and a cancelling-error document (B1).

### M3 — 2b bundles "build and measure a new producer" with "enable it by default"

**Where:** L409–414 (two-card staging), Component 6 L506, Component 7 L508–514,
acceptance bar L555–564.

2a/2b is the right split for the measurement dependency. The problem is the
second half of 2b: it changes the default app path (`PdfWorksheetThread` → auto
chain) and the Slice 1 oracle semantics in the same card that introduces an
unmeasured generic engine. Two different risk classes are fused — a producer
behind a review surface (no posting risk, fully measured by the harness) and a
behaviour change for every unsupported-bank PDF (unmeasured against real
statements, synthetic evidence only). The design's own contingency at L563
concedes enablement should be conditional; making it a separate card costs
nothing and keeps the rollback story simple.

**Required change:** split 2b into 2b (positional engine + templates +
`PositionalRowSource`/`TemplateRowSource` + auto-chain class, measured only
through the harness) and 2c (enable the auto chain default and the
`statement_total` oracle) gated on the real corpus. If the owner wants
enablement now, gate it on a config switch whose default is documented as "on
only for template-matched layouts" so "beyond the layouts the corpus covers"
(L40) is an actual property of the code.

### M4 — A cheaper probe for the same question was not considered

**Where:** Alternatives A–L (L335–408).

The brief notes `pdfplumber` is already installed and its word and table
extraction are unused. Before building a bespoke word-clustering,
header-anchoring, sign-inference and locale engine plus six templates, the
cheapest probe is a `TableRowSource` of a few dozen lines over
`page.extract_table()`/`extract_words()`, measured by the same harness against
the same corpus. It would give the first real evidence on whether a deterministic
geometry layer is promising on generic layouts, and either retire the question
cheaply or be reused as the positional engine's fallback. The design also never
considers "harness only, enable nothing" (a strictly additive slice), only
"build engine first" (A) and "real corpus first" (B).

**Required change:** add the table-extraction producer as a measured baseline in
2a (one producer registry entry), and add "ship 2a + producers behind the
harness, no app-path change" as an explicit alternative with its rejection
reason.

---

## Nits

- **N1 (fact error, Overview L68–70):** "Slice 1's `RowSource` seam and the
  `Auto`/`Deterministic` adapters exist". Only `DeterministicRowSource` and
  `ModelRowSource` exist (`row_source.py`); `AutoRowSource` is introduced by
  this design. Fix the context sentence.
- **N2 (latency/path, L240–253, L506):** the auto chain re-opens the PDF up to
  three times (deterministic parser, text sample, positional extraction) on a
  path the brief says is designed for seconds on 15-page statements. Fall back
  only on an exception, never on a suspicious parse; a statement whose text
  happens to contain a bank keyword can be routed to a bank parser that returns
  rows without raising and never reaches the template/positional step. Add the
  decoy fixture (M2) and read the PDF once per file.
- **N3 (YAGNI/altitude, L224–229, L437, L468):** `p95` latency and
  `tracemalloc` peak over ten one-page synthetic PDFs are not decision-grade —
  report total wall time and say p50/p95/memory become meaningful only with the
  real corpus. `state_counts` includes `Already imported` and `Possible match`,
  which an empty `EvaluationLedger` can never produce. The four-pass fuzzy
  matcher with 0.6/0.8/0.9 thresholds is the most speculative component in 2a;
  exact-field matching plus one documented fallback would classify the synthetic
  corpus equally, and the thresholds should be marked provisional until a real
  corpus shows the mismatch shapes. Private helper names (`_lines`,
  `_find_header`, `_parse_amount`, `ROW_Y_TOLERANCE = 2.0`) and per-message
  regexes are implementation detail in a design document; keep the contracts,
  not the helper list.
- **N4 (YAGNI, L211/L213/L433/L438):** `statement_eval.py` is specified to
  "import 2b producers when present" / register additional producers "in 2b". In
  2a there is nothing conditional to build: hardcode `deterministic` and let 2b
  edit the registry.
- **N5 (inconsistent signatures, L182–183, L239 vs L492):** the flow shows
  `extract_statement(template)` and Component 4 shows
  `extract_statement(pdf_path, template=None)`, while the plan has
  `extract_statement(pdf_path, ledger, template=None)`. Make the design section
  match the plan.
- **N6 (decision record, L102–106):** "a written bar … decides" — where the bar
  is written, who reads it, and what happens to the auto chain when the bar is
  missed after the real corpus arrives is not specified. Name the artefact and
  the flip mechanism (config flag), so the kill criterion is executable rather
  than a sentence.

*Read-only review; no files were modified.*
