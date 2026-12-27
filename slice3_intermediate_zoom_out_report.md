# Stage 8 — Intermediate Zoom Out

**Target:** `docs/designs/local_model_extraction.md` (full file, lines 1–1,844;
feature half 1–1,473, plan/verification 1,474–1,844).
**Standard:** `resources/document_standards/zoom-out-standard.md` (zoom-out
persona).
**Context read:** the brief (`concepts_brief_local_ai.md`), `AGENTS.md`, the
Slice 1/2 designs and `docs/statement_corpus.md`, the Stage 5/6/7 reports and
the re-audit, and the code the design claims to reuse (`row_source.py`,
`positional_extract.py`, `parser_integration.py`, `import_rules.py`,
`worksheet.py`, `statement_eval.py`, `statement_corpus.py`, `pdf_import.py`,
`config.py`).

**Verdict: the revised design is the right shape but not the right size to
build as written.** The architecture is still right and the core contract is
the simplest safe shape — select never write; app parses every digit; child
process; off by default; hash-gated user-supplied weights; pre-registered
criterion. The reuse is real and verified (`parse_date`/`parse_amount`/
`infer_account_type`/`infer_sign_rule`/`infer_currency` in
`positional_extract.py:235–464`, `raw_rows_to_import_lines`
`parser_integration.py:593–662`, `prepare_worksheet` `worksheet.py:432–520`,
`build_bar` `statement_eval.py:1004–1031`); no existing process-tree,
kill-switch or loopback utility exists, so `model_runtime.py` is not
reinventing project code. But the revision **added** mechanisms to answer audit
findings instead of trimming, and it is now a production-hardening spec for an
off-by-default experiment whose designed outcome may be "not enabled". One
Blocker (proportion) and six trimming/scope Majors; the rest are local.

## What holds (keep unchanged)

- **Selection-only contract** (D1/D2) with the app-derived description, the
  A-run rule and the CR/DR rule: the safe shape the brief asks for (brief
  47–49).
- **`model_only`** (D12): the one addition that answers the brief's actual
  question ("is the model a workable general path", brief 121–137). Cheap;
  keep.
- **The kill criterion as a harness `model` block** (D13): the right
  instrument; the `bar`/`BAR_APPLIES_TO` invariance is verified against
  `build_bar`.
- **`http.client` to `127.0.0.1`, no proxy, no redirect** (D8, Alt X): the
  cheap, high-value half of the locality fix; `urllib` is wrong here (the repo
  uses it for network calls in `price_fetch.py:249–252`).
- **Lazy child, cancel, per-request timeout, `finally`/`atexit`, Windows Job
  Object kill-on-close, weight hash, `commercial_ok`** (D9/D10): brief-mandated
  (brief 271–274).
- **Challenge corpus + fake runtime + one source per producer per run**:
  proportionate; the `_spec`/`render_document` path already supports non-truth
  body lines (`statement_corpus.py:254–306`, `1404–1454`, cf.
  `_build_large_spec` 351), so the dated summary lines need no renderer
  redesign.

## Blocker

### Z1 — The revision has grown past a 2–3 week experiment; it hardens a feature whose designed outcome is that it stays off

**Affected scope:** cards 3a–3c and items 1–20 (L1504–1712), especially 3a
(L1509–1519, items 1–12 L1548–1644); NFR (L1219–1275); Risks (L1277–1399);
Future Improvements (L1442–1472); behaviour deltas (L162–175).

The brief's Slice 3 is six things: one Apache-2.0 family, child process,
span-selection output, user-supplied weights, off by default, a written kill
criterion (brief 260–261). The design's own stated outcome is that a 3–8B
model probably fails the real run and "stays off or is removed" (G6 L243–247;
3c L1538–1541). Stage 5 already put the 20-item plan at the upper end of 2–3
weeks. Since then the Stage 7 resolution **added**: loopback bind + owning-PID
verification (Win32 `GetExtendedTcpTable` via ctypes plus POSIX
`/proc/net/tcp` + `/proc/<pid>/fd`), a Windows Job Object, a per-block protocol
with block-local base-26 letters and offset merge, a census pre-screen with a
new CLI mode and exit code, a content anchor that edits pinned fingerprint
code, a runtime state machine with restart and disable-after-two-start-failures,
JSON-mode 400 fallback, four POSIX branches, and an 11-mode fake runtime. Card
3a alone now carries: two new modules (one with ~6 Win32 API surfaces), corpus
refactor + new challenge module, harness (2 producers, 3 flags, a 12-check
decision block, MD section, lifetime restructure), the fake runtime, 3 new test
files + 6 modified test files, the anchor edit in two shipped modules, and the
census pre-screen — a 4–6 week card for a decision that is expected to be "not
enabled".

