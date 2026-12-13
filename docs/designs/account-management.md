# Account management: Simple Mode create and rename, append-only labels

* **Author:** (unresolved — this checkout has no git identity; add your name)
* **Status:** Approved (residual findings recorded in the consolidated review report)
* **Date:** 2026-12-11

--------------------------------------------------------------------------------

## Overview

Simple Mode presents the app as Home, Money, Plans, Reports, Investments, Taxes,
Mobile Sync and Settings. Accounts are the containers money moves through, and
today every account action lives on the Pro "Accounts" screen behind a collapsed
sidebar group.

This design gives Simple Mode one way to create an account in money language from
the shared quick-add form, and a label-only rename dialog. In both modes a rename
stops rewriting the stored name on past records: the stored name is the permanent
identity, a label takes over display, and every account change is written to an
append-only, hash-chained event log. The type becomes permanent once the account
is used.

## The Problem

* **Rename rewrites history.** `update_account` rewrites the name on transaction
  lines, period locks, the lock log, budget envelopes, the budget ledger and
  category rules, and misses statement balances, merchant and recurring
  categories, and the tax profile's category map. No audit row records it.
* **Simple users cannot create or rename without leaving Simple for the Pro screen.** The quick-add form lists only
  existing "everyday" accounts (the `home_data.everyday_accounts` filter: Asset
  or Liability with no report line, Cash and Cash Equivalents, or Credit Cards).
  Renaming means the Pro chart and five accounting types.
* **A lost selection can post to the wrong account.** `refresh_choices` restores
  by name and falls back to index 0 — a different real account — on every Home
  and Money refresh, including when nothing was selected.
* **Account changes leave no record.** Create, rename and delete write no audit
  rows.
* **Importers discard refusals.** The sync server, PDF and OFX paths ignore
  `create_account`'s result.

## Goals

* Create an account from the shared quick-add form in money language: "money I
  have" = Asset, "money I owe" = Liability, with no report line and base currency.
* Rename by label in both modes; every posted entry and reference unchanged.
* Record every account identity change in a separate append-only, hash-chained
  log: baseline, create, rename, type, delete, and report-line or currency edits.
* Lock the type once the account is used, through one shared predicate.
* Verify both chains with a version-aware verifier in the same phase as the first
  v2 row; persist the last result; make absence of the account chain a failure.
* Refuse, never substitute, a missing account or category in quick-add; propagate
  creation refusals from sync and importers; repair pre-existing case variants.
* Keep typed payee and amount; clear the form only when the ledger identity
  changes.

## Non-Goals

* Deleting or hiding accounts in Simple.
* Changing type or currency in Simple.
* Opening balances, categories, or a first-run onboarding step.
* Reverse-and-repost for `reassign_account` (its own later design).
* The in-app verification trigger and the external anchor (deferred work).
* Simple Sync's five-type prompt (tracked in the concepts brief).
* The unconnected Simple Settings reveal checkbox (tracked separately).

--------------------------------------------------------------------------------

## Technical Plan (Architecture)

### Shape

Two append-only hash chains: the existing transaction history (financial events)
and a new `sql_account_events` (identity events). They stay separate because the
legacy table cannot safely gain a strict unique hash constraint and every history
reader would have to learn a new row kind. The account chain is canonical from
its first row.

```text
                 UI: Simple (Home, Money) and Pro (Accounts)
                                |
             +------------------+------------------+
             |                                     |
     shared quick-add form                    Accounts screen
     (create link, rename link)               (Shown as, type, delete)
             |                                     |
             +------------------+------------------+
                                |
                           ledger.py
             +------------------+------------------+
             |                  |                  |
       account rows        write guards       event append
   (stored name + label)  (_account_in_use)  (same cursor/commit)
             |                  |                  |
       sql_accounts      ledger + engine      sql_account_events
                         tables                + chain head
                                                    |
                                       sql_transaction_history (v1/v2)
```

### Data model

