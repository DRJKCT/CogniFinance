# Simple Review Queue

*   **Author:** DRJKCT
*   **Status:** Draft
*   **Date:** 2026-12-18

--------------------------------------------------------------------------------

## Overview

CogniFinance has two presentations over one ledger: Pro and Simple. Simple Mode is
designed for people who do not want accounting detail, but it currently has no
place to review transactions that arrived from an import or a phone scan. The
Reconciliation screen exists and already has a Simple column layout, but Simple
Mode only reaches it through "Show advanced screens", so the default Simple user
never sees it.

This design adds a Simple-only **Review** screen: a queue of transactions that
have not yet been marked reviewed, with plain-language rows, counts, and three
actions — mark reviewed, edit, or void. It reuses the ledger's existing
`reconciled` flag and the existing edit dialog rather than adding a new state or
a second reconciliation engine. It is the verification surface that any future
import improvement, including a local model, must feed before it can be trusted.

## The Problem

Simple Mode users cannot verify what entered their books.

- Imported and scanned transactions are posted immediately. The only review
  surface is the Reconciliation tab, which Simple Mode hides behind
  "Show advanced screens".
- That tab is built around a statement session: account, date range, statement
  ending balance, difference, error search, finish and period lock. It is the
  right tool for bookkeeping, but it is not a glance-and-confirm queue for a
  non-professional user.
- The transaction list in Simple Money is a browsing list, not a review queue:
  it does not show which rows still need a decision, and it has no bulk action.
- Mobile scans land in the ledger and are expected to be reconciled on the
  desktop, but a Simple user has no visible path to do that.
- Without a verification surface, any change that produces rows — a new parser,
  a phone scan, or a model — can only be trusted or distrusted as a whole.

The proposed solution is a dedicated Simple Review screen that lists
unreviewed transactions across accounts, shows the facts needed to decide, and
lets the user mark, edit or void them.

## Goals

- A **Review** entry in the Simple main navigation, reachable without "Show
  advanced screens".
- A queue listing every unreconciled transaction, newest first, with date,
  description, account/category, and signed display amount.
- A visible count of transactions waiting for review, matching
  `ledger.get_unreconciled_transactions()`.
- Three actions: **mark reviewed** (sets the existing `reconciled` flag),
  **edit** (reuses the Simple money edit dialog), and **void** (uses the ledger's
  void path with confirmation).
- Bulk selection with one "Mark reviewed" action for the selected rows.
- Explicit empty, loading and error states, with no silent failures.
- No schema change, no change to Pro Mode, and no new reconciliation engine.
- Both gates stay green, with Qt-free tests for the data builder and UI tests for
  the screen.

## Non-Goals

- No statement session, statement ending balance, difference calculation,
  error-pattern search, or "finish reconciliation" period lock in this screen.
- No new persistence, table, column or migration. Reviewed state uses the
  existing `reconciled` flag.
- No PDF, OFX or model extraction work. This screen is the destination for rows;
  it does not produce them.
- No sync-held-transaction UI. Held mobile transactions stay on the Mobile Sync
  screen for now.
- No change to Pro Reconciliation, its columns, its period lock, or its tests.
- No automatic review, no bulk void, no deletion without an audit-friendly void,
  and no editing of reconciled or voided rows.
- No new top-level Pro screen and no change to the Simple/Pro parity contract
  beyond adding a Simple-only screen.

## Technical Plan (Architecture)

### Components

```text
ledger.get_unreconciled_transactions()
        |
        v
review_data.build_review_data(ledger, amount_fn, now_fn)
        |  ReviewData(total, rows: list[ReviewRow])
        v
SimpleReviewTab (Simple-only screen)
        |  mark reviewed / edit / void
        v
ledger.mark_reconciled / edit_transaction / void_transaction
        |
        v
data_modified -> shell refresh (Home, Money, Plans, ...)
```

Four pieces:

