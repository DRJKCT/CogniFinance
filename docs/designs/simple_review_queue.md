# Simple Review Queue

*   **Author:** DRJKCT
*   **Status:** Reviewed (Stages 5-9); residual Stage 9 items applied after re-audit
*   **Date:** 2026-12-18

--------------------------------------------------------------------------------

## Overview

CogniFinance has two presentations over one ledger: Pro and Simple. Simple Mode
is for people who do not want accounting detail, but it has no place to review
transactions that arrived from an import. Reconciliation exists and has a Simple
column layout, but Simple Mode reaches it only through "Show advanced screens",
and it is built around a statement session.

This design adds a Simple-only **Review** screen: a capped queue of eligible
rows with date, description, account/category and signed amount, a count, three
actions (mark reviewed, edit, void) and an immediate Undo. It reuses
`money_data`, the existing edit dialog and the ledger's `reconciled` flag. It is
a post-write cleanup queue for rows already in the ledger; the pre-write import
worksheet is a separate future design.

**Deliberate decision, disclosed in the UI:** "reviewed" is the ledger's
`reconciled` flag. Marking updates the cleared balance that Pro Reconciliation
uses, removes the row from Pro's unreconciled list, and also confirms merchant
drafts and refreshes recurring evidence. The screen says so before a mark and
offers Undo for the rows just marked. A separate `reviewed` state would need a
schema change, which this slice excludes.

## The Problem

Simple Mode users cannot verify what entered their books.

- Imported transactions are posted immediately. The only review surface is the
  Reconciliation tab, hidden behind "Show advanced screens" and built around a
  statement session (account, date range, statement ending balance, difference,
  error search, finish and period lock).
- The Simple Money list is a browsing list, not a queue: it does not show which
  rows still need a decision and offers no bulk action.
- `get_unreconciled_transactions()` is not a review queue: it returns every row
  whose `reconciled` flag is false, including voided originals and their
  reversals, which no review action can clear.
- Without a review surface, a new parser or a model can only be trusted or
  distrusted as a whole.

## Goals

- A **Review** entry in the Simple main sidebar, reachable without advanced
  screens.
- A queue of **eligible** rows. One predicate, `is_reviewable(tx, ledger)`,
  excludes reconciled rows, voided rows, reversals, rows in a locked period and
  pending mobile rows.
- The header count and the Simple Money card read `count_reviewable(ledger)`.
  The footer reads `MoneyData.shown` / `MoneyData.total`; the plan asserts
  `count_reviewable(ledger) == data.total` on the same snapshot.
- Three actions: **mark reviewed** (with a fan-out disclosure and session
  Undo), **edit** (existing Simple money dialog), **void** (existing ledger
  void, confirmation, reversing entry kept).
- A capped list (default 50) with "Showing X of Y" and a show-more control. A
  select-all checkbox plus Mark reviewed covers "mark the page"; there is no
  separate bulk action.
- Explicit empty, locked-row, first-run and error states; no silent failures.
- No schema change and no change to Pro screens. A ledger batch helper is added
  and tested. The Pro data-view change is disclosed above.
- Both gates green, with the existing tests that change named in the plan.

## Non-Goals

- No statement session, statement balance, difference calculation, error search,
  or "finish reconciliation" period lock.
- No new persistence, table, column or migration. Reviewed state is the existing
  `reconciled` flag.
- No pre-write staging, PDF parsing or model extraction. This screen reviews
  rows already posted.
- No pending mobile rows in this slice. Mobile rows stay on Mobile Sync until
  merged; a merged row arrives reconciled and does not enter the queue.
- No change to Pro screens, their columns, their period lock or their tests.
- No automatic review, no hard delete, no second matching engine.
- No producer identity, import run id, validation state or row reasons in this
  slice; those belong to the pre-write worksheet.
- No account filter. The queue is short enough to scan; a filter would split
  the one count into three populations.

## Decisions Carried from Review

1. **Eligibility is one predicate with one signature:**
   `is_reviewable(tx, ledger)`. A private shared helper
   `_eligible_unreviewed(tx, ledger, check_lock: bool)` backs both counts.
   `count_locked(ledger)` is the intersection:
   `_eligible_unreviewed(..., check_lock=False) and ledger.is_tx_locked(tx)`.
