# Slice 2 Handoff Summary — 2026-12-21

Portable state for continuing on another computer. Everything below is in the
working tree `C:\Users\Jeremy\Project\CogniFinance_working` (no git commits were
made by the agent; the user commits manually). Hindsight page id:
`kp-7ca29a334b644d3da01242418a0ac28d` (bank `coding-agent::CogniFinance_working`).

## Status at a glance

| Item | State |
|---|---|
| Slice 2 design (EGM review Stages 5–9) | **Finalised** — `docs/designs/measurement_and_positional_extraction.md` (1,223 lines, SHA-256 `1A8A25EA968AB0B4563F603097B5CC074DC4D49030F8D72D155A8D6E92184F5A`) |
| Card **2a** — measurement substrate + structured failure fields | **DONE** — `t_jfzd1kec`, approved handoff #210, 8/8 criteria, attempt 1, rework 0 |
| Card **2b-1** — positional engine, 7 templates, row sources, worksheet total + currency guard, config/packaging | **CREATED, READY, NOT STARTED** — `t_fm6i0or9`, implementer `impl-slice2b`, reviewer `rev-slice2` |
| Card **2b-2** — enable auto chain as `PdfWorksheetThread` default | **NOT CREATED** — gated on the 2b-1 report meeting the bar + owner approval |
| Real-corpus hand-off (D15) | **PENDING (after the cards)** — owner labels a private corpus per `docs/statement_corpus.md` |
| Slice 3 (local model) | **NOT STARTED** — out of scope; the harness takes a model `RowSource` as another producer |

Board: `cognifinance-bug-remediation` at `http://127.0.0.1:4777` (daemon:
`node C:\Users\Jeremy\Project\Kanban\bin\kanban.js ensure --url http://127.0.0.1:4777`).
Interpreter: `C:\Users\Jeremy\Project\.venv\Scripts\python.exe` (Python 3.14);
`QT_QPA_PLATFORM=offscreen`, `QT_API=pyside6`.

## What was done

### 1. Design and EGM review (complete)

- Design: `docs/designs/measurement_and_positional_extraction.md` — 16-document
  synthetic corpus, 7 templates, 3 cards (2a / 2b-1 / 2b-2), 19 plan items,
  Verification Plan, bar, Risks R1–R16, CUJs 1–11, Decisions D1–D15, NFRs,
  Alternatives A–N.
- Review artifacts in the repo root: `slice2_zoom_out_report.md` (Stage 5),
  `slice2_comprehension_report.md` (Stage 6), `slice2_critic_report.md`
  (Stage 7), `slice2_critic_reaudit_report.md` (Stage 7 re-audit),
  `slice2_intermediate_zoom_out_report.md` (Stage 8),
  `slice2_implementation_readiness_report.md` (Stage 9), dispositions in
  `slice2_stage7_resolution.md`, `slice2_stage7_reaudit_resolution.md`,
  `slice2_stage8_resolution.md`, `slice2_stage9_resolution.md`, close-out in
  `slice2_delivery_report.md`.
- The review changed the design substantially: real throwaway `GeneralLedger`
  per document (no `EvaluationLedger` stub); `statement_total` as a file-level
  check (rows stay `Unverified`, mismatch refuses the file, recompute on every
  edit/drop/un-drop + post guard); 16-document corpus with one-word CIBC
  descriptions and pinned parser-attempted rows; structured failure codes from
  2a; 80-character description cap; seven build-embedded templates; real
  base-currency guard in `lines_for_posting`; three sign rules; run log
  unchanged; three cards with a bar and owner approval.

### 2. Card 2a — DONE (`t_jfzd1kec`, handoff #210, `rev-slice2` approved)

New files:
- `statement_corpus.py` (60,437 B) — corpus schema/validation/digest +
  deterministic reportlab generator of the 16 documents (400 truth rows; 397
  label rows on 14 expected-rows documents; 350-row 10-page doc; jitter;
  scanned rectangle-only page; wrapped/page-turn; repeated header/footer;
  byte-identical generations).
- `statement_eval.py` (67,269 B) — throwaway real `GeneralLedger(str(db),
  "00"*32)` + `set_base_currency` per document in a temp dir; four-pass
  matching; metrics (`recall`, `precision`, `row_accuracy`, `silent_wrong_rows`
  / `silent_wrong_docs` / rate, flagged, abstention ok/unexpected/missing,
  census, oracle, states); structured taxonomy; JSON + Markdown report;
  `bar` block (`pass: null` in 2a); CLI with `PROJECT_ROOT` refusals and
  logger save/restore; Qt-free.
- `docs/statement_corpus.md` (18,975 B) — labelling guide, privacy rules, D15
  hand-off composition and decision record.