1. **`review_data.py` (new, Qt-free).** Builds the queue as plain data:
   `ReviewData(total: int, rows: list[ReviewRow])` and
   `ReviewRow(tx_id, date, description, account, category, amount_display,
   direction, source, reconciled)`. It selects rows from
   `ledger.get_unreconciled_transactions()`, uses the same display-amount helper
   as Simple Money, sorts newest first (then by id), and derives a source hint:
   `mobile` when the imported id starts with `android_`, `imported` when an
   imported id exists, otherwise `manual`. No Qt, no formatting beyond passing a
   display amount.
2. **`simple_review_tab.py` (new).** The screen: header with count and account
   filter, a scrollable list of rows with checkboxes, a toolbar with
   **Mark reviewed**, **Edit**, **Void**, and empty/error states. Actions call
   the ledger and emit `data_modified`. It receives an edit callback from the
   shell so it reuses the Simple money editor instead of a second dialog.
3. **Shell registration.** `shell_config.py` gains `Simple Review` in
   `SIMPLE_ONLY_SCREENS` (appended to the stack) and a
   `SidebarEntry("Review", "Simple Review")` in the Simple main group.
   `simple_mode.py` registers `Simple Review` as `STATUS_SIMPLIFIED`.
   `ui_main.py` constructs the tab, adds it to the stack and to the theme and
   Simple-mode lists, and connects its `data_modified` and `navigate_requested`
   signals.
4. **Discoverability.** A compact "Review" card in Simple Money (next to the
   import card) shows the count and opens the screen. Home can add the same link
   later; this slice uses Money because imports start there.

### Data contract

`ReviewRow` carries only what the queue needs:

| Field | Purpose |
|---|---|
| `tx_id` | Ledger id for actions |
| `date` | ISO date, shown as-is |
| `description` | Ledger description, truncated for display only |
| `account` | The reconciled/everyday account from the transaction lines |
| `category` | Other account name(s) in the posting |
| `amount_display` | Signed display amount from the shared money helper |
| `direction` | `inflow` / `outflow`, for sign-aware styling |
| `source` | `mobile` / `imported` / `manual` |
| `reconciled` | Always false in the queue; kept for type clarity |

`ReviewData` carries `total` and `rows`, so the header and card count come from
one computation and cannot disagree.

### Actions and their ledger contracts

- **Mark reviewed:** `ledger.mark_reconciled(tx_id, True)`. The row leaves the
  queue on success. No period lock is created; the screen does not call the
  reconciliation finish path.
- **Bulk mark reviewed:** the same call for each selected row, one refresh after
  the batch. If any call fails, the failure is reported and the other rows are
  still attempted; the list is rebuilt from the ledger, not from local state.
- **Edit:** open the existing `MoneyEditDialog` (or the full editor callback when
  the row is not editable in Simple). On success, refresh. Reconciled rows are
  not editable by the ledger, and the queue only contains unreconciled rows.
- **Void:** confirm, then `ledger.void_transaction(tx_id)`. The ledger refuses
  reconciled rows; the queue excludes them. Failures are shown with the ledger's
  message.
- **Refresh:** any successful action emits `data_modified`; the shell refreshes
  the Simple screens. An external change also rebuilds the queue, so the count
  cannot go stale.

### Navigation

- New stack target `Simple Review`, appended after the existing Simple-only
  screens so no existing index moves.
- Sidebar entry label **Review**, target `Simple Review`, in the Simple main
  group. It is reachable with advanced screens off.
- No Pro sidebar entry and no Pro screen change.

### Layout and behavior at the window floor

- The screen uses the same page margins and scroll-area pattern as Simple Money.
- At 900×600 the list scrolls vertically; the toolbar stays above it.
- Columns are date, description, account/category, amount, and a checkbox.
  Long descriptions wrap or ellipsize; the amount never does.
- Empty state: "Nothing to review. Imported and scanned transactions appear
  here until you mark them reviewed." Error state shows the ledger's message and
  a retry button; it does not render a blank list as if it were empty.