* `sql_accounts`: add `label TEXT NULL` (NULL or empty shows the stored name).
  The table's key is `id INTEGER PRIMARY KEY AUTOINCREMENT`; `name TEXT UNIQUE`
  is the stored name.
* `Account`: add `id`, `label`; add a `display_label` property that falls back to
  the stored name (the established pattern, like `Account.subcategory`).
* `sql_account_events` (new; `id`, `account_id`, `stored_name`, `event`, `changed_at`, `actor`, `surface`, `prev_hash`, `row_hash` are NOT NULL; `field`, `old_value`, `new_value`, `reason` are nullable):

| column | meaning |
| --- | --- |
| `id` | chain order |
| `account_id` | `sql_accounts.id` |
| `stored_name` | the account's permanent name |
| `event` | `baseline`, `create`, `rename`, `type`, `report_line`, `currency`, `delete` |
| `field` | the field changed (`label`, `type`, `report_line`, `currency`), or NULL for create/baseline/delete |
| `old_value`, `new_value` | values before/after; baseline records the account type in `new_value` |
| `changed_at` | UTC ISO-8601 with `+00:00` |
| `actor` | `local user`, `system`, or the OS account name |
| `surface` | `simple`, `pro`, `import`, `sync`, `investment`, `crypto`, `seed`, `migration`, `test`, `unknown` |
| `reason` | optional short text |
| `prev_hash`, `row_hash` | NOT NULL; `UNIQUE(prev_hash)` |

* `sql_transaction_history`: add `actor`, `surface`, `hash_version`. Existing rows
  get NULL version (read as 1) and keep their local-time strings; new rows use
  UTC with an offset.

### Ledger API

```text
create_account(name, acc_type, report_line=None, currency=None,
               actor="local user", surface="unknown")
set_account_label(stored_name, label, actor, surface)
change_account_type(stored_name, new_type, actor, surface)
update_account_details(stored_name, label, new_type, currency,
                       actor, surface)          # one cursor, one commit
account_display_label(stored_name) -> str
set_account_report_line(stored_name, report_line, actor, surface)
_account_in_use(stored_name) -> list[str]
_insert_account(cur, name, acc_type, report_line, currency, actor, surface)
    -> (inserted: bool, account_id: int)
_append_event(cur, event, ...) -> int
begin_transaction() -> BEGIN IMMEDIATE
```

* `set_account_label` trims, no-op writes nothing, refuses a case-insensitive
  collision with another account's stored name or label, and writes one event.
* `change_account_type` validates the type exactly as `Account.__init__` does,
  refuses when `_account_in_use` is non-empty (the predicate includes the tax
  map), clears an incompatible `report_line` with the sentence "Its report line
  was cleared since it no longer applies under the new type.", and writes the
  type event plus a separate `report_line` event (old = line, new = NULL).
* `update_account_details` runs label, type and currency on one cursor and one
  commit; a refusal anywhere rolls all three back.
* `set_account_currency` enforces the Asset/Liability rule in the ledger and
  writes a `currency` event.
* `delete_account` consults `_account_in_use`; a period lock counts as use, so a
  locked account is refused and no lock rows are removed. A Pro confirmation
  names the account before deleting.
* Each writer republishes in-memory state: `Account.label`, `Account.account_type`
  and `Account.currency` are updated, and `delete_account` drops the entry.
* `actor`/`surface` default for tests and internal callers; every production call
  site passes them explicitly (table below).

| Call site | actor | surface |
| --- | --- | --- |
| Simple create/rename dialogs | OS account or `local user` | `simple` |
| Pro add/edit/delete | OS account or `local user` | `pro` |
| Seed block | `system` | `seed` |
| Baseline rows | `system` | `migration` |
| OFX/PDF/CSV import | `local user` | `import` |
| Sync server | `local user` | `sync` |
| Investment engine | `local user` | `investment` |
| Crypto engine | `local user` | `crypto` |
| Tests and internal defaults | `system` | `test` or `unknown` |

