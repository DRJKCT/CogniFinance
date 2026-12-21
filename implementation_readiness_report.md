# Stage 9 — Implementation Readiness Report (Consolidated)

**Target:** `docs/designs/simple_review_queue.md`, detailed implementation half
(lines 354–474)
**Reviewers:** implementation readiness, codebase details, style
**Verdict: NOT implementation-ready.** The shell and ledger insertion points are
named accurately, but the focused-test command cannot start, the list-build call
is not a legal call, the Money-card signal cannot connect, the refresh guard does
not guard, and the row widget/selection seam the tests need is never named.

---

## Verified against the tree (no change needed)

- `money_data.build_money_data`, `TxRowData`, `DayGroup` and `MoneyData` exist,
  and `TxRowData` already carries `locked` and `edit_kind`.
- `ledger.is_tx_locked(tx)`, `ledger.mark_reconciled(tx_id, bool)`,
  `ledger.void_transaction(tx_id) -> (bool, str)` and `MoneyEditDialog` exist as
  described.
- `get_unreconciled_transactions()` really does include voided originals and
  reversals, so the Problem statement is accurate.
- The eligibility predicate does make the queue shrink after a void: the
  original is flagged `is_voided` and the reversal carries `reverses_tx_id`.
- The shell plan is internally consistent: appending `Simple Review` keeps
  `ALL_SCREENS[:17] == PRO_TABS`; inserting the sidebar entry between Mobile Sync
  and Settings keeps the first seven labels and Settings last; no
  `TAB_MODE_REGISTRY` entry is the correct call.
- `tab_names` append, stack append, `EXPECTED_TABS`, `Changelog` `[Unreleased]`
  without an `APP_VERSION` bump, and the gate commands all match the tree.

---

## Blockers

### B1 — Two named test files do not exist, so the focused command cannot start

§7 says `test/test_money_data.py` (Modify) and §12 says “the existing Simple Money
test file” (Modify); the focused command names both. Neither file exists. The
test tree is 174 files; `money_data` is exercised only incidentally in
`test/test_edit_merge_reconcile.py:96-98`, and `SimpleMoneyTab` only in the tour
and signed-amount tests. pytest exits 4 on a missing path, so the focused command
fails before running anything, and two “Modify” items are false about current
state.

**Required change:** mark §7 and §12 as **Create** with exact paths, or point
them at real files (`test/test_edit_merge_reconcile.py` and
`test/test_simple_signed_amount.py`), and regenerate the focused command from the
actual paths.

### B2 — The `build_money_data` call is not legal, and the omitted period scopes the queue to one month

The plan writes `build_money_data(reviewable_only=True, limit=50)`. The real
signature requires `(ledger, today, amount_fn, period="this_month", ...)`, so
the call raises `TypeError`. Worse, the default `period="this_month"` means the
page would show this month's eligible rows while `count_reviewable(ledger)`
counts all history: “Showing 1 of 213”, the exact count defect Stage 8 recorded,
and CUJ 3's years of backlog cannot render.

**Required change:** pin
`build_money_data(self.ledger, self._now_fn().date(), self._amount_fn,
period="all", limit=self._limit)`, add `now_fn` to the constructor, and state
which of `MoneyData.total` / `count_reviewable` owns the header and the footer's
Y (they must be the same value).

### B3 — `review_requested = pyqtSignal()` cannot connect to `_navigate_to_target(target: str)`

The handler takes a target string; the sibling `SimpleHomeTab.navigate_requested`
is `pyqtSignal(str)`. A zero-argument signal raises `TypeError` on emit, so the
Money card's Review button would be dead, and a test that only asserts the signal
fired would not catch it.

**Required change:** `review_requested = pyqtSignal(str)` emitting
`"Simple Review"` (or an explicit lambda), plus a test asserting the stack index
changed.

### B4 — The prescribed `getattr` guard does not guard the refresh map