- `test/test_statement_corpus.py` (38,977 B), `test/test_statement_eval.py`
  (92,428 B).

Modified:
- `parser_integration.py` — `UnsupportedStatementError(ValueError)` with `.code`
  at the four unsupported sites (messages unchanged); `"code"` on all ten
  `skipped.append` sites.
- `worksheet.py` — `FileRecord.failure_code` appended after `oracle` (success
  `None`; `UnsupportedStatementError` → its code; other exceptions →
  `PARSE_ERROR`); imports `UnsupportedStatementError`.
- `test/test_parser_integration.py` — skipped codes + exception code.
- `Changelog.md` — `[Unreleased]` subsection "Statement measurement harness and
  synthetic corpus".

Evidence (implementer and reviewer runs, identical counts; logs under
`_gate_tmp/`):
- 2a focused command: **378 passed**, exit 0 (`_gate_tmp/slice2a_focused.log`,
  `_gate_tmp/rev_slice2a_confirm_focused.log`).
- Gate 1 `pytest test -q --ignore=test/ui`: **1574 passed, 35 skipped, 4
  subtests**, exit 0 (`_gate_tmp/slice2a_gate1.log`,
  `_gate_tmp/rev_slice2a_confirm_gate1.log`).
- Gate 2 `pytest test/ui -q`: **569 passed**, exit 0
  (`_gate_tmp/slice2a_gate2.log`, `_gate_tmp/rev_slice2a_confirm_gate2.log`).
- Deterministic baseline (asserted in `test_statement_eval.py`, reproduced by
  the CLI): attempted 6, 18 label rows, 15 extracted, 15 paired, 13 correct
  (`recall 0.833`, `precision 1.0`, `row_accuracy 0.722`), `silent_wrong_rows`
  2 / docs 2 (the two wrapped CIBC/Tangerine rows, `DESCRIPTION_TRUNCATED`),
  abstention 2 ok / 8 unexpected / 0 missing, `UNSUPPORTED_FORMAT` 10,
  `MISSED_ROW` 3 cause `UNMATCHED_LINES` on `generic_credit_card_cibc_payee`,
  `oracle_checked` 5 / `oracle_mismatch` 1 (`tangerine_credit_total`),
  census 2 ok / 4 unknown, states `Ready` 6 / `Unverified` 9 / `Cannot post` 0,
  `bar.pass` null, `templates_digest` "".
- CLI evidence under `_gate_tmp/slice2a_cli/` (`report.md`, `report.json`,
  baseline/validate/corpus/refusal outputs; `--write-fixtures` + `--corpus`
  same numbers).
- Reviewer re-ran the full suite on the current tree after approval (no file
  changed since 12:28:08; SHA-256 fingerprints identical) and posted
  confirmation comment #110 on the card.

Scope held: no `statement_templates.py`, `statement_template_data/`,
`positional_extract.py`, `statement_templates`, `statement_total` behaviour,
currency guard, `PdfWorksheetThread` default change, run-log change, ledger
schema change, commit, or design edit by the implementer.

Accepted 2a deviations (reviewer accepted):
`test_worksheet.py` untouched (failure-code cases live in
`test_statement_eval.py`); `row_accuracy_min_doc = 0.0` by definition for the
deterministic baseline (a 0-row attempted document); rows whose only error is
`CURRENCY_MISMATCH` are five-field-correct for `row_accuracy` but wrong for
silent/flagged; Tangerine credit title right-aligned in the fixture; repo guard
excludes transient scratch; tests Qt-free; the implementer's claim expired
mid-work once and was re-claimed.

## What is left to do (in order)

### 1. Commit 2a (user, manual)

No `.git` directory exists in the workspace and the agent made no commits.
Commit the new/modified 2a files from your repo checkout as usual (the three
`_gate_tmp/` logs are scratch and need not be committed; the card references
them). The design and review artifacts are also uncommitted.

### 2. Card 2b-1 — READY, NOT STARTED (`t_fm6i0or9`)

