# Stage 9 — Implementation Readiness Test (consolidated)

Target: docs/designs/account-management.md (implementation range 483-end)
Reviewers: egm-implementation-readiness, egm-codebase-details, egm-style
Standard: implementation-readiness-standard.md

## Verdict

Not implementation-ready. The plan is a well-organised summary of intended changes, not a
set of executable instructions. It leaves decisions for the implementer in load-bearing
places, names files that do not contain the code it describes, and omits files the change
requires.

## Blockers

**B1. No phasing or checkpoints, and the only ordering terms are undefined.** "Stage 2" and
"stage 3" appear with no stage list; the shim covers one call site that item 4 migrates in
the same pass. Add numbered phases with entry/exit criteria and a proving command per
phase, or delete the stage references.

**B2. `actor`/`surface` are never plumbed into the transaction chain.** The v2 payload must
carry them, but no task changes `_log_history`'s signature or `record_transaction`'s, while
item 17 tells engines to pass them. Nine `_log_history` call sites and the
`record_transaction` callers have no stated values. Specify the signatures, the defaults,
and a per-call-site table of actor and surface.

**B3. The append-lock contract contradicts its own callers.** `_append_event` asserts it is
inside a write transaction, but the seed block and `import_ledger_csv` write accounts
without taking the lock and are not listed as outermost writers. Either they take
`BEGIN IMMEDIATE` through a named helper, or the assertion is removed and the concurrency
claim fails.

**B4. `discard_draft` does not exist and has no owner.** No file defines it, no task adds
it, and the rebind site (`_rebind_ledger_to_tabs`) is in `ui_main.py`, whose item never
mentions it. Add `QuickAddBody.discard_draft()` and `has_draft()`, name the walker move to
`ui_helpers`, and state the fail-closed behaviour.

**B5. Engine test doubles break on the new keyword arguments.** `FakeGL.create_account(self,
name, t, rl)` and `record_transaction(self, date, desc, lines)` raise `TypeError` once the
engines pass actor/surface. List those test files and either update the fakes or require
keyword-tolerant signatures.

**B6. The test plan targets a file pytest does not run and puts Qt tests where there are no
Qt fixtures.** `test/test_ui.py` is an import-time script; the pytest-native successor is
`test/ui/test_accounts_currency.py`. New Qt tests need `test/ui/conftest.py`; the plan
neither moves them nor adds that conftest.

**B7. The baseline event contradicts the new table's schema, and the v2 payload is
undefined.** A database-wide baseline row has no account id or stored name, and no column
holds the account count; the trigger, the marker key, and the fresh-install behaviour are
unstated. The v2 canonical payload's key names, serialisation, `None` encoding, timestamp
format and genesis hash are also unstated, which makes the golden-hash tests
self-fulfilling.

**B8. The audit reader's verification result, ledger-swap handling, and merged filter are
specified with no mechanism.** The verifier has no production caller, so nothing writes
the "last result"; `AuditTab` holds a reader, not a ledger, and the swap machinery cannot
reach it; and the date filter mixes transaction dates with event times while ordering
mixes two id spaces and two time formats. Pick a shape (separate section is smaller),
name the storage key and writer, and define `AuditTab.rebind`.

**B9. Unresolved open questions are depended on by the plan.** The tax-profile lookup is
declared unresolved but both dialogs must refuse a mapped account, with no accessor,
signature or section scope (and `tax_manager.py` is absent from the file list). The
reserved-name question is declared unresolved while the prose states the behaviour as
settled. Close both before coding.

## Majors

**M1. The migration still re-implements `schema_migrations.py` and drops its backup.** Use
the runner (version table, per-migration transaction, encrypted pre-migration backup,
`set_version` for the baseline), or state why not and name the backup producer.

**M2. Pro row identity is self-contradictory.** "Label in column 0, stored name in user
data" versus "identity read from column 0" cannot both hold. Specify `item.data(UserRole)`,
sorting by label, and how selection survives a refresh.

