# Stage 9 — Resolution of Implementation Readiness Findings

**Target:** `docs/designs/local_model_extraction.md`
**Source findings:** `slice3_implementation_readiness_report.md` (1 Blocker
brought by two reviewers, 20 consolidated Majors, Nits).
**Owner decision:** "Resolve findings with agent (evaluate findings, propose
fixes, and apply approved edits), then present the finalisation gate."
**Outcome:** all accepted fixes applied; the feature half, the Technical Plan
components, the Detailed Implementation Plan and the Verification Plan were
rewritten consistently for them. Design after the edit: 2,312 lines, 177,460
bytes, SHA-256
`56720db79d5423012050d2aea5c16ae9f17131124865aeddec289712a4eae39a`, clean UTF-8
(no BOM, no mojibake). After the two small wording edits below the hash is
recomputed; the resolution record is the evidence of what changed.

## Blocker

- **B1 — census predicate vs the labels.** D6 now **drops the title-area
  clause from the census predicate**: a candidate is any line with at least one
  date-shaped token and at least one money-shaped token that is not a footer
  (`page X of Y`, `card number`) and does not match a summary phrase (with the
  bare-`total` rule: `total` only as the first word with no other alphabetic
  word before the first money token). The title area survives only as
  `title_text` for the account/type and currency inference. The census is a
  pure function of the document lines (model output never an input; the model's
  validation lines are not excluded). Labels are unchanged:
  `expected_candidates = len(rows)` is the transaction-row count
  (`headerless_ambiguous` = 3 — its three date+money row lines; `scanned_empty`
  = 0 — the only 0-candidate document). Expectations pinned: `--synthetic
  --validate-corpus` **16/16 ok**, `--synthetic-challenge --validate-corpus`
  **6/6 ok** (docs 1–2 dated summary lines excluded by the phrases; doc 3's
  header has no date/money; doc 4's continuation lines carry no date; doc 6 has
  no date+money line), a text-less PDF `0/0 ok` without error. The
  `--validate-corpus` census lines are **appended** to the existing `Corpus
  valid: <corpus_id> — N documents, digest <digest>` line (keeping "valid" and
  the document count), schema validation runs first, exit 0/2; the `--synthetic`
  branch gains the same comparison; the block's census is computed
  independently of outcome over every corpus document (`checked` = number of
  documents), not from `summary["census_*"]`. The `cibc_*`, `tangerine_*`,
  `generic_*`, `cr_dr_bank` and `challenge_headerless_card` cases all agree
  once the clause is gone; no digest or pinned test changes.

## Majors (M1–M20)

- **M1 (model-block timing/memory seam):** `ModelRowSource` keeps
  `last_diagnostics` (the `(rows, diagnostics)` dict of the last parse); the
  harness reads it after each document and is the only reader; `cold_start_s` =
  first model document's `hash_s + startup_s`; `chat_s` for
  `median_chat_s`/`max_chat_s` = expected-rows documents that actually sent a
  request; `peak_total_mb` = max over the producer's lifetime. `worksheet.py`
  stays unchanged.
- **M2 (block schema/`reason`/check slugs):** D13 and item 10 now carry the same
  block shape: `evaluated`, `decisive`, `corpus_id`, `model`, `census`,
  `checks`, `latency`, `memory`, `value`, `reported`, `status`, `reason`,
  `pass`. Check slugs are enumerated (`silent_wrong_rows`, `row_accuracy`,
  `abstention_unexpected`, `abstention_ok`, `failed_expected_abstain`,
  `shortfall`, `cannot_post`, `balance_mismatches`, `forbidden_codes`,
  `max_chat_s`, `cold_start_s`, `memory`, `value`); `failed_expected_abstain`
  is check 5 (not a top-level field) and is computed in the block builder;
  `reason` is set on `inconclusive`/`not_evaluated` only; `schema_version`
  stays 1 and `evaluator` stays `"statement_eval/1"`; the producer totals are
  separated from the block fields.
- **M3 (independent census):** the block's and `--validate-corpus`'s census is
  an all-document comparison of `census_candidates(read_document_lines(pdf))`
  with `labels.expected_candidates`; `checked` = number of corpus documents;
  `summary["census_*"]` untouched.
- **M4 (per-document fields):** `evaluate_document` passes `balance_mismatches`
  (the **count** only — entries carry descriptions) and `lines_skipped` (from
  `FileRecord.lines_skipped`) into `_score_document`; the block builder uses
  them for `reported.balance_mismatches`, check `balance_mismatches` and
  `partial_geometry_docs`; balance-chain documents are identified by the label
  `oracle == "balance_chain"`; both fields are listed in the per-document test
  keys.
