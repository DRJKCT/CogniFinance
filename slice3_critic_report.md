# Stage 7 — Critic Review (Consolidated)

**Target:** `docs/designs/local_model_extraction.md`, feature half (lines 1–1098;
the Detailed Implementation Plan and Verification Plan at 1099–1375 are read as
evidence only and reviewed in Stage 9).
**Reviewers:** design critic, structural, style — all three completed.
**Standard:** `resources/document_standards/feature-spec-standard.md` (design
critic and structural); style uses no target standard.
**Context:** `concepts_brief_local_ai.md`, `AGENTS.md`, Slice 1/2 designs,
`docs/statement_corpus.md`, and the reused code (`row_source.py`,
`positional_extract.py`, `parser_integration.py`, `import_rules.py`,
`worksheet.py`, `pdf_import.py`, `import_manager.py`, `reconciliation_matcher.py`,
`statement_eval.py`, `statement_corpus.py`, `statement_templates.py`,
`config.py`).

**Verdict: not ready to build as written.** The architecture is right — the
model is the last step behind the existing seam, selects source words only,
never writes values, is off by default, runs as a user-supplied child with a
kill switch and ceiling, and the fake-runtime vs real-run distinction is honest.
The blockers are not in that architecture: they sit in the *measurement and
privacy contracts*, where the design's value lives. As written the decisive
criterion can fail a correct model (census exact-equality against a heuristic
predicate; description-extent exactness gating `silent_wrong_rows`), a reply
with two `A` words can silently post a concatenated amount, and the locality
claim is contradicted by the exact HTTP client the design names (`urllib`
proxy/redirect behaviour) and by an unverified child bind. Structural
conformance is reachable with mechanical edits, and the encoding of the
finalised file is corrupted (clean source: `design_draft_slice3.md`).

Overlaps with Stage 5: the Stage 5 zoom-out findings on the census (B1), the
`A`-run concatenation (B2), the CR/DR marker (M1), the latency budgets (M2),
the standalone model producer (M3), `prompt_version` (M4), the span layer
(M5), the value check (M6), the output/context limits (M7) and the sign-rule
refactor (M8) are carried below where the later reviewers confirmed or extended
them.

---

## Blockers

### B1 — Whole-file double-encoding corrupts the document
**Reviewers:** structural (F1), style (M12).

The finalised file is UTF-8 re-read as CP1252 and rewritten: every en/em dash,
arrow, `≤`, `≥`, `−` and `↔` in the body is mojibake (`â€“`, `â€”`, `â†’`,
`â‰¤`, `â‰¥`, `âˆ’`, `â†”`), including the D/G/R/CUJ label separators and the
kill-criterion thresholds. Line 4 (`Status: Draft — ready for EGM review`) is
correct, and the clean source `design_draft_slice3.md` has the same structure
and line numbers with correct characters — this is accidental corruption from
the finalisation round-trip, not an authoring choice.

**Required change:** regenerate `docs/designs/local_model_extraction.md` from
the clean draft (`design_draft_slice3.md`), apply the status line with a
UTF-8-safe editor, and verify `—`, `→`, `≤`, `≥`, `−` at G6, D13, NFR and the
Verification table. Do this before any further review or sign-off.

### B2 — The locality claim is contradicted by the transport the design names, and loopback is asserted rather than enforced
**Reviewers:** design critic (B1, M8), style (B1, B1a, N3).

- `ModelRuntime.chat` is specified as `POST http://127.0.0.1:<port>/v1/chat/completions` "via `urllib.request`". `urlopen` installs the default opener with `ProxyHandler()` fed by `getproxies()` (Windows: WinINET/registry proxy) and follows redirects. A corporate proxy can receive the full statement prompt in the body, or a redirect makes urllib re-POST it off-machine — while the document says "no statement text leaves the machine", "no network egress from the app", and `G7` says "the app refuses a non-loopback endpoint" (vacuous: there is no endpoint in the config). "loopback or stdio" names a transport D8 does not implement.
- `{host}`/`{port}` are substituted into a **user-supplied** argv; nothing verifies the child bound `127.0.0.1` only (other OpenAI-compatible servers default to `0.0.0.0`), nothing checks the listener on the port is the spawned child's process tree (the port is chosen and released before the child binds), and the weights hash covers the weights, not the runtime binary.
- The honest residual: the child is a user-supplied executable that can log, cache or open its own sockets; the app cannot detect or prevent that (R10 already concedes it).

**Required change:** use a proxy-free, redirect-free transport (`http.client.HTTPConnection("127.0.0.1", port)` or `build_opener(ProxyHandler({}), no-redirect handler)`); assert the target host/port the parent allocated; require `{host}` (or an equivalent loopback flag) in the substituted command as config validation; after readiness verify the port is bound to `127.0.0.1`/`::1` and owned by a PID in the child's tree, else kill and `MODEL_UNAVAILABLE`; add tests with `HTTP_PROXY`/`http_proxy` set, a redirecting fake runtime and a `0.0.0.0`-binding fake; calibrate every locality claim to "the app sends statement text only to the loopback child it spawned; the runtime binary's own behaviour is a user trust decision (R10)"; drop "stdio".

### B3 — The census predicate contradicts the label definition and makes the decisive criterion undecidable on ordinary statements
**Reviewers:** zoom-out (B1), design critic (B2).

