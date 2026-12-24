# Slice 2 — Design Delivery Report

**Design:** `docs/designs/measurement_and_positional_extraction.md`
**Title:** Statement Measurement and Positional Extraction (Local-AI Slice 2)
**Review flow:** EGM `/egm-review` (interactive), Stages 5–9, 2026-12-21.
**Status:** Finalised after EGM review; 2a implemented and approved; 2b-1 card
ready (not started); 2b-2 not created. Current state and the resume steps are
in `slice2_handoff_summary.md`.

## What was delivered

A review-ready design for Slice 2 of the local-AI plan, covering:

- **2a — measurement substrate:** versioned corpus contract (`manifest.json`,
  `documents/*.pdf`, `labels/*.json`), labelling guide (`docs/statement_corpus.md`),
  deterministic reportlab synthetic corpus of sixteen documents (400 truth rows;
  397 label rows on fourteen expected-rows documents), evaluation harness
  (`statement_eval.py`) running every `RowSource` through the real
  `prepare_worksheet` with a throwaway real `GeneralLedger` per document, closed
  failure taxonomy with structured codes, baseline numbers for the current
  CIBC/Tangerine parsers, and a `bar` block that evaluates the enablement bar.
- **2b-1 — positional extraction, templates, chain, worksheet total and currency
  checks:** positional engine over pdfplumber word coordinates; seven
  declarative templates; `PositionalRowSource`, `TemplateRowSource`,
  `AutoRowSource`; structured failure fields (`UnsupportedStatementError.code`,
  ten skipped-line codes, `FileRecord.failure_code` — delivered in 2a because
  the baseline needs them); `statement_total` as a file-level check with
  mismatch refusal, recompute on every edit/drop/un-drop and a post-time guard;
  base-currency guard in `lines_for_posting`; template delivery via
  `config.SHIPPED_STATEMENT_TEMPLATES_DIR`, spec `datas`, and `verify_dist.py`.
  The app's default producer is unchanged.
- **2b-2 — enablement (gated):** the two-line default change in
  `PdfWorksheetThread.__init__`, written only after the owner approves a 2b-1
  report that meets the bar (a `positional` miss blocks it even if `auto`
  passes).

No model, no OCR, no new dependency (reportlab 5.0.1 and pdfplumber 0.11.10 are
already pinned), no ledger schema change, no run-log change, no auto-posting.

## Review record

| Stage | Artifact | Verdict at review time | Findings | Disposition |
|---|---|---|---|---|
| 5 — Initial Zoom Out | `slice2_zoom_out_report.md` | root problem and 2a-first order right; four 2b claims ahead of evidence | 4 blockers, 4 majors, 6 nits | resolved in the Stage 7 revision (`slice2_stage7_resolution.md`) |
| 6 — Comprehension | `slice2_comprehension_report.md` | not self-contained | 2 blockers, 16 majors, 13 nits | resolved in the Stage 7 revision |
| 7 — Critic | `slice2_critic_report.md` | not ready | 7 blockers, 18 majors, nits (3 reviewers) | resolved (`slice2_stage7_resolution.md`) |
| 7 re-audit | `slice2_critic_reaudit_report.md` | not ready; substrate confirmed resolved | 1 blocker, 9 majors, nits (3 reviewers) | resolved (`slice2_stage7_reaudit_resolution.md`) |
| 8 — Intermediate Zoom Out | `slice2_intermediate_zoom_out_report.md` | architecture holds; engine rules and numbers needed correction | 2 blockers, 7 majors, 10 nits | resolved (`slice2_stage8_resolution.md`) |
| 9 — Implementation Readiness | `slice2_implementation_readiness_report.md` | not ready at review time; numbers and chain traced correct | 1–2 blockers, 6–8 majors, nits (3 reviewers) | resolved (`slice2_stage9_resolution.md`) |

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
- Auto-chain acceptance rule: deterministic accepted only when ≥1 row, no
  skipped lines, no shortfall/over-count; template → positional → abstain.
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

## Known limits recorded in the design (R1–R16)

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

## Implementation status (updated 2026-12-21)

- **2a — done.** Card `t_jfzd1kec` on `cognifinance-bug-remediation` is `done`
  (attempt 1, rework 0, approval handoff #210, 8/8 criteria; implementer
  `impl-slice2a`, reviewer `rev-slice2`). Delivered `statement_corpus.py`,
  `statement_eval.py`, `docs/statement_corpus.md`,
  `test/test_statement_corpus.py`, `test/test_statement_eval.py`, plus the 2a
  edits to `parser_integration.py`, `worksheet.py`,
  `test/test_parser_integration.py` and `Changelog.md`.
  Evidence: 2a focused **378 passed**; Gate 1 **1574 passed / 35 skipped / 4
  subtests**; Gate 2 **569 passed**; deterministic baseline asserted and
  reproduced by the CLI (attempted 6, 18 label rows, 15 extracted/paired, 13
  correct, 2 silent-wrong, `UNSUPPORTED_FORMAT` 10, `MISSED_ROW` 3
  `UNMATCHED_LINES`, `ORACLE_MISMATCH` 1, census 2 ok / 4 unknown, states
  `Ready` 6 / `Unverified` 9). The reviewer re-ran the full suite on the
  current tree after approval and posted confirmation comment #110.
- **2b-1 — created, ready, not started.** Card `t_fm6i0or9` (implementer
  `impl-slice2b`, reviewer `rev-slice2`, 10 acceptance criteria, depends on
  `t_jfzd1kec`). Scope: positional engine, seven templates, row sources,
  worksheet `statement_total` + base-currency guard, config/packaging, tests;
  the app default stays deterministic in 2b-1.
- **2b-2 — not created.** The two-line `PdfWorksheetThread.__init__` default
  change is written only after the owner approves a 2b-1 report that meets the
  bar.
- **Real-corpus hand-off (D15) — pending** after the cards.
- No commits were made by the agent; the user commits manually. Full file
  inventory, evidence paths and resume instructions: `slice2_handoff_summary.md`.

## Next steps

1. Commit the 2a changes and the design/review artifacts (user, manual).
2. When ready, start 2b-1 on `t_fm6i0or9`: implementer `impl-slice2b`, then
   reviewer `rev-slice2`.
3. After 2b-1 approval, check the attached harness report against the bar and
   record the owner's approval on the `impl-slice2b2` card.
4. Only then create and implement 2b-2 (`PdfWorksheetThread` default flip,
   app-default tests, manual checks CUJ 3–11, changelog, both gates).
5. After the three cards: the real-corpus hand-off (D15) and the first
   post-slice measurement.
