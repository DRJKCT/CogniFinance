# Stage 6 — Comprehension Test

Target: docs/designs/account-management.md
Ranges: feature 1–482; detailed implementation 483–716
Reviewer: egm-comprehension

## Range 1 (1–482) — paraphrase

**What this proposes.** Simple Mode gets exactly two account controls, both reached
from the shared quick-add form: a "New account…" dialog that asks only for a name and
"money I have / money I owe", and a name-only "Rename account…" dialog over the
everyday accounts. Renaming stops touching posted data: the stored account name becomes
the permanent identity that every existing reference keeps using, and a new nullable
`label` column (empty = show the stored name) plus one accessor, `account_display_label`,
decide what humans see, with a closed table of render sites and three named exceptions
(audit trail, journal CSV identity column, sync wire format). Every account change —
baseline, create, rename, type, delete — is appended to a new strict, hash-chained
`sql_account_events` table kept deliberately separate from the existing
transaction-history chain, carrying account id, stored name, event, old/new value, UTC
time with offset, actor, surface, optional reason, per-row `hash_version`, and
`prev_hash`/`row_hash` with `UNIQUE(prev_hash)`. A version-aware verifier walks both
chains, the last verification result is persisted and surfaced in the audit tab, and
truncation of the newest rows stays undetectable until an external anchor. The account
type becomes permanent once an account is used, enforced by one `_account_in_use`
predicate that delete also consults; quick-add refuses, never substitutes, a missing
account or category; importers and sync must propagate creation refusals and resolve case
variants to an existing account. Nine alternatives are rejected with reasons; thirteen
Non-Goals bound the slice; four NFR areas are stated in a paragraph each.

**How the existing system works, per this document.** Pro Mode owns account management on
an "Accounts" screen — a chart table inside a collapsed "More (N)" sidebar group — where
an account is created by picking one of five accounting types, renamed through an edit
dialog whose save calls `update_account`, and deleted without confirmation or audit.
`update_account` rewrites the stored name across transaction lines, period locks, the
lock log, budget envelopes, the budget ledger and category rules, misses statement
balances, merchant/recurring categories and the tax profile's category map, and leaves no
audit row. The shared quick-add form (two instances, Home and Money) lists only existing
everyday accounts, offers no create or rename control, and its `refresh_choices` restores
the selection by name and falls back to index 0 when that name is gone, so an import,
sync or rename can re-point a live draft. `create_account` already returns accept/refuse
results that the sync server and the PDF and OFX importers discard. The transaction
history is already a hash-chained append-only log with a verifier,
`verify_audit_chain_integrity`, and a payload format.

## Range 2 (483–716) — paraphrase

**What this proposes.** A 24-entry file-by-file plan. `ledger.py` carries the substance:
schema additions through the existing `_init_db` add-column loop plus a new
`sql_account_events` table and a `sql_ledger_meta` marker; a new `_insert_account` used
by create, seed and CSV import so only real inserts log `create`; the new
label/type/detail/display/in-use functions; `BEGIN IMMEDIATE` write locks; a
version-branching verifier with an account-chain walk; an appended `Account Label` column
in the journal CSV; and removal of `update_account` "at stage 3" after a "thin shim
during stage 2". The rest is fan-out: audit reader and tab, Pro dialog and table,
quick-add links and two-state selection, Simple Home/Money data and dialogs, account
combos across budgets, rules, tax, reconcile, recurring, add/edit and investments,
engines passing `actor`/`surface`, importers and sync propagating results, the
tour/helper object walker with `discard_draft`, config's actor source, and a test plan of
three new files plus ten modified ones.

**How the existing system works, per this document.** Existing modules are introduced by
a "Type / Scope" one-liner, and existing tables are extended by an add-column loop in
`_init_db` that currently does not cover `sql_transaction_history`. UI account combos are
built with `addItems(names)` and identity is read back as bare `currentText()`.
Verification today is `python -m compileall` / `pytest` over `test/` and `test/ui/`, plus
an in-app quarterly deep-check runner (a `TestRunnerManager` path that spawns a
subprocess over `test/` against the same database file), plus manual checks and two
static greps.

## Findings

1. **Blocker — "Draft lifetime and rebind" cannot be paraphrased beyond a guess.** The
   section never says what the practice swap is, what the post-unlock rebind is, who
   triggers either, what changes when `QuickAddBody.ledger` is replaced, or which tour
   owns the helper.
2. **Major — the money-language to accounting-type mapping is never stated.** CUJ 1 has
   the user answer "money I have" or "money I owe"; the create event stores "the
   account's type/name at create"; Alternative J argues a default would record money owed
   as money held. A fresh reader must infer have→Asset and owe→Liability, and the five
   accounting types are never enumerated.
3. **Major — the accounting constructs the problem is about are undefined.** Period
   locks, the lock log, budget envelopes, the budget ledger, category rules, statement
   balances, merchant and recurring categories, and the tax profile's category map are
   the substance of the central promise; a reader has no one-line definition or which are
   ledger-owned versus engine-owned.
4. **Major — "everyday" account is load-bearing and never defined.** It decides what
   quick-add lists, what the Simple rename picker offers, and what "today's default"
   means.
5. **Major — account identity is asserted two incompatible ways.** "The stored name stays
   the primary key" versus `account_id` being `sql_accounts.id`; nothing says whether the
   table already has an id or how a name can be reused.
6. **Major — "stage 2" / "stage 3" / "phase 4" are used as if a stage list existed.** No
   staging section exists in either range, yet the plan and the goals depend on it.
7. **Major — the last verification result has no storage or reader in the plan.** The
   design says it is persisted and shown; neither range says where it lives or what
   reads it.
8. **Major — Range 1 and Range 2 disagree about Pro table row identity.** One says the
   stored name in user data; the other says read column 0, which shows the label; the
   tests say identity by stored name.
9. **Major — `_kind` is referenced twice as an acceptance criterion and never
   introduced.**
10. **Major — "the quarterly deep check" is an acceptance gate with no definition.** What
    it runs, why quarterly, what exit zero proves, and what a live database is are
    unstated.
11. **Nit — "COA" is never expanded.**
12. **Nit — `report_line` is used as a design decision without a definition.**
13. **Nit — "seed" is undefined in all three uses, and the baseline row's surface value
    is never named.**
14. **Nit — "audit trail", "audit tab" and "audit reader" read as three things and are
    probably one; the do-not-relabel list has no stated home.**
15. **Nit — "recorded divergence" gives the reader nothing to attach to.**
16. **Nit — "the tax manager" has no referent.**
17. **Nit — reserved-name rule vs. name reuse: does delete free the name or not?**
18. **Nit — Additional Resources are unpathed and non-definitional.**
19. **Nit — verification steps assume unstated setup; the static checks bullet has no
    command, owner or CI hook.**
20. **Nit — two references to things the reader has not seen ("the rename scope message
    is unchanged", "keep unknown-account handling").**

## What is already self-contained (do not lose it)

`_account_in_use` is a closed, enumerable list; the display rule names one accessor, one
rendering convention and one explicit do-not-relabel list; the resolution ladder, the
busy message, the v2 payload definition, the closed surface vocabulary and the event
table's column table are paraphrasable without prior project knowledge. The five CUJs
carry Given/When/Then with observable outcomes. The gaps are concentrated in the
surrounding constructs, not in the mechanical parts.

Verdict: the mechanics are self-contained; the project vocabulary they are stated in is
not. Finding 1 blocks the paraphrase rule; findings 2–10 are worth fixing before
implementation.