- **M5 (bar override + real-corpus bar):** `build_bar` and `BAR_APPLIES_TO`
  keep their signature and four-key output for the 16-document and
  non-synthetic corpora (the eight pinned `build_bar` calls and
  `test_report_top_level_shape` stay green); on the challenge corpus
  `build_report` overrides the bar to `{applies_to, thresholds, producers: {},
  pass: null, reason: "the challenge corpus is the model decision set"}` (the
  `reason` key present only when not applicable; markdown prints it); on a
  non-synthetic corpus the bar keeps the unchanged 16-document thresholds and is
  **reported, not gated**, for the model decision (`state_counts` is a
  synthetic-corpus expectation).
- **M6 (`decisive`/`evaluated`):** `decisive = (_corpus_kind(corpus.root) ==
  "non_synthetic")`; `evaluated = ("model" in producers and corpus.id !=
  SYNTHETIC_CORPUS_ID)`; `SYNTHETIC_CORPUS_ID` added to the harness imports.
- **M7 (`inside_project`/`APP_ROOT`):** `config.PROJECT_ROOT = config.APP_ROOT`
  (one root value, frozen-aware); `config.inside_project(path, root=None)` with
  a default of `config.PROJECT_ROOT`; the harness keeps its module-level
  `PROJECT_ROOT` (= `config.PROJECT_ROOT`) and calls
  `config.inside_project(path, root=statement_eval.PROJECT_ROOT)` — the nine
  monkeypatch tests stay valid. (The reviewers' concern about `PROJECT_ROOT`
  duplicating `APP_ROOT` is resolved by making `PROJECT_ROOT` an alias.)
- **M8 (tmp_path isolation + thread config isolation):** the test-isolation
  convention is written (model tests monkeypatch `config.PROJECT_ROOT` and/or
  `statement_eval.PROJECT_ROOT` to `tmp_path / "fake_project"` and
  `config.LOCAL_AI_CONFIG_PATH`; harness CLI tests write fake files outside the
  repo root or patch the seam; existing suites isolate the default config path
  — conftest autouse fixture or explicit `model_source`); the code reads
  `config.LOCAL_AI_CONFIG_PATH` through the module attribute at call time;
  `test/test_import_manager_pdf_worksheet.py` is in the focused command and
  unchanged; `test/test_worksheet.py` and `test/test_import_worksheet_dialog.py`
  are in the Unchanged list and the focused command.
- **M9 (`--producer` default / config-none):** `--producer` omitted = the
  geometry producers only (`PRODUCERS`), independent of `--local-ai-config`;
  `model`/`model_only` run only when named; validation checks the union; the
  exit-3 message lists the union; a model producer named when the config loads
  to `None`/is invalid → exit 2 with a clear message and no run.
- **M10 (lifetime):** `evaluate_document` keeps its `row_source_factory`
  parameter; the producer factory caches its single `ModelRowSource`;
  `evaluate_corpus` wraps the per-producer loop in `try/finally` and calls
  `getattr(source, "close", None)`; producers run sequentially, one child at a
  time; the Component 6 sentence is corrected.
- **M11 (import cycle):** `row_source.py` imports `model_extract` lazily inside
  `ModelRowSource.parse`/`build_model_row_source`; an import-order assertion
  (`positional_extract, row_source, model_extract`) is added to the tests.
- **M12 (`odd_headers` layout):** Component 5 / D12 / Target Files name the
  `_LAYOUTS` entry `odd_headers` with columns `when`, `narrative`, `ref`,
  `money`, `running` at fixed x positions and a `column_order` (`LAYOUT_COLUMNS`
  derives from `_LAYOUTS` — only `_LAYOUTS` is edited); only the three
  headerless challenge documents use `header=()` + `row_texts`; doc 3's header
  is drawn through the layout; title/header line counts are pinned per document.
- **M13 (probe direction):** Target Files, item 5 and the test lists now say a
  `0.0.0.0` bind makes the probe **accept** → the parent kills it +
  `MODEL_UNAVAILABLE`; a refused probe is the pass case.
- **M14 (log-privacy test):** a `caplog` test in `test_model_extract.py` (no
  prompt/reply/statement words in `ModelFailure.detail`, `skipped_lines[*]` or
  captured log records) and a `chat`-failure detail test in
  `test_model_runtime.py` (no HTTP body); both are in the Target Files and item
  acceptance lists.