2. **"Reviewed" means the cleared flag.** Accepted and disclosed. The prior
   in-code decision in `reconcile_tab.py:79-84` is cited; this design
   deliberately gives Simple users a review path that Pro already has, without
   creating a period lock, and with Undo.
3. **Pending mobile rows are excluded.** Marking one before the bank line
   arrives would make `edit_transaction` refuse the merge and lose the bank
   line.
4. **The queue is post-write.** It is not the pre-write verification surface.
5. **Marks and Undo go through one ledger entry point,**
   `ledger.mark_reconciled_many(ids, value)`. It confirms merchant drafts once
   per valid row, refreshes recurring evidence once only when `reconciled` is
   true, commits once, and publishes the in-memory flags after the commit under
   the state guard.
6. **Refusal text routes through `ledger_messages.for_simple_mode`**, and a
   locked outcome appends `ledger_messages.LOCK_ADVICE_SIMPLE` after the lock
   text, because `for_simple_mode` only swaps the Pro advice string and is
   otherwise a no-op.
7. **Existing predicate owners are cited:** `reconciliation_matcher._matchable`
   owns the voided/reversal exclusion, and `reconciliation_matcher.py:275` owns
   the "unreconciled and not pending mobile" rule. `_eligible_unreviewed`
   reuses `_matchable` and records the deliberate re-derivation of the mobile
   rule. The `android_` prefix is the third copy of
   `desktop_sync_server._SYNC_IMPORTED_ID_PREFIX`; the note says so.

## Critical User Journeys (CUJs)

### CUJ 1: Review the rows from an import

*   **Given**: A Simple Mode user has imported a bank file and the rows are
    posted but not reviewed.
*   **When**: The user opens **Review** from the Simple sidebar or the Money
    header button.
*   **Then**: The queue shows up to 50 eligible rows, newest first, with a count
    of all eligible rows. Marking rows reviews them, the count drops, and the
    Money card updates.

### CUJ 2: Nothing to review

*   **Given**: No eligible rows exist.
*   **When**: The user opens Review.
*   **Then**: The screen shows "Nothing to review. Imported transactions appear
    here until you mark them reviewed." The Money card shows "No transactions
    need review."

### CUJ 3: First run with a backlog

*   **Given**: The user has years of unreconciled rows.
*   **When**: The user opens Review for the first time.
*   **Then**: The header says how many rows are waiting and the footer says how
    many are shown; the list is capped at 50 with show-more; the select-all
    checkbox plus Mark reviewed discloses the count before applying.

### CUJ 4: Correct a wrong row

*   **Given**: A row in the queue is wrong.
*   **When**: The user double-clicks it or selects it and chooses Edit.
*   **Then**: The existing Simple money edit dialog opens; a successful save
    refreshes the queue; a refusal shows the ledger's message (Simple wording)
    and the row stays.

### CUJ 5: Remove a duplicate or invalid row

*   **Given**: A posted row should not exist.
*   **When**: The user selects it, chooses Void and confirms.
*   **Then**: `ledger.void_transaction` runs; the voided original and its
    reversal are excluded by the predicate, so the queue count decreases rather
    than growing.

### CUJ 6: Undo a mistaken review

*   **Given**: The user just marked one or more rows reviewed.
*   **When**: The user chooses Undo.
*   **Then**: `mark_reconciled_many(ids, False)` unmarks them and they return to
    the queue; the count and Money card update. If a period was locked since the
    mark, the refusal names the Simple remedy.

### CUJ 7: Locked rows are visible but not actionable

*   **Given**: Some eligible-looking rows are in a locked period.
*   **When**: The user opens Review.
*   **Then**: The queue excludes them and shows "N rows are in a locked period
    and cannot be reviewed here." followed by the Simple remedy sentence.

## Technical Plan (Architecture)

```text
ledger.transactions
      |
      v
money_data._eligible_unreviewed(tx, ledger, check_lock)
      |  is_reviewable(tx, ledger) = _eligible_unreviewed(..., check_lock=True)
      v
money_data.build_money_data(period="all", reviewable_only=True, limit=50)
      |  MoneyData.days -> flattened TxRowData rows
      v
SimpleReviewTab (QTableWidget)
      |  mark / undo / edit / void
      v
ledger.mark_reconciled_many / edit_transaction / void_transaction
      |
      v
data_modified -> _refresh_all_data
```