**Required change:** one trimming pass before 3a starts (Z2–Z6): drop the
content anchor and the two fingerprint-module edits; Windows-only runtime with
`terminate()`/`atexit` fallback; replace the bind/PID walker with a stdlib
bind-scope probe (or accept the local-port race and keep `http.client` only);
enforce the ceiling with the Job Object the design already creates; replace the
block protocol with one request per document under a line cap and drop the
500-row/900 s stress budget; replace the pre-send `ceil(prompt_chars/3)`
estimate with a manifest `context_tokens` lower bound and keep HTTP 400/413 →
`MODEL_UNRESOLVED`; fold `--check-census` into the existing `--validate-corpus`
or rely on the report's `census` object; do not adopt the "no sample within 10 %
of the ceiling" guard or a `budget_exceeded` vs `MODEL_TIMEOUT` distinction.
Move the cut items to Future Improvements. Keep every safety property the brief
names.

## Majors

### Z2 — The content anchor and the fingerprint edits are YAGNI once the description is app-derived; they touch the one piece of pinned shipped code the slice does not need to touch

**Affected scope:** Overview L43–45, G1 L179–191, D7 L413–434, Component 2
anchors L937–940, Component 4 L992–1009, Alt Q L1208, R4 L1292–1301, R19
L1381–1384, item 9 L1615–1619, Target Files L1492–1493, CUJ 11 L703–706,
Verification L1803–1804.

The existing id is `file_key::date::desc[:40]::amount::occurrence`
(`import_rules.py:226–231`). Under D2 the app derives *all* of `date`, `amount`
and `description` from the selected source words, and the model's role letters
inside the description span are ignored. So two profiles that select the same
row lines and the same `D`/`A` words already produce the same description and
therefore the same id under the **unchanged** formula; a profile that selects
different `D`/`A` words changes `date_part`/`amount_part` and therefore changes
the id under the anchor too. Stability under renumbering is already a property
of a content-based id, and a re-clustering that changes a row line's words
changes both the description and the anchor hash. The anchor adds a second
identity form, a new key through `raw_rows_to_import_lines`, a branch in
`attach_statement_ids`, R19's risk on the pinned path and four tests — for zero
additional stability. It also leaves the claimed `SourceSpan` reuse with no
consumer: the span is constructed but the id hashes normalised text, not
`SourceSpan.resolve` (`row_source.py:99–128`).

**Required change:** delete D7's anchor, Component 4, the `identity_anchor`
passthrough and the `attach_statement_ids` branch, item 9 and R19. Keep the
brief's profile test against the **existing** formula ("the same file produces
the same id set across model profiles"): two scripted profiles that select the
same row lines yield identical ids — which proves the app-derived description
with no shipped-code edit. Either drop `span` from `read_document_lines` or use
`SourceSpan.resolve` to read the row-line text; do not carry a field nothing
reads.

### Z3 — The block protocol is the largest new mechanism and the home of three open re-audit defects; with a line cap it is unnecessary for the decisive run

**Affected scope:** D5 L365–393, D9 defaults L477–480, flow L733–736,
Component 2 L858–899, R14 L1354–1360, Alt W L1214, D13 latency L564–570, item
6 L1586–1592, item 7 L1607–1608; re-audit M1/M2/M14.

Blocks exist for the 500-row / 15-page stress document, which the criterion
*reports but does not gate* — and the decisive real corpus is ≤ 100 rows /
3 pages; the challenge documents are ≤ 10 lines. For every document the
criterion actually decides, blocking buys nothing and costs: block-local
lettering and offset merge, a cross-block `cont` rule that is currently
undefined (a wrapped row starting a block is dropped as `MODEL_ROW_INVALID` and
the previous row keeps a truncated description — a silent-wrong row produced by
the split), document-level oracle/uniqueness that is currently per-block, a
document-level `date_order` replied per block with no merge rule, a document
deadline that does not exist while `request_timeout_s = 180` per block with a
retry can exceed every stated budget by 2–4×, the modal-wait promise "bounded
by the latency budget" that is therefore false, and a progress message that
indexes blocks.

