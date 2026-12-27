# Stage 8 — Resolution of Intermediate Zoom Out Findings

**Target:** `docs/designs/local_model_extraction.md`
**Source findings:** `slice3_intermediate_zoom_out_report.md` (Z1–Z13).
**Owner decision:** "Resolve Stage 8 findings with the agent (apply the trims),
then proceed to Stage 9."
**Outcome:** all Z1–Z8 trimming/scope items and all Z9–Z13 Nits applied (or
explicitly declined where noted); the one Stage 7 re-audit is used, so these
edits are verified in Stage 9 rather than re-audited. Design after the edit:
2,049 lines, 154,714 bytes, SHA-256
`577de2519eff43d4d50e490462e5a6301eeded235d34d26e16a5c635df1f3c41`, clean UTF-8
(no BOM, no mojibake).

## Trims (Z1–Z6)

- **Z1 (proportion, Blocker) → applied.** Removed the content anchor and both
  fingerprint-module edits; replaced the block protocol with one request per
  document under hard caps (150 lines / 60,000 chars, `max_output_tokens` 4096,
  single 300 s request timeout; over-cap → `MODEL_UNRESOLVED` before sending;
  the 500-row / 15-page stress budget dropped and chunking moved to Future
  Improvements); one model-independent census predicate; Windows-only runtime
  guards (Job Object kill-on-close + job memory limit, bind-scope probe,
  `peak_total_mb`); `--check-census` folded into the existing
  `--validate-corpus`; `auto` included in the challenge run; the hand-off
  composition line added. The `--write-challenge-fixtures` flag, the
  `budget_exceeded`/document-deadline split, the "10 % of ceiling" guard, the
  POSIX branches and the content anchor are gone.
- **Z2 (anchor YAGNI) → applied.** D7 is now "the fingerprint is unchanged";
  the `identity_anchor` passthrough, the `attach_statement_ids` branch,
  Component 4 edits, item 9's edits and R19 are removed; Component 4 is now
  "Fingerprint and identity (unchanged; profile test only)"; the profile test
  runs against the existing formula (two profiles selecting the same row lines
  and the same `D`/`A` words → identical id set); the unused `span` field is
  not added to `read_document_lines`, and `PageText`/`SourceSpan` are recorded
  as not consumed by this slice (Future Improvements). `parser_integration.py`,
  `import_rules.py` and `test_parser_integration.py` are back in the unchanged
  list.
- **Z3 (block protocol) → applied.** D1/D5/D8/D9/D13/Component 2/6/7 and the
  flow are single-request: base-26 line ids over the document, one prompt,
  whole-reply retry only for a digit or unparseable JSON, per-entry
  `MODEL_ROW_INVALID` drops, document-level first-wins validation lines,
  `date_order` once per document with evidence over all resolved dates (a
  contradicting hint is ignored per D3, a missing hint on an ambiguous document
  → `MODEL_OUTPUT`). The cross-block continuation case, the per-block-vs-
  document deadline question and the multi-block fixture disappear; a
  > 40-line fixture is no longer needed; an over-cap (> 150 lines) fixture is
  added instead.
- **Z4 (census) → applied.** D6 is a single model-independent predicate
  `census_candidates(document_lines)` with no "model's validation lines"
  clause; the model cannot shrink its own denominator; summary **phrases**
  matched on normalised text with the bare-`total` rule (`TOTAL FITNESS` stays
  a candidate); `expected_candidates` keeps its existing meaning; the guide
  gains the formula, vocabulary and D2 description rule; `--validate-corpus`
  (existing CLI, existing exit code 2) compares app census with
  `expected_candidates` and CUJ 2/3 pre-screen with it; a mismatch remains
  `inconclusive`; `CENSUS_MISMATCH` stays out of the model gate; the 16-doc
  corpus is expected 16/16 ok (verified in 3a).
- **Z5 (runtime guards) → applied.** Windows-only: Job Object
  `KILL_ON_JOB_CLOSE` + `JOB_OBJECT_LIMIT_JOB_MEMORY` (`ProcessMemoryLimit` =
  `memory_ceiling_mb`) as the hard primary ceiling (recommended `--no-mmap`
  recipe); 0.2 s sampler of private commit + working set → single checked and
  reported `peak_total_mb` (kill at ceiling as secondary guard for mapped
  weights; commit/working-set components reported; VRAM out of scope); no POSIX
  branches (non-Windows: `terminate()`/`atexit` only, recorded limitation); the
  bind/PID walker is replaced by a stdlib bind-scope probe (connect to the
  machine's non-loopback IPv4 address on the allocated port; accepted → kill +
  `MODEL_UNAVAILABLE`); the port-allocation race is accepted and documented in
  R10; `config._NO_WINDOW` is reused in the spawn flags; no "10 % of ceiling"
  guard.
- **Z6 (value/hand-off) → applied.** The real-corpus hand-off composition gains
  "≥ 1 statement from a bank/layout with no shipped template,
  `expected_outcome: "rows"`" (item 2/19, D12, the guide row in Target Files,
  CUJ 3); the challenge and real runs include `auto`
  (`--producer auto,model,model_only` / the full list); `value` has one shape on
  both corpora (`expected_rows_docs`, `expected_rows_docs_resolved`,
  `auto_abstained_expected_rows_docs`, `model_resolved_docs`,
  `partial_geometry_docs`); a non-synthetic run without `auto` is
  `inconclusive` ("auto producer not run").

## Local fixes and plan gaps (Z7–Z8)

