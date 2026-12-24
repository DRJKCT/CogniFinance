# Slice 2 â€” Design Delivery Report

**Design:** `docs/designs/measurement_and_positional_extraction.md`
**Title:** Statement Measurement and Positional Extraction (Local-AI Slice 2)
**Review flow:** EGM `/egm-review` (interactive), Stages 5â€“9, 2026-12-21.
**Status:** Finalised after EGM review; 2a, 2b-1 and 2b-2 implemented, reviewed and approved (2026-12-23). Owner manual checks, commit and the real-corpus hand-off remain. Current state, evidence and resume steps: `slice2_handoff_summary.md`.
## What was delivered

A review-ready design for Slice 2 of the local-AI plan, covering:

- **2a â€” measurement substrate:** versioned corpus contract (`manifest.json`,
  `documents/*.pdf`, `labels/*.json`), labelling guide (`docs/statement_corpus.md`),
  deterministic reportlab synthetic corpus of sixteen documents (400 truth rows;
  397 label rows on fourteen expected-rows documents), evaluation harness
  (`statement_eval.py`) running every `RowSource` through the real
  `prepare_worksheet` with a throwaway real `GeneralLedger` per document, closed
  failure taxonomy with structured codes, baseline numbers for the current
  CIBC/Tangerine parsers, and a `bar` block that evaluates the enablement bar.
- **2b-1 â€” positional extraction, templates, chain, worksheet total and currency
  checks:** positional engine over pdfplumber word coordinates; seven
  declarative templates; `PositionalRowSource`, `TemplateRowSource`,
  `AutoRowSource`; structured failure fields (`UnsupportedStatementError.code`,
  ten skipped-line codes, `FileRecord.failure_code` â€” delivered in 2a because
  the baseline needs them); `statement_total` as a file-level check with
  mismatch refusal, recompute on every edit/drop/un-drop and a post-time guard;
  base-currency guard in `lines_for_posting`; template delivery via
  `config.SHIPPED_STATEMENT_TEMPLATES_DIR`, spec `datas`, and `verify_dist.py`.
  The app's default producer is unchanged.
- **2b-2 â€” enablement (gated):** the two-line default change in
  `PdfWorksheetThread.__init__`, written only after the owner approves a 2b-1
  report that meets the bar (a `positional` miss blocks it even if `auto`
  passes).

No model, no OCR, no new dependency (reportlab 5.0.1 and pdfplumber 0.11.10 are
already pinned), no ledger schema change, no run-log change, no auto-posting.

## Review record

| Stage | Artifact | Verdict at review time | Findings | Disposition |
|---|---|---|---|---|
| 5 â€” Initial Zoom Out | `slice2_zoom_out_report.md` | root problem and 2a-first order right; four 2b claims ahead of evidence | 4 blockers, 4 majors, 6 nits | resolved in the Stage 7 revision (`slice2_stage7_resolution.md`) |
| 6 â€” Comprehension | `slice2_comprehension_report.md` | not self-contained | 2 blockers, 16 majors, 13 nits | resolved in the Stage 7 revision |
| 7 â€” Critic | `slice2_critic_report.md` | not ready | 7 blockers, 18 majors, nits (3 reviewers) | resolved (`slice2_stage7_resolution.md`) |
| 7 re-audit | `slice2_critic_reaudit_report.md` | not ready; substrate confirmed resolved | 1 blocker, 9 majors, nits (3 reviewers) | resolved (`slice2_stage7_reaudit_resolution.md`) |
| 8 â€” Intermediate Zoom Out | `slice2_intermediate_zoom_out_report.md` | architecture holds; engine rules and numbers needed correction | 2 blockers, 7 majors, 10 nits | resolved (`slice2_stage8_resolution.md`) |
| 9 â€” Implementation Readiness | `slice2_implementation_readiness_report.md` | not ready at review time; numbers and chain traced correct | 1â€“2 blockers, 6â€“8 majors, nits (3 reviewers) | resolved (`slice2_stage9_resolution.md`) |

Final design: 1,218 lines, 16 synthetic documents, 7 templates, 19 plan items
across 3 cards (2a, 2b-1, 2b-2).

## Key changes forced by review (summary)

- Real throwaway `GeneralLedger` per document instead of an in-memory stub.
- `statement_total` is a file-level check: rows stay `Unverified`, a mismatch
  refuses the file (`Cannot post`), recompute on every mutation, post-time guard;
  `Ready` keeps one meaning (balance chain).
- Synthetic corpus expanded from 10 to 16 documents (multi-page, 350-row,
  jitter, CIBC-payee decoy, total mismatch, Tangerine credit-card total);
  one-word CIBC descriptions; pinned parser-attempted row texts; 80-character
  description cap stated.
- Structured failure taxonomy: exception code, `FileRecord.failure_code`,
  skipped-line codes, causes; no message-substring classification.
- Auto-chain acceptance rule: deterministic accepted only when â‰¥1 row, no
  skipped lines, no shortfall/over-count; template â†’ positional â†’ abstain.
- Currency: `statement_currency` per row, positional currency markers, real
  base-currency guard in `lines_for_posting`; `$`-only US statements default to
  CAD (recorded limit).
- Templates: build-embedded read-only data under `statement_template_data/shipped`,
  `config` resolution, spec `datas`, `verify_dist` seven-name/JSON check;
  `header.forbidden` detected through the default vocabulary.
- Three sign rules only (`balance_chain`, `cr_dr`, `credit_card_charges`);
  no `debit_credit`, no `default_outflow`, no `locale_order`.
