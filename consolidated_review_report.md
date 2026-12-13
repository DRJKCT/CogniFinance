# Consolidated Review Report

Target: docs/designs/account-management.md (716 lines; feature 1–482, implementation 483–716)
Flow: consolidated, all five stages (5 → 6 → 7 → 8 → 9)
Date: 2026-12-11

## Verdict

Not ready for implementation. The core decision — a fixed stored name plus a display label
— survives every stage, and the mechanics (event table, `_account_in_use`, resolution
ladder, busy message) are self-contained. The document fails on context sufficiency,
missing risk treatment, unresolved sequencing, and an implementation plan that leaves
load-bearing decisions to the implementer.

## Stage verdicts

* **Stage 5 (zoom-out):** revise — migration bookkeeping duplicated, financial chain
  re-versioned speculatively, Pro row identity contradictory, label uniqueness
  over-constrained.
* **Stage 6 (comprehension):** the mechanics are self-contained; the project vocabulary is
  not (draft lifetime, money-to-type mapping, "everyday", identity, stages, verification
  result).
* **Stage 7 (critic):** 4 blockers — missing Risks & Mitigations, an empty chain that
  verifies, case-variant duplicates, migration runner duplication — plus 14 majors.
* **Stage 8 (intermediate zoom-out):** no Stage-7 blocker closed; the design's staging
  contradicts the brief; mitigations exist in the brief but not in the design.
* **Stage 9 (implementation readiness):** fails — no phasing, actor/surface unplumbed,
  lock contract contradicts the import paths, `discard_draft` does not exist, engine
  fakes break, test placement wrong, baseline and payload undefined.

## Blockers

**CB1. The mandatory Risks & Mitigations section is missing, and there is no behaviour on
failed verification.** The NFR block lists properties, not risks. Four residual risks are
named and unmitigated: tail truncation, downgrade rewriting stored names, unkeyed hashes,
a busy ledger. No rule says what the app or audit tab does when the verifier returns false.
*Stages 7, 8.*

**CB2. An empty or missing account chain verifies.** The verifier returns success on zero
rows, the table is recreated with `IF NOT EXISTS`, and the reader is told to show an empty
section when the table is absent — so `DROP TABLE` leaves an app with no account trail that
still reports the chain intact. Persist `(head_id, head_hash, row_count)` per chain in the
same commit and make absence or a short count a failure. State the threat model
(tamper-evident against edits, not against a holder of the key) — the brief already writes
it. *Stages 7, 8.*

**CB3. Pre-existing case-variant duplicates break the resolution ladder forever.** The PDF
import already mints "checking Account" beside "Checking Account"; the case-insensitive
ladder then matches two rows and refuses permanently, and nothing prevents new variants.
Add a one-time reported repair step (detect, list, do not auto-merge), a case-insensitive
guard in the ledger insert, and a refusal that names the candidates. *Stages 7, 8.*

**CB4. The migration reimplements `schema_migrations.py` and drops its backup.** The runner
already provides ordered migrations, a version table, per-migration transactions and an
encrypted pre-migration backup, plus `set_version` for a done-once data step. The design
bolts the columns into the ad-hoc loop plus a second marker, so two version sources drift
and "a pre-change backup" has no producer. Register a ledger module or state why not.
*Stages 5, 7, 8, 9.*

**CB5. Re-versioning the transaction-history chain is speculative and the riskiest part of
the slice.** No goal requires actor/surface/hash_version on the financial chain; the argued
benefit is symmetry. The price is a frozen-v1 plus canonical-v2 verifier branch, two
payload forms, golden pins per chain, mixed local/UTC time in one column, and a quarterly
gate that fails on the first v2 row. Leave the chain untouched; the account chain can be
canonical from row one. *Stages 5, 8.*

**CB6. The Pro table's row identity is specified two contradictory ways.** The display
table says label text with the stored name in user data; the plan says identity is read
from column 0, which shows the label. As written, a relabelled account is edited or deleted
by its label — a silent no-op or refusal on the one screen said to keep its shape. Specify
`item.data(UserRole)`, sorting by label, and selection survival across refresh. *Stages 5,
7, 8, 9.*

**CB7. There is no executable phasing.** "Stage 2" and "stage 3" appear with no stage list,
and the shim covers a call site the same item migrates. Add numbered phases with entry/exit
criteria and a proving command, or delete the references. *Stage 9.*

**CB8. `actor`/`surface` are never plumbed into the transaction chain.** The v2 payload
requires them, but no task changes `_log_history` or `record_transaction`, while another
tells engines to pass them. Nine `_log_history` call sites and the `record_transaction`
callers have no stated values. Specify signatures, defaults, and a per-call-site table.
*Stage 9.*