- **Implementer** `impl-slice2b`, **reviewer** `rev-slice2`; depends on
  `t_jfzd1kec` (done); 10 acceptance criteria c1–c10 (two trimmed to the
  board's 500-char limit; full detail in the card description, 9,468 chars).
- Scope: `statement_templates.py` + seven `<id>.json` templates under
  `statement_template_data/shipped/`; `positional_extract.py` with
  `PositionalRowSource` / `TemplateRowSource` / `AutoRowSource`;
  `test_statement_templates.py`, `test_positional_extract.py`,
  `test_auto_row_source.py`, `test_import_rules_base_currency.py`; the 2b-1
  edits to `parser_integration.py` (currency passthrough, DEBUG log),
  `import_rules.py` (base-currency guard), `row_source.py`
  (`producer_name`), `worksheet.py` (total fields, override,
  `recompute_statement_total`, post guard), `import_worksheet_dialog.py`
  (coverage copy, `_apply_total_recompute` on every drop/restore path),
  `config.py` + `packaging/cognifinance.spec` + `packaging/tools/verify_dist.py`,
  `statement_eval.py` (producers, `templates_digest`, bar `state_counts`),
  and the listed test/changelog edits.
- **Not in 2b-1:** the `PdfWorksheetThread` default flip (2b-2), run-log
  changes, ledger schema changes, commits.
- Expected 2b-1 numbers: `template`/`positional` — 14 attempted, 397
  label/extracted/paired/correct, all 1.0, 0 silent-wrong, abstention 2 ok /
  0 unexpected / 0 missing, census 14 ok / 0 unknown / 0 mismatch, oracle 14
  checked / 0 mismatch, `LAYOUT_UNRESOLVED` 1 + `NO_TEXT_LAYER` 1, states
  `Ready` 376 / `Unverified` 18 / `Cannot post` 3; `auto` — same with
  `census_ok` 13 / `census_unknown` 1 and deterministic producers for
  `cibc_credit_clean` and `tangerine_bank_clean`; deterministic baseline
  unchanged; `bar.pass` true; `templates_digest` non-empty.
- Before the engine: run the one-off `pdfplumber.extract_table` probe on
  `generic_bank_columns` and `generic_credit_card_columns` and record the result
  in the `impl-slice2b1` card report.
- Tests: 2b-1 focused command (11 files) + both gates; harness CLI
  `python statement_eval.py --synthetic --producer
  deterministic,template,positional,auto --md <tmpdir>/report.md --json
  <tmpdir>/report.json`; attach the report to the card (not committed);
  `python packaging/tools/verify_dist.py` when a dist is rebuilt.
- Workflow: implementer claims card → heartbeats → implements → focused + both
  gates → `task submit ... --acceptance-all` with test records; reviewer claims
  review (`POST /api/tasks/t_fm6i0or9/review-claim`, body
  `{"actor":"rev-slice2"}`, header `x-kanban-actor: rev-slice2`) → re-runs the
  checks → `task approve ... --verification-all --evidence ... --test ...`.

### 3. Bar report and owner approval (gate for 2b-2)

- After 2b-1 is approved, read the attached harness report: `template`,
  `positional` and `auto` must meet the bar in Verification (silent-wrong 0;
  `row_accuracy_min_doc` 0.95; recall/precision 0.98; abstention 2 ok / 0
  unexpected / 0 missing; `state_counts` `Ready` 376 / `Unverified` 18 /
  `Cannot post` 3; no `CENSUS_MISMATCH`, `ORACLE_MISMATCH`, `CURRENCY_MISMATCH`
  or `PARSE_ERROR`). A `positional` miss blocks 2b-2 even if `auto` passes.
- If the bar is missed: 2b-2 is not written; fix or remove the failing
  template/producer in 2b-1 and re-run the report.
- Owner approval of the report is recorded on the `impl-slice2b2` card.

### 4. Card 2b-2 — default flip (only after the bar + approval)

- Two lines in `pdf_import.py`: import `AutoRowSource` and build it in
  `PdfWorksheetThread.__init__` when `row_source is None` (late-bound
  `parse_statement_to_transactions` lambda); leave `_default_row_source()` and
  `PDFImportThread` untouched.
- Flip the 2b-1 assertion that `PdfWorksheetThread`'s default is the
  deterministic parser; keep the `PDFImportThread` deterministic assertion.
- Add app-default tests; run manual checks CUJ 3–11; `Changelog.md` subsection;
  both gates.

### 5. Real-corpus hand-off (D15), after the cards

- Owner (or delegate) labels at least 20 real statements per
  `docs/statement_corpus.md`, covering CIBC credit card, Tangerine bank and
  Tangerine credit card plus any other bank/layout to be claimed; include at
  least one wrapped description, one credit-card statement with a printed total,
  one multi-page statement and one scanned statement; stored outside the repo.
- `python statement_eval.py --corpus <dir> --validate-corpus`, then
  `--corpus <dir> --md/--json <outside paths>` for all four producers.
- Record the report and decision in `docs/statement_corpus.md`. A miss triggers
  a follow-up card that removes the failing template(s) and/or reverts the 2b-2
  default. This is the step that lifts R1/R2/R15.

### 6. Later (not Slice 2)

- Slice 3: local model row source as another harness producer, measured against
  the same corpus and bar; other Future Improvements are listed in the design.
- Not started: packaging/release work (paused card `t_m6z884au` is still
  `ready`), OCR, FX conversion for imports, credit-card payments/credits.

## Where things live

- Design: `docs/designs/measurement_and_positional_extraction.md`.
- Review artifacts: `slice2_*.md` in the repo root (11 files, all uncommitted).
- 2a code/tests/docs: `statement_corpus.py`, `statement_eval.py`,
  `docs/statement_corpus.md`, `test/test_statement_corpus.py`,
  `test/test_statement_eval.py`; modified `parser_integration.py`,
  `worksheet.py`, `test/test_parser_integration.py`, `Changelog.md`.
- Evidence/scratch: `_gate_tmp/` (`slice2a_*`, `rev_slice2a_*`,
  `slice2a_cli/`); scratch only, not part of the product.
- Board/cards: `t_jfzd1kec` (2a, done), `t_fm6i0or9` (2b-1, ready).
- Hindsight: page `kp-7ca29a334b644d3da01242418a0ac28d`; handoff document
  "Slice 2 handoff — state after 2a (2026-12-21)" ingested in the same bank.

## Taking it to another computer (zip)

The two machines are not connected, so this state is also packaged as
`Slice2_handoff_2026-12-21.zip` in the workspace root (build it from this
summary with the script described below; the zip is self-contained). Contents:

- `README.md` — how to apply the package on the other machine.
- `slice2_handoff_summary.md`, `slice2_delivery_report.md` — state, evidence,
  what is left.
- `design/measurement_and_positional_extraction.md` — the finalised design.
- `review/` — the ten EGM stage/re-audit reports and resolution records.
- `deliverables/files/` — the nine 2a files at their repo-relative paths (five
  new, four modified; `deliverables/MANIFEST.md` lists new/modified, size,
  SHA-256 and source mtime). Copy them over the project root.
- `evidence/` — the focused/gate logs (implementer and reviewer confirmation
  runs), the handoff/approval JSON, and the CLI evidence (`report.md`,
  `report.json`, baseline/validate/corpus/refusal outputs).
- `kanban/` — the two card JSON exports (`t_jfzd1kec` 2a done,
  `t_fm6i0or9` 2b-1 ready) and `recreate_2b1_card.ps1`, because the kanban
  database lives at `%USERPROFILE%\.agent-kanban\kanban.db` on the primary
  machine and the card ids will not exist on a fresh board.

Not included: `_gate_tmp/` scratch beyond the evidence files, the `.venv`, the
kanban database itself, the rest of the repository, generated PDFs (none are
committed) and any private corpus.

## How to resume on the second computer

1. Sync/copy the workspace (the files above) and start the kanban daemon:
   `node C:\Users\Jeremy\Project\Kanban\bin\kanban.js ensure --url http://127.0.0.1:4777`
   then `task show t_fm6i0or9 --url http://127.0.0.1:4777 --board cognifinance-bug-remediation --json`.
2. Read the design's 2b-1 sections (Components 5–11, 13–14; plan items 8–18;
   Tests and seams; Verification).
