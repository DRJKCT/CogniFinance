# Stage 6 — Comprehension Report

**Target:** `docs/designs/local_model_extraction.md`
**Range:** FeatureRange 1–1098; DetailedRange 1099–1375 (the whole document)
**Reviewer:** comprehension Goldfish (fresh reader; design-only, `GoldfishContext: []`)
**Result:** no Blockers. The feature and the plan can be reconstructed from the
document; five Major ambiguities and ten Nits are listed under Findings.

## Paraphrase of Feature Specification

**What this proposes (Lines 1–1098).** Slice 3 is the "model experiment" from
the local-AI brief (quoted at lines 11–13): add *one* Apache-2.0 model family,
run as a child process, whose only output is a *selection* of source text, with
user-supplied weights, off by default, and a written kill criterion. The
document's core claim is that a local 3–8B model can read statement layouts
that the deterministic layers abstain on, while *selecting*, never writing:
the model sees the PDF's own lines lettered `a`..`z`, `aa`..`zz` and replies
with JSON containing only letters — line ids, a `kind` (`row`, `cont`,
`opening`, `closing`, `total`) and one role letter per source word (`D` date,
`S` description, `A` amount, `B` balance, `I` ignore), plus an optional
`date_order` (`dmy`/`mdy`/`ymd`). Any digit anywhere in the reply is rejected
(`MODEL_OUTPUT`); the app resolves the lettered selection back to source
characters and parses every date, amount and balance with its existing
money/date code, infers account type, sign rule and currency from its own
rules, and runs the existing balance-chain / statement-total / census checks.
So model output can never contain a value, enter merchant identity, categories,
currency or totals, and only influences row identity through an app-derived
`identity_anchor` (`p{page}l{line_index}`) that replaces the description in the
import fingerprint.

The feature sits behind the existing `RowSource` seam as a real
`ModelRowSource`, and is the **last** step of the automatic chain:
deterministic parser → matching template → positional engine → **model** →
abstain. It runs only when the earlier three steps yield no rows, local AI is
enabled, and the PDF has a text layer (`NO_TEXT_LAYER` is raised before the
model is considered); rows from an earlier step are never overridden. Model
rows then follow the unchanged Slice 1 path: `prepare_worksheet`, the worksheet
dialog, `post_worksheet_rows`, run log. Enablement is configuration-file only:
an optional `STATE_DIR/local_ai.json` plus user-supplied runtime command,
weights and `model_manifest.json`; absent/invalid/disabled config means today's
behaviour. The manifest carries id, family, revision, quantisation, SHA-256,
size, licence SPDX, `commercial_ok`, context size and `prompt_version`; the app
streams a SHA-256 of the weights, checks `commercial_ok is True`, checks
`prompt_version == PROMPT_VERSION`, and refuses with `MODEL_UNAVAILABLE`
otherwise. Nothing is downloaded, bundled or added to `requirements.txt`.

The runtime is a user-supplied local command speaking OpenAI-compatible chat
completions: the app picks a free `127.0.0.1` port, substitutes
`{host}`/`{port}`/`{weights}` into the argv list (no shell), spawns lazily on
the first file that reaches the model step, polls `GET /v1/models` until ready,
sends `POST /v1/chat/completions` (`temperature: 0`, `stream: false`), and
enforces a startup timeout, request timeout, 0.2 s cancel polling, a 0.5 s
process-tree RSS sample against a hard 8192 MB ceiling, and process-tree
killing (`taskkill /T /F` on Windows, process groups on POSIX); a daemon thread
does the HTTP while the waiting loop polices cancel/RSS/deadline. There is no
endpoint URL in the config, so the app cannot be pointed off the machine.
Failure maps to exactly one of six lettered codes with one message each
(`MODEL_UNAVAILABLE`, `MODEL_TIMEOUT`, `MODEL_MEMORY`, `MODEL_OUTPUT`,
`MODEL_UNRESOLVED`, `MODEL_CANCELLED`), zero rows, nothing posted, one file
error; other files in the run continue. Cancel is the existing button; progress
is the existing signal plus one activity message `Reading <file> with the local
model...`; close/`atexit` kill any live child.

