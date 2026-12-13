# Account management: Simple Mode create and rename, append-only labels

* **Author:** (unresolved — this checkout has no git identity; add your name)
* **Date:** 2026-12-10

## Overview

Simple Mode presents the app as Home, Money, Plans, Reports, Investments, Taxes, Mobile Sync and Settings. Accounts are the containers money moves through. Today the only place to add, rename or delete one is the Pro "Accounts" screen, behind a collapsed "More (N)" sidebar group.

Simple Mode gets one way to **create** an account, in money language, from the shared quick-add form, and a **name-only rename dialog**. Delete is not offered in Simple.

Rename changes in **both modes**. Today `update_account` overwrites the stored name on past records, which breaks append-only. The rule becomes: **the stored name is fixed, the label can change and every change is logged, and the type is locked once the account is used.**

## Analysis

### What happens today

A new ledger seeds six accounts, two of which are the money accounts Simple uses: "Checking Account" (Asset, Cash and Cash Equivalents) and "Credit Card" (Liability, Credit Cards) ([ledger.py](ledger.py#L671-L687)). The realistic gap is a second account or the user's own name for the one they have.

The Pro Accounts screen is in the collapsed More group ([shell_config.py](shell_config.py#L82-L100)). Home's "Your accounts" card already links to it ([simple_home_tab.py](simple_home_tab.py#L256-L259)), and with the default settings that link is visible, because the Pro Settings checkbox it depends on starts checked ([ui_main.py](ui_main.py#L918-L927), [settings_tab.py](settings_tab.py#L188-L193)). Arrival there is silent: the Accounts entry has no note, so the mode banner stays empty, and the sidebar row sits inside the collapsed group, so nothing is highlighted ([ui_main.py](ui_main.py#L1198-L1211)). The quick-add form lists only existing everyday accounts and has no creation or rename control ([quick_add.py](quick_add.py#L118-L126), [quick_add.py](quick_add.py#L153-L166)).

The registry calls Accounts ALREADY_SIMPLE with the reason "The chart of accounts is already a name-and-type list" ([simple_mode.py](simple_mode.py#L135-L138)) — true of the layout, false of the vocabulary. Separately, the Simple Settings "Show Reconciliation tab" checkbox is not connected to anything; only the Pro one is read, and the Pro one sits behind the very group it reveals ([simple_settings_tab.py](simple_settings_tab.py#L220-L222), [ui_main.py](ui_main.py#L864-L865). That is a separate defect, recorded as its own ticket.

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

Each account keeps its stored name as the permanent reference and gains an optional label (`display_name`; empty means show the stored name). A rename sets the label only. No posted entry or reference changes, so balances and history stay on one account and period locks are unaffected. A rename moves no money, so it needs no journal entry, but it does need an audit record.

### Ledger contract

Remove `update_account` and its name parameter. Replace it with:

* `set_account_label(name, label, ...)`
* `change_account_type(name, new_type, ...)`
* `account_label(name)`, the one accessor for display

A type change is allowed only while the account is unused, is confirmed, and is logged. "Used" means any posted line, investment or crypto holding, envelope link, category rule, or merchant or recurring entry that refers to it. After that the type is permanent.

The case-insensitive duplicate rule is enforced in Python. A `UNIQUE lower(name)` index would fail on databases that already hold "checking Account" beside "Checking Account".

### Account event log

A new append-only, hash-chained table, `sql_account_events`, records:

* account ID (`sql_accounts.id`) and stored name
* event: create, rename, type change or delete
* old and new value
* UTC timestamp
* actor ("local user" for now)
* surface (Simple, Pro, import or sync)
* hash format version
* optional reason

Requirements:

* `Account` gains an ID, `_load_from_db` loads it with the label, and creation captures `lastrowid`.
* Every account insert goes through one guarded helper, including seeds and `import_ledger_csv`, which both insert with raw SQL today ([ledger.py](ledger.py#L682), [ledger.py](ledger.py#L1820)).
* The change and its log row commit together on the same cursor.
* One shared append helper serves this log and the transaction history. It takes the write lock (`BEGIN IMMEDIATE`) before reading the last hash. Bulk recategorize currently reads the last hash before any write, so two writers can fork the chain.
* The new table has `UNIQUE(prev_hash)` and a canonical, versioned payload.
* The audit tab and its export show account events.

### Transaction history: capture changes

These cannot be reconstructed later, so they are made now. Transaction history rows gain actor, surface and hash format version, and new rows use UTC. Existing rows keep their original format and local time, and are verified as version 1.

### Verification (planned)

`verify_audit_chain_integrity` exists but only tests call it. A later task adds the in-app trigger and extends it to account events. A chain detects edits but not removal of the newest rows; that is a known limitation until an anchor exists.

### Migration

There is no ledger-level versioned migration path.

* Add `display_name` and the new history columns in the existing add-column loop in `_init_db` (the one that added `sql_accounts.currency`).
* Create the log table with `CREATE TABLE IF NOT EXISTS`.
* Do not register the versioned runner as it stands. It treats a missing version row as version 1 for fresh and existing databases alike, so an unguarded `ALTER` fails with "duplicate column name". If it is used, guard the `ALTER` and test `sql_transactions`, not the seeded `sql_accounts`, for user data.
* Downgrade rule: an older build ignores labels and can still rewrite stored names, so the stored name is authoritative. Restoring a backup from before this change loses labels.

### Showing the label

Screens and reports show the label, and sort and search by it where it is displayed. Ledger calls, combo data values and saved references keep the stored name.

Three surfaces must keep the stored name:

* the hash-covered audit trail (a viewer may show the label alongside)
* the journal CSV identity column, so that export then import does not create duplicate accounts; a label goes in an extra last column
* the sync wire format

Importers and sync also accept the current label when matching incoming names.

Before display work starts, list the affected sites and treat that list as closed. Known places that need care:

* Pro's edit and delete read the selected table cell's text as the account name ([ui_main.py](ui_main.py#L2037-L2111)). The row must carry the stored name separately.
* The quick-add combos use one value as both text and data ([quick_add.py](quick_add.py#L110-L126)), and the disclosure line prints the data value.
* `home_data` account rows need the label for display and sorting.

### Silent substitution in quick-add

`refresh_choices` restores selections by name ([quick_add.py](quick_add.py#L110-L126)). When the saved account is gone it selects index 0, which is a different real account. It runs on every Home and Money refresh ([ui_main.py](ui_main.py#L1805-L1821)), so a live draft can be re-pointed and posted unnoticed. The Category combo is not affected in the same way: its index 0 is a placeholder and Add refuses it.

When the saved account is missing, select nothing, keep the typed text, refuse Add with "That account is no longer available — choose another", and log a warning. A rename does not trigger this, because the stored name does not change.

### Bulk recategorize is not append-only

Bulk recategorize logs the old state and then overwrites `account_name` on posted lines. Change it to reverse and repost. This is an existing defect, fixed in the first stage.

### Creation: a button, not a combo row

An "Add account…" item inside the Account combo fails on every mechanism the form already relies on: the disclosure line blanks on a falsy selection; Add answers "Choose an account" to the user's own entry point; keyboard traversal would open a modal; cancel must restore the index without re-firing the signal; and after a successful create `refresh_choices` looks up the sentinel, fails, and falls back to index 0 — so the new account is not selected. With no accounts at all, there is no item to click.

Instead: a small "New account…" link under the Account field, the same pattern as the app's card links. One instance of the form class serves both Home and Money ([simple_home_tab.py](simple_home_tab.py#L269), [simple_money_tab.py](simple_money_tab.py#L186)), so one control there gives both screens creation.

The dialog: a name, the have/owe question, nothing else. Creation writes `create_account(name, type)` with the report line unset and the currency following the base. Validation at the entry point: trim, refuse blank (the ledger does not check), refuse a name that matches any other account's stored name or label, ignoring case, with a named message ("You already have an account called Chequing"). The log row is written with the account. After creation: refresh the choices, select the new account by name, acknowledge it ("Added 'Savings'. Nothing in it yet."), emit `data_modified`, and call the existing `refresh_account_combos` so Pro's dropdowns stay honest. Do not rely on sort order for feedback: a new account has balance zero and sorts last, and Home shows four ([home_data.py](home_data.py#L167-L169), [home_data.py](home_data.py#L249-L264)).

When the everyday list is empty, the link is the only way forward and must stay visible.

### Rename: one ledger method, two dialogs

Both modes call `set_account_label`.

* **Simple.** A "Rename account…" link beside the create link opens a small Simple-owned dialog, modelled on [money_edit_dialog.py](money_edit_dialog.py): pick an everyday account, edit the label, save. No type, currency or delete.
* **Pro.** The name field becomes "Shown as", with the permanent name visible beneath it. The cascade warning is removed. The currency write currently passes the new name to `set_account_currency`; it must pass the stored name.
* **Duplicates.** A label may not match another account's stored name or label, ignoring case. Changing only the capitalization of an account's own name is allowed. Creation follows the same rule.
* **No change.** Saving the current label writes nothing.
* **Refresh.** Emit `data_modified` and call `refresh_account_combos`.
* **Delete.** No `simple_*` module calls `delete_account`.
* **Scope.** The Simple list is `home_data.everyday_accounts`. The dialog says how many other accounts are managed on the full screen.

The Home card's "See all ›" link stays as the route to the full Accounts screen.

### Draft lifetime: keep the typing, clear only on ledger changes

Clearing the form on tab exit was considered and rejected. It does not cover the path that actually re-points a draft (refresh while the tab stays open), it fires on a same-tab re-click, it loses typed work on an ordinary glance away, and Pro keeps its drafts for the same operation. The fix above removes the wrong-write risk without deleting the user's typing.

Whole-form clearing is reserved for a change of ledger identity: the practice tour's swap in and out, the post-unlock rebind, and a mode switch. Those need one shared method on the form class (`discard_draft`), called fail-closed from the swap, so a new draft-bearing screen that is not registered raises instead of carrying a draft across ledgers.

One related pre-existing defect is in this slice because the feature extends the form's writes: `_rebind_ledger_to_tabs` does not walk nested widgets, so `QuickAddBody.ledger` goes stale after unlock — the tour's practice swap documents this exact seam ([tour_practice.py](tour_practice.py#L173-L213), [ui_main.py](ui_main.py#L1638-L1666)). The rebind is fixed to follow children, with a rebind test.

### Consistency, duplicates and invisible accounts

- **Simple Sync already asks the accounting question.** "Create Missing Account(s)" delegates to the Pro flow with five types ([simple_sync_tab.py](simple_sync_tab.py#L169-L173), [sync_tab.py](sync_tab.py#L265-L296)). Recorded as a known divergence for a later slice; the promise is "creating and renaming in Simple never ask for a type".
- **Importers create accounts too** — OFX from the bank file, PDF with hard-coded names ([import_manager.py](import_manager.py#L593-L595)).
- **Duplicate detection is exact-match only** in the ledger, and the PDF import path creates "checking Account" beside the seed "Checking Account" ([import_manager.py](import_manager.py#L591-L595)). The case-insensitive rule belongs in `ledger.py` so every surface follows it; this import path needs fixing with it.
- **Accounts outside the everyday filter are invisible with no count**; the scope rule says a partial list states how many exist ([home_data.py](home_data.py#L11-L14)), and the combos do not. The rename dialog states its scope.
- **Account create, rename and delete write no audit rows today.** The account log covers all of them.
- **Refusals are silently lost.** The sync server, PDF import and OFX import discard the result of `create_account`. Every caller must check it.

### The premise disagreement

One lens argues the seed covers the common case (one chequing account, one card), so creation is not needed and the redirect alone suffices. The owner's position is that new users add many accounts at first. There is no usage data to settle it; the design works either way, and the creation control is the part that makes the "account name is wrong or missing" case cheap.

## Goals vs. Non-Goals

* **In-Scope Goals:**
  * Add an account from the shared quick-add form, with no report line and no currency override.
  * Rename by label in both modes.
  * Log every account change in a hash-chained, append-only table with a visible reader.
  * Capture actor, surface, UTC time and hash version.
  * Lock the type once an account is used.
  * Remove in-place rewrites of posted entries (rename and bulk recategorize).
  * Refuse, never substitute, a missing account in quick-add.
  * Keep typed work; clear the form only when the ledger identity changes.

* **Out-of-Scope Non-Goals:**
  * Deleting or hiding accounts from Simple.
  * Changing type or currency in Simple.
  * Opening balances or any transaction written on account creation.
  * Creating categories in Simple.
  * The in-app verifier (planned) and the phase 4 items below.
  * A first-run onboarding step.
  * Simple Sync's five-type prompt (recorded divergence).
  * The unconnected Simple Settings reconciliation checkbox (separate ticket).

## Alternatives Weighed

* **Overwrite the stored name (today's Pro behaviour).** Rejected: changes past records, breaks append-only and misses some references.
* **New account and hide the old one.** Rejected: needs a transfer entry, splits history and requires repointing rules, envelopes and imports.
* **New Simple-only Accounts screen.** Rejected: six or seven hand-maintained registrations, a duplicate sidebar label, a registry test that rejects extra entries, and no benefit over a dialog.
* **Simplify the existing Accounts tab in place.** Deferred: the tab is a bare `QWidget` whose table and actions live on `BudgetApp`, so a second presentation needs an extraction first.
* **"Add account…" as a combo row.** Rejected: it breaks the disclosure line, the Add guard, keyboard behaviour, cancel/restore, the post-create selection, and the empty list.
* **Clear the draft on tab exit.** Rejected: misses the refresh-driven re-pointing, fires on same-tab clicks, and loses typed work.
* **No Simple door (shape 1).** Rejected: it removes a live link rather than adding nothing, and leaves rename undiscovered at the point of need. It would also need the dead reveal switch fixed first — a separate bug, not a rename feature.
* **Door with auto-expanded sidebar (shape 2).** Rejected: requires a new sidebar API and sticky expansion state, recreates the More toggle unchecked on every rebuild, needs banner semantics for an ALREADY_SIMPLE entry, and leaves the Pro screen's unconfirmed Delete on screen.
* **Door with auto-return (shape 3).** Rejected: `edit_selected_account` returns nothing and reports through a message box, so a return trigger needs a four-state token that every navigation path must clear; and the forced refresh re-points a half-filled form.
* **Signpost modal (shape 4a).** Rejected: an extra click whose sentence fits on the control or in the arrival banner.
* **Name-based type inference.** Rejected: unreliable and silent.
* **Default type with no question.** Rejected: records money owed as money held, permanently.
* **Editable balance on creation.** Rejected: needs an opening-balance transaction and a counterpart account.
* **Delete in Simple.** Rejected by the owner: unconfirmed, unaudited, and it removes period-lock rows.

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
3. Account events are hash-chained and share an append helper with transaction history.
4. Type is permanent once the account is used; creation warns of this.
5. Creation: a link under the Account field opening a name and have/owe dialog; no report line, base currency, no balance.
6. Simple rename: label only, everyday accounts only. No delete in Simple.
7. Clear the draft only on ledger identity changes, through one shared method.

Staging:

1. Existing defects: account fallback, nested rebind, refusal propagation, bulk recategorize.
2. Schema and log: migration, single insert path, shared append helper, new history fields.
3. Display accessor, site list and Pro dialog.
4. Simple create and rename dialogs.

Tests:

* A missing account refuses Add; the practice swap discards the draft.
* A rename leaves transaction lines and balances unchanged.
* Every creation path, including seeds and CSV import, writes one log row.
* Both chains verify; editing a row fails; a failed log write rolls back the change.
* Two concurrent writers cannot fork a chain.
* Version 1 history rows still verify after the upgrade.
* Migration works on a fresh and on an existing database.
* Type change is refused for each kind of "used".
* CSV export then import with a relabelled account creates no duplicate; sync accepts stored names.
* Bulk recategorize leaves original lines unchanged.
* Case-insensitive duplicates and creator refusals are reported.
* No Simple module calls delete.
* `test/test_ui.py` reaches `update_account` through the Pro dialog and needs updating. The rename cascade itself has no test.

Open questions:

* Original names stay reserved after relabelling. Is that acceptable?
* Should accounts already in an upgraded database get a baseline log row?
* Simple Sync's five-type prompt: adopt the have/owe mapping, or keep the divergence?
* The silent arrival on the full Accounts screen is a separate defect.
* The author line is unresolved.

## Verification notes

Based on reading commit `a515391`; no tests were run, and not every line reference or claim was checked. `test/ui` is not in that commit. It is reported to exist in the local tree, so claims about its tests are unverified.
