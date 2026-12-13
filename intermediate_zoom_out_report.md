# Stage 8 — Intermediate Zoom-Out Review

Target: docs/designs/account-management.md (full document, split at 483)
Reviewer: egm-zoom-out
Inputs: comprehension_report.md, critic_report.md, zoom_out_report.md, concepts_brief.md, code

## Verdict

Revise. The document is materially unchanged since Stages 5–7: zero of the four Stage-7
blockers and zero major findings are closed; three are partially treated. Every Stage-6
vocabulary gap survives. The approved brief already contains the answers the design omits
— staging, the migration-mechanism rationale, the case-insensitive duplicate rule, the
baseline row's exact shape, the threat model — and the design's stage numbers contradict
the brief's. A fresh reader can paraphrase the mechanics but cannot sequence the work, and
an implementer following the plan would break the Pro table, the import path and ~30
`create_account` call sites.

## Delta: prior findings and their status

| Prior finding | Status | Evidence |
| --- | --- | --- |
| S6-1 draft lifetime | Partial — walker move named, mechanism undefined | L275-281, L652-657 |
| S6-2 money to type mapping | Unaddressed | L305, L422-429 |
| S6-3 constructs undefined | Unaddressed; one claim now wrong | L192-199 |
| S6-4 "everyday" | Unaddressed | L269 |
| S6-5 identity two ways | Unaddressed and factually wrong | L140 |
| S6-6 stage 2/3 no stage list | Unaddressed; contradicts the brief | L519, L545-546 vs concepts_brief.md L278-283 |
| S6-7 verification-result storage | Unaddressed | L227-229 |
| S6-8 Pro row identity | Unaddressed | L257 vs L544 |
| S6-10 quarterly deep check | Partial — runner named | L705-706 |
| S7 C1 risks/mitigations | Unaddressed | L448-464 |
| S7 C2 empty chain verifies | Unaddressed | L223-229, L298 |
| S7 C3 case-variant duplicates | Unaddressed (string fix only) | L283-290, L640-643 |
| S7 C4 migration runner + backup | Unaddressed | L231-245 |
| S7 M1-M14 | None closed; M2, M3, M9 partial | majors below |

## Blockers

**B1. The mandatory Risks & Mitigations section is still absent, and there is no stated
behaviour on failed verification.** The document names four residual risks — tail
truncation, downgrade rewriting stored names, unkeyed hashes, a busy ledger — and
specifies a mitigation for none. A reviewer cannot tell whether they are accepted or
overlooked, and an implementer has no rule for what the audit tab does when the verifier
returns False. This is a four-line table, not new design.

