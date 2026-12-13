# Stage 5 — Initial Zoom-Out Review

Target: docs/designs/account-management.md (full document; semantic split at line 483)
Reviewer: egm-zoom-out
Standard: zoom-out-standard.md

## Verdict

Revise before implementation. Root-problem focus passes (the immutable-stored-name +
display-label decision is the right structural fix, and the Alternatives section is the
strongest part of the document). The design fails the standard on Leverage Existing,
YAGNI, and Anti-Weeds: it re-implements migration bookkeeping that exists, re-versions an
audit format nobody asked to change, and hand-edits ~15 UI modules where one existing
helper would do.

## Blockers

**B1. Re-versioning the financial hash chain is speculative and puts the one thing this
design must protect at risk.**
No goal requires actor, surface or hash_version on `sql_transaction_history`. The only
stated reason is symmetry. In exchange the design pays a per-row version branch in the
verifier, a second payload form beside the frozen string, golden-hash tests pinning both,
and a promise that the quarterly subprocess still passes on upgraded files. It also
introduces mixed time semantics in one column with no statement that the reader
normalizes. Simplification: leave the transaction history and its verifier untouched; the
account chain gets exactly one canonical format. A version column on a chain that is
canonical from its first row can only ever hold one value.

**B2. The design re-implements migration bookkeeping that already exists.**
`schema_migrations.py` provides ordered migrations, a version row, per-migration
transactions and a mandatory encrypted backup, and exposes `set_version` for a done-once
data step — exactly the baseline event requirement. The design instead invents a third
mechanism: a bespoke marker in `sql_ledger_meta` plus the ad-hoc ALTER loop. The loop is
fine for additive columns; the baseline event is a data write and belongs in the runner.
Choosing the ad-hoc path also drops the pre-migration backup guarantee.

**B3. The Pro table's row identity is specified two contradictory ways, and the plan
picks the one that breaks the feature.**
The display table says column 0 shows the label with the stored name in user data; the
implementation plan says row identity is read from column 0. Column 0 will be the label.
As specified, a relabelled account would delete/edit by its label — silently no-op or
refuse. This is a blocker-level internal inconsistency in the one screen the design says
is unchanged in shape.

## Majors

**M4. The tax-profile check is pushed into dialogs on a factually wrong premise.**
The tax profile's category map does not live outside the ledger: `ledger._init_db`
creates `tax_profile`, `tax_profile.py` opens it through `gl._connect()`, and its entries
are account names. Putting the check in both dialogs enforces the invariant only where a
human clicks; every engine, importer and sync caller bypasses it. The closed list in
`_account_in_use` should own the tax map too, and the dialogs should just render the
refusal.

**M5. Fifteen hand-edited UI modules where one existing helper already does the work.**
`ui_helpers.create_account_combo` already builds an account combo whose item data is the
stored name; the "label as text, stored name as item data" contract is one loop-body
change there. Roughly ten call sites already follow the `addItem(name, name)` shape; only
a few genuinely read identity by text. A single populating helper removes most of the
plan items and the "no bare currentText()" lint rule. Related: `account_display_label`
duplicates the `Account` object every call site already holds; the established pattern
for a derived display value is a property (Account.subcategory).

**M6. Ledger-wide `BEGIN IMMEDIATE` is disproportionate and collides with the existing
batch mechanism.**
The real need is that two writers must not append the same prev_hash. Changing the
transaction model of every writer collides with `_persist_transaction` reusing
`_active_transaction_conn` and `begin_transaction` issuing a plain BEGIN; a second BEGIN
inside a batch raises "cannot start a transaction within a transaction". The design never
says how a writer knows a batch is active. `busy_timeout` is already 5000 ms and
`UNIQUE(prev_hash)` detects a lost race. Serialize the event append only; leave the hot
posting path alone.