`_refresh_current_tab` builds an eager dict literal keyed by widget and valued by
direct attribute access. A guarded key with an unguarded
`self.tab_simple_review.refresh` value still raises during construction. The
partial fake in `test/test_settings_cross_mode.py` has no such attribute, so the
test goes red.

**Required change:** prescribe the concrete form, and make it non-optional:
`review = getattr(self, "tab_simple_review", None); if review is not None:
refreshers[review] = review.refresh`. Extend the cross-mode fake too, rather than
offering “or”.

### B5 — `is_reviewable` has two signatures, and the locked count is a second undefined predicate

The feature half says `is_reviewable(tx)`; the plan says `is_reviewable(tx,
ledger)`. The lock check needs the ledger (`period_lock.is_tx_locked`). The
locked count cannot reuse a predicate that already excludes locked rows, so it
needs the same eligibility with the lock term removed — no such helper is named,
and the “one predicate, one count function” goal is broken.

**Required change:** one signature `is_reviewable(tx, ledger)` everywhere, and
one shared helper (for example `_eligible_unreviewed(tx, ledger,
check_lock=True)`) with the locked count deriving from it.

---

## Majors

1. **Per-row outcomes do not match the ledger.** `mark_reconciled` returns a bare
   False for voided/reversal and foreign-batch cases (no message), raises
   `ValueError` for a vanished id (a Pro edit between render and click), and
   sets the in-memory flag before the UPDATE/COMMIT (the bug-sweep defect).
   `void_transaction` also refuses investment/crypto-managed rows that the
   predicate does not exclude. Enumerate all outcomes, catch `ValueError` (not
   only `PeriodLockedError`), and define the message-less False copy.
2. **The row widget, selection model and test-facing attributes are unnamed.**
   “Checkbox + columns” implies a table; `MoneyData` returns day groups rendered
   as `TxRow` frames. Every §8 test needs stable accessors. Name the widget, the
   selection model and the label/button attributes.
3. **The account filter has no data path, test, or defined effect** on the header
   count, footer Y, locked notice or mark scope. Cut it or specify it fully.
4. **“Mark all shown” is required by the feature half but absent from the
   detailed plan**; the toolbar has four controls and no test covers it. Cut it
   or name it, its disclosure and its test.
5. **The plan names “the theme loop” and “the Simple-mode loop”; neither
   exists.** The seams are `_apply_theme` (guarded calls),
   `_mode_aware_tabs()` and `_refresh_all_data` (with the
   `is_simple_mode and hasattr` gate).
6. **Refusal wording bypasses `ledger_messages.for_simple_mode`.** The locked
   notice would tell a Simple user to open a hidden Pro screen, which the module
   exists to prevent. Route every refusal and notice through it.
7. **“Reuse the existing void confirmation copy” has no seam.** The copy is
   inline in a private `MoneyEditDialog` handler, and that file is not in the
   target list. Extract a `confirm_void` helper or list the file.
8. **The Edit path omits the `TxRowData` → `Transaction` lookup.** The dialog
   needs the live object, and the row's `tx_id` is `Optional[int]`. Specify the
   lookup, the not-found message and the `changed` refresh.
9. **The Undo precondition is undecidable** (“shown only while those rows are
   still unmarkable”), and its failure paths (a period locked since the mark, a
   void elsewhere) are unhandled. Define `undo_available()` and the per-row
   outcome.
10. **The Review entry lives inside the import card, which hides itself when
    there are no import actions** (for example in the tour). Put the count and
    button somewhere always visible, or state the visibility rule.
11. **The constructor omits `now_fn` and reorders `parent`** relative to the
    sibling tab; `SimpleReviewTab(gl, self)` would pass the parent as
    `amount_fn`. Adopt the sibling signature.
12. **`hidden_count` semantics under `reviewable_only` are undefined**, and the
    void/reversal filter already exists inline in `money_data`. State the field
    mapping (`shown`/`total`; `hidden_count = 0`) and that the existing filter is
    being moved, not copied.