`rows_on_document` is defined as lines with ≥1 date-shaped token and ≥1 money-shaped token, excluding only the model's own opening/closing/total lines. The harness compares that for exact equality with `expected_candidates` — the human count of *transaction rows* (`statement_eval.py:565–570`; `docs/statement_corpus.md:118–122`) — and raises `CENSUS_MISMATCH`, a forbidden code for the criterion. Real statements print summary lines that satisfy "date and money" ("Payment due 05/12/2025 … minimum payment $25.00", "Balance brought forward 01/11/2025 $1,234.56", statement-period lines with a total); the model legitimately does not mark them opening/closing/total, so a *correct* model reports `rows_on_document = N+1`, gets `CENSUS_MISMATCH` + shortfall 1, and fails checks 8 and 10. The positional engine avoids this with a column-scoped predicate plus boilerplate classification, and the corpus guide calls its count a producer heuristic that can be `census_unknown`. The challenge corpus cannot expose it (no date+money summary lines) — the overfit R16 names.

**Required change:** give the model path a defined census: reuse the app's own boilerplate/title/header/footer/summary classification (the `_classify_line` vocabulary) before the predicate, and pre-register that exact formula in `docs/statement_corpus.md` so the owner labels `expected_candidates` consistently; add boilerplate date+money lines to the challenge corpus; add a pre-screen in CUJ 3 that computes the app-derived census on the real corpus and confirms it equals the labels **before** the decisive run; a census-predicate disagreement is `inconclusive`, not `fail`; or keep the census reported with a pre-agreed tolerance and drop `CENSUS_MISMATCH` from the model block's forbidden-code gate.

### B4 — Two `A` words in a row silently concatenate into a model-controlled amount
**Reviewers:** zoom-out (B2).

D5 imposes "exactly one A" for opening/closing/total but for a `row` requires only "D and A". Amount text is the joined `A` words; `_parse_amount_with_marker` strips spaces then applies the auto-separator rule (`positional_extract.py:318–358`). Traced: `"20.00 980.00"` → `"20.00980.00"` → two separators, two trailing digits → the `thousands_sep == decimal_sep` branch → **`2000980.00`**, not a parse failure. A model marking both amount and balance `A` on an adjacent-balance layout yields a valid reply, a posted `Unverified` row on a no-oracle card document, and a `silent_wrong_rows` — failing the criterion through a reply shape the validator should have rejected.

**Required change:** a `row`'s `A` run contains exactly one money-shaped token and its `B` run at most one, checked with `_MONEY_TOKEN_RE`/`_money_tokens`; reject the reply (`MODEL_OUTPUT`) or drop the row as skipped if not.

### B5 — `silent_wrong_rows == 0` gates exact description-text equality, but the description extent is the model's per-word choice
**Reviewers:** design critic (B3).

`statement_eval._make_pair` compares descriptions by exact equality after upper-casing/whitespace collapse (`statement_eval.py:323–326`), emits `DESCRIPTION_MISMATCH`/`DESCRIPTION_TRUNCATED` (`437–444`), and a wrong postable row is silent whenever `state in (READY, UNVERIFIED)` (`253–255`). One extra or missing `S` letter on any row of any expected-rows real document makes `silent_wrong_rows > 0` → kill. On real layouts with a category column, reference number, location, second date column or trailing token, "which printed words are the description" is not an app-side rule — it is the model's `S`/`I` judgement, and the label guide only says "label what the product would post … capped at 80 characters" (`docs/statement_corpus.md:100–106`). Synthetic rows cannot expose it: their descriptions are clean fields. The criterion therefore measures "does a 3–8B model reproduce the labeller's word-boundary convention on every row", not "is the row right".

**Required change:** define a deterministic app-side description-extent rule for the model path (e.g. the contiguous `S` run between the last `D` word and the first `A`/`B` word; non-`S` words inside the run rejected or dropped) and write the same rule into the real-corpus labelling guide; or, for model rows only, report description differences as a `description_ok` metric that does not feed `silent_wrong_rows`, keeping date/amount/direction/contra as the kill fields; add a challenge fixture with a category/reference column so the rule is exercised before 3c.

---

## Majors

### M1 — All-or-nothing reply validation with no constrained decoding, chunking or retry; the whole document is the blast radius
**Reviewers:** design critic (M1).

The reply must be JSON whose every selected line carries a role string of exactly the line's word count, with ids from the 702-id base-26 space; one stray digit, off-by-one role length, hallucinated id or truncated JSON rejects the entire reply → `MODEL_OUTPUT` → zero rows → `abstention_unexpected` → fail. The 500-row target is thousands of role letters and ~10K output tokens; no 3–8B model hits that unaided. The fake runtime never violates the contract (R15 concedes it), so the experiment could fail structurally and be read as "the model can't read statements" — while the brief's candidate notes say "same prompts and **grammar**" (`concepts_brief_local_ai.md:207`).

**Required change:** (a) use constrained decoding when the runtime advertises it (`response_format` JSON schema or `grammar`; capability-probed, not assumed); (b) batch the document into bounded line blocks (e.g. ≤ 40 lines / ≤ 1,500 output tokens per request) so one bad block costs rows, not the file; (c) allow per-entry structural drops (bad role length/unknown id → skipped line with a model code) while keeping whole-reply rejection only for the digit invariant and unparseable JSON — a dropped entry is a shortfall, not a safety hole; (d) one retry on `MODEL_OUTPUT` with a no-statement-text correction hint; (e) add a "structurally sloppy runtime" fake test (one bad role string in 200 lines) and re-derive the challenge expectations.

### M2 — The model is only reachable on zero-row abstention; partial geometry reads never reach it; the "value" check and the brief's general-path claim are not measurable as written
**Reviewers:** design critic (M2, M4), zoom-out (M3, M6), comprehension (M2).

