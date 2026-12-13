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

The type must come from an answer the user gave in money language, not from the name: "Visa", "Savings", "Line of credit" and "Mom's loan" defeat any name rule, and the repository's only name-based inference defaults to Expense, which would make an account vanish from Simple. Creation therefore asks one binary question — "money you have" (Asset) or "money you owe" (Liability) — decided once, never re-derived. A rename passes the stored type through unchanged and shows no type field at all.

### What Pro actually writes

Pro's Add dialog collects name, a five-item type and currency, and passes no report line ([ui_main.py](ui_main.py#L1963-L2020)). `set_account_report_line` has no callers. So `report_line=None` from Simple is byte-identical to what Pro writes; the account appears under "Unclassified" on Pro's Balance Sheet, which is a pre-existing Pro property, not a Simple leak.

### Balances are derived, not entered

A balance is computed from posted entries ([ledger.py](ledger.py#L301-L305)). There is no opening-balance write, and the seed has no Equity account to offset one. "Names with balances" therefore means a name plus a **read-only** balance; creation starts at zero.

### Rename today is not append-only

Pro's edit dialog calls `update_account` ([ui_main.py](ui_main.py#L2098)), which rewrites the name on transaction lines, period locks, the lock log, budget envelopes, the budget ledger and category rules ([ledger.py](ledger.py#L963-L1031)). It does not rewrite statement balances, merchant or recurring categories, or the tax profile's category map, so those can be left pointing at the old name.

### Stored name and label

Each account keeps its stored name as the permanent reference and gains an optional label (`display_name`; empty means show the stored name). A rename sets the label only. No posted entry or reference changes, so no cascade is needed, balances and history stay on one account, and period locks are unaffected.

A rename moves no money, so it needs no journal entry. It does need an audit record. A new append-only, hash-chained account log, built like the transaction history ([ledger.py](ledger.py#L1210-L1226)), records:

* account ID (`sql_accounts.id`) and stored name
* event: create, rename, type change or delete
* old and new value
* timestamp
* surface (Simple, Pro, import or sync)
* optional reason

The label change and its log row commit together, and audit verification covers the new chain. The log refers to the numeric ID because the stored name of a deleted, unused account can be used again.

The label column and log table are a schema change. Fresh databases get them at creation; existing development databases need a migration.

### Type changes

Changing the type of a used account changes how its past entries are read. `update_account` will allow a type change only while the account has no transactions, and log it. After that, the correction is a new account and a transfer, plus an explicit adjusting entry if a transfer cannot express it.

### Showing the label

Every screen, report and export shows the label. Every ledger call, combo data value and saved reference keeps using the stored name. Known places that need care:

* Pro's edit and delete read the selected table cell's text as the account name ([ui_main.py](ui_main.py#L2037-L2111)). The row must carry the stored name separately from the text shown.
* The quick-add combos use one value as both text and data ([quick_add.py](quick_add.py#L110-L126)), and the disclosure line prints the data value.
* `home_data` account rows need the label for display and sorting.

### Silent substitution in quick-add

`refresh_choices` restores both the Account and the Category selection by name and, when the name is gone, selects index 0, which is a different real entry ([quick_add.py](quick_add.py#L110-L126)). Everyday accounts also appear in Category under "Transfer to…". The method runs on every Home and Money refresh ([ui_main.py](ui_main.py#L1805-L1821)), so a live draft can be re-pointed and posted without the user noticing.

For both fields: when the saved value is missing, select nothing, keep the typed text, refuse Add with a message naming the field, and log a warning. A rename no longer triggers this, because the stored name does not change.

### Creation: a button, not a combo row

An "Add account…" item inside the Account combo fails on every mechanism the form already relies on: the disclosure line blanks on a falsy selection; Add answers "Choose an account" to the user's own entry point; keyboard traversal would open a modal; cancel must restore the index without re-firing the signal; and after a successful create `refresh_choices` looks up the sentinel, fails, and falls back to index 0 — so the new account is not selected. With no accounts at all, there is no item to click.

Instead: a small "New account…" link under the Account field, the same pattern as the app's card links. One instance of the form class serves both Home and Money ([simple_home_tab.py](simple_home_tab.py#L269), [simple_money_tab.py](simple_money_tab.py#L186)), so one control there gives both screens creation.

The dialog: a name, the have/owe question, nothing else. Creation writes `create_account(name, type)` with the report line unset and the currency following the base. Validation at the entry point: trim, refuse blank (the ledger does not check), refuse a name that matches any other account's stored name or label, ignoring case, with a named message ("You already have an account called Chequing"). The log row is written with the account. After creation: refresh the choices, select the new account by name, acknowledge it ("Added 'Savings'. Nothing in it yet."), emit `data_modified`, and call the existing `refresh_account_combos` so Pro's dropdowns stay honest. Do not rely on sort order for feedback: a new account has balance zero and sorts last, and Home shows four ([home_data.py](home_data.py#L167-L169), [home_data.py](home_data.py#L249-L264)).

When the everyday list is empty, the link is the only way forward and must stay visible.

### Rename: one ledger method, two dialogs

Both modes call one new ledger method that sets the label and writes the log row. `update_account` stops changing names.

* **Simple.** A "Rename account…" link beside the create link opens a small Simple-owned dialog, modelled on [money_edit_dialog.py](money_edit_dialog.py): pick an everyday account, edit the name, save. No type, currency or delete.
* **Pro.** The existing dialog's name field edits the label. Its warning that historical transactions, budgets and rules will be updated is removed.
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
- **Account create, rename and delete write no audit rows today.** The account log covers all of them. Importers that look up accounts by name must match the stored name and the current label.

### The premise disagreement

One lens argues the seed covers the common case (one chequing account, one card), so creation is not needed and the redirect alone suffices. The owner's position is that new users add many accounts at first. There is no usage data to settle it; the design works either way, and the creation control is the part that makes the "account name is wrong or missing" case cheap.

## Goals vs. Non-Goals

* **In-Scope Goals:**
  * Add an account from the shared quick-add form, with no report line and no currency override.
  * Rename by label in both modes, with an append-only account log.
  * Stop `update_account` changing names; lock the type once an account is used.
  * Show labels on every screen, report and export.
  * Refuse, never substitute, a missing account or category in quick-add.
  * Keep typed work; clear the form only when the ledger identity changes.

* **Out-of-Scope Non-Goals:**
  * Deleting or hiding accounts from Simple.
  * Changing type or currency in Simple.
  * Rewriting any posted entry.
  * Opening balances or any transaction written on account creation.
  * Creating categories in Simple.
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

## Key Decisions & Staging for Next Steps

Decisions carried forward:

1. Stored name fixed; label changeable and logged; type locked once used; both modes.
2. The rules live in `ledger.py`, not in either screen.
3. Account log: append-only and hash-chained; covers create, rename, type change and delete.
4. Creation: a link under the Account field opening a name and have/owe dialog; no report line, base currency, no balance.
5. Simple rename: name only, everyday accounts only. No delete in Simple.
6. Do not clear the draft on tab exit; clear it only on ledger identity changes, through one shared method.

Suggested order:

1. Quick-add fallback fix for both fields, and the post-unlock rebind of nested widgets (existing defects).
2. Label column, migration, account log, ledger method and type lock, with tests.
3. Labels shown everywhere; Pro dialog updated.
4. Simple create and rename dialogs.

Tests: a missing account or category refuses Add; a rename leaves transaction lines and balances byte-identical; each event writes one log row and the chain verifies; editing a log row fails verification; a failed log write rolls back the change; type change is refused on a used account; case-insensitive duplicates are refused; Pro actions work on a relabelled row; the practice swap discards the draft; no Simple module calls delete. Tests that expect the old cascading rename need updating.

Open questions:

* A relabelled account's original name stays reserved. Is that acceptable?
* Should old reports and exports show the current label only, or the stored name as well? Suggested: audit exports show both.
* Should seeded and existing accounts get a "create" row in the log?
* Simple Sync's five-type prompt: adopt the have/owe mapping, or keep the divergence?
* The silent arrival on the full Accounts screen is a separate defect.
* The author line is unresolved.

## Verification notes

Checked by reading commit `a515391`; no tests were run. Not every line reference was checked. The `test/ui` folder, including `test_accounts_currency.py`, is not in that commit, so claims about those tests are unverified.
