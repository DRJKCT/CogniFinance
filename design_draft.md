# Account management: Simple Mode create and rename, append-only labels

* **Author:** (unresolved — this checkout has no git identity; add your name)
* **Status:** Draft
* **Date:** 2026-12-11

--------------------------------------------------------------------------------

## Overview

Simple Mode presents the app as Home, Money, Plans, Reports, Investments, Taxes,
Mobile Sync and Settings. Accounts are the containers money moves through, and
today every account action lives on the Pro "Accounts" screen: a chart table
behind a collapsed "More (N)" sidebar group.

This design gives Simple Mode one way to create an account in money language
from the shared quick-add form, and a name-only rename dialog. In both modes, a
rename stops rewriting the stored name on past records: the stored name becomes
a permanent reference, a label takes over display, and every account change is
written to an append-only, hash-chained event log. The account type becomes
permanent once the account is used.

## The Problem

**Rename rewrites history.** Pro's edit dialog calls `update_account`, which
rewrites the account name on transaction lines, period locks, the lock log,
budget envelopes, the budget ledger and category rules. It does not rewrite
statement balances, merchant or recurring categories, or the tax profile's
category map. Past records therefore change, references are missed, and no
audit row records that any of it happened.

**Simple users cannot create or rename.** The quick-add form lists only
existing "everyday" accounts. When the account the user needs is missing, the
Add button answers "Choose an account." and there is no way forward on that
screen. Renaming means leaving for the Pro chart and choosing among five
accounting types, which is the vocabulary Simple Mode is meant to hide.

**A lost selection can post to the wrong account.** `refresh_choices` restores
the selected account by name and falls back to index 0 — a different real
account — whenever the saved name is gone. It runs on every Home and Money
refresh, so a background import, a sync, or a rename can silently re-point a
live draft and post money to the wrong account.

**Account changes leave no record.** Create, rename and delete write no audit
rows in either mode. The transaction history covers transactions only.

**Importers discard refusals.** The sync server, the PDF import and the OFX
import ignore the result of `create_account`, so a refused creation can become
a silent success followed by a failed import.

## Goals

* Add an account from the shared quick-add form, in money language, writing
  through `create_account` with no report line and no currency override.
* Rename an account by label in both modes, leaving every posted entry and
  reference byte-identical; keep the stored name as the permanent identity.
* Record every account change (baseline, create, rename, type, delete) in a
  separate append-only, hash-chained log with account id, stored name, event,
  old and new value, UTC time, actor, surface and hash version.
* Make the type permanent once the account is used, enforced by one shared
  "account in use" predicate.
* Verify both hash chains with a version-aware verifier in the same stage that
  writes the first new-format row.
* Refuse, never substitute, a missing account or category in quick-add.
* Propagate creation refusals from sync and every importer; resolve a case
  variant to the unique existing account instead of creating a twin.
* Keep typed payee and amount; clear the form only when the ledger identity
  changes.
* Record a baseline event for accounts that exist when an older database is
  upgraded.

## Non-Goals

* Deleting or hiding accounts from Simple.
* Changing the type or currency of an account in Simple.
* Opening balances or any transaction written on account creation.
* Creating categories in Simple.
* Reverse-and-repost for `reassign_account` in this slice (its own later
  design).
* The in-app verification trigger and the external anchor (phase 4).
* A first-run onboarding step.
* Simple Sync's five-type prompt (recorded divergence).
* The unconnected Simple Settings reconciliation checkbox (separate ticket).

## Open Questions

* **Author line**: this checkout has no `git config user.name` and no
  `GIT_AUTHOR_NAME`; the name must be supplied.
* **Tax profile check**: the dialogs must refuse a type change for an account
  mapped in the tax profile's category map. Does the tax manager expose that
  lookup cleanly, or does the design need a small accessor on it?
* **Reserved names**: a relabelled account's stored name stays reserved, so a
  later account cannot reuse it. The refusal message names the hidden holder.
  Confirm this is acceptable before implementation.

--------------------------------------------------------------------------------

## Technical Plan (Architecture)

### Shape

Two append-only hash chains, kept apart on purpose:

* the existing transaction history, which records financial events;
* a new account-events chain, which records identity events (baseline, create,
  rename, type, delete).

Folding account events into the transaction history was rejected: that table
cannot safely gain a unique hash constraint, its columns are nullable, and every
reader and count test would have to learn a new row kind. A separate table can
be strict from its first row, and the transaction chain is left untouched.

