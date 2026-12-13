# Account management: Simple Mode create and rename, append-only labels

* **Author:** (unresolved — this checkout has no git identity; add your name)
* **Date:** 2026-12-11

## Overview

Simple Mode presents the app as Home, Money, Plans, Reports, Investments, Taxes, Mobile Sync and Settings. Accounts are the containers money moves through. Today the only place to add, rename or delete one is the Pro "Accounts" screen, behind a collapsed "More (N)" sidebar group.

Simple Mode gets one way to **create** an account, in money language, from the shared quick-add form, and a **name-only rename dialog**. Delete is not offered in Simple.

Rename changes in **both modes**. Today `update_account` overwrites the stored name on past records, which breaks append-only. The rule becomes: **the stored name is fixed, the label can change and every change is logged, and the type is locked once the account is used.**

## Analysis

### What happens today

A new ledger seeds six accounts, two of which are the money accounts Simple uses: "Checking Account" (Asset, Cash and Cash Equivalents) and "Credit Card" (Liability, Credit Cards) ([ledger.py](ledger.py#L671-L687)). The realistic gap is a second account or the user's own name for the one they have.

The Pro Accounts screen is in the collapsed More group ([shell_config.py](shell_config.py#L82-L100)). Home's "Your accounts" card already links to it ([simple_home_tab.py](simple_home_tab.py#L256-L259)), and with the default settings that link is visible, because the Pro Settings checkbox it depends on starts checked ([ui_main.py](ui_main.py#L918-L927), [settings_tab.py](settings_tab.py#L188-L193)). Arrival there is silent: the Accounts entry has no note, so the mode banner stays empty, and the sidebar row sits inside the collapsed group, so nothing is highlighted ([ui_main.py](ui_main.py#L1198-L1211)). The quick-add form lists only existing everyday accounts and has no creation or rename control ([quick_add.py](quick_add.py#L118-L126), [quick_add.py](quick_add.py#L153-L166)).

The registry calls Accounts ALREADY_SIMPLE with the reason "The chart of accounts is already a name-and-type list" ([simple_mode.py](simple_mode.py#L135-L138)) — true of the layout, false of the vocabulary. Separately, the Simple Settings "Show Reconciliation tab" checkbox is not connected to anything; only the Pro one is read, and the Pro one sits behind the very group it reveals ([simple_settings_tab.py](simple_settings_tab.py#L220-L222), [ui_main.py](ui_main.py#L864-L865)). That is a separate defect, recorded as its own ticket.

### The decision that cannot be avoided: the account type

An account has no untyped state. `Account` accepts only Asset, Liability, Equity, Revenue or Expense, and the type fixes the normal-balance direction — the sign of every balance, and whether Simple renders it as money you have or money you owe ([ledger.py](ledger.py#L262-L282), [ledger.py](ledger.py#L301-L305), [home_data.py](home_data.py#L155-L169)).

The type must come from an answer the user gave in money language, not from the name: "Visa", "Savings", "Line of credit" and "Mom's loan" defeat any name rule. Creation therefore asks one binary question — "money you have" (Asset) or "money you owe" (Liability) — decided once, never re-derived. A rename never touches the type and shows no type field. Because the choice is permanent once the account is used, the creation dialog says so.

### What Pro actually writes

Pro's Add dialog collects name, a five-item type and currency, and passes no report line ([ui_main.py](ui_main.py#L1963-L2020)). `set_account_report_line` has no callers. So `report_line=None` from Simple is byte-identical to what Pro writes; the account appears under "Unclassified" on Pro's Balance Sheet, which is a pre-existing Pro property, not a Simple leak.

### Balances are derived, not entered

A balance is computed from posted entries ([ledger.py](ledger.py#L301-L305)). There is no opening-balance write, and the seed has no Equity account to offset one. "Names with balances" therefore means a name plus a **read-only** balance; creation starts at zero.

### Rename today is not append-only

Pro's edit dialog calls `update_account` ([ui_main.py](ui_main.py#L2098)), which rewrites the name on transaction lines, period locks, the lock log, budget envelopes, the budget ledger and category rules ([ledger.py](ledger.py#L963-L1031)). It does not rewrite statement balances, merchant or recurring categories, or the tax profile's category map, so those can be left pointing at the old name.

### Stored name and label

Each account keeps its stored name as the permanent reference and gains an optional label (column `label`; empty means show the stored name). A rename sets the label only. No posted entry or reference changes, so balances and history stay on one account and period locks are unaffected. A rename moves no money, so it needs no journal entry, but it does need an audit record.

Vocabulary: **stored name** (identity), **label** (display), and `account_display_label(name)` (the one accessor). `display_name` is already the user's own name on Home ([home_data.py](home_data.py#L101), [home_data.py](home_data.py#L249-L257)), and `money_data.account_label` already names a transaction's display category ([money_data.py](money_data.py#L105)); neither is reused.

### Ledger contract

Remove `update_account` and its name parameter. Replace it with:

* `set_account_label(stored_name, label, actor, surface)` — trim; a no-op writes nothing; duplicate checks; writes the event.
* `change_account_type(stored_name, new_type, actor, surface)` — validates the type exactly as `Account.__init__` does; clears an incompatible report line and says so ("Its report line was cleared since it no longer applies under the new type."); refuses on a used account; writes the event.
* `account_display_label(name)` — the label, or the stored name when empty.

The Pro dialog's save is one action but two methods; an internal `update_account_details(name, label, new_type, surface)` runs both on one cursor and one commit so a refused type does not leave the label applied. `set_account_currency` is re-keyed to the stored name (today the dialog passes the edited name, which would now be a label), and the currency-capable rule (`Asset`/`Liability` only) moves into the ledger so no non-UI caller can create an Expense account in USD.

The case-insensitive duplicate rule is enforced in Python. A `UNIQUE lower(name)` index would fail on databases that already hold "checking Account" beside "Checking Account". The refusal names what it collided with ("You already have an account called Chequing", or "The name 'Groceries' is still in use — it is shown as 'Food'").

### What "used" means

One ledger predicate, `_account_in_use(name)`, returns the blocking reason per table. It is used by `change_account_type`, `set_account_currency`, `delete_account` and the Pro currency control. The closed list:

* posted transaction lines
* period locks and the period-lock log
* budget envelopes (`category_name`, which is the envelope's primary key, and `linked_coa_account`)
* the budget ledger
* category rules
* statement balances (a type flip inverts every reconciliation comparison)
* merchant and recurring category columns
* investment and crypto holdings — probed only when those tables exist ([ledger.py](ledger.py#L3740-L3754))

The tax profile's category map is read by `_account_in_use` from the account names in the `tax_profile` rows' `category_map` values (bare names and `{account, sign}` entries), so the type guard lives in the ledger and no dialog check is needed. A reference from an absent engine module is not a blocker.

### Account event log

A separate append-only, hash-chained table, `sql_account_events`, records:

* account ID (`sql_accounts.id`) and stored name
* event: `baseline`, `create`, `rename`, `type`, `report_line`, `currency`, `delete`
* field changed (`label`, `type`, `report_line`, `currency`), or none for create, baseline and delete
* old and new value
* UTC timestamp with an explicit offset
* actor
* surface (`simple`, `pro`, `import`, `sync`, `investment`, `crypto`, `seed`, `migration`)
* optional reason

The account chain is canonical from its first row, so it carries no version column; the transaction history keeps its per-row hash version.

Requirements:

* `Account` gains an ID and label; `_load_from_db` loads both; creation captures `lastrowid` or re-selects the id (an `INSERT OR IGNORE` leaves `lastrowid` unreliable).
* Every account insert goes through one guarded helper, including seeds and `import_ledger_csv`, which both insert with raw SQL today ([ledger.py](ledger.py#L682), [ledger.py](ledger.py#L1820)). The helper reports whether it inserted, and only a real insert writes a `create` event.
* The change and its event commit together on the same cursor.
* The table has `prev_hash NOT NULL`, `row_hash NOT NULL` and `UNIQUE(prev_hash)`.
* The v2 payload is canonical (JSON with sorted keys, or length-prefixed fields); the v1 history payload stays byte-identical.
* Actor and surface are explicit parameters on the public write paths, with a documented default for tests. The sync server, OFX/PDF imports, the investment and crypto engines and the tour are the call sites that must pass real values; a hidden "current surface" attribute would race across the sync thread and the import threads.
* On an upgraded database, one `baseline` row is written per pre-existing account, ordered by account id, with `new_value` = the account's type, surface `migration`, actor `system`, reason "pre-existing account at upgrade", timestamp = upgrade time. It asserts what can be proved: the account existed before the log. A fresh database gets `create` events from the seed path and no baseline rows; the creation-count test is scoped to fresh databases.

### Transaction history: capture changes

These cannot be reconstructed later, so they are made now. Rows gain actor, surface and hash version; new rows use UTC with an explicit offset. Existing rows keep their original local-time format, have `hash_version` NULL (read as 1), and are verified as version 1. The version is stored per row, not per chain, because a downgrade round trip could append old-format rows after new ones.

### Verification

The verifier moves into the same stage as the first v2 row; it cannot be deferred. `verify_audit_chain_integrity` gains a per-row branch: version 1 recomputes the frozen v1 payload, version 2 the canonical payload. A golden-hash test pins one row of each version per chain. The quarterly deep check must pass on an upgraded database — today it runs the test suite against the live ledger and would report tampering on the first v2 row.

Deferred: the in-app verification trigger and the external anchor. The known limitation stays: a chain detects edits, not removal of the newest rows, until an anchor exists. A downgraded build writes no account events, so the chain still verifies but its content is incomplete — that is a stated limitation, not a defect the verifier can see.

### Migration

The ledger has no versioned migration path today; this change registers one with `schema_migrations`.

* The ledger's v2 migration adds `label` to `sql_accounts` and actor/surface/hash_version to `sql_transaction_history`, each through the existing add-column helper so a fresh database is a no-op; the `_init_db` loop keeps the same helper.
* Create `sql_account_events` with `CREATE TABLE IF NOT EXISTS`, strict hashes and the unique constraint.
* Register a `ledger` module with `schema_migrations.run_migrations`: v1 is the current schema, v2 is this change. The migration guards the `ALTER`, probes `sql_transactions` (not the seeded `sql_accounts`) for user data, and the runner takes its encrypted pre-migration backup.
* The runner's version row records the upgrade; the chain head keys in `sql_ledger_meta` record the chain state. No second version marker is written.
* The quarterly deep-check subprocess constructs a `GeneralLedger` and therefore opens the live file; the migration's lock and backup handle the race, a busy ledger reports "not verified, ledger busy" rather than a failure, and the audit reader tolerates a database without the events table (empty section, not a crash).
* Downgrade rule: an older build ignores labels and can still rewrite stored names, so the stored name is authoritative; a pre-change backup is the only rollback, and restoring it loses labels and events.

### Showing the label

Screens and reports show the label, and sort and search by it where it is displayed. Ledger calls, combo data values and saved references keep the stored name.

Three surfaces keep the stored name:

* the hash-covered audit trail (a viewer may show the label alongside)
* the journal CSV identity column, so that export then import does not create duplicate accounts; the label goes in an appended last column (index 13, never inserted)
* the sync wire format — the phone only ever knows stored names, so sync accepts stored names only and does not match labels

Import matching uses one ladder: exact stored name, then case-insensitive stored name, then a unique label. Two matches refuse with a message naming the collision; a label is never identity and never enters posted data or the hash payload. The PDF path's hard-coded "checking Account" resolves to the existing "Checking Account" instead of creating a twin.

The display sites are a closed list, derived by searching for account combos and for `currentText()` used as a name, not from three remembered examples. Each entry gets a ruling: label, stored name, or both.

* Pro accounts table: label text, stored name in the row's user data, sorted by label.
* Every account combo: label text, stored name as the item data, read back with `currentData()`. This includes add/edit, budgets, category rules, tax profile, investments, crypto, plans and the quick-add form.
* Quick-add disclosure line: the label.
* `home_data` account rows, category labels and `top_categories`: label for display; stored name for sorting keys.
* Budget envelope rows and category rules: label of the linked account; the stored name stays the key.
* Balance sheet, income statement, trial balance, graphs, report builders, the dynamic report widget and the Simple reports: label in human columns.
* XLSX/CSV exports: human-readable columns show the label; machine/identity columns and the journal CSV keep the stored name; the journal CSV gains one appended label column.
* Audit trail: stored name, with the label alongside where the viewer shows one.

### Silent substitution in quick-add

`refresh_choices` restores selections by name ([quick_add.py](quick_add.py#L110-L126)). The combos are not editable, so there is no typed account text to preserve; the typed payee and amount are separate. The current fallback also fires when nothing was selected (`keep` is None), so "select nothing" is undone on the next refresh.

The fix distinguishes two states:

* **No selection yet** (first load): keep today's default, the first everyday account.
* **Saved selection gone**: set the combo to no selection (`setCurrentIndex(-1)`), keep the payee and amount, show a status line naming the missing account, refuse Add, and log a warning.

The Category combo's index 0 is already a placeholder, so a lost category refuses Add with "Choose a category or a transfer." The Money filter combo falls back to "All accounts". A rename no longer triggers either path, because the stored name does not change. `_kind` checks membership before indexing.

### Reassigning lines

The method is `reassign_account`, not "bulk recategorize"; it has no UI caller (its only caller is a cross-currency test). It rewrites posted line names and logs the old state, which conflicts with append-only. It is **out of stage 1**. If it is changed to reverse-and-repost later, that needs its own design: one batch and one lock, a reversal dated to the original date, a reconciled-transaction policy, the investment/crypto guard, the cross-currency refusal, and the visible row-count increase.

### Creation: a button, not a combo row

An "Add account…" item inside the Account combo fails on every mechanism the form already relies on: the disclosure line blanks on a falsy selection; Add answers "Choose an account" to the user's own entry point; keyboard traversal would open a modal; cancel must restore the index without re-firing the signal; and after a successful create `refresh_choices` looks up the sentinel, fails, and falls back to index 0 — so the new account is not selected. With no accounts at all, there is no item to click.

Instead: a small "New account…" link under the Account field, the same pattern as the app's card links. The form class is shared by two instances, one on Home and one on Money ([simple_home_tab.py](simple_home_tab.py#L269), [simple_money_tab.py](simple_money_tab.py#L186)), so one control there gives both screens creation.

The dialog: a name, the have/owe question, nothing else. Creation writes `create_account(name, type)` with the report line unset and the currency following the base. Validation at the entry point: trim, refuse blank (the ledger does not check), refuse a name that matches any other account's stored name or label, ignoring case, with a named message. The log row is written with the account. After creation: refresh the choices, select the new account by name, acknowledge it ("Added 'Savings'. Nothing in it yet."), emit `data_modified`, and call the existing `refresh_account_combos` so Pro's dropdowns stay honest. Do not rely on sort order for feedback: a new account has balance zero and sorts last, and Home shows four ([home_data.py](home_data.py#L167-L169), [home_data.py](home_data.py#L249-L264)).

When the everyday list is empty, the link is the only way forward and must stay visible.

### Rename: one ledger method, two dialogs

Both modes call `set_account_label`.

* **Simple.** A "Rename account…" link beside the create link opens a small Simple-owned dialog, modelled on [money_edit_dialog.py](money_edit_dialog.py): pick an everyday account, edit the label, save. No type, currency or delete.
* **Pro.** The name field becomes "Shown as", with the permanent name visible beneath it ("Records are filed under: Checking Account"). The cascade warning is removed. The currency write uses the stored name.
* **Duplicates.** A label may not match another account's stored name or label, ignoring case. Changing only the capitalization of an account's own label is allowed. Creation follows the same rule.
* **No change.** Saving the current label writes nothing.
* **Refresh.** Emit `data_modified` and call `refresh_account_combos`.
* **Delete.** No `simple_*` module calls `delete_account`. Delete keeps its own guard: the account must be unused by `_account_in_use`, and a period lock counts as use, so a locked account cannot be deleted; no lock rows are removed, and the Pro delete asks for confirmation naming the account.
* **Scope.** The Simple list is `home_data.everyday_accounts`. The dialog says how many other accounts are managed on the full screen.

The Home card's "See all ›" link stays as the route to the full Accounts screen.

### Draft lifetime: keep the typing, clear only on ledger changes

Clearing the form on tab exit was considered and rejected. It does not cover the path that actually re-points a draft (refresh while the tab stays open), it fires on a same-tab re-click, it loses typed work on an ordinary glance away, and Pro keeps its drafts for the same operation. The selection fix above removes the wrong-write risk without deleting the user's payee and amount.

Whole-form clearing is reserved for a change of ledger identity: the practice tour's swap in and out, and the post-unlock rebind. A mode switch is not a ledger change and does not clear. One shared method on the form class (`discard_draft`) is found by walking the object tree with the tour's existing helper; if a form still reports a draft after the walk, the swap aborts rather than carrying it across ledgers.

`_rebind_ledger_to_tabs` does not walk nested widgets, so `QuickAddBody.ledger` goes stale after unlock ([tour_practice.py](tour_practice.py#L173-L213), [ui_main.py](ui_main.py#L1638-L1666)). The rebind reuses the tour's object walker, with a rebind test.

### Consistency, duplicates and invisible accounts

- **Simple Sync already asks the accounting question.** "Create Missing Account(s)" delegates to the Pro flow with five types ([simple_sync_tab.py](simple_sync_tab.py#L169-L173), [sync_tab.py](sync_tab.py#L265-L296)). Recorded as a known divergence; the promise is "creating and renaming in Simple never ask for a type".
- **Importers create accounts too** — OFX from the bank file, PDF with hard-coded names ([import_manager.py](import_manager.py#L593-L595)).
- **Refusals are silently lost today.** The sync server, PDF import and OFX import discard the result of `create_account`. Refusal propagation fixes this **before** the case-insensitive rule lands; imports and sync resolve a case variant to the unique match instead of failing, and the sync server reports the ledger's real result.
- **Accounts outside the everyday filter are invisible with no count**; the scope rule says a partial list states how many exist ([home_data.py](home_data.py#L11-L14)), and the combos do not. The rename dialog states its scope.
- **Account create, rename and delete write no audit rows today.** The events log covers all of them, and the audit tab shows them (see below).

### Audit reader and view

There is no audit export today, so the brief does not promise one. The tab gains a separate "Account events" section with:

* the row shape: when, event, account (label and stored name), field, old → new, actor, surface, reason, verification status
* the date filter on the event time, and ordering by event id
* an empty section, not a crash, when the events table is absent
* `AuditTab.rebind` on a ledger swap
* the last verification result (timestamp, ok/failed, entries checked, head hash, per chain) stored in `sql_ledger_meta` and shown in the header; until a verification has run, events are marked unverified

## Goals vs. Non-Goals

* **In-Scope Goals:**
  * Add an account from the shared quick-add form, with no report line and no currency override.
  * Rename by label in both modes.
  * Log every account change in a separate hash-chained, append-only table with a visible reader.
  * Capture actor, surface, UTC time and hash version on new rows.
  * Lock the type once an account is used, with one shared "used" predicate.
  * Verify both chains with a version-aware verifier in the same stage.
  * Refuse, never substitute, a missing account in quick-add; propagate creation refusals from every importer and sync path.
  * Keep typed work; clear the form only when the ledger identity changes.
  * Record a baseline event on upgraded databases.

* **Out-of-Scope Non-Goals:**
  * Deleting or hiding accounts from Simple.
  * Changing type or currency in Simple.
  * Opening balances or any transaction written on account creation.
  * Creating categories in Simple.
  * Reverse-and-repost of `reassign_account` (its own later design).
  * The in-app verification trigger and the external anchor (phase 4).
  * A first-run onboarding step.
  * Simple Sync's five-type prompt (recorded divergence).
  * The unconnected Simple Settings reconciliation checkbox (separate ticket).

## Alternatives Weighed

* **Overwrite the stored name (today's Pro behaviour).** Rejected: changes past records, breaks append-only and misses some references.
* **New account and hide the old one.** Rejected: needs a transfer entry, splits history and requires repointing rules, envelopes and imports.
* **Fold account events into `sql_transaction_history`.** Rejected: the existing table cannot safely gain a unique hash constraint, its columns are nullable, and every history reader and count test would have to learn the new row kind; two chains keep the legacy table untouched and let the new table be strict.
* **New Simple-only Accounts screen.** Rejected: six or seven hand-maintained registrations, a duplicate sidebar label, a registry test that rejects extra entries, and no benefit over a dialog.
* **Simplify the existing Accounts tab in place.** Deferred: the tab is a bare `QWidget` whose table and actions live on `BudgetApp`, so a second presentation needs an extraction first.
* **"Add account…" as a combo row.** Rejected: it breaks the disclosure line, the Add guard, keyboard behaviour, cancel/restore, the post-create selection, and the empty list.
* **Clear the draft on tab exit.** Rejected: misses the refresh-driven re-pointing, fires on same-tab clicks, and loses typed work.
* **No Simple door (shape 1).** Rejected: it removes a live link rather than adding nothing, and leaves rename undiscovered at the point of need.
* **Door with auto-expanded sidebar (shape 2).** Rejected: requires a new sidebar API and sticky expansion state, recreates the More toggle unchecked on every rebuild, needs banner semantics for an ALREADY_SIMPLE entry, and leaves the Pro screen's unconfirmed Delete on screen.
* **Door with auto-return (shape 3).** Rejected: `edit_selected_account` returns nothing and reports through a message box, so a return trigger needs a four-state token that every navigation path must clear.
* **Signpost modal (shape 4a).** Rejected: an extra click whose sentence fits on the control or in the arrival banner.
* **Name-based type inference.** Rejected: unreliable and silent.
* **Default type with no question.** Rejected: records money owed as money held, permanently.
* **Editable balance on creation.** Rejected: needs an opening-balance transaction and a counterpart account.
* **Delete in Simple.** Rejected by the owner: unconfirmed, unaudited, and it removes period-lock rows.
* **Name-only rename without a label (logging the cascade).** Rejected by the owner: past records must not change.

## Phase 4: Professional Assurance (later)

A hash chain in a local database can be rebuilt by anyone who can open and rewrite it. It is not proof against the passphrase holder.

* **External anchor first.** Put the latest hash, row count and date on an exported report or period close, kept by someone else, such as the accountant or client. The verifier checks that the chain still holds that hash at that position. Entries after the last anchor remain unprotected.
* **Optional later:** trusted timestamping (RFC 3161), opt-in because it needs a network. Only the hash leaves the machine.
* **Signing** only if the key can be held by someone else or in non-exportable hardware.
* Truncation protection and professional audit-trail reporting.

## Key Decisions & Staging for Next Steps

Decisions carried forward:

1. Stored name fixed; label changeable and logged; both modes.
2. The rules live in `ledger.py`, not in either screen.
3. Account events are a separate hash-chained table with a shared append helper; the write lock belongs to the outermost writer, and `begin_transaction` moves to `BEGIN IMMEDIATE`.
4. The version-aware verifier ships with the first v2 row; the v1 payload is frozen byte-identical.
5. Type is permanent once the account is used; one `_account_in_use` predicate governs type, currency, delete and the Pro lock; `change_account_type` validates the type and clears an incompatible report line.
6. Creation: a link under the Account field opening a name and have/owe dialog; no report line, base currency, no balance.
7. Simple rename: label only, everyday accounts only. No delete in Simple.
8. Clear the draft only on ledger identity changes, through one shared walker-based method; a mode switch does not clear.
9. Refusal propagation lands before the case-insensitive duplicate rule; imports and sync resolve case variants to a unique match.
10. `reassign_account` stays out of stage one.
11. One baseline row per pre-existing account at upgrade, ordered by account id.
12. The audit tab becomes the reader for account events, with a stated row shape and verification status; there is no audit export in this slice.

Staging:

1. P1 existing defects: refusal propagation (sync, OFX, PDF), quick-add selection state, nested rebind via the `ui_helpers` walker.
2. P2 schema and account chain: label column, events table, chain heads, migration runner, guarded insert helper, append helper with immediate transactions, account-chain verifier, baseline rows.
3. P3 display: accessor, combo factory and closed site list, Pro dialog and table identity, Pro delete confirmation, audit reader section and rebind, journal CSV label column, import resolution ladder.
4. P4 transaction-history v2: payload, verifier branch, golden hashes, head adoption.
5. P5 Simple create and rename dialogs; remove the `update_account` shim.
6. P6 brief and design documents updated.

Tests:

* A missing account refuses Add; a same-tab re-click keeps the payee and amount; the practice swap discards the draft.
* A rename leaves transaction lines, balances and reconciliation unchanged.
* Every creation path, including seeds and CSV import, writes one event; an ignored CSV insert writes none.
* Both chains verify; a v1 row and a v2 row each verify; editing a row fails; a failed event write rolls back the change.
* The quarterly deep check passes after v2 rows exist.
* Two concurrent writers cannot fork a chain (observable: no lock error, no duplicate `prev_hash`).
* A type change that invalidates a report line leaves the ledger reloadable; a used account refuses.
* Each "used" reference blocks a type change; engine tables absent do not crash.
* CSV export then import with a relabelled account creates no duplicate; sync accepts stored names only.
* Account events appear in the audit tab; the tab opens on a database without the events table.
* Case-insensitive duplicates and creator refusals are reported; the sync server returns the ledger's result.
* No Simple module calls `delete`.
* `test/test_ui.py` is deleted and `test/ui/test_accounts_currency.py` is updated with the Pro dialog; `test/test_fx.py` is unchanged in this slice; the rename cascade has no test to update.

Open items:

* The author line is unresolved; add the name before final approval.

## Verification notes

Based on reading the working tree; no tests were run. The brief's line references were checked by the review lenses against this tree. `test/ui/` exists locally with 18 files, including `test_accounts_currency.py`.