**M3. `home_data` sorting is contradictory.** The display table says stored name, item 8
says label, and `top_categories` carries names. Pick one, give the `AccountRow` field and
sort key, and say whether `top_categories` returns labels.

**M4. The shared account-combo factory is out of scope.** `ui_helpers.create_account_combo`
and `transaction_dialogs.py` are the real combo sites; `add_edit_tab.py` has none. Add them
and state the fallback when an engine-supplied name is not in `ledger.accounts`.

**M5. `update_account_details` excludes the currency write.** A refused currency change
still leaves label and type applied. Fold currency into the same commit or state the
ordering and partial-failure rule; name the currency-capability rule's new owner.

**M6. `_account_in_use` names no engine tables or columns and no message composition
rule.** List each `(table, column, message)` and the exact refusal string; state how the
probe detects absent tables; note that historical tables make accounts permanently
undeletable and that delete's envelope unlink becomes dead code.

**M7. Quick-add's two selection states have no mechanism or widget names.** Specify the
state flag, the placeholder or sentinel, the exact widgets, the dialog classes and their
returns, the status strings, and the Add disable/refusal rule.

**M8. The verification plan's gates cannot be run as written.** The deep check is cooldown
gated and treats exit code 1 as success; the manual check has no fixture recipe; the static
checks have no commands. Replace them with executable steps (the concrete pytest invocation
with the live-database env, a pre-change database recipe, and grep/ast checks against a
recorded baseline).

**M9. The test plan is topic-level and omits mandated behaviours.** Missing: rename
byte-identity, one refusal per `_account_in_use` table, label collision and no-op, blank
label clearing, in-memory state after each writer, CUJ 1/CUJ 3, the CSV label column on
import, the busy message, and the account-events reader on a missing table.

**M10. Item 14 misdescribes `recurring_tab.py`,** which has no account combo; the
`addItems` site is `reconcile_tab.py`. Split the item and decide whether the recurring
category combo is relabelled at all.

**M11. The `ui_helpers` walker move is unnamed.** Say which functions move, under what
public names, whether `tour_practice` re-exports, and where the attribute convention and
`LEDGER_ATTRS` live.

**M12. The two-chain verifier's return contract is not pinned.** Existing tests unpack two
values and match message text; adding a second walk leaves the return type, failure
precedence and per-chain message undecided.

**M13. CSV round trip does not say what happens to the new label column on import.** It
must land at index 13, be ignored on import (never fed to `set_account_label`), and the CSV
path must take the write lock because it bypasses `create_account`.

**M14. `config.py`'s actor API and per-surface assignment are unspecified.** Name the
function, the fallback literal, the privacy statement, and a per-call-site table of actor
and surface.

**M15. Item 23 is a documentation edit inside the code plan with a self-contradicting
instruction.** Drop it or restate it as specific edits to named brief sections.

## Nits

* "Proposed Changes" labels settled decisions; use "Changes".
* `test_fx.py` is listed as modified but described as unchanged; drop it.
* `test_ledger_rebind.py` needs its own bullet with an action.
* `compileall` has an "or" inside a gate; pick one command and name the dependency install.
* The hard-coded "checking Account" is in `import_manager.start_pdf_import`, not
  `pdf_import.py`.
* `PracticeSession._discard` already means deleting the temp database; name the new
  method's owner explicitly.
* `_insert_account`'s ellipsis hides parameters three callers depend on.
* Semicolon chains collapse distinct changes; split one change per bullet.
* Refusal strings are unspecified and `ledger_messages.py` is not in the boundary.
* `csv_posters.py` contains no `create_account` call.
* In-memory `Account.label`/`account_type` updates after the new writers are unstated.
* The author placeholder and two open questions remain in a final-state document.

## Recommended minimum to clear Stage 9

Fix B1-B9, then M1, M2, M5, M7, M8. The remaining majors and nits are editorial and can be
folded into the same pass.