**Required change:** choose the smaller shape: **one request per document**
with a hard line cap (e.g. 120–150 lines; `max_output_tokens` 4096; a document
over the cap abstains `MODEL_UNRESOLVED`), and delete the 500-row/900 s budget
line. That removes block lettering/offsets, cross-block `cont`, per-block
retries, the block progress message, the `lines_per_request`/`max_block_chars`
keys, the per-block-vs-document deadline question, and all three re-audit items
at once; the single request timeout becomes the only timer. If blocks are kept,
the re-audit's M1/M2/M14 rules are the minimum: document-level `cont` and
first-wins `opening`/`closing`/`total`, one document-level `date_order` (missing
hint = no vote, evidence over all resolved dates), one `chat_budget_s` deadline
in the 0.2 s loop with one `MODEL_TIMEOUT` code, and a > 40-line fixture. Do not
add `budget_exceeded` as a second latency failure mode.

### Z4 — The census is a three-consumer contract, not a local fix; `--check-census` is unimplementable as specified and the criterion can be decided by a label-guide edit that also breaks the geometry bar

**Affected scope:** D6 L394–412 (vocabulary L399–403 incl. the model's
validation lines; label guide L403–405), Component 2 census L931–934,
`--check-census` L1078–1080, L1749–1753, Verification rows 7/9 L1734–1736, item
2 L1554–1559, `docs/statement_corpus.md` L1054–1056 and Target Files L1497;
re-audit B1.

One field (`expected_candidates`) is consumed by every producer
(`statement_eval.py:561–577`), guarded by `CENSUS_MISMATCH` in the 2b-2 bar's
forbidden codes (`208–213`), and currently equals `len(rows)` on every
synthetic document (`test/test_statement_corpus.py:269`; guide 72, 161). D6
defines a *third* predicate — non-boilerplate line with a date-shaped token and
a money-shaped token, plus its own vocabulary — different from the positional
predicate (`date_tokens or len(money_words) >= 2`, `positional_extract.py:785–793`,
with its own title/footer/total boilerplate at `585–630`, `127–132`) and from
the deterministic parser's `None`. Three consequences: (a) D6's
`rows_on_document` depends on the *model's* `opening`/`closing`/`total` lines
while `--check-census` runs "no producer needed" and reports `census 6/6`
including the expected-abstain letter where the model selects nothing — the two
cannot both hold, and per-block uniqueness lets the model shrink its own
denominator; (b) writing the D6 formula into the shared label guide would
relabel the real corpus under a rule the geometry producers do not implement,
so the `auto`/`positional`/`template` bar reported in the same CUJ 3 run would
emit `CENSUS_MISMATCH` on ordinary card summary lines; (c) the bare `total`
substring excludes ordinary dated rows ("TOTAL FITNESS 05/11/2025 20.00"),
making `rows_on_document < rows` → `CENSUS_MISMATCH` → `inconclusive` on a
correct read.

**Required change:** one **model-independent** predicate in one place, e.g.
`census_candidates(document_lines)` (model output never an input):
non-boilerplate lines containing a date-shaped token and a money-shaped token;
title area = first three non-empty lines; footer patterns as at
`positional_extract.py:144–145`; summary **phrases** only, with `total`
matching only as the line's first word before any other alphabetic word; no
"model's validation lines" clause. Use it for the model path's
`rows_on_document`, for `--check-census`, and in the guide; `--check-census`
becomes a pure function of the document, and a mismatch means "reconcile label
or predicate before the decisive run" (run stays `inconclusive`). Keep
`expected_candidates` = `len(rows)` for synthetic documents and state plainly
that on a real corpus a geometry producer's own census may disagree with the
label (a geometry-census artefact, reported in its own bar, not in the model
block). State the `--check-census --synthetic` expectation or restrict the flag
to the model corpora. Prefer folding the comparison into the existing
`--validate-corpus` (`statement_eval.py:44`, `1721–1731`) over adding a flag,
an exit code and tests.