- `AutoRowSource` step 2/3 return *any* non-empty row set with the shortfall carried (`positional_extract.py:1059–1069`, `1071–1083`); a layout where positional reads 2 of 8 rows silently blocks the model, and the user gets 2 rows plus a shortfall. The brief's owner correction says the model is *the general PDF extraction path*; the design's own Problem says nothing extracts what geometry cannot read — but geometry *partially* reading is the modal real-world failure. The experiment cannot measure the model there.
- The `model` producer is the auto chain with the model step, so the model never runs on a document `auto` resolves; the brief's "is the model a workable general path" question is never answered. The harness already evaluates producers independently; a standalone `model`-only producer (no app change) gives the head-to-head evidence on the same corpus.
- The `value` check ("at least one document `auto` abstains on is resolved by `model`") is ambiguous: `auto_abstained_docs` includes the scanned expected-abstain statement the model can never resolve; the Slice 2 hand-off composition (CIBC card, Tangerine bank, Tangerine card + optional extras, one scanned) does not require a layout `auto` cannot resolve. Read literally the check can only fail; read as "expected-rows documents" it depends on corpus composition, so a valid D15 corpus can decide the outcome.
- The `model` block is "built from the `model` summary, the `auto` summary of the same run", yet the challenge run command uses `--producer model` only — the document never says what the value check does when `auto` did not run.

**Required change:** (a) add a standalone `model`-only (or `model-direct`) producer reported beside the chain producer; (b) define `auto_abstained_expected_rows_docs = {d : expected_outcome == "rows" and auto outcome == "abstained"}`; (c) pre-screen the real corpus with `--producer auto` before the decisive run; if the set is empty, record `inconclusive (corpus has no geometry-abstained readable document)` — deferred, not fail; (d) either admit the model when geometry is incomplete (`shortfall > 0` / non-empty `skipped_lines` / below a stated coverage floor, replacing the partial set only when strictly more complete and safe) or state explicitly in D4/Non-Goals that partial geometry reads are out of scope and add a reported `partial_geometry_docs` figure.

### M3 — Budget and limit arithmetic contradicts itself; token/context accounting is absent and context overflow is misclassified
**Reviewers:** design critic (M3), zoom-out (M7), structural (F9).

Four conflicting numbers: `max_output_tokens = 4096` vs "500 rows ≈ 10K output tokens" (truncation surfaces as `MODEL_OUTPUT`, not a limit abstention); `request_timeout_s = 300` vs the real-corpus `≤ 900 s` budget (the default kills the stress document at 300 s as `MODEL_TIMEOUT`); the 702-line base-26 cap vs a 500-row stress document with headers/footers/title/opening/closing (likely >702 → `MODEL_UNRESOLVED`, so the budgeted stress case is unreachable); `max_prompt_chars = 60000` (characters) vs `context_tokens: 32768` / `-c 32768` (tokens) with no conversion. When prompt + max output exceeds the runtime context, llama-server answers HTTP 400, and Component 1 maps *any* non-200 to `MODEL_UNAVAILABLE` ("The local model is not available") — a document that is merely too large is reported as a missing runtime, and hidden from the forbidden-code gate.

**Required change:** pin the arithmetic in one place: the document class (lines, prompt characters, estimated prompt tokens, output tokens, wall clock) and the matching `max_output_tokens`, `max_prompt_chars`, `request_timeout_s`, `-c`; separate defaults for "typical" and "stress" configs, both written into the run card; pre-send budget check against the manifest's `context_tokens` (conservative estimate and/or the runtime's `/tokenize` when present) abstaining with `MODEL_UNRESOLVED` when over; classify HTTP 400/context overflow as a limit abstention, not `MODEL_UNAVAILABLE`; raise or redesign the 702-line cap (chunking per M1). Also reconcile the config schema: D9 lists `max_prompt_chars` with the runtime defaults while the JSON example puts it top-level; validation must cover every key (`enabled`, `max_prompt_chars` included); name the wire field `max_tokens` separately from the config limit `max_output_tokens`.

### M4 — Harness lifetime: a fresh row source is built per document, so the model producer spawns and loads once per file and never closes
**Reviewers:** design critic (M6).

`evaluate_corpus` loops documents and `evaluate_document` does `row_source = row_source_factory()` per document (`statement_eval.py:763`, `1138–1168`); with a model factory that is one child, one weight hash, one model load **per PDF**, and `evaluate_document`/`prepare_worksheet` never call `close()`, so the previous child survives on `atexit`/`__del__` while the next document spawns another. The run then does not measure the app's behaviour (D9: lazily spawned, reused across files in one run, closed at run end); every document's `latency_ms` includes hash + spawn + load; "20 real statements × 2 models" can leave two children alive between documents (2 × 8 GB on a 16 GB floor); `peak_rss_mb` is unattributable.

**Required change:** write the harness lifetime in Component 6: a process-level runtime owned by the producer factory, closed once after the producer's document loop (and excluded from per-document latency), or per-document sources with `finally: row_source.close()` in the evaluation path and an explicit one-child-at-a-time test. Report `latency` as `{startup_s, chat_s, total_s}` per document plus a separate cold-start figure.

### M5 — The "hard RSS ceiling" measures the wrong quantity, is not enforced during load, and the memory check cannot fail
**Reviewers:** design critic (M5), style (M2).

