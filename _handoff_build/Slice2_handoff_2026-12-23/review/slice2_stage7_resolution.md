# Slice 2 — Stage 7 Resolution Record

**Target:** `docs/designs/measurement_and_positional_extraction.md`
**Findings source:** `slice2_critic_report.md` (design critic ×2, structural,
style) and `slice2_zoom_out_report.md` / `slice2_comprehension_report.md` where
they overlap.
**Action:** findings evaluated; fixes applied to the design; Stage 7 re-audit
follows (`slice2_critic_reaudit_report.md`).

## Disposition of Blockers

| Finding | Disposition | What changed in the design |
|---|---|---|
| B1 `EvaluationLedger` cannot run `prepare_worksheet` (missing `transactions`, `_imported_id_exists`; circular test) | Fixed by removal | D3, Component 2: no stub; a fresh real `GeneralLedger` per document in a temp directory (`GeneralLedger(str(db), "00"*32)` + `set_base_currency(doc.currency)`), removed afterwards; harness exercises the app path; `Already imported`/`Possible match` reported as structurally zero; Alternative J rewritten; test asserts `FileRecord.error is None` with a one-row producer. |
| B2 silent-wrong metric zero by construction (`{"ready","unverified"}` vs `"Ready"`/`"Unverified"`) | Fixed | D4, Component 2: `default_postable` uses the `worksheet.READY`/`UNVERIFIED` constants; title-case states in `state_counts`; tests use a real `Ready`/`Unverified` row, a `Needs a check`/`Cannot post` row and an extra default-postable row. |
| B3 `statement_total` forced into per-row `Ready`; edit/drop/cancel/refusal undefined | Redesigned | D6, Behaviour Deltas, Component 9/10: rows stay `Unverified` (a sum is not per-row proof); mismatch puts every postable row of the file in `Cannot post` (file refused); `{proven} of {n}` form removed; `recompute_statement_total` runs on edit/drop/un-drop and at post time; the sum is over current non-dropped rows; new copy for matched/mismatch; tests for edit/drop/un-drop and a compensating-error producer; `Ready` keeps one meaning (`balance_chain` only); Alternative I rewritten. |
| B4 synthetic corpus cannot support the enablement decision; "explicit selection" has no mechanism; decision stated three ways | Fixed | "What the synthetic corpus can and cannot prove" section; corpus expanded to 15 documents (multi-page, 350-row, jitter/word-split, CIBC-payee decoy, total mismatch, wrapped across page break); one decision rule in Goals + Verification with numbers, owner and artefact; "explicit selection" removed — 2b-2 is written only after the 2b-1 report meets the bar, otherwise the app default stays deterministic; real-corpus decision rule stated; Alternative N; test with a compensating-error producer. |
| B5 auto chain falls back only on exception; non-raising zero-row/shortfall results stop it | Fixed | D7, Component 6/8, Behaviour Deltas: deterministic accepted only when it raises nothing, returns ≥1 row, `skipped_lines` empty, and (when reported) no shortfall; otherwise template → positional → abstain; tests for CIBC-payee decoy, scan with bank preselected, Tangerine-preselected ISO statement, wrapped CIBC/Tangerine escalation. |
| B6 label conventions collide with parsers (year-less CIBC dates wall-clock; credit-card sign) | Fixed | D8, Component 2: year-less CIBC labels are `MM-DD` and compared by month-day (no seam, no wall-clock dependence); bank amounts signed, credit-card charges positive (`tx["amount"]` convention) with `direction`/`contra_account` labelled and compared; `statement_currency` compared; compensating-error and posting-effect tests. |
| B7 shipped templates cannot reach the frozen app; no governance; module/dir name collision | Fixed | D9, Components 5/12, NFR/rollback: data dir renamed `statement_template_data/shipped/`; `config.SHIPPED_STATEMENT_TEMPLATES_DIR` (`sys._MEIPASS` in frozen); `datas` entry in `packaging/cognifinance.spec`; `verify_dist.py` six-file count + JSON parse check; load validates and degrades to `[]` with a warning; build-embedded read-only tier (no user dir); Alternative/risk R9. |