### Z5 — The runtime guards are right in principle, wrong in proportion: four untestable POSIX branches, a ctypes TCP-table/PID walker for a threat R10 concedes, and a sampled ceiling the design calls soft while it already owns a Job Object that can enforce a hard one

**Affected scope:** D8 L435–458 (bind/PID L449–452), D9 L459–481 (Job Object
L468–471, memory L472–476), G3 L200–210, G7 L248–256, Component 1 L807–841
(memory L831–836, seams L840–841), NFR L1254–1261, R10 L1325–1333, R11
L1334–1339, R12 L1340–1345, item 5 L1574–1585, Alt T L1211, Alt Z L1217;
re-audit M3.

(i) **POSIX:** the app is Windows-targeted (`AGENTS.md`; `requirements.txt`
hash-pinned for Python 3.14 on Windows per brief 93); the repo's only platform
checks are in `config.py:183`, `292`, and there is no POSIX process or
socket-introspection code to extend. Four branches can never be exercised on
the dev machine or the target; Windows-only with `terminate()` + `atexit` as
the POSIX fallback is the honest experiment scope. (ii) **Bind/PID:** the cheap
half (no URL in config, `{host}` always 127.0.0.1, `http.client` no
proxy/redirect) enforces the app's own locality. The expensive half
(`GetExtendedTcpTable` + Toolhelp PID ownership, `/proc` equivalents) only
catches a careless `0.0.0.0` default, not a runtime that wants to leak (R10
concedes it can open sockets or log the prompt). A stdlib probe to the
machine's own non-loopback address:port expecting refusal detects a `0.0.0.0`
bind in ~10 lines; the residual owning-PID race is in the same trust domain as
the runtime. Either accept that race and document it, or justify the PID walk
against R10 — do not build both walkers for an experiment. (iii) **Ceiling:**
the design creates a Job Object with `KILL_ON_JOB_CLOSE`, then enforces the
ceiling with a 0.2 s Python sampler that walks the tree and fails
`MODEL_UNAVAILABLE` on an unmeasurable tree, while R11 admits a spike between
samples can exceed it and the brief says "hard memory ceiling". The Job Object
can carry `JOB_OBJECT_LIMIT_JOB_MEMORY`/`ProcessMemoryLimit` in the same
`SetInformationJobObject` call — a tree-wide hard cap for almost no code. State
the caveat: a job commit limit does not count file-mapped weights, so either
document `--no-mmap` in the recommended recipe and enforce on job commit, or
keep the sampler for the *reported* `peak_total_mb` only. (iv) **Metric
(re-audit M3):** one number — `peak_total_mb` = commit + working set, reported
and checked — not three fields. Do not adopt the "no sample within 10 % of the
ceiling" guard.

**Required change:** Windows-only guards; `{host}`/`http.client`/lazy spawn/
cancel/per-request timeout/`atexit` + Job Object kill-on-close and job memory
limit retained; bind-scope probe instead of PID ownership (or document the
race); `peak_total_mb` as the single checked/reported ceiling quantity; remove
R11/R12's sampled-ceiling apology to the extent the job limit covers it; reuse
`config._NO_WINDOW` (`config.py:121`) in the spawn flags rather than hardcoding
`CREATE_NO_WINDOW`.

### Z6 — The decisive value check depends on a real-corpus property the hand-off does not require; the plan amends the guide's census rule but not its composition

**Affected scope:** CUJ 3 L660–670, D13 value L573–581, Verification row 12
L1739, item 19 L1696–1705, item 2 L1554–1559, target file
`docs/statement_corpus.md` L1497, Non-Goals L289–292; guide
`docs/statement_corpus.md:287–302`; measurement design D15 L326–330, L890;
re-audit M13.

