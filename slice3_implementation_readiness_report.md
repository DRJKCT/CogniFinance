# Stage 9 — Implementation Readiness (Consolidated)

**Target:** `docs/designs/local_model_extraction.md`, DetailedRange —
Detailed Implementation Plan, Verification Plan and Review Record (lines
1624–2049; feature half 1–1623 read as the contract).
**Reviewers:** implementation readiness, codebase details, style — all three
completed (the one allowed Stage 9 pass). **Standard:**
`implementation-readiness-standard.md` (implementation readiness and codebase
details); style none. **Context:** the brief, `AGENTS.md`, the Slice 1/2
designs, `slice3_intermediate_zoom_out_report.md`,
`slice3_stage8_resolution.md`, `slice3_critic_reaudit_report.md`, and the code
the plan names.

**Verdict: NOT READY — one Blocker, a set of Major seams/contracts, and Nits;
the plan's structure and almost all code citations are sound.** The three
cards, Target Files, phasing, 20 items, kill-criterion table, commands and
reviewer checks satisfy the Implementation Readiness Standard's shape. The code
claims checked out against `config.py`, `statement_eval.py`,
`positional_extract.py`, `row_source.py`, `worksheet.py`, `statement_corpus.py`,
`statement_templates.py`, `pdf_import.py`, `import_rules.py` and
`parser_integration.py`; the 16-document deterministic baseline numbers match
the pinned `VERIFICATION` dict; the arithmetic (`4096 + ceil(60000/3) = 24,096`;
26 rows = 6+5+6+4+5; `Ready 12 / Unverified 14`; `floor(0.02 × 26) = 0`) and
the Review Record stage counts are correct. The Blocker is the census
predicate; the Majors are unowned seams and claims about existing artefacts
that the code contradicts.

---

## Blockers

### B1 — The D6 census predicate cannot produce the 16/16 (or 6/6) `--validate-corpus` census the plan, the 3a checkpoint and the fake-runtime evidence require

**Reviewers:** implementation readiness (#1), codebase details (#1).

D6 excludes "the title area (the first three non-empty lines)" from the
census. Against the real corpus that swallows transaction rows:

| doc | first three non-empty lines | D6 app census | `expected_candidates` |
|---|---|---|---|
| `cibc_credit_clean`, `cibc_credit_wrapped` | title+header on one line, row 1, row 2 | 1 | 3 |
| `tangerine_credit_total` | title, header, row 1 | 2 | 3 |
| `generic_bank_large` | title, header, row 1 | 349 | 350 |
| `cr_dr_bank`, the three generic credit-card docs | title, header, row 1 | 2 | 3 |
| the other seven (+ `headerless_ambiguous`, `scanned_empty`) | third line not a row / no rows | ok | — |

That is **7 ok / 9 MISMATCH** → `--synthetic --validate-corpus` exits **2**,
not 0, and breaks the pinned `main([... "--validate-corpus"]) == 0` tests
(`test_statement_eval.py:1790–1796`, `1800–1808`). The challenge corpus also
fails: `challenge_headerless_card` has a two-line title followed by its five
rows → row 1 lands in the title area → census 4 vs 5. (The two reviewers
disagree on `headerless_ambiguous`: the code reads `expected_candidates =
len(rows) = 3` — there is no override — so it is consistent with a
title-area-free predicate; `scanned_empty` is the 0-candidate document.)

**Required change:** in D6, **drop the title-area clause from the census
predicate** — the title area stays only as `title_text` for the account/type
and currency inference; a candidate is any line with at least one date-shaped
token and at least one money-shaped token that is not a footer (`page X of Y`,
`card number`) and does not match a summary phrase (with the bare-`total`
rule). With that rule the 16-document corpus is expected 16/16 ok (state this;
the labels are not changed, so no digest or pinned test changes) and the
challenge corpus 6/6 ok, with docs 2–5's title line counts pinned (2-line title
plus the one dated summary line; 3-line title for the bank; etc.). State that a
text-less PDF reports `0/0 ok` (`read_document_lines` returns `[]`, no error).