For transaction rows, `record_transaction(..., actor, surface)` and
`_log_history(..., actor, surface)` take keyword arguments with defaults
`local user` and `unknown`; `post_simple_transaction`, `transfer_funds`,
`edit_transaction` and `void_transaction` pass the caller's surface (`simple` or
`pro`); imports, sync and the engines pass their own.

### What "used" means

One predicate, `_account_in_use`, returns a message per reference. It is the sole
gate for type, currency and delete. The list is exhaustive: a new reference table
is a defect until it is added here.

| Table.column | Message |
| --- | --- |
| `sql_transaction_lines.account_name` | "It is used by posted transactions." |
| `sql_period_locks.account_name`, `sql_period_lock_log.account_name` | "Its periods are locked." |
| `sql_budget_envelopes.category_name`, `sql_budget_envelopes.linked_coa_account` | "It is linked to a budget envelope." |
| `sql_budget_ledger.category_name` | "It has budget history." |
| `sql_category_rules.category` | "A category rule uses it." |
| `sql_statement_balances.account_name` | "Reconciliation checkpoints use it." |
| `sql_merchant_draft.category_suggested`, `sql_merchant_pattern.category`, `sql_merchant_blacklist.category` | "Merchant memory uses it." |
| `sql_recurring_draft.category`, `sql_recurring_pattern.category`, `sql_recurring_blacklist.category` | "Recurring rules use it." |
| `sql_investment_holdings.account_name` | "An investment holding uses it." |
| `sql_crypto_holdings.account_name` | "A crypto holding uses it." |
| `tax_profile.data_json` (`category_map` values: bare names and `{account, sign}` entries) | "The tax profile maps it." |

Engine tables are probed only when present (`sqlite_master` lookup). The refusal
joins the matched messages. Historical tables mean some accounts can never be
deleted or retyped; that is the intended consequence.

### Event append and concurrency

The helper takes a caller-supplied cursor and never opens its own transaction.
The write lock belongs to the outermost writer: `create_account`,
`set_account_label`, `change_account_type`, `update_account_details`,
`delete_account`, `record_transaction`, `_load_from_db`'s seed block,
`import_ledger_csv` and the batch openers take `BEGIN IMMEDIATE` through
`begin_transaction`. The helper asserts `conn.in_transaction`; a missing lock is
a programming error. On lock timeout the change and its event roll back and the
caller shows "The ledger is busy; nothing was changed. Try again."
The lock helper is `_write_tx()`: it takes `BEGIN IMMEDIATE` when the connection
is not already in a transaction, reuses an active batch
(`_active_transaction_conn`), and raises on a nested call from a non-batch writer.
Each listed writer calls it once at entry.

### Payload and verification

* **v1 (frozen):** the existing string
  `f"{tx_id}{change_type}{changed_at}{date}{description}{lines_json}{change_reason or ''}{prev_hash}"`.
* **v2:** `json.dumps` of a dict with sorted keys, `separators=(",", ":")`,
  `ensure_ascii=False`, over
  `{tx_id, change_type, changed_at (UTC +00:00), date, description, lines_json
  (raw string), change_reason, actor, surface, hash_version, prev_hash}`.
* **Account chain:** the same canonical JSON over
  `{account_id, stored_name, event, field, old_value, new_value, changed_at,
  actor, surface, reason, prev_hash}`; genesis `prev_hash` is 64 zeros.
* **Version:** per row; NULL reads as 1.
* **Golden tests** use a fixed actor/surface/date and pin the exact string and
  SHA-256 for one v1 row, one v2 row and one `create` event with a fixed account
  id, name and type.
* **Chain heads:** `sql_ledger_meta` keys `account_head_id`, `account_head_hash`,
  `account_head_count` (and `tx_head_*`). Each append updates the head in the
  same commit. The verifier fails on absence, a short count, or a mismatched head.
  The transaction head is adopted at migration and marked "adopted at upgrade";
  edits before adoption are not detectable.
  `verify_audit_chain_integrity` keeps the `(ok, message)` return: it walks the
  transaction chain, then the account chain, fails if either fails, and names
  each chain and the failing row. An empty chain passes only when the migration
  wrote genesis head values (`head_id = 0`, `head_hash` = 64 zeros, `count = 0`);
  otherwise it is a failure.