### Data ownership

`money_data.py` owns the row model (`TxRowData`) and the eligibility predicate.
No new row dataclass and no new data module.

- `_eligible_unreviewed(tx, ledger, check_lock: bool) -> bool` applies every
  exclusion: `reconciled`, voided/reversal (reuse
  `reconciliation_matcher._matchable(tx)`), a pending mobile row (`imported_id`
  starting with `android_`; the prefix is the third copy of
  `desktop_sync_server._SYNC_IMPORTED_ID_PREFIX`, and
  `reconciliation_matcher.py:275` already owns the pending-row rule), and a
  locked period (`ledger.is_tx_locked(tx)`) when `check_lock` is true.
- `is_reviewable(tx, ledger)` calls it with `check_lock=True`.
- `count_reviewable(ledger)` and `count_locked(ledger)` iterate
  `ledger.get_transactions()` (the guarded snapshot), not the bare
  `ledger.transactions` list:
    - `count_reviewable` counts `is_reviewable`;
    - `count_locked` counts rows where
      `_eligible_unreviewed(..., check_lock=False) and ledger.is_tx_locked(tx)`.
- `build_money_data(..., period="all", reviewable_only=True, limit)` applies the
  predicate before the limit. The review path skips the existing
  void/reversal loop rather than running and zeroing it, reads `shown` and
  `total` for the footer, and treats `hidden_count` as 0. The existing Money
  path keeps its current hidden/kept semantics.

The one existing `build_money_data(..., period="all")` call in
`test/test_edit_merge_reconcile.py:96-97` is the pattern the screen follows.

### Rows and selection

The screen uses a `QTableWidget` named `self.rows_table` with five columns:
checkbox, date, description, account/category, amount. Rows are built by
flattening `MoneyData.days` into `TxRowData` rows. The table uses
`SelectRows`/single-row selection; the checkbox column is the multi-select
control, and the `tx_id` is stored on the checkbox item via
`Qt.ItemDataRole.UserRole`. `select_all_checkbox` toggles every visible row's
check state.

Test-facing attributes: `rows_table`, `count_label`, `footer_label`,
`more_button`, `mark_button`, `undo_button`, `edit_button`, `void_button`,
`select_all_checkbox`, `status_label`, `retry_button`.

Rows with `TxRowData.tx_id is None` are skipped. Edit and Void act on the current
row and are disabled when it has no id; Mark acts only on checked rows and shows
"Select at least one row." when none are checked.

Rows with `TxRowData.tx_id is None` are skipped rather than made actionable.

### Actions

- **Mark reviewed:** `ledger.mark_reconciled_many(ids, True)`. Before calling,
  show the exact disclosure: "Mark N rows reviewed?\n\nThis also updates the
  cleared balance used by Pro reconciliation and removes the rows from its
  unreconciled list. You can undo this immediately." Outcomes are
  `(tx_id, ok, message)`; a message-less failure gets the screen's own copy
  ("That row could not be marked; it is still in the list.").
- **Undo:** the last mark's ids are stored in `self._last_mark_ids`. `refresh()`
  preserves them; they reset after a successful Undo, a new mark,
  `set_simple_mode`, or an external `data_modified`. `undo_available()` filters
  them to rows still present, reconciled, not voided and not locked;
  `mark_reconciled_many(ids, False)` unmarks them. A lock created since the mark
  yields the Simple remedy.
- **Edit:** find the live transaction by id; a missing row shows "That
  transaction could not be found." and refreshes; open `MoneyEditDialog` with
  `full_editor_fn` (a constructor parameter; when `None`, complex rows are
  read-only from this screen and the dialog shows its own copy); after
  `changed`, refresh.
- **Void:** `money_edit_dialog.confirm_void(parent, tx)`; on yes,
  `ledger.void_transaction(tx_id)`; a lock refusal appends
  `ledger_messages.LOCK_ADVICE_SIMPLE` after the lock text, then shows the
  message through `for_simple_mode`.