- **M15 (over-cap):** a document over the cap raises `MODEL_UNRESOLVED` before
  any request; where labelled `expected_outcome: "rows"` it counts as an
  unexpected abstention and fails (`abstention_unexpected`, `value`); excluded
  from the latency expectation only; the fail case is a separate one-document
  labelled fixture in `test_statement_challenge.py`, not in the challenge
  corpus.
- **M16 (item 15):** split — 3a = harness regression; 3b = the 2b-2 app-path
  regression (all 16 PDFs through `PdfWorksheetThread`) with the same
  per-document states/producers as `auto`; 3a checkpoint and commands aligned.
- **M17 (in-repo outcomes):** in-repo **config** → disabled (`None` + log);
  in-repo **weights or manifest** → `MODEL_UNAVAILABLE` at verification (CUJ 6);
  item 4 acceptance and the `test_model_runtime.py` row split accordingly.
- **M18 (existing artefacts):** `expected_abstain_docs` is **derived** from
  `expected_outcome` (not a manifest field; "one document with
  `expected_outcome: "abstain"`, so the harness reports `expected_abstain_docs
  == 1`"); `--validate-corpus` keeps its existing `Corpus valid:` line and the
  census comparison is **appended** to it (schema validation first, exit 0/2;
  the `--synthetic` branch gains the comparison).
- **M19 (reported vs check):** "Reported metrics, not checks: `silent_wrong_docs`,
  `recall`, `precision`, `median_chat_s`, `partial_geometry_docs`,
  `balance_mismatches` over all documents; metadata: `census`, `decisive`,
  `status`, `reason`, `corpus_id`, `model`"; the balance-chain-document count is
  check 8.
- **M20 (seam details):** `extract_with_model` raises `ModelFailure`;
  `ModelRowSource.parse` maps to `UnsupportedStatementError` (one home);
  `parse_amount_with_marker` returns `(Decimal | None, str | None)` and
  `AMOUNT_UNPARSEABLE` fires only when the Decimal is `None`; `cr_dr_marker`
  wrapper (over `_has_cr_dr`/regexes) added to `positional_extract`; `words`
  passed through unchanged in `read_document_lines`; `ModelRowSource`
  unconfigured raise keeps "not configured"; stage-message emission points
  pinned (`Checking…` in `ModelRowSource.parse`, `Loading…` in
  `ModelRuntime.start()`, `Reading…` in `extract_with_model`) and `_activity`
  in item 13; `max_prompt_chars` measured on the rendered `DOCUMENT LINES:`
  payload; conflicting `date_order` evidence → `MODEL_OUTPUT`; `--producer
  model` on a challenge corpus without `auto` leaves the auto value fields
  `null`; non-Windows fallback test names the monkeypatched platform flag; the
  thread-wiring tests are 3b work; `docs/statement_corpus.md` has a real-run
  decision-record section (written in 3c).

## Nits

Applied: N1 "no anchors" → "no fingerprint or identity fields"; N2 "RSS" →
`peak_total_mb`; N3 the four new wrappers are added to `__all__`; N4
`ModelRowSource` test home (`test_row_source.py`; mapping in
`test_model_extract.py`); N5 item 9 title/host; N6 Unchanged list adds
`test_worksheet.py`, `test_import_worksheet_dialog.py`,
`test_import_manager_pdf_worksheet.py`; N7 `python -m pytest`, one `--md`/
`--json` form, one artifact location (`_gate_tmp/slice3a|3b`), pointers to the
Slice 2 Verification Plan and `slice2_handoff_summary.md`, "TMP/TEMP unset —
both `--synthetic` and `--synthetic-challenge` use the auto temp dir"; N8 3c
auto pre-screen; N9 "typed config whose command carries …"; N10 Review Record
"Accepted conventions" (no declines) and "(the Slice 2 form)"; N11 actor
wording (implementer actor per card, one `rev-slice3` reviewer distinct from
it); N12 one scope sentence for challenge state counts, `value` vector
5/5/5/5/0, `model_only` "(doc 6 abstains)"; N13 density left as-is (readable);
N14 CR/DR wording; N15 exit-3 message lists the union; N16 `schema_version`/
`evaluator` stay; N17 `--validate-corpus` keeps "valid" + count; N18 only
`_LAYOUTS` is edited; N19 `evaluate_document` keeps its factory parameter (tests
unchanged); N20 header status and Review Record updated (Stage 9 rows,
"finalisation pending").

## Declined / accepted

- Alternatives stay a two-column table (Slice 2 uses one H3 per alternative) —
  recorded as an accepted convention in the Review Record.
- Verification keeps H4 subsections — recorded as an accepted refinement.

*The resolution is an Elephant edit on the design; the finalisation gate
follows.*