### Tests and seams

- `review_data` is tested without Qt against the real ledger and against the
  shared fake: tie-out with `get_unreconciled_transactions()`, ordering, source
  hints, and an empty ledger.
- The screen is tested with a real ledger in a temporary directory: build,
  render, mark one reviewed, bulk mark, edit path (dialog callback stubbed),
  void path, empty state, and refresh after an external change.
- Shell contract tests: the Simple main sidebar contains Review and
  `shell_config.is_reachable(True, False, "Simple Review")` is true; the mode
  registry entry exists; the tab receives `set_simple_mode(True)`; the app smoke
  test builds and refreshes every screen with a near-empty ledger.
- Pro reconciliation tests are not modified.

## Alternatives Considered

### Alternative A: Expose the existing Reconciliation tab in the Simple main sidebar

-   **Pros**: No new screen; the tab already has a Simple column layout and a
    tested reconciliation engine; smallest code change.
-   **Cons**: The screen is built around a statement session (account, date
    range, statement ending balance, difference, error search, finish and period
    lock). A non-professional user opening it to confirm imported rows meets
    bookkeeping controls first. Hiding those controls would leave the same
    screen doing two jobs.
-   **Reason for Rejection**: Rejected by author: a later migration to a
    purpose-built queue would take as long as building it now, so the cheaper
    first step would become rework.

### Alternative B: Put the review queue inside Simple Money as a card/section

-   **Pros**: No new sidebar entry or stack index; the queue sits next to the
    transaction list and import buttons.
-   **Cons**: The Money screen is already a browsing list with filters; a second
    list inside it would compete for the same space and be easy to miss. Counts
    and bulk actions would be cramped at the 900×600 floor.
-   **Reason for Rejection**: Rejected by author: the verification step deserves
    its own visible entry, and a hidden section repeats the current problem of
    an unreachable review surface.

### Alternative C: Add a separate `reviewed` state in the ledger

-   **Pros**: Review and reconciliation stay distinct concepts; a user could
    review without affecting cleared balances.
-   **Cons**: Requires a schema change (new column or table) in a phase where
    schema changes are not safe; adds a migration and a second state to every
    transaction query and report.
-   **Reason for Rejection**: Rejected by author: the approved scope forbids a
    schema change, and the existing `reconciled` flag already expresses "a human
    has confirmed this row".

### Alternative D: Keep review state only for the current session

-   **Pros**: No persistence change; the queue is simple.
-   **Cons**: Reviewed rows return after a restart, so the queue becomes a
    permanent list that never shrinks; users would re-review the same rows.
-   **Reason for Rejection**: Rejected by author: verification must persist, and
    a queue that cannot empty is not a queue.

### Alternative E: Hard-delete a reviewed-wrong row

-   **Pros**: One click removes the mistake from the ledger.
-   **Cons**: Breaks the audit story; imported rows would disappear without a
    reversal, and the hash-chained history would not record the correction.
-   **Reason for Rejection**: Rejected by author: voiding keeps the audit trail
    and is already supported by the ledger.

### Alternative F: Automatically mark imported rows reviewed

-   **Pros**: No work for the user; the queue stays short.
-   **Cons**: Defeats the purpose of verification; a wrong import would be
    indistinguishable from a confirmed one, and future model output would be
    trusted without review.
-   **Reason for Rejection**: Rejected by author: the queue exists because a
    human decision is required.

## Detailed Implementation Plan

### Target Files to Create/Modify

#### 1. `review_data.py` (Create)

