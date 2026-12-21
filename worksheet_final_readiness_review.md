# Final Independent Readiness Review — Record

**Design:** `docs/designs/prewrite_import_worksheet.md`
**Reviewer:** fresh-context `egm-implementation-readiness` personas (read-only
EGM reviewer runs), dispatched after the delivery-gate `doublecheck_report`
challenged the delivery.
**Purpose:** give the final revision an independent verdict on record.

## Review 1 — final 2008-line revision (before item 6 was aligned)

**Verdict: NOT READY** — one blocker, mechanical.

- **Blocker:** Detailed Implementation Plan item 6 still used undefined names in
  three `import_manager` methods (`_on_pdf_posted` referenced unbound `data`;
  `_on_pdf_worksheet_ready` used undefined `action_keys`; `_on_pdf_finished` had
  no local `data`/`post` bindings) while Components 6 had already been corrected.
  The reviewer wrote: "the plan half is the implementation contract for
  `import_manager.py`, so the self-contradiction on signatures that the gate
  declared blocking is still live."
- **Confirmed fixed:** `merge_summaries` sums `accepted`; `build_run_record`
  `merged` = successful merges; Decision 3 opening/closing-balance exclusion;
  literal `"Review {d} possible duplicates"`; session data/post binding in
  Components 6.
- **Verified against the repository:** the eleven pinned suites
  (`test_pdf_import_rejections`, `test_p1_import_correctness` incl. `exc_info`,
  `test_import_identity_hardening` incl. `file_key`, `test_pdf_import_ids`
  incl. `len(learning) == 2`, `test_row_source`, `test_p1_7_concurrency_hardening`
  30-row cancel, `test_pdf_merge_dedup`, `test_pdf_rejection_detail`,
  `test_parser_integration`, `test_parsers`, `test_core_finance`), plus
  `test_version`, `test_code_shape_guards` and `test_p4_display_money`.
- **Residual nits** (all applied): unused manager imports
  (`postable_keys`/`primary_action`), `pdf_import` import lines and
  `worksheet → import_rules` direction, `prepare_worksheet`'s `row_source.parse`
  call, coverage `{n}` definition, `row_signed_amount`/`row_account_label`
  contract, `shutdown()` return value, `(None, [])` handling, `QMessageBox`
  attribution, phasing/checkpoint statement, CUJ 4 fixture-driven note,
  `PDFImportThread` `check_duplicates`/`auto_skip_*` fate, duplicated name.

## Fix applied

Detailed Implementation Plan item 6 was made identical to Components 6:
`action, action_keys = dialog.action()`; `_on_pdf_posted` calls
`_on_pdf_finished(post.imported, build_review_dict(session["data"], post))`;
`_on_pdf_finished(imported_count, review)` binds `data = session["data"]` and
`post = session["post"]`; the second worker's `canceled`/`finished_signal`/
`error_signal` connections are stated; a `None` action is treated as rejected;
`shutdown()` returns `True` after rejecting. Plus the nits listed above.

## Review 2 — 2051/2053-line revision (focused confirmation)

**Verdict: READY — no blockers.**

- Item 6 now matches Components 6 on all six seams: `action, action_keys =
  dialog.action()`; `_on_pdf_posted` uses `session["data"]`;
  `_on_pdf_finished(imported_count, review)` binds the locals; the second-worker
  signal connections; `None`-action handling; `shutdown()` returning `True`
  after rejecting.
- The five delivery-gate corrections are present and consistent:
  `merge_summaries` sums `accepted`; `build_run_record` `merged` is the
  successful-merge count; Decision 3 excludes opening/closing-balance lines;
  the literal `"Review {d} possible duplicates"` template is used in Behaviour
  Deltas and the flow diagram; the session data/post bindings hold.
- No remaining `data`/`post`/`action_keys` reference in item 6 without a binding;
  no new contradiction introduced.
- **Residual nits** (recorded, not blocking): phasing bullet overlap (fixed after
  the review), `QMessageBox.information` attribution over-wide (fixed), the
  `worksheet_posted` prose name (replaced with `base.imported +
  declined.imported`), `(None, [])` not in the item-17 case list (added as a
  manager-branch test), `shutdown()` return not pinned by a test (added as an
  assertion), `session`/`confirmations` prose shorthand (defined in Components
  6), `{n}` shared by verdict and coverage with separate definitions (accepted).

## Review 3 — exact delivered bytes, 2058 lines

After Review 2 the lead made five small edits (to 2058 lines). A third fresh
focused reviewer was dispatched on the exact delivered file:

- **Identity:** 2058 lines, SHA-256
  `6ADBDF7C48335D058D38773ADFB92139DDAD9772AF9B79ECDB31A01EA5D969A3`, mtime
  2026-12-21 09:07:56. The read-only reviewer confirmed the 2058-line count and
  the five edits; it could not compute the SHA-256 itself (its toolset has no
  shell/hash tool), so the digest is the lead-computed value quoted in the
  dispatch. A later delivery-gate verifier with shell access independently
  confirmed the recorded digest matches the delivered file; the reviewer's
  verdict is therefore tied to the exact delivered bytes by line count, edit
  content and that hash.
- **Verdict: READY — no blockers for these bytes.**
- **Five post-verdict edits confirmed present and consistent:** Decision 14
  `posted` = `base.imported + declined.imported` (and `post.imported` for one
  worker); the phasing/checkpoint bullet (items 1–7, checkpoint after item 6
  including the item-18 `test_p1_7` patch-target update, then items 13–18 and
  docs/config 8–12); `QMessageBox.information` attribution (only
  `test_import_identity_hardening.py` pins the no-review branch;
  `test_p1_import_correctness.py` is the OFX path); Components 6 shorthand
  (`session` = `self._pdf_session`; `confirmations`/`rejections` = the
  `SuggestedMatchesDialog` getters); `shutdown()` returning `True` after
  rejecting and a `None` action treated as rejected.
- **No new blockers or contradictions**; the reviewer also corroborated the
  item-6/Components bindings against the in-flight `import_manager.py` and
  `test_import_manager_pdf_worksheet.py`.
- **Residual nits (accepted, no design decision):** phasing puts items 8–9
  (`config.py`, conftest) after the checkpoint while the item-18 `test_p1_7`
  additions touch the log path (in practice the files are already in place; a
  strict implementation should do items 8–9 with the checkpoint); "items 1–7
  first … after item 6" is loose; `confirmations` is first used in Components 3
  before the shorthand note; item 17/item 18 both cover the dialog-open
  shutdown; `cancelled_at_dialog` for a `None` action holds when rows exist.

## Result

The exact delivered revision (2058 lines, SHA-256
`6ADBDF7C48335D058D38773ADFB92139DDAD9772AF9B79ECDB31A01EA5D969A3`) carries an
independent readiness verdict of **READY — no blockers** (Review 3); the
pre-verdict 2051/2053-line revision was READY (Review 2), and the 2008-line
revision was NOT READY on item 6 (Review 1). The design header and
`worksheet_review_summary.md` record this. The remaining work is the in-flight
implementation on card `t_32bd8cfq`, verified on that card.