---

## Majors

### M1 — The `model` block's latency/memory/cold-start inputs have no seam; `worksheet.py` is unchanged
**Reviewer:** implementation readiness (#2).

`ModelRowSource` puts `model_timing`/`model_memory` in diagnostics, but
`prepare_worksheet` keeps only `skipped_lines`, `balance_mismatches`,
`rows_on_document`, `oracle`, `declared_total`, `producer`
(`worksheet.py:432–490`), `WorksheetData` has no diagnostics field, and
`evaluate_document` receives only the `WorksheetData`. So `hash_s`, `startup_s`,
`chat_s`, `constrained`, `peak_total_mb` and the sampler components never reach
the block builder, and checks 10–11 have no data source.

**Required change:** name the seam: `ModelRowSource` keeps `last_diagnostics`
(the `(rows, diagnostics)` dict returned by `extract_with_model`) and the
harness reads it after each document (`evaluate_document`/`evaluate_corpus`;
the harness is the only reader). Pin: `cold_start_s` = first model document's
`hash_s + startup_s`; `chat_s` for `median_chat_s`/`max_chat_s` = expected-rows
documents that actually sent a request (a document that failed before sending
is excluded); `peak_total_mb` = max over the producer's lifetime.

### M2 — The `model` block schema in item 10 disagrees with D13; no `reason`, no check slugs; `failed_expected_abstain` misplaced
**Reviewers:** style (M5, M6), implementation readiness (#4).

Item 10 lists `(evaluated, decisive, census, checks, latency, memory
peak_total_mb, value, failed_expected_abstain, reported, status, pass)`; D13's
shape has `corpus_id`, `model {id, manifest_sha256, prompt_version}`, no
top-level `failed_expected_abstain` (it is check 5), and no `reason` field —
yet the feature half requires "inconclusive with reason `auto producer not
run`", "inconclusive (corpus has no geometry-abstained readable document)" and
a census-mismatch reason. `checks` is `[{check, value, threshold, pass}]` with
no check slugs named anywhere; the commands list `failed_expected_abstain`
among the producer totals instead of the block. `schema_version`/`evaluator`
are not mentioned.

**Required change:** copy D13's block key list into item 10 verbatim, add
`"reason": str | null` (set when `status` is `inconclusive`/`not_evaluated`, else
null), and enumerate the check slugs (`silent_wrong_rows`, `row_accuracy`,
`abstention_unexpected`, `abstention_ok`, `failed_expected_abstain`,
`shortfall`, `cannot_post`, `balance_mismatches`, `forbidden_codes`, `latency`,
`memory`, `value`) with value/threshold types in D13 and the plan; move
`failed_expected_abstain` out of the producer totals; state that
`schema_version` stays 1 and `evaluator` stays `"statement_eval/1"`; reconcile
the `value` vector (`expected_rows_docs`, `expected_rows_docs_resolved`,
`auto_abstained_expected_rows_docs`, `model_resolved_docs`,
`partial_geometry_docs`) everywhere.

### M3 — The block's and pre-screen's census must be an independent all-document comparison, not `summary["census_*"]`
**Reviewers:** codebase details (#7), implementation readiness (#2).

`summarize_documents` counts `census_ok`/`census_mismatch`/`census_unknown`
over attempted documents only; an abstained document is `census_unknown` (its
failure path records `rows_on_document=None`). On the challenge corpus with
`model`, the expected-abstain document abstains, so `summary["census_ok"]` is
5, not 6; on `auto` all six abstain. The existing per-producer census
semantics are pinned (`VERIFICATION`: census_ok 2 / census_unknown 4) and stay.

**Required change:** state that the `model` block and `--validate-corpus`
compute their own census over **every** `corpus.documents` entry:
`census_candidates(read_document_lines(pdf))` against
`labels.expected_candidates`, independent of outcome/attempted; `checked` =
number of corpus documents (6). `summary["census_*"]` is untouched.

### M4 — `reported.balance_mismatches`, check 8 and `partial_geometry_docs` need per-document fields the harness does not produce
**Reviewer:** implementation readiness (#3).

`statement_eval` has no `balance_mismatches` anywhere: `_score_document`
returns none, `summarize_documents` does not aggregate it, and
`evaluate_document` discards `data.balance_mismatches` (it filters only
`skipped_lines`); `lines_skipped` is not copied into the per-document result,
so "shortfall > 0 or skipped lines non-empty" for `partial_geometry_docs` is
not computable.

**Required change:** add to the `statement_eval.py` Target Files row and item
10: the per-document result gains `balance_mismatches` (the **count** only —
entries carry descriptions, which would violate D15) and `lines_skipped`
(from `FileRecord.lines_skipped`), passed by `evaluate_document` into
`_score_document`; the block builder computes `reported.balance_mismatches`,
check 8 and `partial_geometry_docs` from the model producer's per-document
results; define a "balance-chain document" by the **label**
(`doc.labels.oracle == "balance_chain"`), not the reported oracle, so a model
that drops the opening balance cannot evade the 0-shortfall clause; list the
new fields in `test/test_statement_eval.py`'s expected keys.

### M5 — The challenge bar `pass: null` + reason needs a `build_report` override; the real-corpus bar uses the synthetic thresholds
**Reviewers:** style (M1, M4), implementation readiness (#6, #9), codebase details (#3, #4).

`build_bar(summaries)` takes only summaries, returns exactly `{applies_to,
thresholds, producers, pass}` and has no corpus argument or `reason`; on the
challenge corpus `auto` is in `BAR_APPLIES_TO`, so an untouched `build_bar`
would report `bar.pass: false` (`abstention_unexpected` 5). The exact-dict test
`test_report_top_level_shape` pins `report["bar"]` to those four keys; eight
direct `build_bar(...)` calls are pinned; CLI-vs-in-process equality tests
require identical reports. And on a non-synthetic `--corpus` the bar's
`state_counts` (376/18/3, pinned) and the 16-document `recall`/`precision`
thresholds cannot pass, so a real-corpus bar is `false` by construction.

**Required change:** state that `build_bar` and `BAR_APPLIES_TO` keep their
signature and four-key output for the 16-document and non-synthetic corpora;
the challenge override is produced by `build_report` (or an optional
`build_bar(..., corpus_kind=...)` with a default): when `corpus.id ==
CHALLENGE_CORPUS_ID` (or synthetic and not the bar corpus) set
`bar["producers"] = {}`, `bar["pass"] = None`, `bar["reason"] = "the challenge
corpus is the model decision set"`, with the `reason` key present **only** in
that case; `render_markdown` prints the reason. On a non-synthetic corpus the
bar keeps the unchanged 16-document thresholds, is **reported, not gated**, for
the model decision, and the record notes that `state_counts` is a synthetic
expectation. Add the affected test names (`test_report_top_level_shape`,
`test_bar_block_passes_…`, the CLI-vs-in-process tests) or say they are updated.

### M6 — `decisive = _corpus_kind(corpus)` is not implementable; `evaluated` must use the corpus id
**Reviewer:** codebase details (#2).

`_corpus_kind(corpus_path: Path)` takes a **directory**; `build_report`/
`evaluate_corpus` hold the `Corpus` dataclass (`root`, `id`, `documents`,
`digest`). `_corpus_kind(corpus)` raises `TypeError`. Also the challenge corpus
is `synthetic: true`, so `_corpus_kind` cannot distinguish it from the
16-document corpus.

**Required change:** write `decisive = _corpus_kind(corpus.root) ==
"non_synthetic"` and `evaluated = ("model" in producers and corpus.id !=
SYNTHETIC_CORPUS_ID)`; add `SYNTHETIC_CORPUS_ID` to the `statement_eval` import
list; keep `evaluated: false` on the 16-document corpus.

### M7 — `config.inside_project` "shared with the harness" breaks nine monkeypatch tests; `PROJECT_ROOT` duplicates `APP_ROOT`
**Reviewers:** implementation readiness (#7), codebase details (#5, #6).

`statement_eval._inside_project` reads the module-level `PROJECT_ROOT`; nine
tests monkeypatch `statement_eval.PROJECT_ROOT` to a temp fake root and assert
exact refusal messages (and one pins `PROJECT_ROOT ==
Path(statement_eval.__file__).resolve().parent`). Replacing `_inside_project`
with `config.inside_project(path)` (which would read `config.PROJECT_ROOT`, the
real repo) flips those tests. And `config.APP_ROOT` already is "repository/app
root: PyInstaller's bundle directory when frozen, this file's directory
otherwise"; a second `config.PROJECT_ROOT = Path(__file__).resolve().parent`
creates two roots that diverge in a packaged build.

**Required change:** `config.PROJECT_ROOT = APP_ROOT` (one value, reused);
`config.inside_project(path, root=None)` with default `config.PROJECT_ROOT`;
the harness keeps its module-level `PROJECT_ROOT` (= `config.PROJECT_ROOT`) and
calls `config.inside_project(path, root=statement_eval.PROJECT_ROOT)`, resolving
symlinks/`resolve()` exactly as `_inside_project` does today. List the nine
monkeypatch sites as unchanged.

### M8 — Under the mandated pytest environment every test config/weights/manifest under `tmp_path` is refused as in-repo; `PdfWorksheetThread` config isolation is missing
**Reviewers:** implementation readiness (#8), codebase details (#9).

The Verification Plan mandates `TMP/TEMP=_gate_tmp/s1tmp` for pytest, so
`tmp_path` resolves **inside** the repo root, and D10/D11 refuse config/weights/
manifest inside the project root (`load_local_model_config` → `None`, harness
exit 2). Every new test that builds a fake `local_ai.json`/weights/manifest
under `tmp_path` would fail; harness CLI tests invoking `main([...])` exit 2.
Separately, existing `PdfWorksheetThread` tests construct the thread with no
config isolation, and once card 3c writes the real config into `STATE_DIR`
(`~/CogniSuite/SystemState/local_ai.json`), the default-thread tests would no
longer see the pre-model chain.

**Required change:** state the test convention: model tests monkeypatch
`config.PROJECT_ROOT` (and/or `config.LOCAL_AI_CONFIG_PATH`) to
`tmp_path / "fake_project"`; harness CLI tests either write the fake
config/weights/manifest outside the repo root or patch the project-root seam;
`load_local_model_config`/`build_model_row_source` read
`config.LOCAL_AI_CONFIG_PATH` through the module attribute at call time (so the
monkeypatch works); existing suites isolate the default config path
(conftest autouse fixture pointing at a non-existent temp path, or an explicit
`model_source` override on `PdfWorksheetThread`); add
`test/test_import_manager_pdf_worksheet.py` to the model focused command;
`test/test_worksheet.py` and `test/test_import_worksheet_dialog.py` are in the
Unchanged list and the focused command.

### M9 — `--producer` default and `--producer model` with a config that loads to `None` are undefined
**Reviewers:** implementation readiness (#5), codebase details (#17).

`evaluate_corpus` defaults `producer_names=None` → `sorted(registry)`; with the
union registry a bare `--synthetic --local-ai-config <cfg>` would silently
include `model`/`model_only`. The plan only states that naming `model` without
`--local-ai-config` exits 3. And if `--local-ai-config` is given but loads to
`None` (absent/disabled/invalid/in-repo), a factory returning `None` reaches
`prepare_worksheet` and every document becomes `PARSE_ERROR`.

**Required change:** state: `--producer` omitted = the geometry producers only
(`PRODUCERS`), independent of `--local-ai-config`; `model`/`model_only` run
only when named; `--producer` validation checks the union; the exit-3 message
lists the union when a model producer is named without `--local-ai-config`;
when a model producer is named and the config path loads to `None`/invalid,
`main` exits 2 (or 3) with a clear message and runs nothing (no silent
`PARSE_ERROR`); add the bare-run cases to item 10's acceptance.

### M10 — One cached source per producer needs the factory cache, a `try/finally`, and `getattr(..., "close", None)`; the Component 6 sentence would break tests
**Reviewer:** codebase details (#8).

`evaluate_document` invokes `row_source_factory()` per document
(`statement_eval.py:763`); the only way to get one source per producer without
changing that signature is for the producer factory to cache its instance.
`evaluate_corpus` has no `try/finally` around the per-producer document loop,
and the geometry row sources have no `close()` — an unguarded `source.close()`
raises `AttributeError`. Component 6's "`evaluate_document` no longer builds a
source per document" would break tests that pass zero-arg factories
(`test_statement_eval.py:268–270`, `1553–1554`, `2270–2271`).

**Required change:** keep `evaluate_document`'s `row_source_factory` parameter;
cache the instance inside the producer factory returned to `evaluate_corpus`;
wrap the per-producer loop in `try/finally` and call
`getattr(source, "close", None)`; correct the Component 6 sentence; state that
producers run sequentially, one child at a time.

### M11 — `positional_extract → row_source → model_extract → positional_extract` is an import cycle
**Reviewer:** implementation readiness (#10).

`positional_extract` imports `DeterministicRowSource` from `row_source` at
module import; if `row_source` imports `model_extract` at module level and
`model_extract` imports the new wrappers/helpers from `positional_extract` at
module level, `import positional_extract` executes row_source → model_extract →
half-initialised positional_extract → `ImportError` at app import time.

**Required change:** state that `row_source.py` imports `model_extract` lazily
inside `ModelRowSource.parse`/`build_model_row_source` (or `model_extract`
resolves `positional_extract` attributes at call time); add an import-order
assertion (`import positional_extract, row_source, model_extract` in that
order) to the model tests.

### M12 — The odd-headers challenge document cannot be built from the plan as written
**Reviewer:** codebase details (#10).

`_draw_document` looks up `_LAYOUTS[spec["layout"]]` and draws each header cell
at `columns[key]`; every header key must exist. The plan names only "the
`_LAYOUTS`/`LAYOUT_COLUMNS` entry for the `ref` column" while D12's header has
five new keys (`When | Narrative | Ref | Money | Running`), none in
`DEFAULT_COLUMNS` (so `find_header_line` detects 0 logical columns and
positional abstains — confirmed) and none in any shipped template; the layout
id, the five x positions and `column_order` are undecided. "`header=()` +
`row_texts`" also contradicts doc 3 having a header.

**Required change:** name the layout key (e.g. `odd_headers`), its columns map
for all five keys with fixed x positions, and its `column_order`
(`LAYOUT_COLUMNS` is derived from `_LAYOUTS` — only `_LAYOUTS` is edited);
state that only the headerless challenge docs use `header=()` and that doc 3
draws its header through the layout; pin each challenge document's title/header
line counts so the census (B1) is determinable.

### M13 — The bind-scope probe direction is inverted in the implementation items
**Reviewer:** codebase details (#11).

D8/Component 1: the probe attempts a TCP connection to the machine's
non-loopback IPv4 address; an **accepted** connection proves the runtime is
bound beyond loopback → kill + `MODEL_UNAVAILABLE`; a *refused* probe is the
healthy case. Target Files and item 5 say the opposite ("`0.0.0.0` bind →
probe refuses → `MODEL_UNAVAILABLE`").

**Required change:** reword both: "a child bound to `0.0.0.0` accepts the
non-loopback probe → the parent kills it and raises `MODEL_UNAVAILABLE`; a
refused probe is the pass case".

### M14 — The reviewer is told to "verify the log-privacy test" but no item creates one
**Reviewers:** style (M8), implementation readiness (#11).

D15 and the NFR require statement-free details and no logging of prompt/reply;
the reviewer checks name "the log-privacy test"; no Target Files row or item
acceptance asks for it.

**Required change:** assign it: in `test/test_model_extract.py`, a `caplog`
test over `extract_with_model` with a fake runtime asserting no prompt, reply
or statement words appear in `ModelFailure.detail`, in `skipped_lines[*]` or in
captured log records; in `test/test_model_runtime.py`, a `chat` failure test
asserting the detail/status message contains no HTTP body; add both to the
item acceptance lists.

### M15 — Over-cap documents: "outside the experiment" vs "→ fail", with no fixture home
**Reviewer:** style (M9).

"Documents over the 150-line / 60,000-char cap abstain (`MODEL_UNRESOLVED`)
and are outside the experiment" reads as exempt from gating, while the
failing-mode lists assert "over-cap document → `MODEL_UNRESOLVED` → fail". For
the run to fail, the over-cap document must be labelled `expected_outcome:
"rows"`, which cannot live in the pinned challenge corpus (6 docs / 26 rows /
1 abstain).

**Required change:** state: a document over the cap raises `MODEL_UNRESOLVED`
before any request; in a corpus where it is labelled `expected_outcome:
"rows"` it counts as an unexpected abstention and fails (`abstention_unexpected`,
`value`); cap-exceeding documents are excluded from the latency expectation
only; the fail case is a separate one-document labelled fixture in
`test_statement_challenge.py`, not a challenge-corpus document.

### M16 — Item 15's "app-path regression" is undefined and overlaps the 3a checkpoint
**Reviewer:** style (M10).

Half the listed assertions are harness-only (`bar`, `model` block, baseline);
"app-path regression" has no driver, doc set or assertions of its own, yet it
is the only place the app path runs over the 16-document corpus; the 3a
checkpoint already claims the 16-document regression.

**Required change:** split: 3a = harness run (`--synthetic --producer
deterministic,template,positional,auto,model --local-ai-config <fake cfg>` →
`bar.pass: true`, `model.evaluated: false`, model rows identical to `auto`
where `auto` resolves, `scanned_empty` → `NO_TEXT_LAYER`, `headerless_ambiguous`
reported, baseline unchanged); 3b = the 2b-2 app-path regression re-run with
the fake runtime configured (all 16 PDFs through `PdfWorksheetThread`),
asserting the same per-document states and producers as `auto`.

### M17 — In-repo config vs in-repo weights/manifest have two stated outcomes
**Reviewer:** style (M2).

Item 4 says `load_local_model_config` treats "in-repo" as `None` + log, then
lists "in-repo path" among the `verify_manifest_and_weights` failures that
raise `MODEL_UNAVAILABLE`; Component 1 says both. A test cannot assert both.

**Required change:** in-repo **config** path → disabled (`None` + log); in-repo
**weights or manifest** path → `ModelFailure("MODEL_UNAVAILABLE")` at
verification (CUJ 6); split the item 4 acceptance list and the
`test_model_runtime.py` row accordingly.

### M18 — Claims about existing artefacts/output the code contradicts
**Reviewers:** style (M3, M7), codebase details (#15).

- "manifest `expected_abstain_docs == 1`": the manifest holds `schema_version`,
  `corpus_id`, `documents` only (`statement_corpus.py:1529–1534`);
  `expected_abstain_docs` is **derived** from `expected_outcome`
  (`statement_eval.py:894`) — adding the key would change the 16-doc bytes.
  State "one document with `expected_outcome: "abstain"`, so the harness reports
  `expected_abstain_docs == 1`".
- `--validate-corpus` currently prints one `Corpus valid: <corpus_id> — N
  documents, digest <digest>` line and returns 0; the `--synthetic` branch does
  not even call `validate_corpus`. The plan says "the existing validation
  output includes per document `id: app=N expected=M ok`". State: the census
  lines and summary are **appended** to the existing `Corpus valid:` line
  (keeping "valid" and the document count), schema validation still runs
  first, exit 0 when all match and 2 otherwise; the `--synthetic` branch gains
  the same comparison.

### M19 — `balance_mismatches` is both a reported metric and a required check
**Reviewer:** style (M4).

The reported-metrics sentence lists `balance_mismatches`, while criterion row 8
makes it a required check on balance-chain documents; the same sentence calls
`census`, `decisive`, `status` "metrics".

**Required change:** "Reported only (not gated): `silent_wrong_docs`, `recall`,
`precision`, `median_chat_s`, `partial_geometry_docs`, and `balance_mismatches`
over **all** documents; the balance-chain-document count is check 8.
Metadata, not metrics: `census`, `decisive`, `status`."

### M20 — Seam and test-ownership details left to the implementer
**Reviewers:** implementation readiness (nit list), codebase details (#12, #13, #14, #16).

- `extract_with_model` raises `ModelFailure`; `ModelRowSource.parse` maps it to
  `UnsupportedStatementError` (pick one home — Component 2 currently says
  `extract_with_model` raises `UnsupportedStatementError`).
- `parse_amount_with_marker(text, style=None) -> tuple[Decimal | None,
  str | None]`; `AMOUNT_UNPARSEABLE` only when the Decimal is `None`.
- CR/DR predicate: export `cr_dr_marker(word)` from `positional_extract` (or
  state that `model_extract` mirrors `_has_cr_dr`/`_CR_DR_SUFFIX_RE`/
  `_CR_DR_PREFIX_RE` verbatim).
- `read_document_lines` passes `words` through unchanged (not text-split); that
  is what makes `len(line["words"])` the single token list.
- `ModelRowSource` unconfigured raise keeps the substring "not configured"
  (pinned by `test/test_row_source.py:196–199`).
- Stage messages: pin the emission points — `Checking local model…` in
  `ModelRowSource.parse` before the first start, `Loading local model…` in
  `ModelRuntime.start()` (only when starting), `Reading <file> with the local
  model…` in `extract_with_model`; item 13 includes `_activity(message)`.
- `max_prompt_chars` is measured on the rendered `DOCUMENT LINES:` payload
  (not the system prompt); state it so the over-cap fixture has a fixed size.
- Conflicting `date_order` evidence across selected dates → `MODEL_OUTPUT`
  (document-level evidence conflict); state it.
- `--producer model` on a challenge corpus without `auto`: `value`'s
  `auto_abstained_expected_rows_docs`, `model_resolved_docs` and
  `partial_geometry_docs` are `null`; `expected_rows_docs`/
  `expected_rows_docs_resolved` still computed; non-synthetic without `auto` →
  `inconclusive` ("auto producer not run").
- Non-Windows fallback: name the test seam (a monkeypatched platform flag) and
  what it asserts (no Job Object / sampler; `terminate()`/`atexit` only).
- `test/test_auto_row_source.py` thread-wiring tests are 3b work (not part of
  3a's "all tests" claim).
- `docs/statement_corpus.md`: pick "decision-record placeholder" or the
  real-run decision record (item 2 vs Target Files/D12).

---

## Nits

- **N1 — "no anchors"** at item 7 → "no fingerprint or identity fields (D7)".
- **N2 — "RSS"** where the checked metric is `peak_total_mb` (item 5, item 19)
  → `peak_total_mb`.
- **N3 — `__all__`** at the `positional_extract.py` row: state that the three
  new wrappers are added to `__all__` and existing entries are unchanged.
- **N4 — `ModelRowSource` test home:** `test_model_extract.py` lists
  `ModelRowSource` while item 8/`test_row_source.py` own its configured/
  unconfigured/close/disable tests; keep row-source behaviour in
  `test_row_source.py` and put the `ModelFailure` mapping in
  `test_model_extract.py`.
- **N5 — Item 9 heading "— no edit":** title it "Fingerprint profile test (no
  fingerprint-module edit)" and name `test/test_model_extract.py` as host.
- **N6 — Unchanged list:** add `test/test_worksheet.py` and
  `test/test_import_worksheet_dialog.py` (both in the focused command).
- **N7 — Command details:** use `python -m pytest` in the gates paragraph (as
  `AGENTS.md`); one form for `--md`/`--json` paths (`--md <tmp>/report.md
  --json <tmp>/report.json`); name one artifact location (`_gate_tmp/slice3a/`);
  point at the Slice 2 Verification Plan / `slice2_handoff_summary.md` for the
  2b-1/2b-2 focused commands; say "harness CLI runs with TMP/TEMP unset
  (both `--synthetic` and `--synthetic-challenge` use the auto temp dir)".
- **N8 — 3c paragraph:** add the `--producer auto` pre-screen (or say "as items
  18–19").
- **N9 — "typed config with the three placeholders"** → "typed config whose
  command carries `{host}`, `{port}` and `{weights}`".
- **N10 — Review Record:** "Accepted conventions and declines" records no
  decline — drop "and declines" or list the two conventions; "rather than one
  H3 per alternative, as in Slice 2" → "rather than one H3 per alternative
  (the Slice 2 form)".
- **N11 — Actor wording:** "each card has an implementer actor and a reviewer
  actor distinct from it (`impl-slice3a/3b/3c`, `rev-slice3`)" — not a fresh
  reviewer per card.
- **N12 — Redundant restatements:** keep one scope sentence for the challenge
  state counts; use the `value` vector `5/5/5/5/0`; `model_only` row "26/26
  correct (doc 6 abstains)".
- **N13 — Density:** split the longest Target Files cells, item 10's 16-clause
  acceptance paragraph and the 17-clause reviewer-check chain into semicolon
  lists or sub-bullets.
- **N14 — Awkward wording:** "the CR/DR marker with its role letter `I` and
  `A` (same signed amount)".
- **N15 — `--producer` validation:** state the exit-3 message lists the union
  when a model producer is named without `--local-ai-config`.
- **N16 — Report schema/evaluator:** state `schema_version` 1 and `evaluator`
  `"statement_eval/1"` stay.
- **N17 — `--validate-corpus` wording:** keep "valid" and the document count in
  the output, schema validation first.
- **N18 — "`_LAYOUTS`/`LAYOUT_COLUMNS` entry"** → `LAYOUT_COLUMNS` is derived
  from `_LAYOUTS`; only `_LAYOUTS` is edited.
- **N19 — `evaluate_document` call sites:** name the two tests that pass
  factories (`test_statement_eval.py:268–270`, `1189`/`1553–1554`,
  `2270–2271`) as unchanged (M10 keeps the parameter).
- **N20 — Stage-9 status:** the header status line and Review Record (Stage 9
  `pending`, "Current state") update after the resolution.

## Reviewer completion

| Reviewer | Status | Findings |
|---|---|---|
| implementation readiness | completed | 1 Blocker, 10 Majors, 12 Nits |
| codebase details | completed | 1 Blocker, 11 Majors, 7 Nits (+ verified pass list) |
| style | completed | no Blocker, 10 Majors, 14 Nits |

No reviewer failed. The two Blocker entries are the same defect (B1 — the
census predicate). The codebase-details pass list confirms the reuse inventory:
`STATE_DIR`, `APP_ROOT`, `_NO_WINDOW`, `PRODUCERS`, `BAR_APPLIES_TO`,
`build_bar`, `_corpus_kind`, `_inside_project`/`PROJECT_ROOT`,
`_read_pages`/`cluster_lines`/`_money_tokens`/`_MONEY_TOKEN_RE`, the three
`infer_*` helpers, `AutoRowSource`, `ModelRowSource`, `build_row_source`,
`RowSourceNotConfigured`, `raw_rows_to_import_lines`, `attach_statement_ids`,
the `statement_corpus` helpers and `_LAYOUTS`/`LAYOUT_COLUMNS`,
`PdfWorksheetThread`/`_default_row_source`/`PDFImportThread`, and
`find_date_shapes` all exist with the described shape; the 16-document
deterministic baseline matches the pinned `VERIFICATION` dict; and the
odd-headers abstention rationale checks out against `DEFAULT_COLUMNS` and the
seven shipped templates.

*Read-only review; no files were modified.*