* **Failed verification:** `last_verify_*` is NULL until the first verification,
  and NULL means unverified. A verification runs immediately after migration and
  when the audit tab opens; the in-app trigger and anchor are deferred. On a
  failed result the audit tab shows the failure and the app refuses new account
  writes until a re-verification passes; recovery is a re-verify (clears only on
  pass) or the documented backup restore. An absent table renders an empty
  section and raises the failure flag.
* **Threat model:** tamper-evident against edits; not proof against a holder of
  the database key. The deferred external anchor is the outside evidence.

### Migration and downgrade

* Register a `ledger` module with `schema_migrations.run_migrations`: v1 is the
  current schema, v2 is this change. The migration guards the `ALTER` with the
  existing add-column helper, probes `sql_transactions` (not the seeded
  `sql_accounts`) for user data, and the runner takes its encrypted pre-migration
  backup.
* The v2 migration creates `sql_account_events`; `_init_db` keeps only the
  baseline DDL. Order: baseline DDL → runner v2 (backup, guarded `ALTER`, table,
  baseline rows) → chain head → `_load_from_db` seed. The runner applies v2 on
  fresh and existing databases; its backup is taken before v2.
* A `MigrationError` during startup surfaces a dialog with Retry / Restore
  backup; the app does not open until the migration completes.
* Write one `baseline` row per pre-existing account, ordered by account id, with
  `new_value` = the account's type, surface `migration`, actor `system`, reason
  "pre-existing account at upgrade". A fresh database gets `create` events from
  the seed path and no baseline rows.
* Downgrade: an older build ignores the label and can still rewrite stored names,
  so the stored name wins; a pre-change backup is the only rollback; an older
  build writes no events, so the chain verifies but is incomplete.

### Display

One accessor (`Account.display_label`), one shared combo factory
(`ui_helpers.create_account_combo`: label text, stored name in `UserRole`), one
exhaustive list. Sorting uses the label; posted-data search keeps the stored name
and the transaction screen does not search labels in this slice. The do-not-relabel
sites are the audit trail, the journal CSV identity column and the sync wire.

| Site | Ruling |
| --- | --- |
| Pro accounts table | label text; stored name in the row's `UserRole`; sort by label; identity read from `item.data(UserRole)` |
| `create_account_combo` and `transaction_dialogs.py` | label text; stored name in `UserRole` |
| budgets, rules, tax, plans, reconcile, recurring, add/edit, investments, crypto, quick-add combos | label text; stored name as item data |
| quick-add disclosure line | label |
| `home_data` rows, category labels, `top_categories` | label for display and sorting; stored name for keys |
| budget envelope and rule rows | linked account's label, or "Unlinked account" when `linked_coa_account` is NULL |
| balance sheet, income statement, trial balance, graphs, report builders, dynamic report, Simple reports | label in human columns |
| XLSX/CSV exports | human columns label; identity columns stored name |
| journal CSV | stored name in the identity column; appended label column at index 13, ignored on import |
| merchant memory and recurring category suggestions | label |
| audit trail | stored name; label alongside where shown |
| sync wire | stored name only |

### Quick-add selection

Two states: **no selection yet** keeps today's default (first everyday account);
**saved selection gone** sets no selection, keeps the payee and amount, shows a
status line naming the missing account, refuses Add, and logs a warning. The
carrier is `self._account_chosen`, set on a user pick and after creation and
reset by `discard_draft`. When the list is empty the link is the only control.
The Category combo's placeholder already produces the refusal; the Money filter
falls back to "All accounts".

