# Stage 7 — Resolution Report

**Target:** `docs/designs/simple_review_queue.md`
**Findings:** `critic_report.md` (design, structural, style)
**Decision:** apply the fixes below to the design, then continue the review.

## Fixes applied

| Finding | Resolution |
|---|---|
| B1 queue includes voided originals/reversals and cannot empty | Add one eligibility predicate `is_reviewable(tx)` and `count_reviewable(ledger)` in `money_data.py`: unreconciled, not voided, not a reversal, not period-locked, and not a pending mobile row. The screen, Money card and tests all read these. CUJ 4 now asserts the queue shrinks after a void. |
| B2 `reconciled` means cleared, not “confirmed” | Accept the overload in writing: the design states that marking updates the cleared balance, removes the row from Pro reconciliation candidates, and has no period lock. It adds a before/after disclosure on marks and a session Undo that calls `mark_reconciled(tx_id, False)`. The prior `reconcile_tab.py:79-84` decision is cited and the deliberate exception is argued. |
| B3 marking a phone-scan row breaks the mobile merge | Pending `android_` rows are excluded from the review queue in this slice; they stay on Mobile Sync until merged. The design states that a merged row arrives reconciled, so it never enters the queue. |
| B4 future import/model claim unsupported | Overview reframed: this is a post-write cleanup queue. A pre-write import worksheet is named as a separate future surface; the queue is not called a prerequisite for it. |
| B5 registration fails green tests | Drop the `TAB_MODE_REGISTRY` edit. Insert the sidebar entry after Mobile Sync, leaving the first seven labels unchanged. Enumerate `test_shell_config.py`, `test_settings_cross_mode.py` and `test_app_smoke.py` as tests to update rather than claiming the gates are untouched. |
| B6 first open is the whole ledger | Add a capped list (default 50, “Showing X of Y”, show more), a first-run notice, and a “mark all shown” action that discloses the count. |
| B7 period-locked rows unhandled | Exclude locked rows from the queue, count them, and show a notice naming the Pro reopen path. Catch `PeriodLockedError` in mark, edit and void paths. |
| M1 duplicate row model | Delete `review_data.py`; reuse `money_data.build_money_data` with `reviewable_only=True` and `TxRowData` (which already carries `locked` and `edit_kind`). |
| M2 three counts | Header and Money card both use `count_reviewable`; the Overview “unreconciled” count is documented as a different concept and not reused. |
| M3 bulk recurring scan cost | Cap bulk mark to the shown page (50) and state the cost honestly; a batched ledger API is a future improvement if measurement shows a stall. |
| M4 loading/error theatre | Drop the loading state; specify read failure and per-row action outcomes (ok, refused with message, raised) separately. |
| M5 source string sniffing | Drop `source` from the queue; it has no consumer. Producer identity is out of scope. |
| M6 missing reasons/provenance | State that provenance and reasons are out of scope for this post-write slice; the pre-write worksheet is where they belong. |
| M7 no undo / no disclosure | Add the session Undo and the before/after count disclosure. |
| M8 repeated lists / “audit-friendly” | Reduce the reconciliation control list to one place; replace the slogan with the property (the reversing entry stays in the hash chain). |
| M9 no Risks & Limits | Add a Risks & Limits section covering cleared-balance overload, count differences, mobile rows, locked rows and bulk cost. |

## Deliberately contested

- **“Reuse the reconciliation matcher”** from the brief: contested for this slice.
  The matcher compares bank lines to ledger rows; a review queue lists rows that
  are already posted. Reusing it would mix matching state into a confirmation
  surface. The reuse that matters — `money_data`, the edit dialog and the ledger
  flag — is adopted.
- **A real `reviewed` state**: contested because it needs a schema change, which
  the approved scope excludes. The overload is accepted and disclosed instead.

## Stage 9 resolution (applied)

The detailed half was revised to:

- **Create** the two test files that did not exist
  (`test/test_review_queue_data.py`, `test/test_simple_review_tab.py`,
  `test/test_simple_money_tab.py`) and add `test/test_ledger_mark_many.py`; the
  focused command now names only real files.
- Pin the `build_money_data` call with `period="all"`, `today` from `now_fn`
  and `amount_fn`; the header, footer total and Money card read one
  `count_reviewable`.