- **Failure summary:** one line in `status_label`, for example
  "3 of 12 rows marked; 9 were refused and left in the list." The rows remain
  visible and are re-read from the ledger. A read failure shows
  "The review queue could not be loaded. Try again." with `retry_button`; the
  table is not rendered as empty.

### New ledger entry point

`ledger.mark_reconciled_many(tx_ids, reconciled) -> List[Tuple[int, bool, str]]`
in `ledger.py`:

- checks `_batch_owner_violation()` once; on a violation every id returns
  `(id, False, owner_msg)`;
- finds each transaction, returning `(id, False, message)` for missing,
  voided/reversal and locked rows; the locked message is `period_lock`'s
  exception text plus `ledger_messages.LOCK_ADVICE_PRO`, so
  `for_simple_mode` produces the Simple remedy;
- updates all valid rows in one UPDATE/COMMIT, wrapped so a write failure rolls
  back and returns `(id, False, str(error))` for the affected ids;
- after the commit, under the state guard, sets the in-memory `reconciled`
  flags and publishes the change (the single-row method's current order is the
  known bug-sweep defect);
- when `reconciled` is true only: confirms each line's merchant draft
  best-effort (logged, as `ledger.py:2917-2930` does) and refreshes recurring
  evidence once; when false, neither runs;
- returns the per-row outcomes.

`mark_reconciled(tx_id, value)` keeps its signature and contract by mapping the
single outcome: success returns True; voided/reversal/foreign-batch return
False; a missing id re-raises `ValueError("Transaction not found.")`; a locked
row re-raises `PeriodLockedError`. The docstring stays accurate. Both cases are
added to `test/test_ledger_mark_many.py`.

### Navigation and registration

- `shell_config.py`: append `"Simple Review"` to `SIMPLE_ONLY_SCREENS`; add
  `SidebarEntry("Review", "Simple Review")` after `Mobile Sync` and before
  `Settings`, keeping the first seven labels and Settings last.
- `ui_main.py`:
    - append `"Simple Review"` to `tab_names`;
    - construct `self.tab_simple_review`;
    - add to the stack after `Simple Taxes`;
    - add to `_apply_theme` (guarded `hasattr`) and to `_mode_aware_tabs()`;
    - connect `data_modified` to `_refresh_all_data`;
    - add to `_refresh_all_data` under the
      `is_simple_mode and hasattr(self, "tab_simple_review")` gate;
    - after the `refreshers` dict literal in `_refresh_current_tab` and before
      `refresher = refreshers.get(widget)`, insert
      `review = getattr(self, "tab_simple_review", None)` and
      `if review is not None: refreshers[review] = review.refresh`;
    - add `"Simple Review": "reconciliation.svg"` to `TAB_ICONS`;
    - connect `tab_simple_money.review_requested` (a `pyqtSignal(str)` emitting
      `"Simple Review"`) to `_navigate_to_target`.
- No `TAB_MODE_REGISTRY` entry; Simple-only screens have no Pro behaviour.
- The tour is unchanged. The real reason is that the tour overlay covers the
  screen outside its cutout, and `tour_practice.LEDGER_ATTRS` has no entry for
  this screen so the practice swap refuses it; the disabled sidebar is not the
  guard. `_tour_screens()` still lists the seven existing screens.

### Layout and states at 900×600

- Same page margins and scroll area as Simple Money; toolbar stays above the
  table.
- Table columns: checkbox, date, description, account/category, amount.
  Descriptions ellipsize; amounts are right-aligned and never ellipsized.
- Page size: `self._limit` starts at 50; `more_button` adds 50 and refreshes;
  `refresh()` passes `limit=self._limit`; `more_button` is visible only while
  `data.total > data.shown`. A data change or mark resets `self._limit` to 50.
- Footer "Showing 50 of 213".
- Header count: "N transactions to review" / "1 transaction to review".
- Empty: "Nothing to review. Imported transactions appear here until you mark
  them reviewed."
- Locked notice: "N rows are in a locked period and cannot be reviewed here."
  / "1 row is in a locked period and cannot be reviewed here.", followed by
  `ledger_messages.LOCK_ADVICE_SIMPLE`.
- Read error: "The review queue could not be loaded. Try again." with
  `retry_button`; the table is not rendered as empty.