## Disposition of Majors

| Finding | Disposition | What changed |
|---|---|---|
| M1 missing sections (Risks, CUJs, Decisions, NFR, Additional Resources, Future Improvements); unlinked "brief"; owner attribution | Fixed | Added all sections; the brief, `AGENTS.md`, Slice 1 design and code are named in Additional Resources; Alternative B no longer attributes a maintainer decision; Alternative C corrected (earlier failure was per-bank regex, not declarative templates); section order follows the sibling. |
| M2 taxonomy from error prose; `headerless_ambiguous` contradiction | Fixed | D5, Components 6/7/9/15: `UnsupportedStatementError.code`, `FileRecord.failure_code`, skipped-line `{"code"}`, `cause` from structured fields; `template` no-match and `headerless_ambiguous` are `LAYOUT_UNRESOLVED`; no message-substring mapping; tests assert codes. |
| M3 baseline outcomes wrong (wrapped rows truncated, not missed) | Fixed | Baseline table in Verification: `DESCRIPTION_TRUNCATED` ×2 (silent, default-postable), `MISSED_ROW` ×4 with `UNMATCHED_LINES` on the CIBC-payee document, `UNSUPPORTED_FORMAT` ×10, `abstention_unexpected` 8; tests assert the exact numbers. |
| M4 recall/precision count wrong pairs; abstentions in denominator; zero denominators | Fixed | D4, Component 2: pairing metrics vs `row_accuracy` (all five fields correct); abstention scored against `expected_outcome`; `abstention_ok`/`abstention_unexpected`/`abstention_missing`; zero denominators → `null`; bar uses `row_accuracy`, `silent_wrong_rows`, abstention counts and codes. |
| M5 wrong account/direction posting invisible | Fixed | D8, Component 2: labels carry `direction` and `contra_account`; compared per pair; `DIRECTION_MISMATCH`/`CONTRA_MISMATCH`; `correct` requires them. |
| M6 producer identity not recorded; Decision 17 reconciliation | Fixed | D11, Components 9/11/13: `FileRecord.producer`, `FileRecord.failure_code`, run-log `SCHEMA_VERSION = 2` with `files[*]["producer"]`; tests updated; Slice 1 Decision 17 reconciled (the run log is a field record; the harness measures through the same code path, not by reading the log). |
| M7 multi-page and real scale not designed/measured | Fixed | Corpus: `generic_bank_multipage` (3 pages, repeated header, continuation after page break), `generic_bank_large` (10 pages, 350 rows); continuation joins bounded by next row start/boilerplate; headers recognised per page; latency/peak memory budget stated (R13, NFR); p50/p95 removed in favour of total/median/max/large-doc. |
| M8 `default_outflow` sign guessing | Fixed | Removed `default_outflow`; sign rules are `balance_chain`, `debit_credit`, `cr_dr`, `credit_card_charges`; no sign source → abstain (`LAYOUT_UNRESOLVED`); credit rows on credit-card layouts → `UNSUPPORTED_CREDIT_ROW` shortfall. |
| M9 privacy / logs / digest | Fixed | D12, NFR, R8: in-repo non-synthetic corpus/report paths refused; `--show-examples` off by default; rule-engine log line DEBUG, harness logger WARNING; labels/digest sensitivity stated; repo guard test; docs guide updated. |
| M10 multi-currency `CAD` hardcoding | Fixed | D13, Components 6/7, R7: raw rows carry `statement_currency` from template/layout (default CAD); `raw_rows_to_import_lines` honours it; EUR fixture runs with a EUR-based throwaway ledger and asserts `statement_currency="EUR"`; no FX conversion added; existing `lines_for_posting` refusal applies. |
| M11 census self-reported yet reuses independent-oracle fields | Fixed | Component 6 + R6: candidate predicate defined independently of date/amount parsing; unparseable rows are candidates/shortfall; residual blindness stated; CIBC reports no count (`census_unknown`); the label count is the only independent check; production row count is the producer's candidate count. |
| M12 baseline not durable; digest ignores templates/engine | Fixed | Report header: corpus digest, `templates_digest`, tool versions, evaluator version; baseline asserted in `test_statement_eval.py`; card attaches the report; real-corpus rule; `templates_digest` in the comparison key. |
| M13 2b bundles additive code with default/trust changes | Fixed | D10: 2a → 2b-1 (engine, templates, row sources, structured failure fields, worksheet total check, run-log producer; app default unchanged) → 2b-2 (one-line default flip in `pdf_import.py`), gated on the 2b-1 report and the bar. |
| M14 bar field names/mechanisms | Fixed | Verification bar uses `silent_wrong_rows`, `row_accuracy`, `recall`, `precision`, abstention counts and codes; per-document records include `producer`; the negative branch is "2b-2 not written"; no in-app selection. |
| M15 copy strings | Fixed | Component 14: one canonical user-visible string per case; internal strings marked; "No extractable text…" replaced with a plain message naming the consequence; `none` sentence changed to "No independent balance check; rows are postable but unverified."; statement-total copy defined for matched/mismatch only; per-file clauses lowercase. |
| M16 `cr_dr_bank` ambiguity; template code; signatures; ledger stub message; `RowSource` transport | Fixed | `cr_dr_bank` defined as `Date | Description | Amount` with CR/DR and no balance; `headerless_ambiguous` → `LAYOUT_UNRESOLVED` for template/positional; `extract_statement(pdf_path, ledger, template=None)` everywhere; stub removed; `RowSource` return and diagnostics schema stated; `FileRecord` fields listed. |
| M17 `oracle` overload / label oracle / `rows_expected` vs `rows_on_document` | Fixed | D8/Component 2: `oracle` defined as the file's validation check; label `oracle` vs reported oracle compared → `ORACLE_MISMATCH`; manifest `truth_rows`; labels `expected_candidates`; `census` status ok/mismatch/unknown. |
| M18 fixture materialisation; Alternative H; `invariant` version | Fixed | D2, Component 2: synthetic generated into a temp dir; never committed; `--write-fixtures` writes only when asked; Alternative H rewritten; reportlab 5.0.1/`pdfplumber` 0.11.10 named; determinism depends on the pinned reportlab (R12/NFR). |