**B2. Deleting the account-event table, or every row in it, still reads as "chain
verified", and the threat model the brief already wrote was dropped.** The existing
verifier returns success on zero rows; the design adds only a per-row branch and a second
walk, keeps `CREATE TABLE IF NOT EXISTS`, and tells the reader to show an empty section.
The whole value proposition is defeated by `DROP TABLE`. The brief already carries the
missing sentence ("a hash chain in a local database can be rebuilt by anyone who can open
and rewrite it; it is not proof against the passphrase holder"). Cheapest fix: persist
`(head_id, head_hash, row_count)` per chain in the same commit as the append and treat
absence or a short count as failure.

**B3. Migration bookkeeping still reinvents `schema_migrations.py` and has no backup
producer — and the rationale the brief supplies was not carried over.** The runner
provides ordered migrations, a version table, per-migration transactions and an encrypted
pre-migration backup, and exposes `set_version` for a done-once data step (the baseline).
The design bolts the columns into the ad-hoc `_init_db` loop plus a second marker, so two
version sources drift and "a pre-change backup is the only rollback" has no producer. The
brief already contains the decision and reason (missing version row read as v1,
duplicate-column ALTER, guard and probe `sql_transactions`, accept the backup); the design
states neither the reuse nor the rejection rationale.

**B4. The case-variant repair is still missing, and the design's own promise cannot hold
on a real database.** `sql_accounts` is `name TEXT UNIQUE` under binary collation, and the
PDF path today mints the twin. The design fixes that one literal and keeps a rung-2 ladder
that matches two rows and refuses forever on databases that already contain the pair. It
adds no ledger-side case-insensitive guard on insert and no one-time "detect, report, do
not auto-merge" upgrade step, both of which the brief already decided.

**B5. Pro table row identity is specified two incompatible ways, and the plan picks the
one that breaks the screen.** The table says label text with the stored name in user data;
the plan says row identity is read from column 0, which will now be the label. The current
code reads `selected[0].text()` for both edit and delete, so as written a relabelled
account is edited or deleted by its label: a silent no-op or refusal on the one screen the
design says keeps its shape.

## Majors

**M1. Reuse is still not leveraged.** `ui_helpers.create_account_combo` already builds an
account combo whose item text and UserRole are the stored name; the contract "label as
text, stored name as item data" is one line in that loop plus one repopulate helper.
Instead the design hand-edits ~20 modules. `Account` already demonstrates the property
pattern (`subcategory`), so a free `account_display_label(name)` re-does a lookup every
call site already holds. Naming the helper and the property removes most of the plan and
the "no bare `currentText()`" lint rule.

**M2. The transaction-history v2 format is unchanged speculative scope, and it is the
riskiest thing in the slice.** No goal requires actor, surface or hash_version on the
financial chain; the only argued benefit is symmetry. The price is a frozen-v1 plus
canonical-v2 verifier branch, two payload forms, two golden-hash pins per chain, mixed
local-time and UTC semantics in one column with no reader normalisation statement, and a
quarterly gate that fails on the first v2 row. The new account chain can be canonical from
row one, which makes a hash_version column on it capable of only one value.

**M3. The baseline event still has no defined shape, cardinality or home for its count.**
The migration says one row per database with the account count and upgrade time, while the
table implies account id and stored name. `reason` is the only column that could hold the
count and no listed path writes it. The brief already fixed the values (surface migration,
actor system, reason "pre-existing accounts: N"); the design dropped them. Because the
genesis row fixes the first hash, the ambiguity propagates into every test fixture.

**M4. Pro Save is still non-atomic on currency.** `update_account_details` covers label and
type on one commit, then the dialog calls `set_account_currency`, which opens its own
commit. Once an account has entries, currency refusal is the common case, so a refused
currency leaves label and type applied. Fold it into the same cursor or state the ordering
and partial-failure rule.

**M5. "Every account change" is still narrower than the event vocabulary.** A type change
clears an incompatible report line and currency writes mutate the table; neither produces
an event, and no event records which report line was lost. Either widen the enum or narrow
the goal sentence and say the log is not a complete identity history.

**M6. The display list is still not closed, and the sorting rule still contradicts
itself.** Merchant memory and recurring categories render account names and appear in
neither the table nor the do-not-relabel list; `create_account_combo` is unnamed. The
prose says sorting follows the label, the table says `home_data` sorts by stored name, and
the plan says show and sort by label. Pick one and state the tie-break and the behaviour
at do-not-relabel sites.

**M7. The last verification result has no storage and no writer.** The design promises a
persisted result shown in the audit tab, and neither half of the document names a table, a
`sql_ledger_meta` key, or the plan item that writes it.

**M8. Adding actor/surface to `create_account` is specified without a default, against
~30 call sites and fixed-signature fakes.** The design never says the new parameters
default, and the test plan does not list those stubs, so the first pytest run fails for a
reason the design did not anticipate.

**M9. Two "new work" items are already done, and one structural claim is false.** "The
stored name stays the primary key" is wrong (`id INTEGER PRIMARY KEY AUTOINCREMENT, name
TEXT UNIQUE`); `set_account_currency` already resolves the stored name and already refuses
once the account has entries, so "re-keyed to the stored name" reads as new work; and "the
tax profile's category map lives outside the ledger" is contradicted by `_init_db`
creating the table. A structural invariant enforced only in two dialogs is enforceable
only where a human clicks; the Stage-5 recommendation to put it in `_account_in_use`
stands.

**M10. `_kind`, "everyday", "stage", "COA" and "seed" are still used without definition.**
Each has a one-line answer in the code (`home_data.everyday_accounts`, the dictionary
lookup at quick_add, the brief's mapping). Naming the functions is cheaper than defining
the concepts and removes five findings at once.

## Nits

* CUJs are still the eleventh H3 of the Technical Plan; promote to an H2 peer of Goals.
* Alternatives still mix "Rejected" and "Rejected by author"; Alternative L's Cons
  contradicts the design's delete rule; Alternative H's Cons is a six-clause run-on; no
  summary table.
* Cross-references remain unlinked; the workspace holds three copies of the brief, so "the
  approved brief" has no unique referent.
* Open Questions still carry two answered items and duplicate the author line.
* Dead weight: `config.py` OS-account actor (personal data in a permanent log) and
  `reason` (never written).

## Simplification path (in order, inside this document)

1. Import the brief's decisions instead of re-deriving them: staging (the shim timing
   differs — stage 3 here, stage 4 in the brief), the migration rationale, the
   case-insensitive duplicate rule, the baseline row's exact values, the threat-model
   paragraph.
2. Add one risk table with the four residual risks, the verification-failure rule and the
   head/count checkpoint (closes B1, B2).
3. Fix the two one-line contradictions (Pro row identity, sorting rule) and the false
   schema claim (B5, M6, M9).
4. Drop the transaction-history v2 work (M2) and the dead `reason`/`hash_version` columns
   and `config.py` actor; the account chain becomes canonical from row one and the
   verifier stays as it is.
5. Replace plan items 4–18 with `create_account_combo` plus one repopulate helper plus
   `Account.display_label` as a property (M1), and state the `create_account` defaults
   (M8).

**Bottom line:** root-problem focus still passes — the fixed stored name plus a display
label is the right structural fix, and the mechanics remain self-contained. The document
fails Context Sufficiency and Anti-Weeds: the reader is given a vocabulary it never
defines, the implementer is given sequencing that does not exist and contradicts the
approved plan, and the mitigations Stage 7 demanded sit in the brief next to the design
rather than inside it.