`auto_abstained_expected_rows_docs` must be non-empty or the decisive run is
`inconclusive`. The hand-off the owner will actually follow names CIBC credit
card, Tangerine bank and Tangerine credit card — all layouts the 2b-2 bar
proves `auto` resolves — and makes other layouts optional. The design adds a
run-time instruction in CUJ 3 ("at least one statement from a bank/layout with
no shipped template") but writes no such line into the hand-off composition;
item 19 falls back to "deferred". The one required change to make the decisive
run decidable is missing from the plan. Relatedly, the `value` object has no
defined content on the challenge run because `auto` is not in `--producer
model,model_only` (comprehension Major 2, re-audit M13).

**Required change:** add to item 2/19 and the Target Files
`docs/statement_corpus.md` row: the hand-off composition gains "≥N statements
from a bank/layout with no shipped template, `expected_outcome: "rows"`, and ≥1
scanned statement" (the scanned one is already there). Include `auto` in the
challenge run (`--producer auto,model,model_only`, CUJ 2 and the challenge
command) so `value` has one shape on both corpora and `partial_geometry_docs`
is measured on both; then `value` is unconditional and the "when present"
conditionals disappear.

### Z7 — The open re-audit defects are local fixes, not scope problems; several were carried from Stage 7 and are still unapplied

Each local: **S alphabet (M4)** — G1 says "`S` only on `cont` lines"; D1, the
prompt and the validator accept `S`/`I` on a row line; one sentence in G1:
`S`/`I` accepted and ignored on a row line, `S` required on a `cont`.
**`build_model_row_source` home (M5)** — one owner: `row_source.py`; fix flow
L752 and Target Files L1481. **`ModelFailure` / codes home (M6)** — one owner:
`model_runtime.py` defines them, `model_extract` imports/re-exports; update D5
L392 (still "16 error codes" — the document enumerates 12: six file-level
messages + six skipped-line codes) and Target Files. **Post-disable outcome
(M7)** — one rule in flow/D4/D9/CUJ 6: after two consecutive start failures the
model is disabled for the rest of the run; a later file that needs the model
raises `MODEL_UNAVAILABLE` (no spawn attempted); files the pre-model chain
resolves import normally; with no model configured the chain still raises
`LAYOUT_UNRESOLVED`. **Pre-send estimate (M8)** — validate `context_tokens >=
max_output_tokens + ceil(max_block_chars/3)` at manifest load; drop the
per-request estimate and `output_tokens_est`; keep HTTP 400/413 →
`MODEL_UNRESOLVED`. **A-run code (M9)** — `MODEL_ROW_INVALID` in item 7;
`AMOUNT_UNPARSEABLE` only for a money-shaped token that fails
`parse_amount_with_marker`. **`abstention_ok` (M10)** — do not edit
`summarize_documents`; compute `failed_expected_abstain` in the `model` block
builder (expected-abstain docs whose failure code is a `MODEL_*` other than
`MODEL_UNRESOLVED`) and add it to the checks. **Owner trust (M12)** — "the
owner's trust decision" at all four sites. **Anchor test home (N16)** — resolves
with Z2. **`config.LOCAL_AI_CONFIG_PATH` (N17)** — put the one-line `config.py`
change in 3a (item 4), or state 3a passes explicit paths only. **`--
check-census --synthetic` (N25)** — state 16/16 or restrict the flag.

### Z8 — Plan scope gaps: a referenced constant that does not exist, a harness registry that cannot take the config, and an understated corpus-layout change

(a) "outside the app/repo root (`APP_ROOT`, `PROJECT_ROOT`)" — `config.py` has
`APP_ROOT` and **no** `PROJECT_ROOT`; `PROJECT_ROOT` and `_inside_project` live
only in the harness (`statement_eval.py:138`, `1561–1567`). The app-side refusal
in `load_local_model_config`/`verify_manifest_and_weights` therefore needs a
new constant/helper the plan never lists. (b) `PRODUCERS` is a module-level
dict of zero-arg factories (`statement_eval.py:218–223`) and `--producer`
validation checks membership there (`1695–1705`); the plan says the
`model`/`model_only` producers "require `--local-ai-config`" and that "the
producer factory caches its instance" without saying where the path or the
cache lives. (c) The odd-headers challenge document needs a `ref` column that
no `_LAYOUTS` entry has (`statement_corpus.py:92–167`), i.e. a new layout entry
plus a `LAYOUT_COLUMNS` entry, and the public aliases rename the existing
`_spec`/`_bank_truth`/`_credit_truth`/`_draw_document`/`_write_json`; "same
spec/render path" understates it. (d) Item 13 lists a "`request_cancel` →
cancel/close path" change while Component 3 says `request_cancel()` is
unchanged and the poll reads `self._cancelled`; pick one. (e) `--check-census`
says `--synthetic` is supported but only challenge and real expectations are
given.

**Required change:** add `config.PROJECT_ROOT` (or one shared `inside_repo`
helper in `config.py` used by app and harness) to Target Files and Component 7;
state the registry wiring in Component 6/item 10 (e.g. `main` builds `{**PRODUCERS,
"model": ..., "model_only": ...}` around the config path, with one cached source
per producer closed in `finally`); list the `_LAYOUTS`/`LAYOUT_COLUMNS` entry
and the aliases in Component 5/item 2; align item 13 with Component 3.

## Nits

- **Z9 — Balance-chain shortfall rationale:** a missed balance-chain row does
  not surface as `Cannot post`; a mismatch sets `Needs a check`
  (`worksheet.py:236–247`), and `Cannot post` comes only from row-rule failures
  or the `statement_total` override (`worksheet.py:578–599`); `pair_codes` does
  not look at `balance_check` (`statement_eval.py:420–451`). Keep the clause
  (it is the only thing catching a broken chain besides recall); fix the
  parenthetical to "surfaces as `Needs a check` / balance mismatch", or check
  `balance_mismatches == 0` on balance-chain documents directly.
- **Z10 — `model` block implied checks:** `silent_wrong_docs == 0` is implied
  by `silent_wrong_rows == 0`; `recall >= 0.95` is implied by `row_accuracy >=
  0.95` (`correct_rows <= paired`); keep them as reported metrics, not required
  checks; `decisive` should reuse the existing classifier (`_corpus_kind(...)
  == "non_synthetic"`) rather than a new "no document is synthetic" rule that
  disagrees with the harness on a mixed corpus; Verification row 12 still puts
  thresholds in the Check cell.
- **Z11 — duplicated sign/balance loop has no equivalence test:** add one test
  that feeds the same raw rows through `extract_statement` and through
  `resolve_selection`'s sign/balance step and asserts the same
  `balance_check`/state outcomes — a cheap guard against the copy drifting
  from `positional_extract.py:871–894` without touching the pinned engine.
- **Z12 — role-index token list:** the prompt shows `<id>: word word ...` while
  the validator compares `len(roles)` to the line's word list; use one
  canonical token list for both (`line["words"]` — what `money_tokens_in_line`
  reads — and render the prompt from it), so a word containing whitespace
  cannot desynchronise the role string.
- **Z13 — Review Record and accepted Stage 7 Nits stale:** header and Review
  Record still say "Stage 7 re-audit pending" while the re-audit report exists;
  the record says the Nits were applied while accepted Nits survive
  ("decisively" twice, "post-ship", "16 error codes", `∅`, "licence gate"/
  "commercial_ok gate", "once the model ships", row 12's threshold cell,
  Alternatives parentheticals `(M1, M3)`/`(D8, B2)`). Update the status/record
  with the re-audit and Stage 8 outcomes and apply or explicitly decline the
  remaining Nits.

## Overall verdict

**The revised design is the right shape but not the right size to build as
written.** The contract, the seam, the corpus split and the pre-registered
criterion are sound, the reuse claims check out against the code, and the open
re-audit findings are mostly local contract defects a single editing pass can
close. What makes it a Stage 8 problem is proportion: answering the re-audit by
adding a loopback/PID walker, a cross-platform guard suite, a sampled tree
memory ceiling, a block protocol with undefined cross-block state, a census
pre-screen and a content anchor has taken 3a well past the brief's 2–3 week
experiment and loaded the one pinned shipped-code path (the fingerprint) that
the slice does not need to touch.

After the trims in Z1–Z6 — anchor cut, Windows-only runtime guards with a Job
Object memory limit and a single `peak_total_mb`, one request per document
under a line cap with the 500-row budget dropped, one model-independent census
predicate, `auto` always in the model runs, and the one-line real-corpus
composition amendment — the slice returns to two new Qt-free modules, one
challenge corpus, one fake runtime, one harness block and additive edits to
existing code: the simplest way to answer "can a local 3–8B Apache-2.0 model
read statements the pre-model chain cannot, safely, within budget", with a
realistic chance of a recorded "not enabled" answer.

*Read-only review; no files were modified.*