13. **The tour's practice-ledger swap does not include the new screen.** State
    whether it is added to `_tour_screens()`/`tour_practice`, and update the
    “seven Simple screens” contract text if not.
14. **Existing predicate owners are not cited.**
    `reconciliation_matcher._matchable` already excludes voided/reversal rows,
    and its second pass already excludes reconciled and `android_` rows; the
    mobile prefix constant lives in `desktop_sync_server`. Cite them, reuse
    them, or record a deliberate re-derivation.

## Nits

- `TxRowData.tx_id` is `Optional[int]`; guard rows without an id.
- `MoneyData` returns day groups, not a flat list; state that the tab flattens
  them.
- `TAB_ICONS` is not extended; the sidebar icon would be blank.
- `[Unreleased]` must contain no version digits or `test_version.py` goes red.
- `money_data`'s module docstring and scope statement need updating for the
  second screen.
- `test/ui` turns modal dialogs and slot exceptions into failures; state which
  paths use modals and that they are patched in the new test.
- The “existing void copy” and the `_MOBILE_IMPORTED_PREFIX` duplicate should
  cite exact locations.
- Two refreshes per mark are harmless but should be stated.
- `tour_practice.LEDGER_ATTRS` is correctly untouched because the sidebar is
  disabled during a tour; say so.

---

## Minimum changes to make the detailed half implementable

1. §7/§12 → Create with exact paths; fix the focused-test command.
2. Pin the `build_money_data` call with `period="all"`, `today`, `amount_fn`;
   add `now_fn`; settle the single count owner.
3. One `is_reviewable(tx, ledger)`; one shared eligibility helper for the locked
   count.
4. Write the per-row outcome table against the ledger's real returns and raises.
5. Name the row widget, selection model and test-facing attributes.
6. Resolve or cut the account filter and “mark all shown”.
7. Give the concrete guarded refresh-map form.
8. Fix `review_requested` to carry the target.
9. Name the default `amount_fn`, the void-confirm helper and the `ledger_messages`
   routing.
10. State the tour-practice treatment and the existing predicate reuse.

**Reviewer limitations:** no test or app run; the `TypeError`, the false gate
and the scan costs are derived from the named signatures and call chains, not
observed.

---

# Stage 9 Re-Audit (after resolution)

**Target:** revised detailed half, lines 411–568.
**Verdict: still not implementation-ready, but six of the twelve prior blockers
are fully closed.**

## Closed

1. Test files and focused command: the Create/Modify labels are now accurate and
   the command names only files that exist or will exist.
2. Signal arity: `review_requested = pyqtSignal(str)` emitting `"Simple Review"`
   matches `_navigate_to_target(str)` and the sibling precedent.
3. Refresh guard: the concrete guarded `refreshers` form is correct for the
   existing fake, which lacks the attribute.
4. Account filter and “mark all shown” are gone; select-all plus Mark reviewed
   replaces them.
5. Void helper: `confirm_void(parent, tx)` extracts the existing copy and
   `money_edit_dialog.py` is in the target list.
6. Constructor: `(ledger, parent, amount_fn, now_fn)` matches the sibling and
   `ui_helpers.get_signed_display_amount` exists.

## Remaining blockers

### R1 — `count_locked` is a superset, so the locked notice reports the wrong N

The described mechanism (`_eligible_unreviewed(..., check_lock=False)`) returns
true for unlocked eligible rows too. The count must be the intersection with
`ledger.is_tx_locked(tx)`. Add a fixture with one locked and one unlocked
eligible row and assert `count_locked == 1`.

### R2 — `refresh()` hard-codes `limit=50`, so show-more has no data path

`self._limit` must be introduced (start 50), `more_button` grows it by 50,
`refresh()` passes `limit=self._limit`, and the reset rule is stated. Otherwise
the show-more test is unwritable.

## Remaining majors

