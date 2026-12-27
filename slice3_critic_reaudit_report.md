# Stage 7 — Critic Review Re-Audit (Consolidated)

**Target:** `docs/designs/local_model_extraction.md`, feature half (current lines
1–1473; lines 1474–1844 read as evidence).
**Reviewers:** fresh design critic, structural and style (all three completed;
the one allowed Stage 7 re-audit). **Standard:** `feature-spec-standard.md`;
style none. **Context:** `slice3_critic_report.md`, `slice3_stage7_resolution.md`,
the brief, Slice 1/2 designs, `docs/statement_corpus.md`, and the reused code.

**Verdict: much closer; one Blocker remains — the census — plus a set of
cross-section agreement defects introduced by the resolution rewrite.** The
encoding is clean UTF-8, and the accepted fixes were verified in the text
against the code: B2 transport/loopback verification, B4 A-run rule, B5
app-derived description, D12 `model_only`/value/partial geometry, M4 harness
lifetime, M6 orphan guard, M11 state machine, M12 CR/DR, M14 manifest, M15 no
refactor, M16 `D15` references, M17 structure, M18 actors/terms, M19
contradictions, and most Nits. The remaining problems are precision defects in
the rewritten contracts and their cross-references, not a reopening of the
architecture.

---

## Blockers

### B1 — The D6 census is still not single-valued: model-dependent, written into the shared `expected_candidates` field, and different from the geometry producers' predicate