*   **Type / Scope**: Python data module, Qt-free, no ledger writes.
*   **Proposed Changes**: Define frozen dataclasses `ReviewRow` and `ReviewData`.
    `ReviewRow` carries `tx_id`, `date`, `description`, `account`, `category`,
    `amount_display`, `direction`, `source`. `ReviewData` carries `total`,
    `rows`, and `counts_by_account`. Expose
    `build_review_data(ledger, amount_fn, now_fn=None) -> ReviewData`.
    It reads `ledger.get_unreconciled_transactions()`, filters out voided rows
    and reversal rows, derives the account from the transaction lines, derives
    the category label from the other posting lines, takes the amount from
    `amount_fn`, and sorts newest first then by descending id. Source hint:
    `mobile` when `imported_id` starts with `android_`, `imported` when any
    `imported_id` exists, otherwise `manual`. No formatting, no Qt, no
    statement-balance logic.

#### 2. `simple_review_tab.py` (Create)

*   **Type / Scope**: PyQt6 screen, Simple Mode only.
*   **Proposed Changes**: `class SimpleReviewTab(QWidget)` with
    `data_modified` signal. Constructor takes `(ledger, amount_fn=None,
    now_fn=None, parent=None)`. Layout: title and count line, account filter
    combo with "All accounts", a toolbar with **Mark reviewed**, **Edit**,
    **Void**, a scrollable row list, and a footer note. Each row is a checkable
    frame with date, description, account/category and right-aligned signed
    amount; double-click opens edit. Selection drives the bulk actions.
    `refresh()` rebuilds from `build_review_data`, shows the empty state
    ("Nothing to review...") or an error state with retry. `set_dark_mode`
    re-applies the theme and refreshes. Actions call
    `ledger.mark_reconciled`, `MoneyEditDialog`, or
    `ledger.void_transaction`; success emits `data_modified` and refreshes;
    failures show the ledger message and keep the row.
    `set_simple_mode` exists as a no-op so the shell's generic loop works.

#### 3. `shell_config.py` (Modify)

*   **Type / Scope**: Pure-Python navigation registry.
*   **Proposed Changes**: Append `"Simple Review"` to `SIMPLE_ONLY_SCREENS`.
    Add `SidebarEntry("Review", "Simple Review")` to `_SIMPLE_MAIN`, after
    `Simple Money` and before `Plans`, so it is visible with advanced screens
    off. No Pro entry, no change to `PRO_TABS` or `ADVANCED_TARGETS`.

#### 4. `simple_mode.py` (Modify)

*   **Type / Scope**: Pure-Python mode status registry.
*   **Proposed Changes**: Add `"Simple Review": (STATUS_SIMPLIFIED, "")` to
    `TAB_MODE_REGISTRY`. This satisfies the contract test that every screen in
    `ALL_SCREENS` has a status.

#### 5. `ui_main.py` (Modify)

*   **Type / Scope**: Application shell and wiring.
*   **Proposed Changes**:
    *   Import `SimpleReviewTab`.
    *   Add `"Simple Review"` to the local `tab_names` list, at the end after
        `"Simple Taxes"`, matching `SIMPLE_ONLY_SCREENS`.
    *   Construct `self.tab_simple_review = SimpleReviewTab(self.gl)` after the
        other Simple tabs.
    *   Add it to `self.stacked_widget` after `Simple Taxes`.
    *   Add it to the theme loop (`set_dark_mode`) and the Simple-mode loop that
        calls `set_simple_mode`.
    *   Connect `tab_simple_review.data_modified` to `_refresh_all_data`.
    *   Connect `tab_simple_money.review_requested` to `_navigate_to_target`.
    *   Include it in `_refresh_all_data`'s Simple refresh block and in the
        tab-refresh map used by `_refresh_current_tab`.

#### 6. `simple_money_tab.py` (Modify)

*   **Type / Scope**: Existing Simple Money screen.
*   **Proposed Changes**: Add a `review_requested` signal. Add a compact
    "Review" card below the import card with a count label
    (`"N transaction(s) need your review"` or the empty sentence) and a
    `Review` button that emits `review_requested`. `refresh()` updates the count
    from `len(ledger.get_unreconciled_transactions())`; the card hides nothing
    and does not add another list.

#### 7. `Changelog.md` (Modify)