The two dialogs are `NewAccountDialog` and `RenameAccountDialog` in
`quick_add.py`. `NewAccountDialog` returns `(ok, message, stored_name)` and
`RenameAccountDialog` returns `(ok, message)`; both are modal, and on success the
form keeps the payee and amount and selects the new (or renamed) account.

### Draft lifetime and rebind

Add `QuickAddBody.discard_draft()` (clears payee, amount and selection and
returns whether anything was cleared) and `QuickAddBody.has_draft()`. Move
`tour_practice._iter_objects` and `objects_referencing` to `ui_helpers` as public
`iter_objects` and `objects_referencing`; `tour_practice` re-exports. The
practice swap in and out and `_rebind_ledger_to_tabs` walk the tree, call
`discard_draft`, and abort the swap if any `QuickAddBody.has_draft()` still
returns true afterward (an unvisited or unregistered form). A mode switch does
not clear.

### Imports and sync

Resolution ladder: exact stored name, case-insensitive stored name, unique
label; more than one match at any rung refuses with the candidate list; a label
is never identity in posted data or the transaction payload. At migration, the
repair step detects existing case variants and lists them in the startup notice
and the audit tab; it never auto-merges. `_insert_account` refuses a new case
variant. The sync wire keeps stored names only; sync, OFX and PDF propagate
the ledger's real result; the PDF path resolves "checking Account" to the seed
"Checking Account".

### Audit reader

A separate "Account events" section. Rows show time, event, account label and
stored name, field, old to new, actor, surface, reason, and verification status;
the section's date filter uses `changed_at`; ordering is by account-event id;
a missing table shows an empty section; `AuditTab.rebind(db_path, dek_hex)`
follows a ledger swap. The last verification result is stored in
`sql_ledger_meta` (`last_verify_at`, `last_verify_ok`, `last_verify_rows`,
`last_verify_head`, per chain) and written by the verifier wrapper.

## Critical User Journeys

### CUJ 1: create an account while recording a transaction

* **Given** a Simple user on Money with the form partly filled and no matching
  account.
* **When** they follow "New account…", type a name, answer "money I have" or
  "money I owe", and save.
* **Then** the account is created with no report line and base currency, one
  `create` event is written, the new account is selected in the form, the payee
  and amount are intact, and Home and Pro's accounts table show it.

### CUJ 2: rename an account

* **Given** an account with history.
* **When** the user renames it from Simple (everyday list, name only) or Pro
  ("Shown as", permanent name beneath).
* **Then** only the label changes, one `rename` event is written, transaction
  lines, balances, reconciliation, budgets and rules are unchanged, and the Home
  card, Money rows and Pro table show the label.

### CUJ 3: the selected account disappears

* **Given** a half-filled form whose selected account was deleted in Pro.
* **When** the list refreshes.
* **Then** the account field is unselected, the payee and amount remain, Add
  refuses with a message naming the account, and a warning is logged. It never
  posts to another account.

### CUJ 4: upgrade an older database

* **Given** a database written before this change.
* **When** the app opens it.
* **Then** the label column and event table appear, one baseline row per
  pre-existing account is written in id order, the schema version is recorded,
  the chain head is written, and both chains verify.

### CUJ 5: read the account log

* **Given** a rename.
* **When** the user opens the audit tab's Account events section.
* **Then** the event appears with the label, stored name, old and new value,
  actor, surface and time, and the header shows the last verification result or
  "unverified".

## Risks & Mitigations

| Risk | Trigger | Mitigation | Residual |
| --- | --- | --- | --- |
| Tail truncation undetectable | newest rows deleted | chain head + count checkpoint | anchor is deferred work |
| Whole chain deleted | table dropped | head/count absence is a failure; app refuses account writes | a key holder can rebuild |
| Unkeyed hashes | attacker with the DEK | threat model stated; optional keyed payload later | local DB only |
| Downgrade rewrites names | older build | stored name wins; pre-change backup; upgrade marker | older build writes no events |
| Busy lock | concurrent sync/import | `BEGIN IMMEDIATE`, 5 s timeout, rollback + message | the write is refused; retry required |
| Case-variant duplicates | pre-existing PDF imports | repair report + insert guard | user must resolve listed pairs |
| Migration busy at startup | sync batch or deep-check subprocess holds the lock | runner transaction + backup; `MigrationError` surfaces a startup dialog with Retry / Restore backup; the next start retries | the app cannot open until the lock clears or the user restores |
| Failed verification | tamper or bug | banner, refuse account writes, persisted result | a re-verify clears only on pass; otherwise restore the backup |