**CB9. The append-lock contract contradicts its callers.** The helper asserts it is inside
a write transaction, but the seed block and `import_ledger_csv` write accounts without the
lock and are not listed as outermost writers. Either they take `BEGIN IMMEDIATE` through a
named helper, or the assertion and the concurrency claim both fail. *Stage 9.*

**CB10. `discard_draft` does not exist and has no owner.** No file defines it, no task adds
it, and the rebind site is in `ui_main.py`, whose item never mentions it. Add
`QuickAddBody.discard_draft()` and `has_draft()`, name the walker move, and state the
fail-closed behaviour. *Stages 8, 9.*

**CB11. Engine test doubles break on the new keyword arguments.** `FakeGL.create_account`
and `record_transaction` use fixed signatures and will raise `TypeError` once the engines
pass actor/surface. List those test files and update the fakes or require tolerant
signatures. *Stage 9.*

**CB12. The test plan targets files pytest does not run and puts Qt tests where there are
no Qt fixtures.** `test/test_ui.py` is an import-time script; the pytest-native successor
is `test/ui/test_accounts_currency.py`. New Qt tests need `test/ui/conftest.py`; the plan
neither moves them nor adds it. *Stage 9.*

**CB13. The baseline event contradicts the new table's schema, and the v2 payload is
undefined.** A database-wide baseline row has no account id or stored name and no column
for the count; the trigger, marker key and fresh-install behaviour are unstated. The
canonical payload's key names, serialisation, `None` encoding, timestamp format and genesis
hash are unstated, making the golden-hash tests self-fulfilling. *Stage 9.*

**CB14. The audit reader's verification result, ledger-swap handling and merged filter have
no mechanism.** The verifier has no production caller, so nothing writes the "last result";
`AuditTab` holds a reader, not a ledger, so the swap cannot reach it; and the date filter
mixes transaction dates with event times while ordering mixes two id spaces and two time
formats. Pick a shape (separate section is smaller), name the storage key and writer, and
define `AuditTab.rebind`. *Stages 8, 9.*

**CB15. Unresolved open questions are depended on by the plan.** The tax-profile lookup is
declared unresolved but both dialogs must refuse a mapped account, with no accessor,
signature or section scope; `tax_manager.py` is absent from the file list. The reserved-name
question is declared unresolved while the prose states the behaviour as settled. Close
both before coding. *Stages 7, 8, 9.*

## Majors

**CM1. Reuse is not leveraged.** `ui_helpers.create_account_combo` is the shared combo
factory (text and UserRole are the stored name) and `transaction_dialogs.py` is the real
Pro dialog site; the plan hand-edits ~20 modules and names `add_edit_tab.py`, which has no
combo. `Account.subcategory` already demonstrates the property pattern for a derived
display value. *Stages 5, 8, 9.*

**CM2. The label uniqueness model is over-constrained.** A new label must differ from every
other account's stored name and label, while stored names stay reserved forever, so a
refusal can name a holder the user cannot see. Allow duplicate labels with combo
disambiguation, or restrict to label-vs-label. *Stage 5.*

**CM3. The event schema does not fit its events.** `old_value`/`new_value` is one pair for
rename, type, create and baseline; there is no field column and no place for a count;
`account_id` and permanent `stored_name` duplicate one identity; `reason` is never written;
`hash_version` on the new chain can only hold one value. *Stage 5.*

**CM4. The draft walker and abort-swap are machinery with no stated problem.** `swap_in`
already walks and rebinds; refresh already restores choices; the two-state selection
neutralises the residual risk. A new protocol plus a fail-closed abort gives the tour a new
way to be blocked. *Stage 5.*