The **kill criterion** is pre-registered and evaluated by the harness: a new
synthetic *challenge corpus* (`cognifinance_statements_challenge_v1`, six
documents, 26 truth rows, one expected-abstain account-summary letter) plus the
decisive labelled real corpus from the Slice 2 hand-off. Checks:
`silent_wrong_rows == 0`, `row_accuracy >= 0.95`, `recall >= 0.95`, abstention
checks, zero census shortfall, zero `Cannot post` rows, none of
`CENSUS_MISMATCH`/`ORACLE_MISMATCH`/`CURRENCY_MISMATCH`/`PARSE_ERROR`, latency
budgets, peak RSS ≤ 8192 MB, and a value check that the model resolves
documents the geometry layer abstains on. The challenge run is feasibility
only (`decisive: false`); only the real corpus (`decisive: true`) can pass the
experiment; if the real corpus is unavailable the decision is recorded as
deferred and the model stays off. A new `model` producer runs the same chain in
`statement_eval.py`; `BAR_APPLIES_TO` and the 16-document corpus
(bytes/digest/counts) are untouched, `bar.pass` is `null` on the challenge
corpus and computed as today elsewhere. The document also records goals G1–G8,
non-goals, decisions D1–D17, twelve CUJs, alternatives A–V, NFRs, twenty risks
R1–R20, additional resources and future improvements.

**How the existing system works, per this document.** Imports run through a
`RowSource` behind a seam introduced in Slice 0 (`RowSource`, `PageText`,
`SourceSpan`, `DeterministicRowSource`, the absent-by-default `ModelRowSource`
placeholder, `build_row_source`). The automatic `AutoRowSource` chain is
deterministic parser → matching template → positional engine → abstain
(`LAYOUT_UNRESOLVED`), with `NO_TEXT_LAYER` for image-only PDFs. Rows become
import lines via `raw_rows_to_import_lines`, are fingerprinted by
`attach_statement_ids` as `file_key::date::desc[:40]::amount::occurrence`,
staged and validated by `prepare_worksheet`, reviewed in the worksheet dialog,
posted by `post_worksheet_rows` to the ledger and logged in the run log; states
are `Ready` only with a verified `balance_chain`, otherwise
`Unverified`/`Cannot post`. Slice 2 added the harness `statement_eval.py` with
four geometry producers, a 16-document labelled synthetic corpus, metrics and a
`bar` block gated by `BAR_APPLIES_TO`. A geometry layer that resolves all
expected-rows synthetic formats but abstains by design on `headerless_ambiguous`
and `scanned_empty` is all that exists today; there is no general path.

**What changes.** New files `model_runtime.py`, `model_extract.py`,
`statement_challenge.py`, `docs/local_model.md`, three new test modules plus
`test/fake_model_runtime.py` (a stdlib OpenAI-compatible child). Additive edits
to `config.py` (`LOCAL_AI_CONFIG_PATH`), `positional_extract.py`
(`read_document_lines`, `money_tokens_in_line`, an `apply_sign_rule` refactor,
the `AutoRowSource` model step and `close()`), `row_source.py` (real
`ModelRowSource`), `pdf_import.py` (`PdfWorksheetThread` wiring/activity/close),
`parser_integration.py` (anchor passthrough), `import_rules.py` (anchor branch
in `attach_statement_ids`), `statement_corpus.py` (generalised generation +
public helpers), `statement_eval.py` (`model` producer,
`--synthetic-challenge`, `--write-challenge-fixtures`, `--local-ai-config`,
`model` block, MD/JSON report), `Changelog.md`, and the listed tests. **What
does not change:** `worksheet.py`, `import_worksheet_dialog.py`,
`import_manager.py`, `import_run_log.py`, `requirements.txt`, packaging/spec,
`_default_row_source()`, `PDFImportThread`, the templates and positional
behaviour (pure refactor), ledger schema, OFX/QFX, the 16-document corpus, the
2b-2 bar and `BAR_APPLIES_TO`, and the app's behaviour when no valid config is
present.