## Alternatives Considered

* **Overwrite the stored name (today).** Rejected: changes past records and
  misses references.
* **New account and hide the old one.** Rejected: a transfer, split history and
  repointing.
* **Fold events into the transaction history.** Rejected: the legacy table cannot
  gain a strict unique hash constraint.
* **Id-based references (the missed alternative).** Migrate the ~8 name-keyed
  tables and three JSON stores (tax map, merchant/recurring) to `account_id`
  foreign keys, making renames free and removing the label column. Rejected: it
  touches every reference and export, needs a data migration with no rollback
  short of a backup, while the label model keeps the stored name in exports, the
  sync wire and the audit trail — a real residual difference, not an equivalence —
  for an additive column.
* **A new Simple-only Accounts screen.** Rejected: registrations, a duplicate
  sidebar label, and no benefit over a dialog.
* **Simplify the Accounts tab in place.** Deferred to a later phase: the tab is a
  bare QWidget needing extraction.
* **A combo row for creation.** Rejected: breaks the disclosure, guard, keyboard,
  cancel/restore and post-create selection.
* **Clear the draft on tab exit.** Rejected: misses refresh re-pointing and loses
  work.
* **Navigation-based rename (door, auto-expand, auto-return, signpost).**
  Rejected: sidebar state, no completion signal, and the Pro vocabulary and
  delete in front of a Simple user.
* **Stored-name rename without a label (log the cascade).** Rejected: past
  records still change.
* **Name-based type inference or a default type.** Rejected: silent, permanent
  miscategorisation.
* **Editable balance at creation.** Rejected: an unannounced journal entry.
* **Delete in Simple.** Rejected: too destructive for Simple Mode (unconfirmed,
  unaudited, removes period-lock rows).

## Non-Functional Requirements

* **Security and privacy**: the event log stores account names, labels and the
  actor; never amounts. The database stays SQLCipher-encrypted. The actor is
  personal data in a permanent log; the fallback is `local user`.
* **Performance**: the event table grows by one row per account change (tens per
  ledger), never per transaction; `_account_in_use` runs only on type, currency
  and delete; the label rides the existing single account select, with no
  per-row query.
* **Rollout and rollback**: additive columns and a new table; the migration
  runner takes an encrypted backup; an older build ignores the label and can
  still rewrite stored names, so the stored name wins and a pre-change backup is
  the only rollback.
* **Compatibility**: journal CSV, sync and the audit trail keep stored names; the
  CSV gains an appended label column ignored on import.

## Additional Resources

* [concepts_brief.md](../../concepts_brief.md) — the concepts brief
* [design_draft.md](../../design_draft.md) — the drafting working copy
* The ledger, audit and quick-add code paths cited in the concepts brief

## Future Improvements

* **External anchor**: publish the chain head on an exported report or period
  close (deferred work).
* **In-app verification trigger**: run the check at unlock and offer "Verify
  now".
* **`reassign_account`**: a batched reverse-and-repost design.
* **Accounts tab simplification**: extract the Pro tab into a class.

--------------------------------------------------------------------------------

## Detailed Implementation Plan

### Phases