- RSS/working set sums resident pages: misses committed-but-paged memory and, critically, GPU/VRAM — on the dev machine (4 GB GPU) offloaded layers never appear in the child's RSS; on the 16 GB iGPU floor the budget is shared with system RAM.
- Sampling every 0.5 s is not a hard ceiling (R11 concedes a spike can be missed) while NFR says "hard"; the monitor is described only inside `chat()`'s wait loop, yet `start()` polls readiness for up to 90 s with no ceiling enforcement — exactly when weights and compute buffers are allocated.
- `peak_rss_mb <= 8192` with a kill at 8192 MB can only fail via a kill (tautological); the report's `peak_rss_mb` has no source — the harness records only the parent's `tracemalloc` `peak_python_mb` (`statement_eval.py:767–768`, `884–885`), blind to the child.

**Required change:** specify the metric as private commit (`PagefileUsage`/`PrivateUsage`) plus working set, sampled at ≤ 0.2 s, enforced during startup/load as well as chat; state whether VRAM/GPU allocations are in or out of scope (if out, say so in NFR/Risk and set the ceiling against total machine commit, not a single process); replace the tautological check with an independent one (e.g. `peak_commit_mb <= budget` derived from the supported machine class, plus "no ceiling-kill and no sample within 10% of the ceiling"); define the plumbing that carries the child's measured peak into the `model` block (per document and aggregated, with the sampling interval recorded); calibrate "hard" to the sampled-kill semantics in G3/Overview/NFR.

### M6 — No orphan-child protection when the app itself dies
**Reviewers:** design critic (M10).

`finally`, `atexit`, readiness timeout and tree kill all require the parent to be alive and orderly. On Windows a child does not die with its parent: a crash, Task Manager kill or debugger stop leaves a 4.5–6 GB `llama-server` holding the weights and the port until the user or a reboot kills it. `CreateToolhelp32Snapshot` tree-kill and `atexit` do not help; a Job Object with `JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE` does.

**Required change:** add a Job Object (per runtime; assign the child and its tree; kill-on-job-close) on Windows and a process-group + `PR_SET_PDEATHSIG`/parent-watch on POSIX as the primary orphan guard, with `finally`/`atexit`/`taskkill` secondary; add a test that starts a fake runtime, kills the *parent test subprocess* abruptly, and asserts the child dies. If a Job Object is out of scope, downgrade R12/G3 wording from "no orphan child" to the residual risk and record it.

### M7 — The only progress surface is a window-modal dialog; a 3–15 minute read blocks the whole app with no intra-read progress
**Reviewers:** design critic (M9).

`PdfWorksheetThread` runs under `_open_progress`, a `WindowModal` `QProgressDialog` with only Cancel; the bar sits at `int(self._last_fraction * 100)` — frozen for the whole read. With `request_timeout_s = 300` and a 900 s budget for large statements, the user sees a modal with a frozen percentage for 5–15 minutes per model-read file, and a multi-file run repeats it per file; the Problem section names this exact gap and the design's answer is "the existing dialog is the only surface". No elapsed time or stage indication, so a hung read is indistinguishable from a slow one until the timeout.

**Required change:** emit stage-progress messages on the existing signal (checking weights → loading model → reading lines 1–40 of N → …) with elapsed time, and state whether the dialog becomes modeless for the experiment; or state the modal block as an accepted experiment limitation with a hard cap tied to the budget (e.g. `request_timeout_s = 120` while chunking keeps per-request time bounded), record measured wall clock in the report, and add the modal-block consequence to Risks.

### M8 — The identity anchor is a document-global line ordinal: brittle to clustering drift; R4's matcher safety net is overstated; the Slice 0 span layer is bypassed
**Reviewers:** design critic (M7, N3), zoom-out (M5), style (M3).

`identity_anchor = p{page}l{line_index}` with `line_index` a document-global index in `read_document_lines` is deterministic for the same file read by the same code, but it is a prefix count: one inserted/removed line anywhere earlier (a pdfplumber/pdfminer upgrade changing word `top` values, a tolerance tweak, a footer newly recognised, a PDF re-export) renumbers every subsequent row and changes every id in the file — while the description-based id it replaces is insensitive to that. D7 says "index of the selected row line in the clustered line list"; Component 2 says "its index in `read_document_lines`" (document-global) — two implementers would emit different ids. The anchor also invents a second span representation and bypasses the Slice 0 `PageText`/`SourceSpan` layer (`row_source.py:57–128`), documented as "the span layer a future extractor must return". And R4's safety net is conditional: `extract_suggested_matches` Pass 2 scans only unreconciled non-mobile ledger rows (`reconciliation_matcher.py:272–277`); `classify_match` requires equal amounts and a date within 14 days with merchant similarity ≥ 0.6 (`53–56`, `187–208`); `_imported_id_exists` only catches an identical id; rows reconciled since the first import get no protection. "Model output never participates in the fingerprint / a model change must not change identity" holds only for changes that select the same row lines (R4 concedes it).