## Paraphrase of Detailed Implementation Plan

**Shape.** The plan is a table (lines 1103–1126) of every file to create,
modify, or leave unchanged with a one-line purpose each; then three ordered
cards (3a, 3b, 3c) with distinct implementer/reviewer actors and explicit
checkpoints (1130–1164); then twenty numbered implementation items, each with
acceptance criteria (1166–1291); then the Verification Plan — a fourteen-row
kill-criterion table, the exact commands with expected report values, the
test/gate commands, reviewer checks, and the board workflow (1293–1368). A
Review Record placeholder (1370–1375) is to be filled by the EGM review.

**Files/cards.** 3a builds everything except app thread wiring:
`statement_corpus` helpers (16-doc output byte-identical),
`statement_challenge.py`, `positional_extract` helpers and refactor,
`model_runtime.py` (config/manifest/weights and child runtime with injectable
seams), `model_extract.py` (prompt, `parse_reply`, `resolve_selection`),
`row_source.ModelRowSource` + `build_model_row_source`, the anchor, the
`AutoRowSource` model step, and the harness `model` producer/CLI/`model` block
plus the fake runtime and tests. Checkpoint: model-focused command, 2b-1/2b-2
focused commands and both gates green; fake-runtime challenge report
`evaluated: true, decisive: false, pass: true`; 16-doc `bar.pass: true`
unchanged; no app-default change. 3b wires `PdfWorksheetThread` (config path,
`AutoRowSource` carrying the model source, `_activity`, `_last_fraction`,
`finally: close()`, cancel path), automates CUJs 4–11, and re-runs the
16-document regression with the model enabled. 3c is the owner-assisted real
experiment: two Qwen weights (4B then 7B) + runtime + manifests outside the
repo, the challenge runs, the real-corpus run if labelled, and a verdict
written into `docs/local_model.md` and `docs/statement_corpus.md` plus the
card; the model stays off by default either way, and the owner commits.

**Verification.** The kill-criterion table (1297–1312) lists each check,
threshold, and whether it applies to challenge/real; `pass = all(checks)` when
evaluated, `null` when not. Expected evidence: the fake-runtime challenge
command yields exit 0 with per-document results (6/6 `Ready` 6 balance_chain;
6/6 `Ready` 6 balance_chain; 5/5 `Unverified`; 4/4 joined descriptions
`Unverified`; 5/5 `Unverified`; the letter abstained via `MODEL_UNRESOLVED`),
totals 26 label rows / 26 extracted-paired-correct, metrics 1.0, abstention
1/0/0, `bar.pass: null`. Scripted failure modes (digit/malformed reply, omitted
row, wrong amount on a card doc, slow, memory hog, crash, cancel) each yield
the named `MODEL_*` code and `pass: false`. The 16-document regression run
expects `bar.pass: true` unchanged, `model.evaluated: false`, model rows
identical to `auto` where `auto` resolves, `scanned_empty` → `NO_TEXT_LAYER`,
the `headerless_ambiguous` outcome reported not gated, and the deterministic
baseline numbers unchanged (6 attempted, 18 label rows, 15 extracted/paired, 13
correct, 2 silent-wrong, `ORACLE_MISMATCH` 1, census 2 ok/4 unknown, `Ready` 6 /
`Unverified` 9). Tests: the model-focused pytest command, unchanged 2b-1 (11
files) and 2b-2 (5 files) focused commands, both gates (`pytest test -q
--ignore=test/ui`; `pytest test/ui -q`), with the Slice 2 sandbox environment
workaround. Reviewer checks re-run those and verify the digit-free invariant,
the `model` block numbers, `bar` rules, anchor ids literally, the disabled-
default regression, process-tree kill/RSS, and the absence of weights or
statement text from the repo and reports.