| Phase | Work | Exit criterion |
| --- | --- | --- |
| P1 | Quick-add selection states, refusal propagation (sync, OFX, PDF, CSV), nested rebind via `ui_helpers` walker | `python -m pytest test/test_quick_add.py test/test_simple_home_tab.py test/test_tour_practice.py test/test_ledger_rebind.py test/test_imports.py -p no:cacheprovider` exits 0 |
| P2 | Account schema and chain: label column, events table, head keys, migration v2, guarded insert, append helper, baseline rows, account-chain verifier, `config.actor_name()` | `python -m pytest test/test_account_events.py -p no:cacheprovider` exits 0; a fresh and an upgraded database verify |
| P3 | Display: `Account.display_label`, `create_account_combo`, closed site list, Pro dialog/table identity, Pro delete confirmation, audit reader and rebind, import resolution ladder and case-variant repair | `python -m pytest test/ui/test_accounts_currency.py test/ui/test_home_data.py -p no:cacheprovider` exits 0 |
| P4 | Transaction-history v2: `record_transaction`/`_log_history` actor and surface, payload, verifier branch, golden hashes, head adoption, migration v3 for the history columns | `python -m pytest test/test_audit_chain_integrity.py test/test_forensic_integrity.py -p no:cacheprovider` exits 0 with the live-DB env; both chains verify |
| P5 | Simple create/rename dialogs; remove `update_account`; rebind | `python -m pytest test/test_quick_add.py -p no:cacheprovider` exits 0; `rg -n "update_account" --glob "*.py"` returns nothing |

### Target Files to Create/Modify

1. `ledger.py` (Modify): `Account.id`/`label`/`display_label`; `_load_from_db`
   select; `_init_db` baseline DDL only; the `schema_migrations` ledger module
   (v2 account schema, v3 history columns); a `_write_tx()` lock helper and
   `begin_transaction()` → `BEGIN IMMEDIATE`; `_insert_account` (create, seed,
   CSV) with case-variant refusal and `(inserted, id)`; `record_transaction` and
   `_log_history` gaining `actor`/`surface` keyword arguments (defaults
   `local user`/`unknown`); `set_account_label`, `change_account_type`,
   `update_account_details`, `set_account_report_line`, `set_account_currency`
   (type rule), `account_display_label`, `_account_in_use`; `delete_account` guard
   and confirmation hook; `_append_event`; `verify_audit_chain_integrity`
   returning `(ok, message)` with per-chain text and failure precedence; journal
   CSV label column at index 13; remove `update_account` in P5; `reassign_account`
   unchanged.
2. `quick_add.py` (Modify): create/rename links, dialogs, `_account_chosen`,
   `discard_draft`/`has_draft`, `_kind` membership, label disclosure, item data.
3. `ui_helpers.py` (Modify): public `iter_objects`, `objects_referencing`,
   `create_account_combo` label/UserRole.
4. `tour_practice.py` (Modify): re-export the walker; discard drafts on swap in
   and out; abort on a surviving draft.
5. `ui_main.py` (Modify): Pro "Shown as" + permanent name; `update_account_details`
   with currency; table label/UserRole/sort/selection; delete confirmation; shim;
   rebind via the walker.
6. `audit.py`, `audit_tab.py` (Modify): account-events reader, missing-table
   tolerance, section UI, verification status, `rebind`.
7. `home_data.py`, `money_data.py`, `money_edit_dialog.py` (Modify): label in
   rows, category labels, `AccountRow.label`, sort by label, combos by data.
8. `plans_dialogs.py`, `budgets_tab.py`, `category_rules_tab.py`,
   `tax_profile_dialog.py`, `reconcile_tab.py`, `recurring_tab.py`,
   `add_edit_tab.py`, `transaction_dialogs.py`, `ui_transactions_tab.py`,
   `investments_tab.py`, `simple_investments_tab.py`, `investment_forms.py`
   (Modify): label text with stored-name item data; `create_account_combo`
   refuses rather than selecting index 0 when a name is missing; `reconcile_tab.py`
   is the only `addItems` account combo; `recurring_tab.py` keeps its category
   list; `tax_profile.py` and `plans_data.py` are data-only and unchanged.
9. `graphs.py`, `simple_reports_tab.py`, `report_builders.py`,
   `html_renderers.py`, `dynamic_report_widget.py` (Modify): labels in human
   columns.