3. Run the 2a sanity check before starting:
   `$env:TMP="C:\Users\Jeremy\Project\CogniFinance_working\_gate_tmp\s1tmp"; $env:TEMP=$env:TMP; $env:PYTHONPATH="C:\Users\Jeremy\Project\CogniFinance_working\_gate_tmp\compat"; $env:QT_QPA_PLATFORM="offscreen"; $env:QT_API="pyside6"; & "C:\Users\Jeremy\Project\.venv\Scripts\python.exe" -m pytest test/test_statement_corpus.py test/test_statement_eval.py -q`
   and `python statement_eval.py --synthetic` (TMP/TEMP unset; expect the
   baseline numbers above). The TMP/PYTHONPATH workaround is for the DSH
   workspace-write sandbox on Windows (Python 3.14 `0o700` temp dirs); it
   changes no app or test code.
4. Dispatch the 2b-1 implementer on `t_fm6i0or9` (or, if you implement
   yourself, still have `rev-slice2` review and approve); then the reviewer;
   then the bar/approval step; then 2b-2.

## Notes and caveats

- The design was last edited before 2a implementation started (CLI refusal
  wording: the automatic `--synthetic` temp dir is exempt from the in-repo
  refusal because the platform temp may sit inside the workspace; user-supplied
  `--corpus`/`--write-fixtures` inside the repo are refused). Its hash is in
  the table above.
- `_gate_tmp/` contains scratch probes and logs from both cards; do not treat
  them as product files.
- The 2a card's claim expired once mid-work; it was re-claimed; the reviewer
  re-ran the full suite after approval and confirmed identical counts.
- Run logs on the card are `_gate_tmp/` paths; they are not committed. The
  handoff summary, the card JSON and the evidence files are the record.