**Reviewer:** design critic (B-1; carried from the previous round's B3).

1. **Model-dependent clause.** D6 defines boilerplate as title area + footers +
   summary vocabulary **+ "the model's `opening`/`closing`/`total` lines"**
   (L402–403), and Component 2 implements `census_candidates(document_lines,
   selected_validation_lines)` (L931–934). But `--check-census` is specified as
   "no producer needed" (L1078–1080) and the expected `model` block reports
   `census: {checked: 6, ok: 6, mismatched: 0}` (L1105) — including
   `challenge_expected_abstain`, where the model produces no selection. The two
   statements cannot both hold. A model that labels a missed row
   `opening`/`closing`/`total` removes it from the denominator and produces no
   shortfall at all; since "a second `opening`/`closing`/`total`" is a
   **per-block** rule (L377–379, 894–896), the model can shrink its own census
   once per block (≈13 for the stress document).
2. **Labels shared with the geometry producers.** D6 writes the formula into
   `docs/statement_corpus.md`, so `expected_candidates` — a single label field
   consumed by every producer (`statement_eval.py:564–570`) and guarded by a
   forbidden `CENSUS_MISMATCH` in the 2b-2 bar (`208–213`, `197`) — would
   follow the model rule. The geometry engine's census is different: a
   non-boilerplate line counts when `date_tokens or len(money_words) >= 2`
   (`positional_extract.py:790–793`), title area = lines before the header
   (`713–716`), and a narrower vocabulary (`128–132` — no `payment due`,
   `minimum payment`, `previous balance`, `statement period`, `amount due`).
   On the exact case B3 was raised for ("Payment due 05/12/2025 minimum payment
   $25.00") the D6 label excludes the line while the positional census counts
   it; re-labelling the real corpus under D6 would make `auto`/`positional`/
   `template` emit `CENSUS_MISMATCH` on the same run whose bar CUJ 3 reports.
   `--check-census` prints only one `app=N`, so it validates the model predicate
   only.
3. **Vocabulary matching.** A bare substring `total` (and `amount due`) also
   excludes ordinary dated rows ("TOTAL FITNESS 05/11/2025 20.00"); a
   model-selected row matching the vocabulary gives `rows_on_document < rows` →
   `census_status = "mismatch"` → `CENSUS_MISMATCH` → `inconclusive`.

**Required change (one definition per consumer):**
(a) make the **app census model-independent**: drop the "model's
`opening`/`closing`/`total` lines" clause from the app census, the `--check-
census` count, the label guide and `census.checked`; a candidate line the model
marks as a validation line still counts in the census, so the model cannot
shrink its own denominator and a mis-marked row shows as shortfall;
(b) keep `expected_candidates` as the existing label field (the geometry bar
and the Slice 2 hand-off keep their meaning). The model block's census check is
`app census == expected_candidates`; a disagreement is `inconclusive`, not
fail; `--check-census` compares the app census with `expected_candidates` for
the model path and the geometry producers keep their own reported census
(`CENSUS_MISMATCH` for them is unchanged);
(c) fix the matching rule: summary **phrases** matched on the normalised line
(`opening balance`, `closing balance`, `previous balance`, `balance brought
forward`, `balance carried forward`, `new balance`, `payment due`, `minimum
payment`, `statement period`, `amount due`, `total purchases`, `total
payments`, `total amount`, `total due`, `total for`); a bare `total` matches
only when `total` is the line's first word and no other alphabetic word
appears before the first money token (so `Total 1,234.56` matches, `TOTAL
FITNESS 05/11/2025 20.00` does not);
(d) make `opening`/`closing`/`total` uniqueness document-level (first valid
wins; later ones dropped `MODEL_ROW_INVALID`) — also fixes the per-block census
shrink;
(e) state the `--check-census --synthetic` expectation (16-document corpus:
16/16 ok — verify in 3a; adjust the guide only if a doc disagrees);
(f) state what happens to a model-selected row that matches the vocabulary
(`rows_on_document < rows` impossible now because the model's validation lines
no longer reduce the census; a candidate line marked `total` is a shortfall).

---

## Majors

### M1 — Block-wise replies leave cross-block state undefined
**Reviewer:** design critic (M-1).

- **Continuations across a block boundary:** "a `cont` … before any row" is
  `MODEL_ROW_INVALID` (L376–377, 893–894), and blocks are split by line count/
  char budget with no row-boundary awareness (L863–868); a wrapped description
  whose continuation starts block *k* is dropped and block *k−1*'s last row
  keeps a truncated description — a silent-wrong row on a no-oracle document
  produced by the split, and untested (all fixtures are ≤ 10 lines).
- **Oracle/census uniqueness** is block-scoped; `resolve_selection` reads "the
  opening/closing/total line" without saying which block wins (L928–930).
- **`date_order`** is document-level but replied per block; missing hints,
  a hint only in block 1, and conflicting hints are unspecified; evidence
  aggregation across blocks is unstated (L346–349, L885–899).

**Required change:** state the merge rules: (a) a `cont` is valid if a row
exists earlier in the **document** (the first `cont` of a block attaches to the
previous block's last row), or `build_blocks` never starts a block on a
continuation line; (b) `opening`/`closing`/`total` uniqueness and oracle
selection are document-level (first wins, later dropped as `MODEL_ROW_INVALID`);
(c) one document-level `date_order`: missing hints in a block are no-vote;
evidence is computed over all resolved dates; conflicting hints with ambiguous
dates → `MODEL_OUTPUT`; a contradicting hint is ignored per D3; (d) add a
> 40-line test fixture (not in the challenge corpus) with a wrapped row across
the boundary and a second `total`, and a fake-runtime test for the split.

### M2 — No document-level wall-clock cap; the per-block timeout exceeds the stated budgets
**Reviewer:** design critic (M-2); structural (Nit 9).

`request_timeout_s = 180` **per block** with one retry (up to 360 s per block);
the budgets are total chat time: ≤ 300 s for ≤ 100 rows / 3 pages (≈3 blocks →
worst case 540 s) and ≤ 900 s for the 15-page/500-row stress document (≈13
blocks → 2,340 s, 4,680 s with retries). Nothing aborts the file at the budget;
D17 says the modal limitation is "bounded by the latency budget and the kill
switch" (L638) and R21 says "the budget caps the wait" (L1393), but the budget
is only an after-the-fact check. Also the stress document's block count (~14)
is not stated.

**Required change:** add a **document-level chat deadline** (`chat_budget_s`,
default 300 s / 900 s, enforced in the same 0.2 s loop as cancel and memory);
each block's timeout is `min(request_timeout_s, remaining)`; a retry is charged
against the same deadline; record `budget_exceeded` vs per-block `MODEL_TIMEOUT`
distinctly; correct D17/R21/G6/NFR to "the document deadline caps the wait; the
budget is the acceptance bar"; state the stress document's ~14 blocks and that
the 900 s budget is a criterion threshold, not the kill bound.

### M3 — The memory ceiling is enforced on one quantity and checked/reported on another
**Reviewer:** design critic (M-3).

D9/NFR define the enforced ceiling as "private commit **plus working set**",
while D13 checks "no `MODEL_MEMORY` kill and `peak_commit_mb <= 8192`" and the
report records only `peak_commit_mb`, `peak_working_set_mb`. On llama.cpp
(`llama-server` is the recommended runtime) the GGUF is mmap'd: the weights are
file-backed pages, in the working set but not in private commit, so a 7B Q4
process can show ~1–3 GB `peak_commit_mb` (check passes) while its working set
is 5–6 GB and the enforced sum breaches the ceiling. M5's "no sample within
10 % of the ceiling" guard was not adopted.

**Required change:** one enforced quantity = `peak_total_mb` = private commit +
working set of the child tree; record it and add `peak_total_mb <=
memory_ceiling_mb` to the checks; report `peak_commit_mb`,
`peak_working_set_mb`, `peak_total_mb`; state that mmap-backed weights are why
commit alone is insufficient; add the "no sample within 10 % of the ceiling"
guard; state whether the harness `memory` figures are producer-lifetime maxima
(they are, L1074) or per document.

### M4 — `S` on a row line: G1 forbids it, D1/prompt/validator allow it
**Reviewers:** style (Major 1), structural (Major 1), design critic (M-4).

G1 says "`S` only on `cont` lines" (L182–184); D1 says "`S`/`I` are accepted
on a row line; `S` is required on a `cont` line" (L303–306); the prompt
(L872–876) invites `S` on any selected line; the validator (L890–893) accepts
any role in `{D,S,A,B,I}` and imposes no S restriction on rows; item 9's
two-profile test is only constructible if `S` is legal inside a row line's
description span. An implementer following G1 would drop every row whose reply
marks description words `S` as `MODEL_ROW_INVALID`.

**Required change:** one alphabet: `S`/`I` are accepted on a row line and
ignored for the app-derived description extent; `S` is required on a `cont`
line (`D`/`A`/`B` invalid there); fix G1.

### M5 — `build_model_row_source` has three conflicting homes
**Reviewer:** structural (Major 2).

Flow L752 says `model_extract.build_model_row_source(...)`; Component 3
(L966–968) and item 8 (L1609) place it in `row_source.py`; Target Files L1481
(Create `model_extract.py`) and L1490 (Modify `row_source.py`) both list it.

**Required change:** one owner — `row_source.py` (it returns `ModelRowSource`,
is Component 3's item, and `model_runtime` is stdlib-only so no cycle). Remove
it from Target Files 1481; change L752 to
`row_source.build_model_row_source(...)`; keep Component 3, 1490 and item 8.

### M6 — `ModelFailure` and the six `MODEL_*` codes/messages are doubly owned and the re-export direction is unstated
**Reviewer:** structural (Major 3).

Component 1 (`model_runtime.py`) lists the six codes and says "all in
`model_extract.py`, re-exported"; Component 2 says "the six `MODEL_*` codes and
their messages above … the single source of the strings"; D5 says "in Component
2"; Target Files claims `ModelFailure`/codes/messages in both modules. The
module that raises them is `model_runtime` (L805, 826), and `model_extract`
imports `ModelRuntime` from `model_runtime` — putting the constants in
`model_extract` would create an import cycle, which is presumably why
"re-exported" was written, but the direction is never stated.

**Required change:** state the one direction: `model_runtime.py` defines
`ModelFailure` and the six codes + message constants; `model_extract.py`
imports and re-exports them; update D5's pointer (L392) and Target Files L1481
so one module owns the strings.

### M7 — Post-disable outcome for later files is undefined and the flow contradicts D4/CUJ 6
**Reviewer:** structural (Major 4).

The flow says the model step is "skipped if the runtime is unavailable"
(L728–730), but no section says what a file reaching a skipped model step
returns: D4 says other `MODEL_*` failures "propagate … not as
`LAYOUT_UNRESOLVED`"; CUJ 6 says the first model-reaching file gets one
`MODEL_UNAVAILABLE`; D9 says two consecutive start failures "disable the model
for the remainder of the run with `MODEL_UNAVAILABLE`". For a later headerless
file after the disable, the document never says whether it takes
`LAYOUT_UNRESOLVED` (flow) or `MODEL_UNAVAILABLE` (D4/CUJ 6) — two different
user-visible outcomes and harness outcomes.

**Required change:** one rule, echoed in D4, D9, CUJ 6 and the flow: after two
consecutive start failures the model is disabled for the rest of the run; a
later file that needs the model raises `MODEL_UNAVAILABLE` (no spawn
attempted), while files the pre-model chain resolves import normally; with no
model configured (`model_source is None`) the chain still raises
`LAYOUT_UNRESOLVED`.

### M8 — The pre-send context-budget rule has no component or item home
**Reviewer:** structural (Major 5); design critic (N-4).

`ceil(prompt_chars / 3) + max_output_tokens > context_tokens` → `MODEL_UNRESOLVED`
exists only in R14 (L1354–1358) and obliquely in D5 ("an over-limit prompt");
no component or item owns it; fields `prompt_chars`/`output_tokens_est` are
diagnostics with no consumer. `context_tokens` has no lower-bound validation
(a manifest declaring 4096 makes every block `MODEL_UNRESOLVED`).

**Required change:** add the pre-send rule to Component 2's block loop before
each request (`extract_with_model`); reference it from D5; add it to item 6's
acceptance; validate `context_tokens >= max_output_tokens + ceil(max_block_chars
/ 3)` (≈ 4,715 with defaults) in manifest validation / `docs/local_model.md`.

### M9 — The A-run rule maps to two skipped-line codes
**Reviewer:** design critic (M-5).

D5/Component 2 make an `A` run without exactly one money-shaped token (or a
`B` run with more than one) a structural drop → `MODEL_ROW_INVALID`; item 7
says "A-run rule → `AMOUNT_UNPARSEABLE`".

**Required change:** use `MODEL_ROW_INVALID` for the structural rule in item 7;
`AMOUNT_UNPARSEABLE` remains for a money-shaped token that fails
`parse_amount_with_marker`.

### M10 — `abstention_ok` semantics: D13 states a rule the harness does not implement
**Reviewer:** design critic (M-6).

D13 (L552–556) says `MODEL_UNRESOLVED` on an expected-abstain document counts
as `abstention_ok` and "any other `MODEL_*` code is a failed document and is
neither abstention nor attempted". The harness sets
`outcome = "abstained" if failure_code else …` (`statement_eval.py:555–558`)
and computes `abstention_ok` as expected-abstain docs whose outcome is
abstained (`915–916`), so a `MODEL_UNAVAILABLE`/`MODEL_TIMEOUT`/`MODEL_OUTPUT`
on an expected-abstain document **does** count toward `abstention_ok`; the
stated taxonomy needs a metric change that no component/item lists.

**Required change:** add a harness metric `failed_expected_abstain` = count of
expected-abstain documents whose failure code is a `MODEL_*` other than
`MODEL_UNRESOLVED`; add `failed_expected_abstain == 0` to the checks; list the
small `summarize_documents` edit in Component 6 and the Target Files; restate
D13 in terms of `abstention_ok` (existing metric) plus that count.

### M11 — D7 overstates anchor stability; the acceptance fixture is undefined; the Overview/G8 identity claim is still absolute and D7's pointer to it is false
**Reviewers:** design critic (M-7); style (Major 2).

The anchor is stable under **renumbering** and re-clustering that leaves the
row line's word set unchanged, but a drift that merges a continuation into the
row line, splits a row or moves a word across a cluster changes the normalised
text and the id (and the description). D7 says "stable under line renumbering
and clustering drift" unconditionally and pins it with "a fixture re-reads a
file under a changed `LINE_TOLERANCE` and asserts the identical id set" — a
fixture that trivially passes if the tolerance change alters nothing and fails
if it alters row lines. R4 lists only profile change, not reader-version drift.
Separately, the Overview (L44–45) still says "Model output never participates
in the import fingerprint …" and G8 (L259) says "no model output in
fingerprint …", while D7 (L429–431) claims "the same-row-lines condition is
stated in G1, the Overview and here" — the Overview contains no such condition.

**Required change:** qualify: "stable under renumbering and under any
re-clustering that leaves the row line's word set unchanged; a reader change
that alters a row line's words changes that row's anchor, as it changes its
description"; add reader/tolerance drift that changes a row line to R4; define
the fixture precisely (a tolerance change that merges two non-row lines so
indices shift while row lines keep their words); calibrate the Overview and G8
("Model output never supplies a value: identity, merchant identity, categories,
currency and totals are computed by the app; a model row's id is anchored to
the row line's source text (D7), so two profiles that select the same row lines
produce the same id; a profile that selects a different row line can change an
id (R4)"); fix D7's pointer (the condition is in G1 and R4, and now in the
Overview).

### M12 — "user trust decision" contradicts the owner/user actor definition
**Reviewer:** style (Major 3).

The Actors paragraph (L73–78) fixes the vocabulary: the **owner** supplies the
runtime/weights/manifest; the **user** imports statements and has no enablement
path. Four sentences attribute the runtime's trust decision to "the user"
(G7 L255–256, D15 L611–613, NFR L1251, R10 L1330).

**Required change:** "the owner's trust decision, as the party who supplies the
runtime (documented in `docs/local_model.md`, R10)" at all four sites; keep
"user-supplied runtime/weights" where it quotes the brief.

### M13 — Value check when `auto` did not run; `auto` outcome values on the challenge run
**Reviewers:** design critic (N-6, N-10).

D13 requires `auto` outcomes for `auto_abstained_expected_rows_docs`, the
report block reads "the `auto` summary of the same run (when present)", and the
challenge command runs `--producer model,model_only` — so on the challenge run
the `value` object's `auto_abstained_expected_rows_docs`/`model_resolved_docs`/
`partial_geometry_docs` have no `auto` outcomes and the document does not say
what they hold.

**Required change:** define `value` fields: `expected_rows_docs_resolved`,
`expected_rows_docs`, and (only when `auto` ran) `auto_abstained_expected_rows_docs`,
`model_resolved_docs`, `partial_geometry_docs` (else `null`); on the challenge
run the first two are 5/5 and the rest `null`; on a non-synthetic run without
`auto` the `model` block is `status: "inconclusive"`, `pass: null`, reason
`"auto producer not run"`.

### M14 — Multi-block paths are untested by any fixture or acceptance item
**Reviewers:** design critic (N-7; part of M-1).

All challenge documents are ≤ 10 lines; the block split, offset merge, per-block
retry and per-block deadlines are the mechanism that removes the 702-line cap
and makes the 500-row stress document reachable.

**Required change:** add a > 40-line fake-runtime test fixture (not in the
challenge corpus) with a wrapped row across a block boundary, a second `total`
and a block that fails once then succeeds; add it to items 6/7/10 acceptance.

---

## Nits

- **N1 — "challenge set"** survives at L106, 155, 291, 1205 → "challenge corpus".
- **N2 — "the revenue threshold"** at L495 → "LFM2 below its US$10M
  annual-revenue threshold".
- **N3 — config keys vs code constants:** `rss_interval_s=0.2` /
  `cancel_poll_s=0.2` sit in D9's defaults list without being in the config
  schema; label them code constants (like `temperature`) or add them to the
  schema and validation.
- **N4 — `context_tokens` lower bound** (see M8).
- **N5 — dotted-date contradiction:** D3 says a dotted date counts as `dmy`
  evidence, while `mdy` contains `%m.%d.%Y` (unreachable); the "dotted US-style
  date" test has no stated outcome. Remove `%m.%d.%Y` from the `mdy` tuple; the
  dotted test expects 11 May (dmy evidence).
- **N6 — `--producer model` on a real corpus without `auto`** → M13.
- **N7 — block fixture** → M14.
- **N8 — log-privacy test (N19)** stated at D15/Component 1 but absent from the
  new-tests list and item 5's acceptance → add "no statement token in captured
  log records for every failure mode" to Component 7 tests and item 5.
- **N9 — "decisively" twice** (L58, 232) → keep one (drop the G6 aside).
- **N10 — challenge `value` fields** → M13.
- **N11 — two model sources in one invocation:** state that producers run
  sequentially and each closes before the next starts (`--producer
  deterministic,template,positional,auto,model,model_only` builds two children
  across the run, one at a time).
- **N12 — "the geometry layer"** at L25–26, 127–128: add "(called the geometry
  layer in the Slice 2 documents)" to the Terms and use "pre-model chain" at
  127–128.
- **N13 — component annotations:** annotate Components 5–7 consistently
  (`(new)` + `(modify)` as appropriate).
- **N14 — Verification row 12:** split "Check | Threshold | Challenge | Real"
  so the value thresholds sit in the threshold cell.
- **N15 — `lines` parameter names:** `build_blocks(document_lines, …)` and
  `parse_block_reply(reply_text, block_lines)` — use `document_lines` (and name
  "line model (`document_lines`)" once at L858).
- **N16 — anchor-test home:** Component 7 says
  `test/test_import_rules_base_currency.py` or a model anchor test; Target
  Files puts the anchor tests in `test/test_row_source.py` /
  `test/test_parser_integration.py` — pick one (keep
  `test_parser_integration.py`; drop the other).
- **N17 — `config.LOCAL_AI_CONFIG_PATH` timing:** Component 1 (3a, item 4)
  treats it as existing, but item 13 (3b) creates it; move the one-line
  `config.py` change to item 4 (3a), or state that 3a passes explicit paths
  only.
- **N18 — Actors first use:** L51 says "the owner" before the Actors paragraph
  (L73–78); move Actors above the bullets or write "the owner (see Actors)".
- **N19 — Alternatives table convention:** 26 alternatives in one 2-column
  table with very long cells (row W ~450 chars) vs Slice 2's `### Alternative
  A …` H3s; record the table as an accepted convention in the Review Record
  (or convert).
- **N20 — Alternatives rows W/X** cite Stage 7 IDs `(M1, M3)` / `(D8, B2)` with
  no legend and `B2` collides with role letter B → drop the parentheticals or
  add a one-line legend.
- **N21 — "16 error codes" stale count** (D5 L392) → "six file-level `MODEL_*`
  messages and six skipped-line codes".
- **N22 — "ships"/"post-ship"** at L288, 1196, 1458 → "if the model is
  enabled"; "a follow-up change if the model is enabled".
- **N23 — "gate" overload:** "licence gate" (L1148, 1483), "manifest gate"
  (L219), "commercial_ok gate" (L1331) → "licence check", "manifest check" /
  "the `commercial_ok` check"; keep "forbidden-code gate" and "both test
  gates".
- **N24 — `∅`** at L917–918 → "the empty set".
- **N25 — `--check-census --synthetic` expectation** → state 16/16 ok (verify
  in 3a).
- **N26 — "budget caps the wait"** → M2.
- **N27 — `test_model_runtime`/`test_statement_eval` coverage of the fixed
  items** (M1–M13) — fold into the items' acceptance lists.

## Reviewer completion

| Reviewer | Status | Findings |
|---|---|---|
| design critic (re-audit) | completed | 1 Blocker, 7 Majors, 12 Nits |
| structural (re-audit) | completed | 5 Majors, 10 Nits (+ out-of-range notes) |
| style (re-audit) | completed | 3 Majors, 13 Nits |

No reviewer failed. Encoding, label integrity, heading hierarchy, tables and
fences passed in all three; the accepted fixes were verified in the text
against the code, not only against the resolution report. The remaining items
are one measurement-contract defect (B1), cross-section agreement defects
introduced by the rewrite (M1–M14), and wording Nits.

*Read-only review; no files were modified.*