**CM5. Several plan items describe work already done, and one claim is false.** "The stored
name stays the primary key" is wrong (`id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT
UNIQUE`); `set_account_currency` already resolves the stored name and refuses once entries
exist; "the tax profile's category map lives outside the ledger" is contradicted by
`_init_db` creating the table. *Stages 5, 8, 9.*

**CM6. Five independent changes ship as one.** Label/rename, the event chain, the quick-add
mis-posting bug, importer refusal propagation, and the transaction-history v2 payload. The
last is the riskiest; the middle two are small and independently valuable. *Stage 5.*

**CM7. The display list is not closed and the sorting rule contradicts itself.** Merchant
memory and recurring categories render account names and are absent from the table; the
prose says sort by label, the table says stored name, the plan says label. Pick one rule,
state the tie-break and the nullable-link fallback. *Stages 7, 8, 9.*

**CM8. "Every account change" is narrower than the event vocabulary.** Report-line and
currency edits produce no event, and a type change that clears a report line does not record
which line was lost. Widen the enum or narrow the goal sentence. *Stages 7, 8.*

**CM9. The pivotal alternative is missing.** No alternative evaluates migrating references
to a surrogate id. That decision determines the schema; the one-line justification is a
statement of the choice, not a trade-off. *Stage 7.*

**CM10. The quarterly deep check races the migration and can write into the live chain.**
The check runs pytest against the live encrypted database while the app holds it open; the
audit test constructs a full ledger, so the subprocess runs `_init_db` concurrently with a
possible sync batch. Specify retry/backoff, a distinct "not verified, ledger busy" outcome,
and throwaway databases for chain-writing tests. *Stages 7, 9.*

**CM11. The verification plan's gates cannot be run as written.** The deep check is cooldown
gated and treats exit code 1 as success; the manual check has no fixture recipe; the static
checks have no commands. Replace with executable steps and a recorded baseline. *Stage 9.*

**CM12. The test plan is topic-level and omits mandated behaviours.** Rename byte-identity,
one refusal per in-use table, label collision and no-op, blank-label clearing, in-memory
state after each writer, CUJ 1 and CUJ 3, the CSV label column on import, the busy message,
and the account-events reader on a missing table. *Stage 9.*

**CM13. The Alternatives section is inconsistent.** Mixed attributions, reasons that restate
the Cons or the heading, Alternative L contradicting the design's delete rule, Alternative I
circular, Alternative H a six-clause run-on, and no decision summary. *Stages 7, 8.*

**CM14. Cross-references are unlinked or undefined.** "phase 4", "recorded divergence",
"separate ticket", "its own later design", and the Additional Resources entries carry no
path or anchor; the workspace holds three copies of the brief. *Stages 7, 8.*

**CM15. The CUJs are buried and the Open Questions block is stale.** CUJs are the eleventh
H3 under architecture; Open Questions repeats answered items and the author line.
*Stages 7, 8.*

**CM16. Terminology drifts.** `surface` is both a logged enum and a metaphor for a UI area;
"closed list" is undefined; three synonyms describe the stored name; "name-only rename"
points the wrong way. *Stages 7, 8.*

**CM17. The tax-map guard is split and unenforced for non-dialog callers.** Put it in
`_account_in_use` or a shared guard, not only in the two dialogs. *Stage 8.*

**CM18. `config.py`'s actor source is dead weight and personal data in a permanent log.**
Name the function, fallback and privacy statement, or drop the OS account and keep
`local user`/`system`. *Stages 8, 9.*

**CM19. Item 14 misdescribes `recurring_tab.py`.** The `addItems` site is `reconcile_tab.py`;
the recurring category combo is a different case and its relabelling is undecided.
*Stage 9.*

**CM20. The `ui_helpers` walker move, the verifier return contract, and the CSV label-column
import behaviour are unspecified.** Name the public functions and re-export; pin the return
type and failure precedence; state that the label column is index 13 and ignored on import.
*Stage 9.*

## Nits

* Orphan H3 sections after the NFR H2; promote or remove.
* NFR bullets use a different marker and carry no bounds.
* Metadata duplicates the author question.
* Problem uses bold run-ins while Goals uses bullets.
* No alternatives lead-in or decision table.
* Filler phrases and undefined shorthand ("strict from its first row", "money language",
  "everyday", "identity events").
* "byte-identical" used technically and metaphorically.
* Display-table budget/category rows overlap.
* "the OS account where available" needs a fallback.
* Downgrade and migration rules duplicated with drift.
* CUJ 3 attributes a vanished account to imports or sync; neither deletes accounts.
* "A label never enters the hash payload" must be scoped to the transaction payload.
* "The existing table cannot safely gain a unique hash constraint" needs the real mechanism.
* "Proposed Changes" labels settled decisions.
* `test_fx.py` listed as modified but unchanged; `test_ledger_rebind.py` needs its own
  bullet; `compileall` has an "or"; the "checking Account" location is
  `import_manager.start_pdf_import`; refusal strings lack an owner (`ledger_messages.py`);
  `csv_posters.py` has no `create_account` call; in-memory updates after the new writers are
  unstated; the author placeholder remains.

## Traceability matrix

| Consolidated item | Stage sources |
| --- | --- |
| CB1 Risks and failed-verification policy | S7 C1; S8 B1 |
| CB2 Empty chain verifies | S7 C2; S8 B2 |
| CB3 Case-variant duplicates | S7 C3; S8 B4 |
| CB4 Migration runner and backup | S5 B2; S7 C4; S8 B3; S9 M1 |
| CB5 Transaction-chain re-versioning | S5 B1; S8 M2 |
| CB6 Pro row identity | S5 B3; S7 M; S8 B5; S9 M2 |
| CB7 Phasing | S9 B1 |
| CB8 actor/surface plumbing | S9 B2 |
| CB9 Append-lock inventory | S9 B3 |
| CB10 discard_draft | S9 B4; S8 M |
| CB11 Engine fakes | S9 B5 |
| CB12 Test placement | S9 B6 |
| CB13 Baseline and v2 payload | S9 B7 |
| CB14 Audit result, swap, filter | S9 B8; S8 M7 |
| CB15 Open questions | S9 B9; S8 N4 |
| CM1 Reuse of combo factory | S5 M5; S8 M1; S9 M4 |
| CM2 Label uniqueness | S5 M7 |
| CM3 Event schema fit | S5 M8 |
| CM4 Draft machinery | S5 M9 |
| CM5 Already-done work and false claims | S5 M10; S8 M9; S9 M5 |
| CM6 Five changes as one | S5 M11 |
| CM7 Display closure and sorting | S7 M4; S8 M6; S9 M3 |
| CM8 "Every account change" | S7 M6; S8 M5 |
| CM9 Missing id-based alternative | S7 M8 |
| CM10 Deep-check race | S7 M9; S9 M8 |
| CM11 Unrunnable gates | S9 M8 |
| CM12 Test cases | S9 M9 |
| CM13 Alternatives inconsistency | S7 M11; S8 N2 |
| CM14 Cross-references | S7 M12; S8 N3 |
| CM15 CUJs and open questions | S7 M13; S8 N1, N4 |
| CM16 Terminology | S7 M14 |
| CM17 Tax-map guard | S8 M9; S9 M10 |
| CM18 config actor | S8 N5; S9 M14 |
| CM19 recurring_tab item | S9 M10 |
| CM20 Walker, verifier return, CSV import | S9 M11, M12, M13 |

## Recommended remediation order

1. **Decide scope:** drop the transaction-history v2 work (CB5) unless a goal justifies it;
   split the quick-add and refusal-propagation fixes into their own slice (CM6).
2. **Fix the evidence story:** risk table and failed-verification policy (CB1); chain head
   and absence-is-failure (CB2); case-variant repair (CB3); migration via the existing
   runner or a stated reason (CB4).
3. **Fix the contract:** Pro row identity (CB6); baseline and payload (CB13); actor/surface
   plumbing and lock inventory (CB8, CB9); audit reader shape (CB14); close the open
   questions (CB15).
4. **Fix the plan:** phases and gates (CB7, CM11); `discard_draft` (CB10); engine fakes
   (CB11); test placement and cases (CB12, CM12); reuse the combo factory (CM1).
5. **Editorial pass:** alternatives, cross-references, CUJs, terminology, nits.

---

## Post-remediation status (final)

The design was revised after the Stage 7 and Stage 9 re-audits. Closed by the revision:

* Stage 7 blockers: risks and failed-verification policy, chain head with absence-as-failure,
  case-variant repair, migration via `schema_migrations`.
* Stage 7 majors: `discard_draft`, selection states, display closure, sorting, event
  vocabulary, baseline shape, id-based alternative, alternatives consistency, CUJs, links.
* Stage 9 blockers: file boundary, transaction `actor`/`surface`, `_write_tx()` lock,
  dialog specifications, baseline/payload, audit reader, test deletion and placement.
* Stage 9 majors: Pro row identity, sorting, combo factory, currency atomicity, in-use list,
  runnable verification, test cases, walker move, verifier contract, CSV import, config
  actor, item 12's brief edit.

Residual findings, accepted and recorded rather than closed:

* The phase table has no entry criteria, and several exit gates name files without every
  assertion.
* Refusal strings are quoted only for the busy lock and the in-use table; the rest are
  composition rules.
* The transaction `actor`/`surface` table is subsystem-level; per-call-site enumeration is
  left to code review.
* The verifier's per-chain message text and failure precedence beyond "either chain fails"
  are not pinned.
* The author line is unresolved.
* The Stage 9 re-audit's final verdict was "still not implementation-ready"; the minimum
  repair set above was applied afterwards but not re-audited (the review cap allows one
  re-audit per stage). The author accepted the residual list and approved the design for
  implementation planning.

`doublecheck-spec.md` was re-recorded after this conclusion so the implementation contract
matches the final design.