- Money header: the existing title row becomes a `QHBoxLayout` in the same
  `(0, 0, 1, 12)` slot holding the title, a stretch, `review_count_label` and
  `review_button`; rows 1–3 and their spans do not move. The count says
  "N transactions need review" / "1 transaction needs review" /
  "No transactions need review." and is always visible outside `import_card`.

### Tests and seams

- `test/test_review_queue_data.py` (new): `is_reviewable` for reconciled,
  voided, reversal, locked, mobile-pending and normal rows; `count_reviewable`
  and `count_locked` with seeded locked and unlocked eligible rows so the counts
  differ; `reviewable_only` filtering, `period="all"`, ordering and
  `count_reviewable == data.total`; empty ledger.
- `test/test_ledger_mark_many.py` (new): per-row outcomes for valid, voided,
  missing and locked ids; `mark_reconciled` still raises `ValueError` for a
  missing id and `PeriodLockedError` for a lock; one commit; in-memory flags
  match the database; merchant drafts run only when `reconciled` is true;
  recurring refresh runs once; a write failure returns refusals.
- `test/test_simple_review_tab.py` (new): table and counts; mark disclosure
  (patched) and count drop; undo preserves ids across refresh; select-all mark;
  edit (patched `MoneyEditDialog`) and missing-id case; void (patched
  `confirm_void`) and a locked refusal containing `LOCK_ADVICE_SIMPLE`;
  external refresh; empty, first-run, locked and read-error states; 50-row cap,
  show-more and limit reset; dark mode.
- `test/test_shell_config.py` (modify): Review in `SIMPLE_ONLY_SCREENS`, entry
  after Mobile Sync, reachable, first seven labels unchanged.
- `test/test_settings_cross_mode.py` (modify): the existing single case stays
  unchanged as the guarded branch (its fake has no `tab_simple_review`); add a
  second test whose `stacked_widget.widget` returns the review page and assert
  its `refresh` ran once.
- `test/ui/test_app_smoke.py` (modify): add `tab_simple_review` to
  `EXPECTED_TABS` so the screen is built.
- `test/ui/test_simple_review_nav.py` (new): click the Money Review button and
  assert the stacked index is `_tab_names.index("Simple Review")`.
- `test/test_simple_money_tab.py` (new): the Money header count, singular,
  plural and zero copy, the empty sentence, and the `review_requested` payload
  `"Simple Review"`.

## Alternatives Considered

### Alternative A: Expose the existing Reconciliation tab in the Simple main sidebar

*   **Pros**: No new screen; Simple columns exist; tested engine.
*   **Cons**: It is a statement session with account, date range, statement
    balance, difference, error search, finish and period lock.
*   **Reason for Rejection**: The Simple variant deliberately withholds quick
    mark-as-reconciled (`reconcile_tab.py:79-84`); exposing the full tab would
    either keep that refusal or turn a statement workflow into a review queue.

### Alternative B: Add an "unreconciled" filter to Simple Money instead of a new screen

*   **Pros**: One file; existing list and count widgets.
*   **Cons**: A filter inside a browsing list is easy to miss; the disclosure,
    Undo, locked notice and bulk actions crowd the Money screen; the count
    competes with the transaction list.
*   **Reason for Rejection**: Verification needs a visible destination and an
    action surface. The reuse that matters (row model, dialog, ledger calls) is
    kept.

### Alternative C: Add a separate `reviewed` state in the ledger

*   **Pros**: Review and reconciliation stay distinct; marking does not change
    cleared balances.
*   **Cons**: Requires a schema change and a migration; adds a second
    transaction state to every query and report.
*   **Reason for Rejection**: The approved scope excludes schema changes. The
    overload is disclosed and reversible with Undo.

### Alternative D: Keep review state for the current session only

*   **Pros**: No persistence change.
*   **Cons**: Reviewed rows return after restart; the queue never empties.
*   **Reason for Rejection**: Verification must persist.

### Alternative E: Hard-delete a wrong row

*   **Pros**: One click removes the mistake.
*   **Cons**: Breaks the audit trail; the reversal would not be recorded.
*   **Reason for Rejection**: Void keeps the reversing entry in the hash chain.