```text
                    UI: Simple (Home, Money) and Pro (Accounts)
                                   |
             +---------------------+---------------------+
             |                                           |
    shared quick-add form                        Accounts screen
    (create link, rename link)                   (Shown as, type, delete)
             |                                           |
             +---------------------+---------------------+
                                   |
                              ledger.py
             +---------------------+---------------------+
             |                     |                     |
       account rows          write guards          event append
    (stored name + label)  (_account_in_use)   (same cursor, same commit)
             |                     |                     |
       sql_accounts          ledger-owned +        sql_account_events
                             engine tables          (account chain)
                                                           |
                                            sql_transaction_history
                                              (transaction chain, v1/v2)
```

### Data model

**`sql_accounts`** gains one column, `label TEXT NULL`. Empty or NULL means
"show the stored name". The stored name stays the primary key and every
reference — transaction lines, period locks, budget envelopes, the budget
ledger, category rules, statement balances, merchant and recurring rows, engine
holdings, and the tax profile's category map — keeps using it.

**`Account`** gains `id` and `label` alongside the stored `name`. The display
rule lives in one accessor, `account_display_label(name)`, never in a screen.

**`sql_account_events`** (new):

| column | meaning |
| --- | --- |
| `id` | row id; also the chain order |
| `account_id` | `sql_accounts.id`; survives a deleted account whose name is later reused |
| `stored_name` | the account's permanent name |
| `event` | `baseline`, `create`, `rename`, `type`, `delete` |
| `old_value`, `new_value` | the changed field, or the account's type/name at create |
| `changed_at` | UTC with an explicit offset |
| `actor` | `local user`, `system`, or the OS account where available |
| `surface` | `simple`, `pro`, `import`, `sync`, `investment`, `crypto`, `seed`, `migration` |
| `reason` | optional text |
| `hash_version` | 1 or 2; stored per row |
| `prev_hash`, `row_hash` | `NOT NULL`; `UNIQUE(prev_hash)` |

**`sql_transaction_history`** gains `actor`, `surface` and `hash_version`.
Existing rows get `NULL` version (read as 1) and keep their local-time strings.
New rows use UTC with an offset. The version is stored per row, not per chain.

### Ledger API

```text
set_account_label(stored_name, label, actor, surface) -> (ok, message)
change_account_type(stored_name, new_type, actor, surface) -> (ok, message)
account_display_label(stored_name) -> str
_account_in_use(stored_name) -> list[str]        # blocking reason per table
_insert_account(cur, ...) -> (inserted: bool, account_id: int)
_append_event(cur, event, ...) -> int            # returns the new row id
```

* `set_account_label` trims, writes nothing when unchanged, refuses a label that
  collides (case-insensitively) with another account's stored name or label, and
  writes one `rename` event.
* `change_account_type` validates the type exactly as `Account.__init__` does,
  refuses when `_account_in_use` is non-empty, clears an incompatible
  `report_line` and returns the sentence saying so, and writes one `type` event.
