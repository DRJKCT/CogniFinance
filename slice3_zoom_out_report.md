# Stage 5 — Initial Zoom Out

**Target:** `docs/designs/local_model_extraction.md` (full file, 1–1,375)
**Standard applied:** `resources/document_standards/zoom-out-standard.md`
(zoom-out persona), plus the project brief `concepts_brief_local_ai.md`,
`AGENTS.md`, the Slice 1 and Slice 2 designs, `docs/statement_corpus.md`, and
the code the design says it will reuse (`row_source.py`,
`positional_extract.py`, `statement_eval.py`, `statement_corpus.py`,
`worksheet.py`, `pdf_import.py`, `import_rules.py`, `parser_integration.py`,
`config.py`).

**Verdict: scope and complexity are broadly justified for a 2–3 week
experiment, conditional on fixing the two measurement bugs and the CR/DR gap
before implementation and trimming the scope list. The core shape is right:
two new Qt-free stdlib modules, one fake runtime, one challenge corpus, the
existing seam and worksheet untouched, no dependency, no UI, no packaging
change, off by default, with an explicit alternatives table and a pre-registered
criterion. Two things push it past what the experiment needs: the criterion can
fail or pass for non-model reasons as written, and the one avoidable edit to
gate-pinned shipped code (`apply_sign_rule`) should not ride along.**

What holds: context sufficiency, root-problem focus and the reuse of the
parsing stack pass. Verified against the code: `AutoRowSource`
(`positional_extract.py:986–1085`), `parse_date` / `parse_amount` /
`_parse_amount_with_marker` / `_money_tokens` / `infer_account_type` /
`infer_sign_rule` / `infer_currency` (`positional_extract.py:235–501`),
`attach_statement_ids` (`import_rules.py:184–232`),
`raw_rows_to_import_lines` (`parser_integration.py:593–662`),
`prepare_worksheet` shortfall/ids (`worksheet.py:473–486`),
`PRODUCERS`/`BAR_APPLIES_TO` (`statement_eval.py:197–223`),
`PdfWorksheetThread` default (`pdf_import.py:77–136`). No existing
RSS/process-tree/kill utility exists, so `model_runtime.py` is not reinventing
project code; the heavy part (process-tree RSS, kill switch, timeout, atexit)
is brief-mandated (`concepts_brief_local_ai.md:274`), not gold-plating.

---

## Blockers

### B1 — The app-derived census predicate contradicts the corpus label definition and will fail the criterion on ordinary real statements

**Where:** D6 (`L272–278`), Component 2 census (`L670–673`), D13 checks 8/10
(`L373–377`), Verification #8/#10 (`L1306–1308`).

The design defines `rows_on_document` as "document lines with ≥1 date-shaped
token and ≥1 money-shaped token, excluding the model's opening/closing/total
lines". That is a third census semantic:

- The label definition the harness compares against is "the number of
  transaction rows; continuation lines, titles, headers, footers,
  opening/closing balances and totals are not candidates"
  (`docs/statement_corpus.md:118–122`); `statement_eval.py:561–570` sets
  `census_status = "mismatch"` whenever `rows_on_document !=
  expected_candidates`, which raises `CENSUS_MISMATCH` — a forbidden code for
  the criterion (`statement_eval.py:208–213`).
- The positional predicate counts only non-boilerplate lines
  (`positional_extract.py:785–793` after `_classify_line`, `585–630`), and it
  is documented as a heuristic (`docs/statement_corpus.md:259–262`).

A real credit-card statement prints summary lines that are date-shaped and
money-shaped — "Payment due date 03/02/2025 … Minimum payment $50.00",
"Statement period 01/01/2025 - 31/01/2025 … balance $0.00". The model
legitimately does not label those `opening`/`closing`/`total`, so the model
path reports `rows_on_document = N+1` against labels `N` → `CENSUS_MISMATCH`
and shortfall 1 → checks 8 and 10 fail on a document the model read perfectly.
The author-built challenge corpus cannot expose this (its title/footer lines
carry no date+money pair), which is exactly the overfit R16 names.

**Required change:** fix by definition, not by tuning: reuse the label/boilerplate
notion (a shared `census_candidates(lines)` behind the existing
`_classify_line` vocabulary) so every producer reports the same quantity, or
make the model's census the positional predicate.

### B2 — A reply with two `A` words in a row silently parses to a concatenated amount — model-controlled money

**Where:** D1 (`L219–228`), D5 (`L256–268`), prompt contract (`L619–631`),
resolution (`L638–653`).