10. `import_manager.py`, `ofx_import.py`, `pdf_import.py`, `desktop_sync_server.py`,
    `sync_tab.py` (Modify): refusal propagation, resolution ladder, `surface`
    values, case-variant repair listing.
11. `config.py` (Modify): `actor_name()` with the `local user` fallback.
12. `concepts_brief.md` (Modify): update the Key Decisions (migration runner,
    audit section, per-account baseline, delete confirmation) and remove the
    tax-map and reserved-name questions from Open Questions.
13. `simple_money_tab.py`, `simple_home_tab.py` (Modify): the filter combo and
    account rows show labels with stored-name data.
14. `investment_engine.py`, `crypto_engine.py` (Modify): pass `surface` to
    `create_account` and `record_transaction`.
15. `ledger_messages.py` (Modify): Simple wording for the label collision,
    missing account, type-in-use and delete refusals.
16. Tests (Create/Modify/Delete): create `test/test_quick_add.py` (selection
    states, dialogs, `_kind`, disclosure, CUJ 1 and 3), `test/test_account_events.py`
    (schema, per-account baseline, golden v2/create, atomic rollback, two-writer
    no-fork, empty-chain head, missing-table reader, in-memory state),
    `test/ui/test_simple_money_tab.py` (filter label, refresh); modify
    `test/ui/test_accounts_currency.py` (label/type/currency split, row identity
    by UserRole), `test/test_home_data.py` (label/sort/top_categories),
    `test/test_imports.py` (CSV label column, case-variant resolution, refusal),
    `test/test_audit_chain_integrity.py` (v2 + account chain + heads + empty
    chain), `test/test_forensic_integrity.py` (v2), `test/test_tour_practice.py`
    (discard), `test/test_ledger_rebind.py` (nested), `test/test_simple_home_tab.py`
    (no selection), `test/test_corporate_actions.py`, `test/test_crypto_rewards.py`,
    `test/test_investment_multi_account.py` (fake signatures),
    `test/test_budget_engine_invariants.py` (docstring and tuple unpack);
    **delete** `test/test_ui.py`; `test/test_fx.py` is unchanged (it has no fake
    objects).

### Verification

* **Build**: `python -m compileall .` exits zero.
* **Baseline**: before the change, run `python -m pytest test/ -p no:cacheprovider`
  and save the output to `verification-baseline.txt`. If no pre-change build is
  available, record that in the file; the gate is "no new failures against it".
* **Unit tests**: run `python -m pytest test/ -p no:cacheprovider` and
  `python -m pytest test/ui/ -p no:cacheprovider` separately (the deleted
  `test/test_ui.py` used to poison the first run, and `test/test_fx.py` opens its
  own temp database at import).
* **Migration and chain**: build a v1 database with the last release build, open
  it with the new build, then run
  `COGNIFINANCE_DB_PATH=... COGNIFINANCE_DB_PASSPHRASE=... python -m pytest test/test_audit_chain_integrity.py -p no:cacheprovider`;
  the account and transaction assertions must run, not skip.
* **Failure modes**: one test case per bullet — label collision, blank label, each
  `_account_in_use` row, period-locked delete refusal, busy lock message, and the
  account-events reader on a database without the table.
* **Static checks**: `rg -n "currentText\\(\\)"` over the files in items 8 and 13
  against a recorded allowlist of non-account combos; `rg -n "delete_account"
  simple_*.py` returns nothing.
* **Manual**: import a CSV with a relabelled account and confirm no duplicate;
  run the Simple tour and confirm no draft crosses ledgers; query
  `sql_ledger_meta` for the baseline rows and head keys on an upgraded database.
* **Deep check**: `python -m pytest test/ -p no:cacheprovider --timeout=120` with
  the live-DB env; run the command directly, because the in-app runner is
  cooldown-gated and treats exit code 1 as success.

--------------------------------------------------------------------------------

*Drafted with EGM*
