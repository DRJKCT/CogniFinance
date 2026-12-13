# Stage 7 — Critic Review (consolidated)

Target: docs/designs/account-management.md (feature range 1–482)
Reviewers: egm-design, egm-structural, egm-style
Standards: feature-spec-standard.md (design, structural); style persona for language

## Blockers

**C1. The mandatory Risks & Mitigations section is missing.** The standard requires
failure modes, security implications and scalability limits with mitigations. The NFR
block lists properties, not risks. Several acknowledged limits have no mitigation at all:
undetectable tail truncation, a downgrade that silently rewrites stored names, unkeyed
hashes, and no stated behaviour when verification fails. Add a risk table (risk, trigger,
mitigation, residual risk, phase) and specify what the app does on a failed verification.

**C2. An empty or missing account chain verifies.** The verifier returns success on zero
rows; the migration recreates the table with `IF NOT EXISTS` while the marker survives;
the reader is told to show an empty section when the table is absent. Dropping the table
or deleting every row therefore produces an app with no account audit trail that still
reports the chain intact. Persist `(head_id, head_hash, row_count)` for both chains in the
same commit as each append and make absence or a short count a verification failure. State
the threat model: tamper-evident against edits, not against a holder of the database key,
unless the payload is keyed or the anchor moves into this slice.

**C3. Pre-existing case-variant duplicates break the resolution ladder.** Real databases
hold "checking Account" beside the seed "Checking Account" (the PDF import creates the
twin; `name TEXT UNIQUE` is case-sensitive). The case-insensitive ladder then matches two
rows and refuses forever, and nothing prevents `create_account` from minting a new variant.
Add a one-time reported normalisation step to the upgrade (detect, do not auto-merge, list
for the user), a case-insensitive guard in the ledger insert, and a ladder fallback that
refuses with the candidate list.

**C4. The migration reimplements the project's migration runner and drops its backup.**
`schema_migrations.py` already provides ordered migrations, a version table, per-migration
transactions and an encrypted pre-migration backup; it also exposes `set_version` for a
done-once data step (the baseline event). The design bolts the columns and table into the
ad-hoc `_init_db` loop plus a second version marker in `sql_ledger_meta`, so two version
sources drift and "a pre-change backup is the only rollback" has no producer. Register a
ledger module with `run_migrations`, or state why the runner is insufficient.

## Majors

**M1. Pro Save is still non-atomic on currency.** `update_account_details` covers label
and type in one commit, then the dialog calls `set_account_currency` as a second commit.
The promise "a refused type cannot leave the label applied" holds, but a refused currency
still leaves the label and type applied — and currency refusal is the common case once an
account has entries. Fold currency into the same cursor and commit, or state the ordering
and partial-failure rule.

**M2. `discard_draft` is undefined.** The section refers to a method that exists nowhere,
is not in the API list, and has no owning file. Add `QuickAddBody.discard_draft()` to the
quick-add plan item, name the walker move to `ui_helpers`, and state what "a draft
survived" means.

**M3. The two selection states lack a mechanism.** The account combo has no placeholder;
index 0 is a real account. `refresh_choices` re-reads `currentData()` at the top, so "not
chosen yet" cannot survive a refresh without a carrier. Specify the carrier (an explicit
flag plus a "Select account…" row, or a sentinel item), its interaction with the
disclosure line, the empty-list behaviour, and the Add refusal/disable rule.

**M4. The display table is not the closed list it claims.** Merchant memory and recurring
categories render account names (import suggestion, recurring rows) and are absent from
the table and the do-not-relabel list; `create_account_combo` is the shared choke point
and is not named. Add the rows or state why they are excluded.

**M5. The sorting rule contradicts its own table.** The prose says sorting and searching
follow the label; the table says `home_data` uses the stored name for sorting; the plan
says "show and sort by label". Pick one rule, state the tie-break, and state what happens
at do-not-relabel sites.

**M6. "Every account change" is narrower than the design admits.** `report_line` and
`currency` edits mutate `sql_accounts` with no event, and a type change that clears an
incompatible report line does not record which line was lost. Either extend the event
vocabulary or narrow the goal sentence and say the log is not a complete identity history.