D5 imposes "exactly one A" for `opening`/`closing`/`total` but for a `row`
requires only "D and A". Amount text is the joined `A` words, and
`_parse_amount_with_marker` strips spaces then applies the auto-separator rule
(`positional_extract.py:318–358`; `_amount_separators` `278–302`). Traced:
`"20.00 980.00"` → `raw="20.00980.00"` → two separators, two trailing digits →
`thousands_sep == decimal_sep` branch → **`2000980.00`**, not a parse failure.
A model that labels the amount *and* the balance word `A` on an
adjacent-balance layout produces a structurally valid reply (D5 accepts it), a
posted `Unverified` row on a no-oracle card document, and one
`silent_wrong_rows` — failing the criterion through a reply shape the
validator was supposed to reject.

**Required change:** add the invariant D5 already applies elsewhere: a `row`'s
`A` run contains exactly one money-shaped token and its `B` run at most one,
checked with the existing `_MONEY_TOKEN_RE`/`_money_tokens`
(`positional_extract.py:139–143`, `391–396`). This is the cheapest way to make
"the app owns every value" literally true.

---

## Majors

### M1 — The printed CR/DR sign is model-selected: the marker word only counts if the model marks it `A`

**Where:** D1 roles (`L219–228`), D2 "cr_dr keeps the printed marker sign"
(`L229–239`), resolution (`L638–642`, `L658–662`), G1 (`L128–135`), R5
(`L965–968`).

`_parse_amount_with_marker` takes the DR/CR sign from the amount text
(`positional_extract.py:322–330`, `371–374`); amount text is built from `A`
words only. On the design's own `challenge_cr_dr_bank` (amounts printed with
trailing `DR`/`CR`, `L765–767`) the marker is a separate word. If the model
marks `DR` as `I`/`S`, the app parses `+20.00` and posts a withdrawal as a
deposit — a silent-wrong row with no app-side detection, and R5's mitigation
("app-side sign rules only") does not cover `cr_dr`.

**Required change:** append any CR/DR-shaped word on the selected row line to
the amount text, or reject a row carrying a printed marker not covered by the
`A` run, using `_CR_DR_SUFFIX_RE`/`_has_cr_dr` (`positional_extract.py:146–147`,
`399–403`).

### M2 — The kill criterion's latency budget is stated three different ways

**Where:** G6 (`L167–180`, esp. `172–173`), D13 latency refinement (`L387–394`),
NFR (`L903–907`), Verification #11 (`L1309`), R3 (`L954–958`).

G6 says "≤ 3 minutes … for a 15-page / 500-row statement"; D13 and the
Verification table say ≤ 300 s for ≤100 rows/3 pages and ≤ 900 s for the
15-page/500-row document. A pre-registered criterion cannot be pre-registered
in three forms: the implementation item that "pins the numbers" could pin
either.

**Required change:** collapse to one table (per case), state the owner
confirmation as a single open line, and delete the superseded 3-minute figure
from G6 so Goals, D13 and the Verification table agree byte for byte.

### M3 — The `model` producer only ever measures the fallback, not the brief's "general path" claim

**Where:** D4 (`L247–255`), Overview (`L21–30`), Alternatives D/M (`L878`,
`L887`), Component 6 (`L780–788`), D13 value check (`L384–386`).

The brief's product correction says the model **is** the general PDF path and
templates/positional are the optimisation (`concepts_brief_local_ai.md:121–137`),
and the design repeats that premise in its Overview. Putting the model last
and registering only a chain producer means the model never runs on any
document the geometry layer resolves, so the experiment cannot answer "is the
model a workable general path" (accuracy, latency, silent-wrong rate on common
layouts) — only "does it patch geometry's gaps". The harness already evaluates
producers independently (`statement_eval.py:218–223`); a standalone `model`
row source (no app change, one extra producer name, reported beside the chain
producer) gives the head-to-head evidence on the same real corpus for about a
day of work and no new risk to the bar. Without it, a challenge-pass +
value-pass can recommend enabling a model nobody has ever measured on a clean
statement.

**Required change:** add a standalone `model_only` (or `model-direct`) producer
that calls `ModelRowSource` directly on every document, reported next to the
chain `model` producer; keep the chain producer as the app-path measure.

### M4 — `prompt_version` in the weights manifest couples prompt iteration to hash-verified artifacts

**Where:** G4 (`L151–158`), D10 (`L321–333`), manifest schema (`L560–563`),
Component 1 verification (`L566–571`), item 17 (`L1265–1272`).

The manifest describes the artifact — id, family, revision, quantisation,
SHA-256, licence, `commercial_ok` — per the brief
(`concepts_brief_local_ai.md:271`). The app already owns the prompt version
(`PROMPT_VERSION` is recorded in diagnostics and in the `model` block,
`L933–935`, `L420–421`). Requiring `manifest.prompt_version == PROMPT_VERSION`
adds a second source of truth for a code constant, and every prompt tweak —
which the experiment is expected to do (`L1086`) — invalidates all manifests
and surfaces `MODEL_UNAVAILABLE` ("The local model is not available"), a
message that is simply false.