* The Pro dialog's save calls a private `update_account_details(name, label,
  new_type, actor, surface)` that runs both methods on one cursor and one
  commit, so a refused type cannot leave the label applied.
* `set_account_currency` is re-keyed to the stored name, and the
  currency-capable rule (Asset/Liability only) moves into the ledger.
* `delete_account` consults `_account_in_use`. A period lock counts as use, so
  a locked account is refused; no lock rows are removed.

### Account in use

One predicate, one closed list: posted transaction lines; period locks and the
period-lock log; budget envelopes (`category_name`, which is the envelope key,
and `linked_coa_account`); the budget ledger; category rules; statement
balances; merchant and recurring category columns; investment and crypto
holdings (probed only when those tables exist). The tax profile's category map
lives outside the ledger; both dialogs ask the tax manager before a type change.

### Event append and concurrency

The append helper takes a caller-supplied connection and cursor and never opens
its own transaction. The write lock is taken by the outermost writer —
`create_account`, `set_account_label`, `change_account_type`,
`update_account_details`, `delete_account`, `record_transaction` and the batch
openers — with `BEGIN IMMEDIATE`. `begin_transaction` moves from `BEGIN` to
`BEGIN IMMEDIATE`; the helper asserts it is inside a write transaction. The
account change and its event share one cursor and one commit.

If the lock cannot be taken within the busy timeout, the whole change rolls back
and the caller receives one stated message ("The ledger is busy; nothing was
changed. Try again.") rather than a raw SQLite string. The one unsafe existing
caller is `reassign_account`, which is out of this slice.

### Payload and verification

The version-1 history payload is frozen byte-identical to today's string. The
version-2 payload is canonical: JSON with sorted keys, containing the existing
fields plus actor, surface and the change hash version. The account chain uses
the same canonical form from its first row.

`verify_audit_chain_integrity` gains a per-row branch on `hash_version` and a
second walk for the account chain. A golden-hash test pins one v1 row and one v2
row per chain. The quarterly deep check must pass after v2 rows exist. The last
verification result (time, ok/failed, rows checked, head hash, per chain) is
persisted and shown in the audit tab; until a verification has run, events are
labelled unverified. Truncation of the newest rows remains undetectable until
the phase-4 anchor.

### Migration and downgrade

* Add `label` to `sql_accounts` and the three history columns in the existing
  `_init_db` add-column loop; the loop's table list gains
  `sql_transaction_history`.
* Create `sql_account_events` with `CREATE TABLE IF NOT EXISTS`.
* Write a durable schema marker in `sql_ledger_meta`.
* Keep the migration idempotent and lock-protected (`BEGIN IMMEDIATE`); the
  quarterly deep-check subprocess opens the same file and will run `_init_db`.
* Write one `baseline` event per upgraded database as the chain's first row,
  with the account count and the upgrade time.
* Downgrade: an older build ignores the label and can still rewrite stored
  names, so the stored name wins; a pre-change backup is the only rollback, and
  restoring it loses labels and events; the older build writes no events, so the
  chain verifies but its content is incomplete.

### Display

One accessor, one closed list. Every account combo carries the label as text
and the stored name as item data, and reads the identity back with
`currentData()`. Every render site either shows the label or is on the
do-not-relabel list (audit trail, journal CSV identity column, sync wire
format). Sorting and searching follow the label where it is displayed.

| Site | Ruling |
| --- | --- |
| Pro accounts table | label text; stored name in the row's user data; sort by label |
| add/edit, budgets, category rules, tax profile, investments, crypto, plans, quick-add combos | label text; stored name as item data |
| quick-add disclosure line | label |
| `home_data` account rows, category labels, `top_categories` | label for display; stored name for keys and sorting |
| budget envelopes and category rules | linked account's label; stored name stays the key |
| balance sheet, income statement, trial balance, graphs, report builders, dynamic report, Simple reports | label in human columns |
| XLSX/CSV exports | human columns label; identity columns stored name |
| journal CSV | stored name in the identity column; one appended label column |
| audit trail | stored name; label alongside where shown |

### Quick-add selection

Two states, not one: **no selection yet** keeps today's default (first everyday
account); **saved selection gone** sets no selection, keeps the payee and
amount, shows a status line naming the missing account, refuses Add, and logs a
warning. The Category combo's existing placeholder already produces the refusal
behaviour; the Money filter falls back to "All accounts".

### Draft lifetime and rebind

`discard_draft` is found by walking the object tree with the tour's existing
helper; if a form still reports a draft after the walk, the swap aborts. It runs
on the practice swap in and out and on the post-unlock rebind. A mode switch
does not clear. The rebind reuses the same walker so `QuickAddBody.ledger` never
goes stale.

### Imports and sync

One resolution ladder: exact stored name, then case-insensitive stored name,
then a unique label. Two matches refuse with a message naming the collision; a
label is never identity and never enters posted data or the hash payload. The
sync wire keeps stored names only. The sync server, OFX and PDF paths propagate
the ledger's real result, and the PDF path resolves its hard-coded "checking
Account" to the existing "Checking Account".

### Audit reader

The tab gains an account-events section (or a merged view with a source
column). Rows show when, event, account label and stored name, old to new,
actor, surface, reason and verification status. The date filter uses the event
time for account events. The detail view branches for rows without a transaction
id. The reader shows an empty section when the table is absent and follows a
ledger swap.

### Critical User Journeys

**CUJ 1: create an account while recording a transaction.**
Given a Simple user on Money with the form partly filled and no matching
account; when they follow "New account…", type a name, answer "money I have" or
"money I owe", and save; then the account is created with no report line and
base currency, one `create` event is written, the new account is selected in the
form, the payee and amount are intact, and Home and Pro's lists show it.

**CUJ 2: rename an account.**
Given an account with history; when the user renames it from Simple (everyday
list, name only) or Pro ("Shown as", permanent name beneath); then only the
label changes, one `rename` event is written, transaction lines, balances,
reconciliation and rules are unchanged, and every screen updates.

**CUJ 3: the selected account disappears.**
Given a half-filled form whose selected account was removed by an import or a
sync; when the list refreshes; then the account field is unselected, the payee
and amount remain, Add refuses with a message naming the account, and a warning
is logged. It never posts to another account.

**CUJ 4: upgrade an older database.**
Given a database written before this change; when the app opens it; then the
label column and event table appear, one `baseline` event records the existing
accounts, the schema marker is written, and the chains verify.

**CUJ 5: read the account log.**
Given a rename; when the user opens the audit tab; then the event appears with
old and new label, actor, surface and time, and the header shows the last
verification result or "unverified".

--------------------------------------------------------------------------------

## Alternatives Considered

### Alternative A: Overwrite the stored name (today's Pro behaviour)

* **Pros**: no new column, no display mapping, and a rename appears everywhere
  immediately.
* **Cons**: rewrites past records on transaction lines, period locks, the lock
  log, budget envelopes, the budget ledger and category rules; misses statement
  balances, merchant and recurring categories, and the tax profile's category
  map; writes no audit row.
* **Reason for Rejection**: Rejected by author: past records must not change,
  and the missed references leave the books inconsistent.

### Alternative B: New account, hide the old one

* **Pros**: history stays under the old name; no label column; no display
  mapping.
* **Cons**: needs a transfer entry, splits history across two accounts, and
  requires repointing rules, envelopes and imports; the old account lingers.
* **Reason for Rejection**: Rejected by author: a transfer and a permanent split
  are heavier than the problem.

### Alternative C: Fold account events into the transaction history

* **Pros**: one chain, one verifier, one reader, one truncation surface.
* **Cons**: the existing table cannot safely gain `UNIQUE(prev_hash)`; its
  columns are nullable; every history reader and count test would have to learn
  a new row kind; the payload version branch is still needed.
* **Reason for Rejection**: Rejected by author: a separate table can be strict
  from its first row and leaves the transaction chain untouched. The audit tab
  can merge the two views at read time.

### Alternative D: A new Simple-only Accounts screen

* **Pros**: a plain list with add and rename; no Pro screen change; self
  contained.
* **Cons**: six or seven hand-maintained registrations, a duplicate sidebar
  label, a contract test that rejects extra registry entries, and the tab is a
  bare `QWidget` whose actions live on `BudgetApp`.
* **Reason for Rejection**: Rejected: the cost exceeds a dialog with no user
  benefit.

### Alternative E: Simplify the existing Accounts tab in place

* **Pros**: one owner for account management; no new screen.
* **Cons**: the tab is a bare `QWidget` whose table and actions live on
  `BudgetApp`; a second presentation needs an extraction first.
* **Reason for Rejection**: Deferred, not rejected: possible later once the
  screen is a class.

### Alternative F: "Add account…" as a combo row

* **Pros**: no new control; discoverable in the dropdown.
* **Cons**: breaks the disclosure line, the Add guard, keyboard behaviour,
  cancel and restore, the post-create selection, and the empty list.
* **Reason for Rejection**: Rejected: the combo is a value selector, not an
  action menu.

### Alternative G: Clear the draft on tab exit

* **Pros**: simple; removes stale selections.
* **Cons**: misses the refresh-driven re-pointing; fires on a same-tab click;
  loses typed work; Pro keeps its drafts for the same operation.
* **Reason for Rejection**: Rejected: it does not cover the real path and it
  costs work the user typed.

### Alternative H: Navigation-based rename (a door to the Pro screen)

* **Pros**: reuses the existing Accounts screen; no new dialog.
* **Cons**: the destination is a collapsed sidebar entry with no banner or
  highlight; it shows five accounting types, the whole chart, a currency picker
  and an unconfirmed Delete; auto-expand needs new sidebar state and rebuilds
  unchecked; auto-return needs a completion signal the edit dialog does not
  have; a signpost modal adds a click whose sentence fits on the control.
  Leaving the tab to rename also puts the half-filled form at risk.
* **Reason for Rejection**: Rejected: four variants (plain door, auto-expand,
  auto-return, signpost) all pay navigation-state costs and put the Pro
  vocabulary and Delete in front of a Simple user.

### Alternative I: Name-only rename without a label (log the cascade)

* **Pros**: no schema change, no display mapping; the audit log records the
  change.
* **Cons**: past records still change; the log records the rewrite but does not
  prevent it; references are still missed.
* **Reason for Rejection**: Rejected by author: append-only requires the stored
  name to stay fixed.

### Alternative J: Name-based type inference, or a default type with no question

* **Pros**: no question at creation.
* **Cons**: name rules fail on "Visa", "Savings" and "Mom's loan"; the only
  existing helper defaults to Expense, which turns an account into a category;
  a default records money owed as money held, permanently.
* **Reason for Rejection**: Rejected: both produce silent, permanent
  miscategorisation.

### Alternative K: Editable balance on creation

* **Pros**: the form can match the bank statement.
* **Cons**: needs an opening-balance transaction and a counterpart account the
  seed does not have; writes a transaction the user did not describe.
* **Reason for Rejection**: Rejected: it turns account creation into an
  unannounced journal entry.

### Alternative L: Delete in Simple

* **Pros**: removes a mistaken account.
* **Cons**: the Pro delete is unconfirmed and unaudited, and it removes
  period-lock rows; a Simple user could delete a mistyped account with one
  click.
* **Reason for Rejection**: Rejected by author: too destructive for the Simple
  surface.

## Non-Functional Requirements

*   **Security and privacy**: the event log stores account names and labels,
  never amounts; the database remains SQLCipher-encrypted; no new network path
  is added. Labels can be sensitive ("Mom's loan"), which is the same exposure
  as today's stored names.
*   **Performance**: the event table grows with account changes, not
  transactions; `_account_in_use` runs only on type, currency and delete; the
  display accessor reads in-memory data; the label column rides the existing
  single account select rather than a per-row query.
*   **Rollout and rollback**: columns are additive and the event table is new;
  no posted data is rewritten. A pre-change backup is the rollback. An older
  build ignores the label but can still rewrite stored names and writes no
  events; the schema marker records that the file was upgraded.
*   **Compatibility**: journal CSV, the sync wire format and the audit trail
  keep stored names; the journal CSV gains one appended label column; imports
  and sync resolve names through the stated ladder.

--------------------------------------------------------------------------------

## Detailed Implementation Plan

### Target Files to Create/Modify

#### 1. `ledger.py` (Modify)

*   **Type / Scope**: Core accounting engine.
*   **Proposed Changes**:
    *   `Account`: add `id` and `label`; keep `name` as the stored name.
    *   `_load_from_db`: select `id, name, account_type, report_line, currency,
      label`; construct `Account` with id and label.
    *   `_init_db`: add `label` to the `sql_accounts` add-column entry; add
      `actor`, `surface`, `hash_version` for `sql_transaction_history` and add
      that table to the loop's list; create `sql_account_events` with
      `CREATE TABLE IF NOT EXISTS`, non-null hashes and `UNIQUE(prev_hash)`;
      write the schema marker into `sql_ledger_meta`.
    *   New `_insert_account(cur, ...) -> (inserted, id)` used by
      `create_account`, the seed block and `import_ledger_csv`; only a real
      insert writes a `create` event.
    *   New `set_account_label`, `change_account_type`,
      `update_account_details` (private, one cursor/commit),
      `account_display_label`, `_account_in_use`.
    *   `create_account`: accept `actor`/`surface`, route through
      `_insert_account`, capture the id, write the event.
    *   `set_account_currency`: resolve the stored name, enforce the
      currency-capable rule in the ledger.
    *   `delete_account`: consult `_account_in_use`; refuse when any
      reference exists, including a period lock or lock-log row; write the
      event only when it proceeds. No lock rows are removed.
    *   `_log_history` / new `_append_event`: caller-supplied cursor, assertions
      inside a write transaction, canonical v2 payload; `begin_transaction`
      changes to `BEGIN IMMEDIATE`.
    *   `verify_audit_chain_integrity`: per-row `hash_version` branch, v1 payload
      frozen, v2 canonical; add the account-chain walk.
    *   `export_journal_csv`: append one `Account Label` column; keep the
      identity column as the stored name.
    *   Remove `update_account` at stage 3 (a thin shim during stage 2).
    *   `reassign_account`: unchanged in this slice; its docstring records the
      out-of-scope reverse-and-repost decision.

#### 2. `audit.py` (Modify)

*   **Type / Scope**: Audit reader.
*   **Proposed Changes**: add account-event query methods; tolerate a missing
  events table (empty result, not an exception); keep the transaction query
  unchanged.

#### 3. `audit_tab.py` (Modify)

*   **Type / Scope**: Audit UI.
*   **Proposed Changes**: account-events section or merged view with a source
  column; filter vocabulary for account events; detail view for rows without a
  transaction id; verification-status header; re-point the reader when the
  ledger is swapped.

#### 4. `ui_main.py` (Modify)

*   **Type / Scope**: Shell and Pro accounts screen.
*   **Proposed Changes**: Pro dialog name field becomes "Shown as" with the
  permanent name visible; save calls `update_account_details`; currency write
  uses the stored name; accounts table shows the label and keeps the stored name
  in the row's user data; row identity is read from column 0 of the selected
  row; refresh fan-out after account changes; remove the `update_account` shim
  at stage 3.

#### 5. `quick_add.py` (Modify)

*   **Type / Scope**: Shared quick-add form (two instances: Home and Money).
*   **Proposed Changes**: "New account…" and "Rename account…" links; the
  create dialog (name + have/owe) and the rename dialog (everyday list, name
  only); selection restore distinguishes "no selection yet" from "saved
  selection gone" (`setCurrentIndex(-1)`, status line, refuse Add, log); `_kind`
  checks membership; disclosure line shows the label; account combos carry the
  stored name as item data.

#### 6. `simple_money_tab.py` (Modify)

*   **Type / Scope**: Simple Money screen.
*   **Proposed Changes**: filter combo shows labels with stored-name data;
  refresh path stays the single route that re-reads accounts.

#### 7. `simple_home_tab.py` (Modify)

*   **Type / Scope**: Simple Home screen.
*   **Proposed Changes**: account card shows labels; the form is the shared one,
  so creation and rename links are inherited.

#### 8. `home_data.py` (Modify)

*   **Type / Scope**: Simple Mode data rows.
*   **Proposed Changes**: account rows carry both stored name and label; show
  and sort by label; category labels and `top_categories` resolve the linked
  account's label.

#### 9. `money_data.py` (Modify)

*   **Type / Scope**: Money screen rows.
*   **Proposed Changes**: transaction rows and category labels show the label
  of the account they come from.

#### 10. `money_edit_dialog.py` (Modify)

*   **Type / Scope**: Simple transaction editor.
*   **Proposed Changes**: account combos show labels, keep stored names as item
  data, and read them back with `currentData()`.

#### 11. `plans_data.py`, `plans_dialogs.py` (Modify)

*   **Type / Scope**: Plans data and dialogs.
*   **Proposed Changes**: envelope rows and account combos show labels; the
  stored name stays the key; the rename scope message is unchanged.

#### 12. `budgets_tab.py`, `category_rules_tab.py` (Modify)

*   **Type / Scope**: Pro budget and rules screens.
*   **Proposed Changes**: account combos show labels with stored-name data;
  envelope and rule rows show the linked account's label.

#### 13. `tax_profile_dialog.py`, `tax_profile.py` (Modify)

*   **Type / Scope**: Tax profile mapping.
*   **Proposed Changes**: account combos show labels; expose a small accessor
  the dialogs use to refuse a type change for a mapped account.

#### 14. `reconcile_tab.py`, `recurring_tab.py` (Modify)

*   **Type / Scope**: Pro reconcile and recurring screens.
*   **Proposed Changes**: replace `addItems(names)` with label text plus
  stored-name data; read the identity back with `currentData()`.

#### 15. `add_edit_tab.py`, `ui_transactions_tab.py` (Modify)

*   **Type / Scope**: Pro add/edit and transaction list.
*   **Proposed Changes**: account combos show labels with stored-name data;
  rendered rows show labels.

#### 16. `investments_tab.py`, `simple_investments_tab.py`, `investment_forms.py` (Modify)

*   **Type / Scope**: Investment forms.
*   **Proposed Changes**: cash, brokerage and wallet account combos show labels
  and read stored names from item data.

#### 17. `investment_engine.py`, `crypto_engine.py`, `csv_posters.py` (Modify)

*   **Type / Scope**: Engines that create accounts and post transactions.
*   **Proposed Changes**: pass `actor`/`surface` to account creation and
  transaction posting; no behaviour change.

#### 18. `graphs.py`, `simple_reports_tab.py`, `report_builders.py`, `html_renderers.py`, `dynamic_report_widget.py` (Modify)

*   **Type / Scope**: Charts and report renderers.
*   **Proposed Changes**: render account labels in human-facing columns; keys
  stay stored names.

#### 19. `import_manager.py`, `ofx_import.py` (Modify)

*   **Type / Scope**: Importers.
*   **Proposed Changes**: propagate `create_account`'s result; resolve a
  case-variant name to the unique existing account; resolve the PDF path's
  hard-coded "checking Account" to the seed "Checking Account"; pass
  `surface="import"`.

#### 20. `desktop_sync_server.py`, `sync_tab.py` (Modify)

*   **Type / Scope**: Phone sync.
*   **Proposed Changes**: accept stored names only; return the ledger's real
  result; pass `surface="sync"`; keep unknown-account handling for genuinely
  unknown names.

#### 21. `tour_practice.py`, `ui_helpers.py` (Modify)

*   **Type / Scope**: Practice-ledger swap and shared UI helpers.
*   **Proposed Changes**: move the object walker to `ui_helpers` so both the
  swap and the unlock rebind use it; find and run `discard_draft`; abort the
  swap if a draft survives.

#### 22. `config.py` (Modify)

*   **Type / Scope**: App configuration.
*   **Proposed Changes**: expose the OS account name used as `actor` where
  available; a constant is the fallback.

#### 23. `concepts_brief.md` (Modify)

*   **Type / Scope**: Approved brief.
*   **Proposed Changes**: record the two-chain decision and the corrections
  already folded in; keep it as the intake source for this design.

#### 24. Tests (Create and Modify)

*   **Create `test/test_quick_add.py`**: selection states, create and rename
  links, `_kind` membership, disclosure labels.
*   **Create `test/test_account_events.py`**: event schema, chain verifies,
  v1 and v2 golden hashes, atomic rollback, baseline row, concurrency (no lock
  error, no duplicate `prev_hash`), account-chain verifier.
*   **Create `test/test_simple_money_tab.py`**: filter labels, refresh after
  create and rename.
*   **Modify `test/test_audit_chain_integrity.py`**: v2 rows verify; account
  chain verifies; the quarterly command passes on an upgraded database.
*   **Modify `test/test_forensic_integrity.py`, `test/test_engines.py`**:
  existing assertions still pass with v2 rows.
*   **Modify `test/test_imports.py`**: CSV round trip with a relabelled account
  creates no duplicate; refusal propagation; the label column is appended.
*   **Modify `test/test_ui.py` and `test/ui/test_accounts_currency.py`**: Pro
  dialog label/type/currency split; row identity by stored name.
*   **Modify `test/test_simple_home_tab.py`**: Add without choosing an account
  still refuses; no selection is not silently replaced.
*   **Modify `test/test_tour_practice.py`**: the swap discards a draft in both
  directions; `test_ledger_rebind.py` covers the nested rebind.
*   **Modify `test/test_home_data.py`**: label display and sorting.
*   **Modify `test/test_budget_engine_invariants.py`**: docstring no longer
  describes a rename cascade.
*   **Modify `test/test_fx.py`**: unchanged for `reassign_account`; the test
  stays as the cross-currency guard.

### Verification Plan

*   **Compilation**: `python -m compileall .` (or import the touched modules)
  reports no syntax errors.
*   **Unit tests**: `python -m pytest` over `test/` and `test/ui/`; the new
  files above and the existing suite pass. The environment used for the tests
  must have the project's dependencies installed.
*   **Deep check**: the app's quarterly runner (`TestRunnerManager` path over
  `test/`, pointed at a live database) exits zero on an upgraded database.
*   **Manual**: open an old database and confirm the label column, event table,
  schema marker and baseline event; run the Simple tour and confirm no draft
  crosses ledgers; import a CSV with a relabelled account and confirm no
  duplicate.
*   **Static checks**: no new bare `currentText()` account identity; no
  `simple_*` module calls `delete_account`.

--------------------------------------------------------------------------------
