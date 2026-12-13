# Resolution Plan — account-management design review

Target: docs/designs/account-management.md
Source reports: zoom_out, comprehension, critic, intermediate_zoom_out, implementation_readiness (consolidated)
Mode: resolve with the agent (propose fixes, apply approved edits, then re-run the affected stage)

## Author decisions needed

**D1. Transaction-history v2 (actor/surface/hash version).**
The brief requires it; the review calls it speculative and the riskiest part of the slice.
Proposed: keep it (it is a stated brief decision and the evidence value is real), but define
it fully: exact canonical JSON payload, v1 frozen, per-row version, golden hashes with a
fixed test actor, and the verifier branch shipping with it. Alternative: drop it and keep
the transaction chain untouched; the account chain stays canonical from row one.

**D2. Migration mechanism.**
Proposed: register a ledger module with `schema_migrations.run_migrations`, use a guarded,
idempotent `ALTER`, probe `sql_transactions` for user data, and accept the encrypted
pre-migration backup. This reverses the brief's "do not register the runner as it stands";
the brief's reason (duplicate-column on fresh databases) is handled by the guard. Alternative:
keep the ad-hoc `_init_db` loop plus a marker and state why the backup is forgone.

**D3. Label uniqueness.**
Proposed: keep the strict rule (no label equal to another account's stored name or label,
case-insensitive) and fix the refusal to name the visible holder ("The name 'Groceries' is
still in use — it is shown as 'Food'"). Alternative: allow duplicate labels and disambiguate
in the combos; simpler but weaker.

**D4. Audit reader shape.**
Proposed: a separate "Account events" section in the audit tab. Smaller than a UNION view,
keeps the transaction filters untouched, and makes the different date semantics explicit.
Alternative: merged view with a source column.

**D5. Baseline event.**
Proposed: one genesis row per upgraded database, with `account_id` NULL, `stored_name` NULL,
`old_value` NULL, `new_value` = the account count as text, `reason` = "pre-existing
accounts: N", `surface` = migration, `actor` = system, timestamp = upgrade time. The table's
`account_id`/`stored_name` become nullable for that one row. Alternative: one baseline row
per account (more rows, no nullable columns).

**D6. Pro delete confirmation.**
Proposed: add a confirmation naming the account (the design already edits the Pro dialog).
Alternative: leave delete unconfirmed and record it as accepted.

**D7. Id-based references alternative.**
Proposed: add it to Alternatives with its concrete cost (migrating ~8 name-keyed tables and
three JSON stores, ~14 files of lookups) and the reason the label model was chosen. This is
documentation only.

## Mechanical fixes (apply without further decisions)

* Add a Risks & Mitigations table (risk, trigger, mitigation, residual, phase) and the
  failed-verification rule: the app marks the chain unverified, shows a banner, and refuses
  new account writes until a verification passes.
* Add the chain head checkpoint `(head_id, head_hash, row_count)` per chain in
  `sql_ledger_meta`, updated in the same commit; absence or a short count is a verification
  failure, not an empty section. Add the threat-model paragraph.
* Add the one-time case-variant repair step (detect, list, do not auto-merge) and a
  case-insensitive guard in `_insert_account`.
* Define the v2 canonical payload exactly (key names, order, `None` encoding, timestamp
  format, genesis constant) and one worked example per chain.
* Define the event table's column types, NOT NULLs and the genesis row values.
* Fix the Pro row identity: label text, stored name in `UserRole`, identity read from
  `item.data(UserRole)`, sort by label, selection survives refresh.
* Fix `home_data` sorting: one rule (sort by label), `AccountRow.label` field, `top_categories`
  returns labels with stored names for keys.
* Close the display list: add merchant-memory and recurring category sites, name
  `create_account_combo` and `transaction_dialogs.py`, state the nullable-link fallback.
* Widen the event vocabulary to `report_line` and `currency`, or narrow the goal sentence;
  proposed: widen, and record the lost report line in the type event.
* Add the `_account_in_use` table/column list with one message per table and the refusal
  composition; note historical tables and the envelope-unlink dead code.
* Define `QuickAddBody.discard_draft()` and `has_draft()`, the walker move to `ui_helpers`
  (public names), and the fail-closed abort.
* Define `change_account_type` type validation and report-line clearing; fold currency into
  `update_account_details` (one cursor and commit).
* Define the actor/surface per-call-site table and the `create_account` defaults (tests pass
  `actor="system"`, `surface="test"` or equivalent).
* List the engine fakes and `test/ui` conftest in the test plan; move new Qt tests under
  `test/ui/`.
* Define the verifier return contract, failure precedence and per-chain message.
* Define the audit reader's storage key, writer, `AuditTab.rebind`, filter and ordering.
* Add numbered phases with entry/exit criteria and a proving command per phase.
* Replace the verification gates with executable steps: the exact pytest invocation with
  `COGNIFINANCE_DB_PATH`/`COGNIFINANCE_DB_PASSPHRASE`, the pre-change database recipe, and
  grep/ast checks against a recorded baseline.
* Add the missing test cases (rename byte-identity, one refusal per in-use table, label
  collision and no-op, blank label, in-memory state, CUJ 1 and 3, CSV label on import,
  busy message, missing-table reader).
* Reuse `create_account_combo` and the property pattern; replace the hand-edit list.
* Fix the Alternatives: one attribution, one criterion per reason, fix L's Cons, split H's
  Cons, add a decision summary table.
* Fix the structure: promote CUJs to H2, resolve or delete Open Questions, link the brief
  and phase references, promote the orphan H3s, normalise the NFR bullets, fix the metadata.
* Terminology: stored name, label, label-only rename; reserve `surface` for the column.
* Nits: byte-identical usage, overlapping display rows, OS-account fallback, duplicate
  downgrade text, CUJ 3 cause, payload-label scoping, unique-constraint mechanism,
  "Proposed Changes" label, test_fx/test_ledger_rebind bullets, compileall gate, PDF path
  citation, `PracticeSession._discard` naming, `_insert_account` signature, refusal strings
  in `ledger_messages.py`, `csv_posters.py`, in-memory updates.

## Contested findings

* **"Drop the transaction-history v2 work."** Contested: the brief decides it. Resolved by
  D1; if kept, the design must fully specify it rather than defer.
* **"The stored name should not be the primary key."** Accepted: the schema already uses `id`;
  the prose is corrected, and the event table keeps both id and name.
* **"Five changes ship as one."** Partly contested: the brief's staging already separates
  existing defects from schema work; the design will make the slice boundary explicit and
  keep the transaction-chain change behind D1.

## Application and re-audit

After approval: rewrite the affected sections of docs/designs/account-management.md, update
the brief where a decision changes it (D1-D6), then re-run Stage 9 (implementation readiness)
on the revised implementation range, with a targeted re-check of Stage 7 blockers. Cap: one
re-audit per stage per the review skill.