**Required change:** pin one anchor definition (document-global index over the flattened `read_document_lines`) in D7 and Component 2; prefer a content/geometry anchor that survives renumbering (e.g. hash of the row line's normalised source text, model-independent, qualified by page and a rounded y, occurrence counter for identical lines), or keep the ordinal and state it is version-pinned with a fixture that re-reads a file under a changed `LINE_TOLERANCE` and asserts the id set; derive the anchor from / resolve against `PageText`/`SourceSpan` or state plainly why the Slice 0 span layer is unusable and what happens to it; rewrite R4 with the matcher's actual preconditions and state what the product does about a reconciled-row duplicate; make G1/Overview/D7 state the same-row-lines condition consistently.

### M9 — Date-order precedence is not pinned, and the default format list defeats an `mdy` hint
**Reviewers:** design critic (M11), zoom-out (N2).

`resolve_selection` parses "with `parse_date` over the order's numeric formats plus the default formats". `DEFAULT_DATE_FORMATS` puts `%d/%m/%Y` before `%m/%d/%Y` (`positional_extract.py:114–117`), so unless the order-specific formats are strictly prepended and the slashed defaults removed from the fallback, `parse_date("11/05/2025", formats)` returns 11 May regardless of an `mdy` hint — silently, on an ambiguous document, which is precisely what D3/Alternative R exist to prevent. `%d.%m.%Y` (dotted) is in the defaults and is unambiguous by parse, so it would count as "dmy evidence" even on a US statement that uses dots; dotted dates are not in the order-free list.

**Required change:** write the exact ordered format tuple per order in D3/Component 2 (order-specific numeric formats first, then only order-free formats: ISO, `%d %b %Y`, `%b %d %Y`, `%d %b %y`, `%d-%b-%Y`, `%b %d`; exclude both slashed defaults from the fallback); define dotted-format evidence; add unit tests for `11/05/2025` under `dmy`/`mdy`/`ymd` and for a dotted US-style date.

### M10 — The stated thresholds are inoperative: the kill criterion collapses to "100% of rows exactly correct"
**Reviewers:** design critic (M12, N5), comprehension (N9).

`shortfall = max(0, rows_on_document − rows_parsed)` (`worksheet.py:473–477`) means any missed row gives shortfall > 0, so check 8 forces recall = 1.0; combined with `silent_wrong_rows == 0` and `Cannot post == 0`, the only wrong rows left are `Needs a check` rows on balance-chain documents (postable, not silent), so `row_accuracy >= 0.95` and `recall >= 0.95` can never bind. The parenthetical in D13 notices the recall/shortfall tension but never states that the effective bar is every row of every expected-rows real document, exact on date, amount, direction, contra and description. For a 3–8B model over ≥20 real statements (>300 rows, ~1,500 compared fields) that likelihood is close to zero — the experiment is effectively pre-decided. Also `abstention_ok == expected_abstain_docs` and `abstention_missing == 0` are the same condition (`statement_eval.py:915–920`), and `Ready 12 / Unverified 14` is challenge-corpus-only inside a generic check list.

**Required change:** state the effective bar explicitly in D13 ("no missed row and no silent-wrong row on any expected-rows document; only flagged wrong rows up to 5% are tolerated") with a short probability note; either keep it as an all-or-nothing quality gate and say the likely outcome is "model not enabled, recorded", or replace `shortfall == 0` with a stated per-corpus budget (e.g. total shortfall ≤ 2% of label rows and 0 on the balance-chain documents) so `recall >= 0.95` becomes operative; re-derive the Verification table so the four thresholds are not jointly vacuous; drop the duplicate abstention check and scope the state-count expectation to the challenge corpus.

### M11 — Post-kill state machine is undefined: after `MODEL_TIMEOUT`/`MODEL_MEMORY`/`MODEL_CANCELLED` the child is dead, and nothing says the next file gets a fresh one
**Reviewers:** design critic (M13).

CUJ 8 promises "the app stays usable and the next file can still run", and CUJ 6 promises other files in the same run still import. `ModelRowSource` "builds the runtime lazily (`start()` on first use)"; once killed, the runtime object holds a dead `Popen` and a closed port; the design never says whether `parse()` restarts a new runtime (new port, new load, new ceiling) or whether the rest of the run is model-less. A file after a timeout would otherwise raise `MODEL_UNAVAILABLE` or reuse a dead handle.

**Required change:** add an explicit runtime state machine: `stopped → starting → ready → failed`; any kill/transport failure marks the runtime `failed`; `parse()` for the next file calls `start()` again on a fresh port; a hard failure count (e.g. two consecutive start failures) disables the model for the remainder of the run with `MODEL_UNAVAILABLE`; test timeout on file 1, clean read on file 2.

### M12 — The printed CR/DR sign is model-selected: the marker word only counts if the model marks it `A`
**Reviewers:** zoom-out (M1).

`_parse_amount_with_marker` takes the DR/CR sign from the amount text (`positional_extract.py:322–330`, `371–374`); amount text is built from `A` words only. On the design's own `challenge_cr_dr_bank` the marker is a separate word. If the model marks `DR` as `I`/`S`, the app parses `+20.00` and posts a withdrawal as a deposit — a silent-wrong row with no app-side detection; R5's "app-side sign rules only" does not cover `cr_dr`.

**Required change:** append any CR/DR-shaped word on the selected row line to the amount text, or reject a row carrying a printed marker not covered by the `A` run, using `_CR_DR_SUFFIX_RE`/`_has_cr_dr` (`positional_extract.py:146–147`, `399–403`).

### M13 — The latency budget is stated three different ways, with a contradictory floor/dev-machine basis
**Reviewers:** zoom-out (M2), structural (F3), comprehension (M5), style (N10), design critic (M3).

G6 says ≤ 3 min for the 15-page/500-row statement "at the floor; measured on the dev machine"; D13's check pins ≤ 120 s challenge, ≤ 300 s real (≤ 100 rows / 3 pages), ≤ 900 s stress; D13's refinement says "≤ 3 min typical and ≤ 10–15 min stress"; NFR says ≤ 300 s typical. D13's check says ≤ 300 s for ≤ 100 rows/3 pages while the refinement says "≤ 3 min" — the same number written two ways — and G6 was never updated after the owner confirmed the refinement. The floor is explicitly not tested on the dev machine (R3) yet G6 says "at the floor; measured on the dev machine".

**Required change:** one canonical budget in D13 (challenge / typical / stress), with G6 and NFR referencing it rather than restating it; delete the superseded 3-minute figure and the floor/dev conflation from G6; state the owner confirmation as a single closed line.

### M14 — `prompt_version` in the weights manifest couples prompt iteration to hash-verified artifacts
**Reviewers:** zoom-out (M4).

The manifest describes the artifact (id, family, revision, quantisation, SHA-256, licence, `commercial_ok` — brief line 271); the app already owns `PROMPT_VERSION`. Requiring `manifest.prompt_version == PROMPT_VERSION` adds a second source of truth for a code constant; every prompt tweak — expected in the experiment — invalidates all manifests and surfaces `MODEL_UNAVAILABLE` ("The local model is not available"), which is false.

**Required change:** drop `prompt_version` from the manifest; key results by the `(model id, manifest sha256, prompt_version)` triple the report already records.

### M15 — `apply_sign_rule` refactors the gate-pinned positional engine for a feature that stays off
**Reviewers:** zoom-out (M8).

The sign loop is ~20 lines (`positional_extract.py:871–894`) inside the engine that carries the 2b-2 bar. The design calls the extraction a "pure refactor" and lands it in the same card as the new modules; the designed-for outcome of this slice is that the model is killed or kept off — if so, the shipped engine has been edited and the bar re-proved for nothing.

**Required change:** duplicate the ~20 lines in `model_extract` for the experiment and unify only if the model ships; or isolate the shared rule as its own card item with the bar evidence attached.

### M16 — `D15` is overloaded: this document's D15 is "Privacy and locality", but `(D15)` is also used for the Slice 2 real-corpus hand-off
**Reviewers:** comprehension (M1), structural (F2), style (M7).

`docs/designs/measurement_and_positional_extraction.md:326` defines D15 as "Real-corpus hand-off and acceptance"; `docs/statement_corpus.md:6–8` already resolves it by writing "Decision D15 of `docs/designs/measurement_and_positional_extraction.md`". Here the first D15 at line 414 is privacy, so every unqualified `(D15)` in the feature half points a fresh reader at the wrong decision; line 454 ("as D15 requires") and 805 ("as today (D15)") cannot refer to privacy. Also line 356 ("D15's real-corpus bar check") is not what Slice 2 D15 says — Slice 2 D15 defines the hand-off and delegates the bar to its Verification section.

**Required change:** qualify every Slice 2 reference ("the Slice 2 hand-off (measurement design D15)"; "the Slice 2 design D15 real-corpus bar check"; "as the Slice 2 design D15 requires"), or renumber this document's D15; correct line 356 to cite Slice 2 D15 + Verification.

### M17 — Structural conformance: section names, component nesting, and the `(lines, diagnostics)` return contract
**Reviewers:** structural (F4, F5, F6; out-of-range notes).

- Four section names diverge from the Slice 2 house pattern and the standard's vocabulary: `CUJs` vs `Critical User Journeys`, `Alternatives Weighed` vs `Alternatives Considered`, `NFR` vs `Non-Functional Requirements`, `Risks` vs `Risks and Limits`; `Technical Plan` drops "(Architecture)".
- The component run is not enclosed in a `### Components` container and is interrupted by a non-component H3 (`### Risk to the experiment's meaning…`) that duplicates R15 and the Overview limits; components are H3s directly under `## Technical Plan` instead of `#### 1.`–`#### 7.` with new/modify annotations.
- Component 2's `extract_with_model(...)` "returns `(lines, diagnostics)`" — but `lines` is this document's term for the clustered document lines (`[{"page","text","words"}]`), whereas the value returned to `ModelRowSource.parse`/`AutoRowSource` is `(rows, diagnostics)` (the Slice 0 `RowSource` contract); a fresh implementer can return the line model.
- Out-of-range notes to reconcile in Stage 9: `## Verification Plan` is H2 here vs H3 under `## Detailed Implementation Plan` in Slice 2; `### Target Files` vs `### Target Files to Create/Modify`; items flat 1–20 vs grouped per card; cancel timing ~0.3 s (item 13) vs 0.2 s (D9/CUJ 7); the 14-row table groups differently from D13's bullet list.

**Required change:** rename the four headings to the house pattern (or record the renamed headings as a deliberate convention); add `### Components`, demote components to `#### 1.`–`#### 7.`, move the risk paragraph to `## Risks`/the Overview limits; make the return contract `(rows, diagnostics)` and rename the internal line model; reconcile the out-of-range structural items in Stage 9.

### M18 — Terminology and actors: "the user" vs "the owner", four names for the pre-model chain, "bar" vs kill criterion
**Reviewers:** style (M8, M10, N1), structural (F12), comprehension (N8).

- "Runs only when the user sets it up" vs the plan's "enabling the model for users is a later, separate change" and "Owner supplies the weights": in this slice the *owner/operator* enables it by editing a config file; the end *user* has no enablement path (D11). "The owner" is used throughout CUJs/decisions without definition.
- Four names for the pre-model chain: "deterministic layer", "the bank parsers, templates and positional engine", "the geometry layer" (never defined here; inherited undefined from the brief), "the deterministic producers"; "geometry producers" in the harness includes `deterministic`, while the 2b-2 bar covers only `template`, `positional`, `auto`; the value check "at least one real layout the deterministic producers cannot resolve" reads as naming only the bank parsers.
- "The bar" is the 2b-2 geometry acceptance block (`BAR_APPLIES_TO`, `bar.pass`); the model's criterion is deliberately separate — "meets the bar on real documents" (line 50–53) invites conflation.
- "the 2b-2 bar" / "2b-1" / "2b-2" are load-bearing regression invariants used without definition.

**Required change:** add a one-line actor definition (owner vs user) and align the Overview; define "the pre-model chain" (deterministic parsers + templates + positional engine) and "geometry producers" once and substitute throughout; say "kill criterion" not "bar" for the model's decision; define "the 2b-2 bar"/"2b-1"/"2b-2" at first use.

### M19 — Feature-half statements contradict the plan and the normative tables
**Reviewers:** style (M1, M4, M5, M6, M9, M11), design critic (N7), comprehension (N15).

- "The model ships only if it meets the bar on real documents" (50–53) vs "No app enablement change in Slice 3: the model stays off by default regardless; enabling it is a follow-up after the real-corpus pass" (1290–1291). Passing buys keeping the code for a follow-up enablement change, not shipping.
- "Every degraded state has exactly one user-visible message" (106–109) excludes a reachable state: a present but malformed (or `enabled: false`) `local_ai.json` produces only a log line and takes today's `LAYOUT_UNRESOLVED` path.
- "Absent configuration means today's behaviour byte for byte" vs the NFR's own "one small config-file stat/read when a worksheet thread starts"; the read point is stated three ways (worksheet parse start; thread start; `PdfWorksheetThread.__init__`).
- Challenge corpus described as layouts the geometry layer "misparses" (49–50, 161–162) — all five expected-rows challenge documents are abstention cases (`auto` abstains on all six).
- A `MODEL_*` failure is called an "abstention" in the Overview, while D4 and the Slice 2 taxonomy call it a failure (a document with a failure code is not attempted); `abstention_ok == expected_abstain_docs` cannot be evaluated without deciding which reading governs — and `MODEL_UNRESOLVED` on the expected-abstain document is expected to count as `abstention_ok`.
- Licence scope: G4 excludes Llama/Gemma ("out until licence review") while D10/R17 let the owner run any `commercial_ok: false` model by editing the manifest; "out" and "runnable by owner override" are different gates; "the shipped default set is Apache-2.0" sits oddly where no weights ship.
- Slice 2's approved hand-off note (`measurement_and_positional_extraction.md:891`: "Local model row source (Slice 3) registered as another harness producer, measured against the same corpus and bar") is superseded by D12/O without saying so.
- Target Files lists `docs/statement_corpus.md` as "Unchanged" while requiring "add the real-run decision record only".

**Required change:** calibrate each statement to the plan and tables (keep/remove the code, not "ship"; "the model is kept for a follow-up enablement change only if…"; "every degraded state reached at import time ends in exactly one `MODEL_*` message; a missing/disabled/unparseable config is not a message — the model is disabled, the reason logged, and the file takes today's `UNRECOGNISED…` path"; align the config read point and soften "byte for byte"; "layouts the pre-model chain abstains on"; state the failure-vs-abstention classification and how `MODEL_UNRESOLVED` counts as `abstention_ok`; make G4 match D10's `commercial_ok` gate; add the supersession sentence to D12; fix the `docs/statement_corpus.md` row).

---

## Nits

- **N1 — Spawn flags (zoom-out N11):** `config.py:121–126` has `_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)`; `ModelRuntime.start()` sets only `CREATE_NEW_PROCESS_GROUP`, so a console window flashes for `llama-server.exe` on Windows. OR in `CREATE_NO_WINDOW` (or reuse `config._NO_WINDOW`).
- **N2 — `date_order` semantics (zoom-out N12, merged into M9):** if the hint is only consulted for ambiguous documents, a disagreeing hint on an unambiguous document should be ignored, not a whole-reply `MODEL_OUTPUT` rejection that throws away a correct selection over an advisory field.
- **N3 — Harness extras (zoom-out N13, structural F11):** `build_bar` already yields `pass: null` when no bar-subject producer is registered (`statement_eval.py:1013–1031`); forcing `null` on a challenge run where `auto` is registered needs a corpus-conditional branch in the 2b-2 contract — simpler to leave `build_bar` untouched and let the `model` block be the only challenge decision. `--write-challenge-fixtures` duplicates `--write-fixtures`; and the Behaviour Deltas Harness row omits the challenge `bar.pass: null` behaviour and the new flag.
- **N4 — Config constants (zoom-out N14):** `temperature` is in `local_ai.json` and hard-coded to 0 in the request; the reply contract is validated to letters, so temperature is an experiment constant, not a user setting; `max_prompt_chars`/`context_tokens` must stay consistent with the manifest. Keep one constant per concept; document it in `docs/local_model.md`.
- **N5 — `decisive` definition (zoom-out N15, comprehension N9):** `Corpus` has no `synthetic` attribute (`synthetic` is per `CorpusDocument`, `statement_corpus.py:220–231`); state one rule ("decisive iff no document is synthetic") and derive it as the harness already classifies corpora (`statement_eval.py:1710–1740`); the Verification table lists `decisive` as row 14 while D13's `checks` omits it — make clear it is not part of `pass`.
- **N6 — "Already public" helpers (zoom-out N16, structural F8):** `find_date_shapes` is defined in `statement_templates.py:168` and only re-imported by `positional_extract.py:56–62`; `_parse_amount_with_marker` and `_MONEY_TOKEN_RE` stay underscore-private and would be called across a module boundary by `model_extract`. Attribute `find_date_shapes` correctly and add public wrappers for the amount/money-token helpers.
- **N7 — Product claim (zoom-out N7, merged into B2):** "no statement text leaves the machine" is a property of the app's own HTTP client only; the honest statement is "the app sends statement text only to the loopback child it spawned".
- **N8 — Missing failure mapping for currency (structural F7):** `infer_currency` has no failure mapping in Component 2 and can raise `LAYOUT_UNRESOLVED` on multiple markers; state that every helper abstention raised inside `resolve_selection` is mapped to `MODEL_UNRESOLVED`.
- **N9 — `max_tokens` vs `max_output_tokens` (structural F10):** D8 says the POST carries "the manifest's model id and `max_output_tokens`"; the wire field is `max_tokens`.
- **N10 — Brief file naming (structural F13, comprehension N11):** the first in-text brief citation is a bare "(lines 260–261)"; name `concepts_brief_local_ai.md` at first reference; the Additional Resources range map does not cover brief lines 36–42, 121–138 and 247, which the text cites.
- **N11 — Flow fence label (structural F14):** label the architecture flow fence `text` (house pattern).
- **N12 — "Challenge set" synonym (structural F15, style?):** use "challenge corpus" throughout.
- **N13 — Component ownership (structural F16):** Component 2 is titled `model_extract.py` but defines `ModelRowSource` (in `row_source.py`); move the class definition to a `row_source.py` component or a shared component.
- **N14 — Constructor signatures (comprehension N6):** `UnsupportedStatementError(message, code=code)` (line 690) vs `UnsupportedStatementError(code, message)` (line 1212) — make them consistent with the real class.
- **N15 — `detected` argument (comprehension N7):** `infer_sign_rule(account_type, detected, amount_texts)` — state what `detected` is for the model path (`{"balance"}` iff any row has a `B` role; otherwise the CR/DR scan).
- **N16 — Shorthand (comprehension N12):** "the complete-result rule" and "397/397" are undefined here; "the revenue threshold" and "the shipped default set" wording.
- **N17 — Cancel timing (comprehension N13, structural out-of-range):** 0.2 s poll, "~0.2 s" (CUJ 7), "~0.3 s" (item 13) — align.
- **N18 — Process vocabulary (comprehension N14):** "EGM review (Stages 5–9)", "repo-root `slice3_*` artifacts", "per the board workflow", "the card", `--test`, `--artifact`, "sandbox workaround as in Slice 2 … `_gate_tmp/compat`" — explain or cross-reference once.
- **N19 — Log details must be statement-free (design critic N1):** `ModelFailure` detail strings and `parse_reply` details flow into the worksheet exception log (`worksheet.py:604–605`); state details contain ids/codes/counts only (never prompt/reply/statement words/HTTP bodies) and add a test asserting no statement token in captured logs for every failure mode.
- **N20 — In-repo weights/config not refused (design critic N2):** refuse a `weights.path`/manifest path inside the project root (same pattern as `_inside_project` in `statement_eval.py`), and a `local_ai.json` inside the repo.
- **N21 — Zero-amount model rows vanish (design critic N4):** `raw_rows_to_import_lines` drops `amount == 0` rows without a skipped line (`parser_integration.py:619–620`), so a model row parsing to 0.00 disappears with an unexplained census shortfall; record a skipped line before the line builder or state the behaviour.
- **N22 — R13 overstates injection safety (design critic N6):** "worst case is a bad selection, which is flagged or abstained" is not true on a no-oracle document — a wrong but parseable word selection yields a postable `Unverified` row with no flag; reword: the structural guarantee is only that digits are source characters; `silent_wrong_rows == 0` measures it; `Unverified` + review are the product mitigation.
- **N23 — "Out of scope" and G8 restate Non-Goals (style N7):** keep one list; reduce G8 to the acceptance items it alone adds ("both test gates green; no commit by the agent; Slice 1/2 behaviour unchanged when disabled").
- **N24 — Emphatic repetition (style N8):** "decisively" twice and ~12 uses of "decisive/dedicated decision"; keep the first statement of the fact.
- **N25 — G6 is a subset of D13 (style N9):** add "the normative check list is D13; the numbers below are short form", and drop the superseded figures (M13).
- **N26 — Letter ids incomplete (style N2):** the reply also carries `kind` and optional `date_order`, both letter enums; state that in the Overview/G1.
- **N27 — "Session" vs "process" for the weights cache (style N4):** D10 says "before the first spawn in a session"; Component 1 says "first use per process, cached by path+size+mtime"; state the one-off hash delay for a ~4.5 GB file.
- **N28 — "Gate" overloaded (style N5):** pytest gates vs evidence gate vs licence gate; use "both test gates", "feasibility evidence only", "licence check".
- **N29 — Subjective adjective (style N6):** "`NO_TEXT_LAYER` stays the honest answer" → "stays the answer".
- **N30 — Challenge/real `state_counts` in generic checks (design critic N5):** scope `Ready 12 / Unverified 14` to the challenge corpus only (also in M10).
- **N31 — `abstention 1/0/0` order (comprehension N10):** state the order used.
- **N32 — G6/floor wording (style N10):** "the 16 GB floor class" → "the 16 GB iGPU floor".

---

## Reviewer completion

| Reviewer | Status | Findings |
|---|---|---|
| design critic | completed | 3 Blockers, 13 Majors, 7 Nits |
| structural | completed | 1 Blocker, 5 Majors, 10 Nits (+ out-of-range notes) |
| style | completed | 1 Blocker (+1 Major sub-item), 12 Majors, 12 Nits |

No reviewer failed. All three reports are consolidated above; overlapping
findings are merged under one item with all reviewers named.

*Read-only review; no files were modified.*