## Disposition of Nits

- Casing, unreachable states, "clean" undefined, eight vs ten, `OTHER` in the
  closed list, "oracle" definition, "headline" register, evaluative phrases,
  "refusal" vs abstention, repeated earlier-failure argument, section order,
  internal strings, `--producer` syntax, `CorpusDocument` fields, `tx` access,
  `Template` shape, "text sample"/"header-like line", `account_type` heuristic,
  wrap/overflow rules, `rows_expected` vs `rows_on_document`, cause list,
  `cibc_credit_*` oracle, unlinked attribution, precedent wording: all applied
  in the revision. The synthetic corpus count is fifteen everywhere; "clean"
  is not used as a bar term (the bar names documents and states explicitly);
  `rows_on_document`/`expected_candidates` are distinct names; `cr_dr`,
  `european` and credit-card layouts state their exact headers.

## Remaining acknowledged limits (not fixed, recorded in Risks)

- R1/R2: synthetic corpus is a regression gate; real-statement generalisation
  is unproven until the private corpus is labelled and measured.
- R3: a whole-file total proves only the sum; credit cards have no per-row
  oracle; compensating errors are counted as silent-wrong but not prevented.
- R4: credit-card credits/payments unsupported; row skipped as a shortfall.
- R5/R6: geometry and candidate-count heuristics have blind spots; they produce
  abstention or shortfall, not silent posting.
- R7: no FX conversion; foreign statements refused by existing message.
- R9: bundled templates are tamperable by a user with write access to the
  install directory.
- R13: latency/memory measured on synthetic documents only.

## Re-audit

Stage 7 re-audit (one permitted) runs on the revised document; its report is
`slice2_critic_reaudit_report.md`. Any new blocker is resolved before Stage 8.