### Alternative F: Automatically mark imported rows reviewed

*   **Pros**: No work for the user.
*   **Cons**: Defeats verification; a wrong import would look confirmed.
*   **Reason for Rejection**: The queue exists because a human decision is
    required.

## Non-Functional Requirements

- **Security / privacy**: No new storage, network call or model. The queue shows
  data already visible in Money. Void keeps the hash chain complete.
- **Performance**: One in-memory pass to count, one page to build. One batch
  mark performs one commit and one recurring refresh; the 50-row page cap bounds
  the work.
- **Rollout / rollback**: Additive screen; revert the touched files. Marked rows
  retain the `reconciled` flag, which is existing ledger state.

## Risks and Limits

- **Cleared-balance overload.** Marking from Simple changes Pro's cleared
  balance, reconciliation candidates and merchant drafts. Mitigation:
  disclosure, Undo, one batch entry point, and a single flag definition.
- **Two different counts.** The Overview/report "unreconciled" count and the
  review count use different predicates. Mitigation: distinct labels and one
  owner for the review count.
- **Pending mobile rows excluded.** A phone scan cannot be reviewed here until
  merged; after merge it is already reconciled. Mitigation: Mobile Sync remains
  the mobile review path.
- **Locked rows.** Excluded and counted; changing them needs the Pro reopen
  path. Mitigation: visible notice with Simple wording.
- **Write-order defect.** The existing single-row mark sets memory before the
  database write; the batch helper sets memory after the commit. Mitigation:
  both paths use the helper.
- **The flag split later.** If `reviewed` becomes a real state, rows marked here
  will need an un-clear decision. Mitigation: disclosed now, Undo available.

## Additional Resources

*   `concepts_brief_local_ai.md` — brainstorm that identified the missing
  verification surface and the separate pre-write worksheet.
*   `AGENTS.md` — project pillars and the two-gate test rule.

## Future Improvements

*   A Review count on Simple Home as well as Simple Money.
*   A pre-write import worksheet with run ids, reasons and a line census.
*   A real `reviewed` state if the flag overload becomes a problem.

--------------------------------------------------------------------------------

## Detailed Implementation Plan

### Target Files to Create/Modify

#### 1. `money_data.py` (Modify)

*   **Type / Scope**: Qt-free data module.
*   **Proposed Changes**: Add `_MOBILE_IMPORTED_PREFIX = "android_"` with a note
    naming all existing copies (`desktop_sync_server._SYNC_IMPORTED_ID_PREFIX`
    and `reconciliation_matcher.py:235,275`). Add
    `_eligible_unreviewed(tx, ledger, check_lock: bool) -> bool` (Transaction
    objects only), reusing `reconciliation_matcher._matchable(tx)` for the
    voided/reversal exclusion. Add `is_reviewable(tx, ledger)`,
    `count_reviewable(ledger) -> int` and `count_locked(ledger) -> int`; both
    counts iterate `ledger.get_transactions()`, and `count_locked` is the
    intersection with `ledger.is_tx_locked(tx)`. Add
    `reviewable_only: bool = False` to `build_money_data` before `limit`; apply
    the predicate before the limit; skip the existing void/reversal loop on the
    review path; keep the default path unchanged. Update the module docstring to
    name the second screen and the review-path scope rule.

#### 2. `ledger.py` (Modify)

*   **Type / Scope**: Ledger write path.
*   **Proposed Changes**: Add
    `mark_reconciled_many(tx_ids, reconciled) -> List[Tuple[int, bool, str]]`:
    one `_batch_owner_violation()` check (on violation, every id returns
    `(id, False, owner_msg)`), per-row validation for missing/voided/reversal/
    locked, one UPDATE/COMMIT wrapped with rollback on failure, in-memory flags
    set after the commit under the state guard, merchant-draft confirmation per
    line only when `reconciled` is true, one recurring refresh only when true,
    and per-row outcomes. The locked message is the `PeriodLockedError` text plus
    `ledger_messages.LOCK_ADVICE_PRO`. `mark_reconciled(tx_id, value)` maps one
    outcome: True on success, False for voided/reversal/foreign-batch, re-raises
    `ValueError("Transaction not found.")` for a missing id and
    `PeriodLockedError` for a lock, preserving its docstring. Add the batch tests
    to `test/test_ledger_mark_many.py`.