## Findings

No Blockers. The following gaps are things a fresh reader could not resolve
from the document alone.

### Majors

1. **`D15` is used for two different decisions.** This document's own `D15` is
   "Privacy and locality" at line 414, but `D15` is used thirteen times (lines
   51, 72, 104, 211, 356, 452, 805, 888, 950, 1152, 1163, 1284, 1350) to label
   the *Slice 2* real-corpus hand-off. The reader can infer the intended
   referent at line 51 because it says "the Slice 2 hand-off (D15)", but lines
   452 ("The `bar` block reports the geometry producers as D15 requires") and
   805 ("the bar is computed as today (D15)") are unresolvable from this
   document: looking up `D15` in the Decisions section gives a privacy rule
   with no statement about the bar. Qualify these references (e.g. "the Slice 2
   D15 hand-off") or use a distinct label.
2. **The `model` block's construction needs an `auto` run, but the primary
   verification commands run only `--producer model`.** Component 6 says the
   block is "built from the `model` summary, the `auto` summary of the same
   run, and the corpus id/synthetic flag" (line 795), and the block contains
   `"value": {auto_abstained_docs, model_resolved_docs}` (line 362) with a
   value check defined in terms of documents "the `auto` producer abstains on"
   (lines 384–386). Yet CUJ 2 (lines 445–446) and the Verification Plan's
   fake-runtime challenge run (lines 1320–1332) invoke `--synthetic-challenge
   --producer model` only, and both expect `evaluated: true`, `pass: true` and
   a full value check. The document never says what `auto_abstained_docs` (or
   the block itself) becomes when `auto` did not run in that invocation, nor
   that the challenge run should also include `auto`.
3. **Where `identity_anchor` survives the hand-off into `attach_statement_ids`
   is not stated.** The change touches two existing modules:
   `raw_rows_to_import_lines` gains `"identity_anchor"` (lines 721–723) and
   `attach_statement_ids` reads `tx.get("identity_anchor")` (lines 724–728),
   with the architecture diagram placing `attach_statement_ids` *after* the
   unchanged `prepare_worksheet` (line 518). Line 677 says only that "the
   anchor rides through `raw_rows_to_import_lines` into
   `attach_statement_ids`". Because `worksheet.py` is not changed and the plan
   does not say whether `prepare_worksheet` passes row dicts through untouched
   (or that `attach_statement_ids` sees the raw rows), a fresh reader cannot
   tell whether the anchor key is preserved at the point it is read — the one
   behaviour the new fingerprint tests depend on (item 9, lines 1215–1219).
4. **`STATE_DIR` is never defined.** It is the sole location for enabling the
   feature (CUJ 1, lines 438–440: "The owner writes
   `STATE_DIR/local_ai.json`") and for the config constant
   (`config.LOCAL_AI_CONFIG_PATH = STATE_DIR / "local_ai.json"`, lines 529,
   715, 1113), and is mentioned at lines 122, 204–205, 335, 1029. The reader
   can infer it is the app's per-machine state directory outside the repository
   (R20, line 1030), but nothing in the document says what it is, where it
   resolves, or how a user finds it, so the first step of the only enablement
   journey cannot be followed without leaving the document.
5. **The "pre-registered" latency budget is stated twice with different
   numbers and a contradictory measurement basis.** G6 (lines 172–174)
   proposes "≤ 3 minutes and ≤ 8 GB RSS for a 15-page / 500-row statement **at
   the floor; measured on the dev machine**" — a self-contradiction, since the
   dev machine (RTX 5060, 31 GB RAM) is explicitly not the 16 GB iGPU floor.
   D13 (lines 378–394) instead pins ≤ 120 s challenge, ≤ 300 s typical (≤ 100
   rows / 3 pages) and ≤ 900 s for the stress document, all measured on the
   dev machine with the floor recorded as a limit. The document does flag this
   as a "Latency refinement vs the approved Overview" and says the owner
   confirms before the card starts, so a reader who reaches D13 is warned; but
   the Goals section that states the pre-registered criterion still contains
   the superseded, self-contradictory formulation, and the reader cannot tell
   which set is "written into the design before implementation starts" (line
   179) if the owner never responds.

### Nits

6. **`UnsupportedStatementError` is given two different constructor
   signatures.** Line 690: `UnsupportedStatementError(message, code=code)`;
   line 1212: `UnsupportedStatementError(code, message)`. The class itself is
   referenced as existing (lines 681, 1052) but not defined here, so the reader
   cannot tell which is correct.
7. **The `detected` argument of `infer_sign_rule(account_type, detected,
   amount_texts)` is never identified for the model path** (line 658).
   Positional extraction presumably derives `detected` from its own scan; the
   model path does not say whether it is derived from the selected `A` words,
   CR/DR tokens, or something else.
8. **"the 2b-2 bar" / "2b-1" / "2b-2"** are used as a load-bearing regression
   invariant (lines 121, 163, 342, 889, 1352, 1361) but are never defined: a
   fresh reader cannot say what "the bar" asserts or what 2b-1/2b-2 are, only
   that they must not change. "both gates" *is* defined later (lines
   1352–1353), which makes the omission of the bar jarring.
9. **`decisive` is listed as row 14 of the kill-criterion table** with threshold
   "`false` on challenge, `true` on the real corpus" (line 1312), while D13's
   list of `checks` (lines 369–386) omits it and line 1314 says `pass =
   all(checks)`. The challenge column says "n/a", so a reader can infer it is
   not part of `pass` on the challenge, but the table text as written can be
   misread as requiring `decisive: true` for `pass`, which would contradict
   CUJ 2's `pass: true, decisive: false`.
10. **"abstention 1/0/0" (line 1230)** is given in an order that differs from
    D13's ordering of the three abstention checks (`unexpected`, `missing`,
    `ok`, lines 371–372). Harmless but ambiguous.
11. **Brief citations are not all covered by the resource map.** The Additional
    Resources entry (lines 1037–1041) gives the brief as the bare filename
    `concepts_brief_local_ai.md` (no path) and maps line ranges 260–261,
    264–274, 44–49, 60–66, 83–89, 91–99, 101–107, 201–217, 252–275, 276–285 —
    but the text also cites brief lines 36–42 (line 289), 121–138 (line 79)
    and 247 (line 400), which fall outside the mapped ranges. A reader checking
    those quotes has to search the brief.
12. **Unexplained shorthand:** "the complete-result rule" (line 505) and "the
    geometry layer already resolves that corpus (397/397)" (line 887) — the
    units of 397/397 are never given. Also "the revenue threshold" for LFM2
    (lines 157, 330) and "the shipped default set is Apache-2.0" (lines 333,
    1016), where no weights ship at all; the reader can infer "the documented
    recommended set", but the wording sits oddly against "nothing is bundled".
13. **Cancel-kill timing is inconsistent:** 0.2 s poll (line 311), "~0.2 s"
    (CUJ 7, line 473), "~0.3 s" (item 13 acceptance, line 1246).
14. **Process-only vocabulary** that a naive reader must accept on faith: "EGM
    review (Stages 5–9)" and "in the repo-root `slice3_*` artifacts" (lines
    1370–1375), "per the board workflow" / `impl-slice3*` / `rev-slice3` /
    "the card" / `--test` / `--artifact` (lines 1130–1131, 1365–1368), and
    "sandbox workaround as in Slice 2" with `PYTHONPATH=_gate_tmp/compat`
    (lines 1354–1355), where how `_gate_tmp/compat` is created is not stated.
    None blocks reconstruction of the feature or plan.
15. **`docs/statement_corpus.md` is listed as "Unchanged" while requiring "add
    the real-run decision record only"** (line 1126) — a minor internal
    contradiction in the Target Files table.

*Read-only review; no files were modified.*