- **S alphabet (re-audit M4):** G1 now states `S`/`I` accepted and ignored for
  the description on a row line, `S` required on a `cont`; D1, the prompt and
  the validator agree.
- **`build_model_row_source` (re-audit M5):** one owner — `row_source.py`;
  flow, Component 3, item 8, Target Files agree.
- **`ModelFailure` and the six messages (re-audit M6):** defined in
  `model_runtime.py`; `model_extract` imports/re-exports; D5, Component 1/2 and
  Target Files agree; "16 error codes" replaced by the six messages + six
  skipped-line codes.
- **Post-disable outcome (re-audit M7):** one rule in D4, D9, CUJ 6/8, the flow
  and Component 3/6 — after two consecutive start failures a later
  model-needing file gets `MODEL_UNAVAILABLE` (no spawn attempted); files the
  pre-model chain resolves import normally; with no model configured the chain
  still raises `LAYOUT_UNRESOLVED`.
- **Pre-send estimate (re-audit M8):** replaced by the manifest lower bound
  `context_tokens >= max_output_tokens + ceil(max_prompt_chars / 3)` (≈ 24,096);
  the per-request estimate and `output_tokens_est` are removed; HTTP 400/413 →
  `MODEL_UNRESOLVED` remains.
- **A-run code (re-audit M9):** `MODEL_ROW_INVALID` in D5, Component 2 and
  item 7; `AMOUNT_UNPARSEABLE` only for a money-shaped token failing
  `parse_amount_with_marker`.
- **`abstention_ok` (re-audit M10):** no `summarize_documents` edit; the block
  builder computes `failed_expected_abstain` (expected-abstain docs whose
  failure code is a `MODEL_*` other than `MODEL_UNRESOLVED`) and the criterion
  requires it to be 0; D13, the checks table and the report block agree.
- **Owner trust (re-audit M12):** "the owner's trust decision, as the party who
  supplies the runtime" in G7, D15, NFR, R10.
- **Value fields / `auto` (re-audit M13):** Z6 above.
- **Anchor test home (re-audit N16):** resolved by Z2 (no anchor tests).
- **`config.LOCAL_AI_CONFIG_PATH` (re-audit N17):** the one-line `config.py`
  change (with `PROJECT_ROOT`/`inside_project`) is in item 4 (3a); item 13 is
  the thread wiring only.
- **`--check-census --synthetic` (re-audit N25):** replaced by
  `--validate-corpus`; the 16-document expectation is 16/16 ok (3a).
- **`config.PROJECT_ROOT` / shared `inside_project` (Z8a):** added to
  `config.py` (Component 7, Target Files, D10/D11); the harness uses the same
  helper.
- **Producer registry wiring (Z8b):** Component 6/item 10 — `main` builds
  `{**PRODUCERS, "model": ..., "model_only": ...}` around the config path; one
  cached source per producer; producers sequential, each closed in `finally`.
- **`_LAYOUTS`/`LAYOUT_COLUMNS` & aliases (Z8c):** listed in Component 5/item 1
  and the `statement_corpus.py` Target Files row; the odd-headers `ref` column
  is a new layout entry.
- **`request_cancel` mismatch (Z8d):** Component 3 and item 13 now both say
  `request_cancel()` is unchanged and the model source reads `self._cancelled`.
- **`--check-census --synthetic` (Z8e):** covered by the `--validate-corpus`
  wording.

## Nits (Z9–Z13)

- **Z9:** the balance-chain shortfall rationale is corrected ("surfaces as a
  `Needs a check` row and a balance mismatch, not `Cannot post`") and a
  `balance_mismatches == 0` check on balance-chain documents is added.
- **Z10:** `silent_wrong_docs`, `recall`, `precision`, `balance_mismatches` are
  reported metrics, not checks; `decisive` reuses `_corpus_kind(corpus) ==
  "non_synthetic"`; Verification row 12 is split into Check / Threshold /
  columns.
- **Z11:** a sign-loop equivalence test against `extract_statement` is added
  (Component 2, item 7, tests).
- **Z12:** the prompt renders `line["words"]` and the validator/parser compare
  against the same list (one token list).
- **Z13:** header status, Review Record and the accepted Nits are updated (one
  "decisively" removed, "post-ship"/"ships" reworded, "16 error codes" fixed,
  `∅` replaced, "licence gate"/"commercial_ok gate" → "licence check"/
  "`commercial_ok` check" where touched, Alternatives W/X parenthetical IDs
  dropped, "challenge set" → "challenge corpus", "the revenue threshold" →
  "the LFM2 US$10M annual-revenue threshold", component annotations, Actors
  first-use, dotted-date mdy format removed and the dotted test expectation set
  to 11 May, `document_lines` naming, row 12 split); the Alternatives table
  convention and the Verification Plan H4 refinement are recorded as accepted
  in the Review Record.

## What was declined / left as accepted

- Alternatives section stays a 2-column table (26 rows A–Z) rather than one H3
  per alternative — recorded as an accepted convention in the Review Record.
- Verification Plan keeps H4 subsections — recorded as an accepted refinement.
- Stage 7 re-audit items that are local fixes were applied in this round;
  Stage 9 (implementation-readiness) is the verification pass, as the re-audit
  cap allows.
- The Stage 5/6/7/8 findings that were contested or declined in earlier rounds
  stand as recorded there; nothing new was declined except the two conventions
  above.

*Read-only review artifacts; this resolution is an Elephant edit on the design.*