#### 3. `simple_review_tab.py` (Create)

*   **Type / Scope**: PyQt6 screen, Simple Mode only.
*   **Proposed Changes**: `SimpleReviewTab(QWidget)` with
    `data_modified = pyqtSignal()`, constructor
    `(ledger, parent=None, amount_fn=None, now_fn=None, full_editor_fn=None)`;
    defaults resolve to `simple_money_tab._default_amount_fn()` and
    `datetime.now`. Layout: `count_label`, `select_all_checkbox`, `rows_table`
    (5 columns; `tx_id` in `UserRole` on the checkbox item),
    `status_label`, `retry_button`, toolbar `mark_button`, `undo_button`,
    `edit_button`, `void_button`, `footer_label`, `more_button`. State:
    `self._limit = 50`, grown by 50 on show-more and reset on refresh/mark;
    `self._last_mark_ids` preserved across `refresh()` and reset as described in
    Actions. `refresh()` flattens `build_money_data(ledger, now_fn().date(),
    amount_fn, period="all", reviewable_only=True, limit=self._limit)`.
    Selected-row access `selected_tx_ids()`; current-row Edit/Void; Mark checked
    rows; disclosure; locked remedy; `confirm_void`; `for_simple_mode`; states
    empty/first-run/locked/read-error. `set_dark_mode` re-themes; `set_simple_mode`
    is a no-op.

#### 4. `shell_config.py` (Modify)

*   **Type / Scope**: Navigation registry.
*   **Proposed Changes**: Append `"Simple Review"` to `SIMPLE_ONLY_SCREENS`. Add
    `SidebarEntry("Review", "Simple Review")` after `Mobile Sync` and before
    `Settings` in `_SIMPLE_MAIN`. Do not change `PRO_TABS` or
    `ADVANCED_TARGETS`.

#### 5. `ui_main.py` (Modify)

*   **Type / Scope**: Shell wiring.
*   **Proposed Changes**: Import the tab; append `"Simple Review"` to
    `tab_names`; construct `self.tab_simple_review`; add it to the stack after
    `Simple Taxes`; add it to `_apply_theme` and `_mode_aware_tabs()`; connect
    `data_modified`; add it to `_refresh_all_data` under the existing
    `is_simple_mode and hasattr` gate; after the `refreshers` dict literal in
    `_refresh_current_tab` and before `refresher = refreshers.get(widget)`,
    insert `review = getattr(self, "tab_simple_review", None)` and
    `if review is not None: refreshers[review] = review.refresh`; add
    `"Simple Review": "reconciliation.svg"` to `TAB_ICONS`; connect
    `tab_simple_money.review_requested` (a `pyqtSignal(str)` emitting
    `"Simple Review"`) to `_navigate_to_target`.

#### 6. `simple_money_tab.py` (Modify)

*   **Type / Scope**: Existing Simple Money screen.
*   **Proposed Changes**: Add `review_requested = pyqtSignal(str)`. Replace the
    page title row with a `QHBoxLayout` in the same `(0, 0, 1, 12)` slot holding
    the title, a stretch, `review_count_label` and `review_button`; rows 1–3 and
    their spans do not move. The button emits `"Simple Review"`. `refresh()` sets
    the count from `money_data.count_reviewable(self.ledger)` with
    "N transactions need review" / "1 transaction needs review" /
    "No transactions need review." The control stays visible when
    `import_actions` is empty.

#### 7. `money_edit_dialog.py` (Modify)

*   **Type / Scope**: Shared edit dialog.
*   **Proposed Changes**: Extract the inline void confirmation into a module-level
    `confirm_void(parent, tx) -> bool` with the existing title and body strings,
    naming the transaction in the body; `_on_void` calls it. The Review screen
    calls the same helper.

#### 8. `Changelog.md` (Modify)

*   **Type / Scope**: Release notes.
*   **Proposed Changes**: Add `[Unreleased] - Simple Review queue` (no version
    digits) above `[0.9.73]`. Do not bump `config.APP_VERSION`; new modules carry
    the current `For CogniFinance ver 0.9.73` header.