- **R3 — Count ownership is still double-claimed:** header/Money card use
  `count_reviewable`; footer uses `MoneyData.shown/total`. Name one owner and
  assert `count_reviewable == data.total` on the same ledger; both counts must
  iterate the guarded `ledger.get_transactions()` snapshot.
- **R4 — `mark_reconciled` delegation does not preserve its contract.** Today it
  raises `ValueError` for a missing id and `PeriodLockedError` for a lock; a
  naive delegate turns both into `False`. Write the mapping table (and update the
  docstring if the contract changes) and add both cases to the batch tests.
- **R5 — A locked refusal through `for_simple_mode` is a no-op.** The lock text
  does not contain `LOCK_ADVICE_PRO`, so the promised Simple remedy never
  appears. Append `LOCK_ADVICE_SIMPLE` in the batch/screen, or add
  `LOCK_ADVICE_PRO` to the lock text before `for_simple_mode`; assert
  `LOCK_ADVICE_SIMPLE in shown_text`.
- **R6 — The settings cross-mode test change cannot pass as described.** The
  existing fake returns one fixed page for every `widget()` call; adding an
  attribute never routes the refresher. Keep the existing case (guard), and add
  a second test whose `widget()` returns the review page.
- **R7 — Edit/Void/Mark scope is undefined with checkboxes.** Pin Edit/Void to
  the current row (disabled when its `tx_id` is None), Mark to checked rows,
  tx-id storage (`UserRole` on the checkbox item), and select-all behaviour.
- **R8 — The failure summary and retry controls have no widget names.** Add
  `status_label` and `retry_button` and say what each shows.
- **R9 — Undo’s stored ids and lifetime are unspecified**, and `refresh()` would
  plausibly clear them. Name `_last_mark_ids`, state that refresh preserves it,
  and list the reset points.
- **R10 — `full_editor_fn=None` hides the full editor**, so complex/split rows
  are a dead end. Add `full_editor_fn` to the constructor or state they are
  read-only with the copy shown.
- **M1 — §2 omits merchant-draft confirmation** and makes the recurring refresh
  unconditional; the real code confirms drafts per line and only refreshes when
  `reconciled` is true. Undo must not trigger either.
- **M2 — `count_locked` repeats R1.** Define it as the intersection with
  `is_tx_locked`.
- **M3 — The batch’s write failure path is unspecified.** Wrap the
  UPDATE/COMMIT, roll back on failure, publish under the state guard, and
  define what the screen shows.
- **M4 — The Money header “no grid-slot change” is false.** Row 0 is a
  full-width title; the header must become an HBox in the same slot, with the
  count and button outside the hiding import card.
- **M5 — The navigation assertion is missing.** Add one shell test that clicks
  the Money Review button and asserts the stacked index changes.
- **M6 — The “second case” in the settings test does not exist.** State that the
  existing case stays as the guard case and add a new one.
- **M7 — Only one of the existing predicate owners is cited.**
  `reconciliation_matcher._matchable` and its second-pass mobile rule are
  Qt-free owners; cite or deliberately re-derive them.
- **M8 — `test/test_ledger_mark_many.py` is missing from the feature-half test
  list**, though the detailed half and the focused command require it.

## Re-audit nits

- `_default_amount_fn` fallback is dropped without a statement.
- `confirm_void(parent, tx)` never uses `tx`.
- Batch publish should be under the state lock; counting is several passes, not
  one.
- `hidden_count` should be skipped on the review path, not zeroed after.
- The tour-safety rationale is wrong (the overlay, not the disabled sidebar,
  blocks the screen); state the real reason or add the screen.
- Count and locked sources should be explicit about `get_transactions()`.
- The locked outcome should say “catch `PeriodLockedError`”, not “locked message”.

**Re-audit verdict:** the shell and registry work is accurate; the residual risk
is concentrated in the ledger batch spec, the locked count and remedy, and the
screen’s action/undo/limit state. The design should not be implemented until
R1–R10 are settled in the document.