**Required change:** drop `prompt_version` from the manifest; key results by
the `(model id, manifest sha256, prompt_version)` triple the report already
records.

### M5 — The fingerprint anchor invents a second span representation and leaves the Slice 0 `PageText`/`SourceSpan` layer with no consumer

**Where:** Overview (`L14–16`), D7 (`L279–293`), line model (`L613–618`),
anchors (`L674–677`), Component 4 (`L719–734`), Additional Resources
(`L1042–1043`).

`row_source.py:57–128` ships `PageText` + `SourceSpan` with `resolve()`,
documented as "the span layer a future extractor must return". The design's
`read_document_lines` returns plain dicts, and the anchor is
`p{page}l{line_index}` — an index into the clustered line list. Nothing in the
plan calls `SourceSpan.resolve`, so the codebase would carry two incompatible
notions of "where in the source" and the brief's "source span" in identity
(`concepts_brief_local_ai.md:36–42`) is served by a line counter whose values
shift with clustering order.

**Required change:** either have the line model resolve against
`PageText`/`SourceSpan` and derive the anchor from that span (one
representation, reused), or state plainly why the Slice 0 span layer is not
usable and what happens to it. As written the design claims the span layer as
its foundation and then bypasses it.

### M6 — The decisive "value" check depends on a corpus property nothing requires

**Where:** D13 value check (`L384–386`), Verification #13 (`L1311`), CUJ 3
(`L450–456`), Non-Goals (`L210–212`), Target Files (`L1126`).