#### 9. `test/test_review_queue_data.py` (Create)

*   **Type / Scope**: Qt-free eligibility and count tests.
*   **Proposed Changes**: Build a real temporary ledger with reconciled, voided,
    reversal, locked, mobile-pending and normal rows. Assert `is_reviewable`,
    `count_reviewable`, `count_locked` (seeded locked and unlocked eligible rows
    must produce different numbers), `reviewable_only` filtering, `period="all"`,
    ordering, `count_reviewable == data.total`, and the empty ledger.

#### 10. `test/test_ledger_mark_many.py` (Create)

*   **Type / Scope**: Ledger batch-helper tests.
*   **Proposed Changes**: Assert per-row outcomes for valid, voided, missing and
    locked ids; `mark_reconciled` still raises `ValueError`/`PeriodLockedError`;
    one commit's effect visible after the call; in-memory flags match the
    database; merchant drafts only when `reconciled` is true; recurring refresh
    once (call counter); a write failure returns refusals; the single-row method
    maps outcomes as specified.

#### 11. `test/test_simple_review_tab.py` (Create)

*   **Type / Scope**: Offscreen PyQt6 tests.
*   **Proposed Changes**: Table and counts; mark disclosure (patched) and count
    drop; Undo preserves ids across refresh; select-all mark; edit
    (patched `MoneyEditDialog`) and missing id; void (patched `confirm_void`) and
    a locked refusal containing `LOCK_ADVICE_SIMPLE`; external refresh; empty,
    first-run, locked and read-error states; 50-row cap, show-more and limit
    reset; dark mode.

#### 12. `test/test_shell_config.py` (Modify)

*   **Type / Scope**: Navigation contract tests.
*   **Proposed Changes**: Review in `SIMPLE_ONLY_SCREENS`; entry after
    `Mobile Sync` with label `Review`; reachable in default Simple Mode; first
    seven labels unchanged; Pro never lists it.

#### 13. `test/test_settings_cross_mode.py` (Modify)

*   **Type / Scope**: Cross-mode refresh test.
*   **Proposed Changes**: Keep the existing single case unchanged as the guarded
    branch (its fake has no `tab_simple_review`). Add a second test whose
    `stacked_widget.widget` returns the review page and assert its `refresh` ran
    once.

#### 14. `test/ui/test_app_smoke.py` (Modify)

*   **Type / Scope**: App smoke coverage.
*   **Proposed Changes**: Add `tab_simple_review` to `EXPECTED_TABS` so the new
    screen is built; the smoke test asserts existence, not refresh.

#### 15. `test/test_simple_money_tab.py` (Create)

*   **Type / Scope**: Simple Money header tests.
*   **Proposed Changes**: Assert the count line's singular, plural and zero
    copy; the Review button emits `"Simple Review"`; the control is visible even
    when no import actions are supplied.

#### 16. `test/ui/test_simple_review_nav.py` (Create)

*   **Type / Scope**: Shell navigation test.
*   **Proposed Changes**: Build the app, click the Money Review button, and
    assert `stacked_widget.currentIndex() == _tab_names.index("Simple Review")`.

### Verification Plan

*   **Build/Startup**: `python main.py` starts; the Simple sidebar shows
    **Review**; advanced screens are off.
*   **Focused tests** (one command, one line; `python` means
    `C:\Users\Jeremy\Project\.venv\Scripts\python.exe`):
    `python -m pytest test/test_review_queue_data.py test/test_ledger_mark_many.py test/test_simple_review_tab.py test/test_shell_config.py test/test_settings_cross_mode.py test/test_simple_money_tab.py -q`
*   **Gate 1**: `python -m pytest test -q --ignore=test/ui` (green, exit 0).
*   **Gate 2**: `python -m pytest test/ui -q` (green, exit 0). It covers
    `test/ui/test_app_smoke.py` and `test/ui/test_simple_review_nav.py`.
*   **Manual checks at 900×600**: Review reachable; table scrolls; toolbar
    visible; mark disclosure names the count; Undo restores; void shrinks the
    count; locked notice appears when a period is locked; 50-row cap and
    show-more work; Money header button opens the screen.
*   **Rollback**: Revert the touched files; no schema or data migration.