- Run-log v2 dropped (no consumer); `FileRecord.producer` in the report.
- Three cards by risk; bar with `state_counts`; real-corpus hand-off and owner
  acceptance recorded as D15.

## Known limits recorded in the design (R1â€“R16)

Synthetic validity (R1/R2/R15); whole-file sum weakness and no per-row check for
credit cards (R3); credit-card credits unsupported (R4); layout/join limits and
no OCR (R5); heuristic candidate count (R6); currency: no FX conversion and
`$`-only US statements default to CAD (R7); privacy limits (R8); bundle
tamperability (R9); escalation changes for CIBC/Tangerine with odd skipped lines
and the Tangerine credit-card continuation gap (R10); ambiguous totals (R11);
baseline drift / reportlab pin (R12); synthetic-only performance (R13);
`statement_total` changes Slice 1 behaviour (R14); 80-character description cap
(R16).

## Verification state

The review was of the design only; no application code, tests or CLI were run
for Slice 2. The plan's Verification Plan names the exact focused commands,
both gates, the bar numbers, the CAD-ledger currency check, the real-corpus
hand-off and the rollback. The design's expected numbers were independently
re-derived by three Stage 9 reviewers and checked against the current parser
code.

## Implementation status (final, 2026-12-23)

- **2a — done.** Card `t_jfzd1kec` on `cognifinance-bug-remediation` is `done`
  (attempt 1, rework 0, approval handoff #210, 8/8 criteria; implementer
  `impl-slice2a`, reviewer `rev-slice2`). Delivered `statement_corpus.py`,
  `statement_eval.py`, `docs/statement_corpus.md`,
  `test/test_statement_corpus.py`, `test/test_statement_eval.py`, plus the 2a
  edits to `parser_integration.py`, `worksheet.py`,
  `test/test_parser_integration.py` and `Changelog.md`.
  Evidence: 2a focused **378 passed**; Gate 1 **1574 passed / 35 skipped / 4
  subtests**; Gate 2 **569 passed**; deterministic baseline asserted and
  reproduced by the CLI. Post-approval confirmation comment #110.
- **2b-1 — done and approved.** Card `t_fm6i0or9` is `done` (attempt 1, rework
  0, approval handoff #212, 10/10 criteria; implementer `impl-slice2b`,
  reviewer `rev-slice2`). Delivered `statement_templates.py` + seven templates
  under `statement_template_data/shipped/`, `positional_extract.py`, row
  sources, worksheet `statement_total` + base-currency guard, config/packaging
  and `verify_dist`, harness producers/`templates_digest`/`bar` block, tests and
  changelog. Evidence: 2b-1 focused **673 passed**; Gate 1 **1920 passed / 35
  skipped / 4 subtests**; Gate 2 **569 passed**; harness `Bar: pass=true` —
  `template`/`positional`/`auto` 397/397 correct, 0 silent-wrong, 2 abstentions,
  states `Ready` 376 / `Unverified` 18 / `Cannot post` 3, `auto` census 13 ok /
  1 unknown; deterministic baseline unchanged; CAD-ledger EUR check passed;
  `extract_table` probe returned `None` on both borderless generic layouts so
  the positional engine was built per design. Post-approval confirmation
  comment #112.
- **2b-2 — done and approved.** Card `t_ksa0u1st` is `done` (attempt 1, rework
  0, approval handoff #214, 6/6 criteria; implementer `impl-slice2b2`,
  reviewer `rev-slice2`). `pdf_import.py` two-line default flip
  (`PdfWorksheetThread.__init__` builds `AutoRowSource`; `_default_row_source()`
  and `PDFImportThread` untouched), `test_auto_row_source.py` assertion flip +
  11 app-default tests, `Changelog.md`. Evidence: red 11 failed / 45 passed →
  green 56 passed; 2b-2 focused **136 passed**; Gate 1 **1931 passed / 35
  skipped / 4 subtests**; Gate 2 **569 passed**; CUJ 10 harness
  `Bar: pass=true`. CUJ 3–9 and 11 are automated; the 900×600 visual pass,
  manual re-import UI behaviour and manual CUJ 3–11 walkthrough are pending
  owner checks. Post-approval confirmation comment #113.
- **Owner manual checks — pending** (see `slice2_handoff_summary.md`): 900×600
  visual copy pass for CUJ 4/5; manual re-import UI; manual CUJ 3–11 walkthrough.
- **Commit — owner.** The workspace `.git` is an empty stub; the agent made no
  commits. Commit from your repo checkout.
- **Real-corpus hand-off (D15) — pending.** Owner labels ≥20 real statements
  per `docs/statement_corpus.md`, runs `--validate-corpus` then `--corpus` for
  all four producers, records the report/decision; a miss triggers a follow-up
  card. This is the step that lifts R1/R2/R15.
- **Full inventory, evidence and resume steps:** `slice2_handoff_summary.md`.
  Refreshed portable package: `Slice2_handoff_2026-12-23.zip`.

## Next steps

1. Owner manual checks: 900×600 visual copy pass for CUJ 4/5; manual re-import
   UI behaviour; manual CUJ 3–11 walkthrough in the real app.
2. Commit the Slice 2 deliverable files and the design/review artifacts.
3. Real-corpus hand-off (D15): label a private corpus per
   `docs/statement_corpus.md`, validate, run `--corpus`, record report/decision;
   a miss triggers a follow-up card removing failing template(s) and/or
   reverting the 2b-2 default.
4. Slice 3: local model `RowSource` as another harness producer, measured
   against the same corpus and bar.