**M7. The label uniqueness model is over-constrained and produces refusals the user
cannot act on.**
A new label must differ case-insensitively from every other account's stored name and
label, while stored names stay reserved forever — so a refusal can name a holder the
user can never see or edit. Allowing duplicate labels and disambiguating in the combo, or
restricting the rule to label-vs-label, is simpler and removes three-way name
bookkeeping.

**M8. The event schema does not fit the events it must record.**
`old_value`/`new_value` is a single pair, but the table must carry rename (label), type
(type), create (type/name at create) and baseline (account count and upgrade time). No
field column, no place for a count, two values crammed into one slot. Either add an
explicit field or store one canonical payload. Also: `account_id` and permanent
`stored_name` are two identities for the same stable thing; `reason` is never written by
any listed path; `hash_version` on the new chain can only hold one value. Each is dead
weight in the first row of a strict new table.

**M9. The draft-lifetime walker and abort-swap are machinery with no stated problem.**
No problem statement mentions a draft crossing ledgers. `swap_in` already walks the tree
and rebinds every ledger reference, then calls each screen's refresh; refresh on both
Simple screens already calls `refresh_choices`. The residual risk is already neutralised
by the two-state selection rule. A new duck-typed `discard_draft` protocol plus a
fail-closed swap abort adds a way for the tour to be blocked by a half-typed form. If
clearing is wanted, call the existing public method on the two known form instances.

**M10. The plan states work that is already done and changes signatures without checking
call sites.**
`set_account_currency` already keys on the stored name and already refuses once
`acc.entries` is non-empty; only the Asset/Liability rule lives in the UI. The design's
"re-keyed to the stored name" reads as new work that already exists. `sql_accounts` has
`id INTEGER PRIMARY KEY AUTOINCREMENT` with `name TEXT UNIQUE`, so "the stored name stays
the primary key" is wrong, and that matters for the account_id rationale. Adding
actor/surface to `create_account` touches ~30 call sites, including fake ledgers with
fixed signatures; the design should say they default.

**M11. Five independent changes ship as one.** (a) label + rename, (b) the account-event
chain, (c) the quick-add mis-posting bug, (d) importer/sync refusal propagation, (e) the
transaction-chain v2 payload. (c) and (d) are small, self-contained and independently
valuable; tying them to a new hash chain plus a re-versioned audit format means none can
land until the largest risk clears. Slice them; the design reads as one release because
the problems were enumerated together, not because they are coupled.

## Nits

**N12.** The audit reader is specified as "account-events section or a merged view with a
source column". That either/or decides whether the reader needs a UNION and whether two
disjoint filter vocabularies must be merged. Pick the section — it is the smaller change.

**N13.** The import resolution ladder's third rung ("then a unique label") is speculative:
stored names are permanent, so any file this app ever wrote keeps resolving at rung one
forever. Rung three exists only for hand-typed labels — say so, or drop it. It also sits
oddly with "a label is never identity".

**N14.** Currency changes write no event (the enum has no currency), yet the Goals
promise "every account change" and the plan touches that path. Either widen the list or
narrow the goal sentence.

**N15.** Unresolved process items remain in an implementation-ready document: the author
line, an API question the design could answer by reading tax_profile.py, and a
user-facing behaviour decision still awaiting confirmation. The plan also references
stage 2 / stage 3 shim sequencing while no staging section exists.

**N16.** Altitude in the second half: `setCurrentIndex(-1)`, "_kind checks membership",
"read from column 0", "one appended label column" are code-level details in a plan whose
value should be the interface and data-flow changes; and the migration/verification/
display rulings are restated almost verbatim between Technical Plan and Detailed
Implementation Plan, so the two halves will drift.

## What should survive the revision

The stored name as permanent identity (which keeps lines_json, and therefore the existing
hash payload, byte-identical through a rename), the label TEXT NULL column with NULL
meaning "show the stored name", the two-state quick-add selection, the single
`_account_in_use` predicate as a structural replacement for acc.entries-only guards, and
reuse of the tour's object walker rather than a second copy.