Check 13 requires "at least one document the `auto` producer abstains on is
resolved by `model`". The existing real-corpus hand-off requires ≥20 statements
of CIBC credit card, Tangerine bank, Tangerine credit card plus a scanned
statement (`docs/statement_corpus.md:296–302`) — all layouts the 2b-2 bar
proves `auto` resolves; nothing requires a layout `auto` cannot. The design
explicitly leaves the hand-off spec alone ("add the real-run decision record
only"). On a corpus labelled as the guide instructs, the decisive run fails
check 13 for corpus-composition reasons; `headerless_ambiguous`-shaped
documents are the only ones that could satisfy it.

**Required change:** either add one line to the hand-off (≥N statements from
banks/layouts with no shipped template, and an expected_outcome for them) or
make check 13 conditional ("measured when the corpus contains ≥1
auto-abstained expected-rows document; otherwise recorded as not measured").
As written the criterion is not decidable.

### M7 — `max_output_tokens=4096` cannot deliver the 500-row document the criterion budgets 900 s for

**Where:** D9 defaults (`L317`), config example (`L532–546`), R14
(`L1002–1006`), D13 latency/memory (`L377–383`), base-26 cap (`L613–618`).

R14 states 500 rows ≈ 10K output tokens while the default
`max_output_tokens` is 4096, `context_tokens`/`-c` is 32768 and
`max_prompt_chars` is 60000 (~15K tokens): the stress document the criterion
gives ≤ 900 s to cannot produce an untruncated reply under the design's own
defaults, and truncation surfaces as invalid JSON → `MODEL_OUTPUT`, whereas
R14 names `MODEL_UNRESOLVED` for "too large". The letter-id scheme also caps
the document at 702 lines, and a 15-page statement with 500 rows,
continuations, titles and footers sits close to that.

**Required change:** pin one size model — either drop the 500-row stress budget
or set the default output/context numbers to what 500 rows needs (e.g.
`max_output_tokens` 12288, context 32768) and state the arithmetic once; add a
`MODEL_OUTPUT`-vs-`MODEL_UNRESOLVED` rule for an over-limit prompt/output.

### M8 — `apply_sign_rule` refactors the gate-pinned positional engine for a feature that stays off

**Where:** D2 (`L662–665`), Component 7 (`L816–818`), item 3 (`L1177–1182`),
item 7 (`L1201–1209`).

The sign loop is ~20 lines (`positional_extract.py:871–894`) inside the engine
that carries the 2b-2 bar (`Ready 376 / Unverified 18 / Cannot post 3`,
`statement_eval.py:207`). The design calls the extraction a "pure refactor" and
lands it in the same card as the new modules. The designed-for outcome of this
slice is that the model is killed or kept off (`L1289–1291`); if that happens,
the shipped engine has been edited and the bar re-proved for nothing.

**Required change:** duplicate the ~20 lines in `model_extract` for the
experiment and unify only if the model ships — or, if the shared rule is judged
worth it, isolate it as its own card item with the bar evidence attached.

---

## Nits

- **N1 (spawn flags, D9 `L311–316`, `ModelRuntime.start()` `L572–576`):**
  `config.py:121–126` establishes `_NO_WINDOW = getattr(subprocess,
  "CREATE_NO_WINDOW", 0)` for spawning external Windows tools. The design sets
  `creationflags=CREATE_NEW_PROCESS_GROUP` only; `llama-server.exe` is a
  console executable, so a console window flashes on every model-enabled import
  on the primary platform. OR `CREATE_NO_WINDOW` (or reuse `config._NO_WINDOW`)
  and follow the existing pattern.
- **N2 (`date_order` semantics, D3 `L240–246`, D5 `L262–263`, resolution
  `L643–648`):** if the hint is consulted only for ambiguous documents, a
  disagreeing hint on an unambiguous document is simply ignored — no error
  path, and no whole-reply `MODEL_OUTPUT` rejection that throws away a correct
  selection over an advisory field. Also `DEFAULT_DATE_FORMATS` already lists
  `%d/%m/%Y` before `%m/%d/%Y` (`positional_extract.py:114–117`), so "the
  order's numeric formats plus the default formats" only honours the order if
  the order-specific formats are tried *first*; say so explicitly or the
  inference is inert and R6 survives.
- **N3 (harness extras, D12 `L352–356`, Component 6 `L789–792`, `L801–805`,
  Alternative O `L889`):** `build_bar` already yields `pass: null` when no
  bar-subject producer is registered (`statement_eval.py:1013–1031`); forcing
  `null` on a challenge run where `auto` *is* registered needs a
  corpus-conditional branch in the 2b-2 contract. Simpler: leave `build_bar`
  untouched and let the `model` block be the only challenge decision (the
  report already carries the corpus id). `--write-challenge-fixtures`
  duplicates `--write-fixtures` for a debugging want the JSON/MD report already
  covers.
- **N4 (config surface, `L528–547`, D8 `L296–299`, D9 `L317`):** `temperature`
  is in `local_ai.json` and also hard-coded to 0 in the request; the reply
  contract is validated to letters, so temperature is an experiment constant,
  not a user setting — exposing it invites an unreproducible run. Same for
  `max_prompt_chars`/`context_tokens`, which must stay consistent with the
  manifest. Keep one constant per concept in one place, and let
  `docs/local_model.md` document it.
- **N5 (`decisive` definition, D13 `L364–367`, Component 6 `L795–798`):** the
  `Corpus` object has no `synthetic` attribute; `synthetic` is per
  `CorpusDocument` (`statement_corpus.py:220–231`). State one rule ("decisive
  iff no document is synthetic") and derive it the same way the harness
  already classifies corpora (`statement_eval.py:1710–1740`).
- **N6 ("already public" helpers, Component 7 `L813–818`, resolution
  `L638–653`, Additional Resources `L1047–1050`):** `find_date_shapes` is
  public in `statement_templates.py:168` and only re-imported by
  `positional_extract.py:56–62`; it is not in `positional_extract.__all__`
  (`66–86`). `_parse_amount_with_marker` and `_MONEY_TOKEN_RE` stay
  underscore-private and would be called across a module boundary by
  `model_extract`, turning the positional module's internals into API. Either
  import `find_date_shapes` from its home, or add the public wrappers the plan
  already adds for `_read_pages`/`_money_tokens` to the amount/money-token
  helpers too.
- **N7 (product claim, `L54–57`, `L181–185`, `L414–422`):** "no statement text
  leaves the machine" is a property of the app's own HTTP client only — the
  app spawns a *user-supplied* executable, which R10 concedes can do anything.
  The honest statement is "the app sends statement text only to the loopback
  child it spawned"; that is still the right design, but it should not be
  written as a guarantee the app cannot enforce.

---

## Overall verdict

**Scope and complexity are broadly justified for a 2–3 week experiment,
conditional on fixing B1–B2 and M1 before implementation and trimming M3–M8.**
Two things push it past what the experiment needs: (1) correctness of the
measurement, not its size — B1 and B2 mean the criterion can fail or pass for
non-model reasons, and M3, M6 and M7 mean the decisive run may never answer the
brief's actual question; (2) blast radius on shipped, gate-pinned code — the
anchor branch in `attach_statement_ids` and the `apply_sign_rule` refactor of
`extract_statement` are the only edits to code the 2b-2 bar pins, in a slice
whose stated outcome is "the model stays off regardless". One is brief-driven
(keep, but drop `prompt_version` from the manifest and justify the span
representation); the other (M8) is avoidable.

The 20-item, three-card plan is at the upper end of the brief's 2–3 weeks — 3a
alone carries both new modules, the corpus refactor, the harness, the fake
runtime and five test files — but it follows the house pattern of the Slice 1/2
designs, so the detail level itself is not flagged as weeds. Trim to make 3a
fit: defer the sign-rule refactor (M8), drop `prompt_version` and the
`temperature`/experiment-constant knobs (M4, N4), skip the `bar.pass: null`
override and `--write-challenge-fixtures` (N3), and add the standalone model
producer (M3) so the same weeks buy an answer to the question the brief
actually asks.

*Read-only review; no files were modified.*