**M7. The baseline event's shape and cardinality are undefined.** The goal says "for
accounts"; the migration says one row per database; the table requires an account id and
stored name. A genesis row has no account to name, and its payload fixes the first hash
and therefore every golden-hash test. Define the cardinality and the exact column values.

**M8. The pivotal alternative is missing.** No alternative evaluates migrating references
to a surrogate account id. That decision determines the whole schema; the one-line
justification is a statement of the choice, not a trade-off. Add it with its concrete
migration cost.

**M9. The quarterly deep check races the migration and can write into the live chain.**
The deep check runs pytest against the live encrypted database while the app holds it
open; the audit test constructs a full ledger, so the subprocess runs `_init_db` (now a
migration taking `BEGIN IMMEDIATE`) concurrently with a possible sync batch. A busy
timeout then surfaces as "DEEP CHECK FAILURE", indistinguishable from tampering. Specify
retry/backoff and a distinct "not verified, ledger busy" outcome, and require new
chain-writing tests to use throwaway databases.

**M10. Open Questions is stale and contradicts the body.** All three questions are
answered or duplicated inside the range: the author line repeats the metadata; the tax
question is answered (an accessor is required — `TaxProfileManager` exposes no enumerate
method and the maps live in `data_json` blobs); the reserved-name question is specified as
a refusal rule. Resolve or delete them.

**M11. The Alternatives section is inconsistent.** Five entries say "Rejected by author",
seven say "Rejected", one says "Deferred, not rejected" with no pointer; several reasons
restate the Cons or the heading; Alternative L's Cons (lock removal) contradicts the
design's own delete rule; Alternative I's rejection is circular; Alternative H's Cons is a
six-clause run-on. Normalise to one attribution, one criterion per reason, and fix L.

**M12. Cross-references are unlinked or undefined.** "phase 4", "recorded divergence",
"separate ticket", "its own later design", and the Additional Resources entries
(`concepts_brief.md`, `design_draft.md`) carry no path, anchor or id. Link them as the
sibling brief already does.

**M13. The CUJs are buried.** They sit as the eleventh H3 under the architecture section,
although they are the document's acceptance criteria. Promote them to an H2 peer of Goals
or Alternatives.

**M14. Terminology drifts.** `surface` is both a logged enum and a metaphor for a UI area;
"closed list" is undefined; "permanent reference", "permanent identity" and "permanent
name" are three synonyms for the stored name; and "name-only rename" points the wrong way
in a design where the name never changes. Standardise: stored name, label, label-only
rename; reserve `surface` for the column.

## Nits

* Orphan H3 sections (`Additional Resources`, `Future Improvements`) follow the NFR H2 with
  no intervening H2; promote them or remove them.
* NFR bullets use `*   ` while the rest of the document uses `* `; NFR claims carry no
  bounds or observable.
* The metadata block duplicates the author question; one of the two should go.
* The Problem section uses bold run-ins while Goals uses bullets; make the enumeration
  style consistent.
* Alternatives have no lead-in or decision summary; the document already uses tables, so
  an alternative/verdict table is available.
* Filler phrases ("kept apart on purpose", "a durable schema marker") and undefined
  shorthand ("strict from its first row", "money language", "everyday", "identity
  events") need one parenthetical or removal.
* "byte-identical" is used technically for the payload and loosely for rows.
* The display table's two budget/category-rule rows overlap; split combo versus row.
* "the OS account where available" needs a named fallback.
* The downgrade and migration rules are duplicated between Technical Plan and NFR with
  drift.
* CUJ 3 attributes a vanished account to an import or sync; neither deletes accounts (the
  Pro delete and a ledger swap do).
* A label does enter the account-event hash payload; the "never enters the hash payload"
  sentence must be scoped to the transaction payload.
* "The existing table cannot safely gain a unique hash constraint" needs the real
  mechanism (no table rebuild on an encrypted production file; nullable `prev_hash`).
* "stage 2 / stage 3" vocabulary appears only in the plan; no staging section exists.

## Verdict

Not implementable as written. The four blockers are cheap to fix inside the document: a
risk section, a chain head checkpoint plus absence-is-failure, a case-variant repair step,
and a decision on the migration mechanism. The majors are mostly specification gaps an
implementer would otherwise discover halfway through `ledger.py` and `ui_main.py`.