*   **Type / Scope**: Release notes.
*   **Proposed Changes**: Add an `[Unreleased]` section above `[0.9.73]`
    describing the Simple Review screen. Do not bump `config.APP_VERSION` in
    this slice; `[0.9.73]` stays the newest numbered entry, so
    `test_version.py` is unaffected. New modules carry the
    `For CogniFinance ver 0.9.73` header used by the current tree.

#### 8. `test/test_review_data.py` (Create)

*   **Type / Scope**: Qt-free unit tests for the data builder.
*   **Proposed Changes**: Build a real temporary ledger with unreconciled,
    reconciled, imported, mobile-imported and voided rows. Assert: total equals
    `len(get_unreconciled_transactions())` minus voided/reversal rows; ordering
    is newest first; source hints are `mobile`/`imported`/`manual`; the account
    and category labels match the posting lines; an empty ledger returns
    `total == 0` and an empty list; amount display matches the shared helper.

#### 9. `test/test_simple_review_tab.py` (Create)

*   **Type / Scope**: PyQt6 widget tests (offscreen).
*   **Proposed Changes**: Construct the tab on a real temporary ledger. Assert
    the list and count render; marking one row reviewed calls the ledger and
    removes it; bulk mark reviews only checked rows; edit opens the dialog path
    (dialog patched to return a fixed result) and refreshes; void requires
    confirmation (patched) and calls the ledger; an external `data_modified`
    refresh rebuilds the count; the empty state text appears when the queue is
    empty; dark mode applies without raising.

#### 10. `test/test_shell_config.py` (Modify)

*   **Type / Scope**: Navigation contract tests.
*   **Proposed Changes**: Add assertions: `Simple Review` is in
    `SIMPLE_ONLY_SCREENS`; `shell_config.entry_for_target(True, False,
    "Simple Review")` exists with label `Review`; it is not in
    `ADVANCED_TARGETS`; Pro never lists it.

#### 11. `test/test_simple_money_tab.py` (Modify, if present; otherwise the existing Simple Money test file)

*   **Type / Scope**: Count card and signal test.
*   **Proposed Changes**: Assert the Review card shows the unreconciled count,
    emits `review_requested` when its button is clicked, and shows the empty
    sentence when there is nothing to review.

#### 12. `test/ui/test_app_smoke.py` (No change expected)

*   **Type / Scope**: Existing smoke coverage.
*   **Proposed Changes**: None. It already builds and refreshes every screen,
    including the new one; if it fails, the new tab must be fixed rather than
    the smoke test weakened.

### Verification Plan

*   **Build/Startup**: `python main.py` starts with `cogni_vault` importable;
    the Simple sidebar shows **Review**.
*   **Focused tests**:
    `python -m pytest test/test_review_data.py test/test_simple_review_tab.py
    test/test_shell_config.py test/test_simple_money_tab.py test/test_simple_home_tab.py -q`
*   **Gate 1**: `python -m pytest test -q --ignore=test/ui` (green, exit 0).
*   **Gate 2**: `python -m pytest test/ui -q` (green, exit 0).
*   **Manual checks at 900×600**: Review reachable with advanced screens off;
    list scrolls; toolbar stays visible; mark reviewed empties the queue and the
    Money count drops; edit and void show the ledger's messages on refusal.
*   **Rollback**: The change is additive (new files plus registry entries);
    reverting the touched files removes the screen with no data migration.

### Non-Functional Requirements

*   **Security / privacy**: No new storage, network call or model. The queue
    shows only data already visible in Simple Money. Voiding keeps the
    hash-chained audit trail.
*   **Performance**: One pass over the in-memory transaction list per refresh;
    the same order of cost as Simple Money's list. No new database reads or
    queries.
*   **Rollout / rollback**: Additive screen, no feature flag required. If the
    screen is wrong, reverting the touched files returns the app to its current
    state; reviewed flags already exist in the ledger and need no migration.