- Replace the per-row mark with `ledger.mark_reconciled_many`, which commits
  once, sets in-memory flags after the commit, refreshes recurring evidence
  once and returns per-row outcomes; `mark_reconciled` delegates for one id.
- Use one signature `is_reviewable(tx, ledger)` backed by a shared
  `_eligible_unreviewed(tx, ledger, check_lock)`; `count_locked` derives from it.
- **Drop** the account filter and the separate “mark all shown” action;
  select-all plus Mark reviewed replaces it.
- Name the `QTableWidget`, its columns, the selection accessor and every
  test-facing widget attribute.
- Make `review_requested` a `pyqtSignal(str)` emitting `"Simple Review"`.
- Prescribe the concrete guarded refresh-map form and test both branches.
- Add the missing `now_fn`/`parent` constructor order and the default
  `amount_fn`.
- Extract `confirm_void` in `money_edit_dialog.py`, route refusals and the
  locked notice through `ledger_messages.for_simple_mode` /
  `LOCK_ADVICE_SIMPLE`, and name the full-editor and missing-id edit path.
- Add `TAB_ICONS`, state the tour swap is unchanged (sidebar disabled during a
  tour), and document `hidden_count = 0` on the review path.
- Cite `reconciliation_matcher._matchable` and the existing mobile prefix as the
  predicate owners being re-derived for this slice.

Residual after the resolution: the “reviewed = cleared” overload remains a
disclosed product decision; a real `reviewed` state would need a schema change.

## Final fixes after the Stage 9 re-audit

The remaining re-audit findings were applied to the design:

- **`count_locked`** is now the intersection of eligible-ignoring-lock with
  `ledger.is_tx_locked`; the count test seeds locked and unlocked eligible rows.
- **Page size** is `self._limit` (start 50, grows by 50, resets on data change),
  and `refresh()` passes `limit=self._limit`.
- **Count ownership** is explicit: header and Money card use
  `count_reviewable`; footer uses `MoneyData.shown/total`; the design asserts
  they match on the same snapshot. Both counts read `ledger.get_transactions()`.
- **`mark_reconciled` delegation** maps the single outcome: True, False, or
  re-raises `ValueError`/`PeriodLockedError`; the docstring stays true.
- **Locked remedy** appends `LOCK_ADVICE_SIMPLE` after the lock text and the
  batch adds the Pro advice first, so `for_simple_mode` produces the Simple
  sentence.
- **Settings cross-mode test**: the existing case stays as the guarded branch,
  with a new second case whose `widget()` returns the review page.
- **Action scope** is explicit: Edit/Void current row, Mark checked rows,
  `tx_id` in `UserRole`, no-selection copy.
- **Status and retry controls** are named (`status_label`, `retry_button`), with
  copy for the failure summary and read error.
- **Undo** stores `_last_mark_ids`, preserves them across `refresh()`, and names
  the reset points.
- **Complex rows**: `full_editor_fn` is a constructor parameter; when `None`
  complex rows are read-only from Review.
- **Batch helper** confirms merchant drafts only when `reconciled` is true,
  refreshes recurring evidence once, rolls back on write failure, and publishes
  under the state guard.
- **Money header** is an HBox in the existing `(0,0,1,12)` slot, with exact
  singular/plural/zero copy.
- **Tour safety** is justified by the overlay and `LEDGER_ATTRS`, not the
  disabled sidebar.
- **Test inventory** adds `test_ledger_mark_many.py` and
  `test/ui/test_simple_review_nav.py`; the focused command is one line and names
  the venv interpreter.

## Residual risks after the final fixes

- The “reviewed = cleared” overload remains a disclosed product decision; a real
  `reviewed` state needs a schema change.
- The Overview count and the review count use different predicates; both are
  labelled.
- The pre-write worksheet remains a separate future design.
- The batch ledger helper is new write-path code; it needs the mark-many tests
  (commit order, merchant-draft condition, recurring refresh, rollback) before
  implementation.
- The design has not been re-audited after these final fixes; the single
  re-audit was used on the previous revision.


- “Reviewed” and “cleared” remain the same flag; a future decision to split them
  will have to un-clear rows that were never tied to a statement.
- The Overview count and the review count will differ; both are labelled.
- The pre-write worksheet with run ids, reasons and a line census remains a
  separate future design.
- The batch ledger helper is new code on the write path; it needs the
  mark-many tests to prove the commit order and the single refresh.
