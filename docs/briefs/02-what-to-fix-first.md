# Brief 2 — What to fix first

**Date:** 2026-12-12
**Question:** what is broken today, and in what order should it be fixed?

---

**Status, 2026-12-12.** Every tier in this brief is now closed. The name-resolution
defects went in the F821 sweep (brief 4, step 2); Tier 0 in step 3; Tier 1.1 and 1.2
in step 4; Tier 1.3 in step 5; Tier 1.4 and the audit-tab wiring in step 6; and the
matcher cleanup on the same day. No open defect from this list remains. The one
decision recorded rather than taken — shipping pytest with the app — is intentional
for phase 1 (personal use) and belongs to the phase-4 gate. The gate is green: 1335
passed, 35 skipped.

---

## The ranking rule

Severity labels in the existing bug list (`CogniFinance_bugs.md`) rank by *how bad
it looks*. That is the wrong axis. The order below ranks by **consequence times
reachability**, with one extra rule on top:

> A defect that is currently unreachable can be the most dangerous thing on the
> list, because fixing the thing in front of it is what makes it reachable.

That rule produces the first two items, and they must be fixed together, in
order.

Everything below was re-verified against today's files. The bug list was written
against an older commit (`a515391`) that this checkout cannot resolve, and every
line number in it
has moved.

---

## Tier 0 — the recovery path (two defects, one change)

### 0.1 `main.py:399` calls the wrong unlock function, so recovery is dead today

`main.py:399` calls `unlock_with_recovery(recovered)` to sanity-check the
passphrase that was just recovered from the escrow. But `recovered` is the
**primary** passphrase, and `unlock_with_recovery` unwraps the envelope's
*recovery* slot (`crypto_envelope.py:93–105`), which is wrapped with the recovery
key — a different secret. The call raises, the handler at `main.py:400–406`
shows "Your recovery key was valid, but the recovered passphrase no longer opens
this database", and the function returns.

The comment immediately above it (`main.py:392–396`) says the check "must check
the modern envelope (`unlock_with_primary`)". The code below the comment does the
opposite. The result: on every healthy install, the correct recovery key produces
a failure message, and lines 408–448 — the whole "set a new passphrase after
recovery" feature — have never run.

- **Reachable?** Yes, on every recovery attempt.
- **Consequence:** the break-glass feature does not work, and it tells the user
  their recovery key is untrustworthy.
- **Coverage:** none. No test constructs the unlock dialog; the only test that
  imports `main` is `test_onboarding.py`.
- **Fix:** one word — `unlock_with_primary(recovered)`.
- **Proving test:** a round trip that creates an envelope, writes the escrow,
  reads it back and asserts `unlock_with_primary(recovered)` succeeds.

### 0.2 `main.py:436` uses an undefined name, after the passphrase has changed

`if recovery_key_used:` — that name exists nowhere else in the repository. The
intended value exists: `RecoveryUnlockDialog` stores it as
`self.recovery_passphrase_used` (`passphrase_recovery_dialogs.py:172–177`), with a
comment saying it exists exactly so the caller can re-escrow afterwards.

Do **not** fix this one first. With 0.1 in place, the failure is: the passphrase
changes at `main.py:429`, the `NameError` is caught by the blanket handler at
`main.py:442–443`, the user is told "Could Not Change Passphrase", `final_passphrase`
never advances from the *old* passphrase (`main.py:414`), the escrow is never
rewritten, and the app then tries to start with the old passphrase
(`main.py:562`). Envelope rotated, escrow stale, recovery permanently broken, and
only a restart discovers it.

Fixed out of order this produces a test that goes green while proving an
unreachable line. That is the trap.

- **Decision needed (a):** `if recovery_key_used:` becomes always true once the
  real value is wired in. Drop the guard, or keep it?
- **Decision needed (b):** if `write_recovery_escrow` fails *after* the primary
  change succeeded, the user is locked out permanently. The single `except` at
  442–443 cannot tell the two failures apart. Choose: write the escrow to a temp
  path and swap, or keep the new passphrase in memory and re-offer.

---

## Tier 1 — reachable now

### 1.1 `import_manager.py:120` and `:185` — missing attribute, after the import is committed

`SuggestedMatchesDialog` reads `self.is_simple_mode`, which is never assigned on
that class. `__init__` copies only `is_dark_mode` (`import_manager.py:37`) and
then calls `_populate_tree()` unguarded, which reaches
`_create_confidence_tag` and dereferences the missing attribute.

- **Trigger:** a second, overlapping statement import that produces suggested
  matches. The dialog is built unguarded at `import_manager.py:696` and `:750`.
- **Consequence:** `AttributeError` escapes a Qt slot; with no
  `sys.excepthook` installed anywhere in the app, the process dies — **after**
  the worker thread has already written the imported transactions and **before**
  the user can confirm or reject matches. Retrying double-counts. That is a
  silent wrong balance, not a crash report.
- **Coverage:** none; no test constructs this dialog.
- **Fix:** assign the attribute the way line 37 assigns `is_dark_mode`, and add
  `import simple_mode` (see 1.1b). Three lines.
- **Same file, same fix:** `import_manager.py:280` uses `simple_mode.ledger_mode`
  without importing it. It is currently hidden behind 1.1; fixing 1.1 makes it
  reachable.

### 1.2 `tax_profile_dialog.py:169–170` — the loop variable is `entry`, the code uses `acct`

`_populate` binds `entry` and uses `acct` twice. It is called from `__init__`
(line 92) and again after every addition (line 243), so the crash fires in the
**first session, immediately after the first successful account mapping**, and on
every later open.

- **Consequence:** `NameError` inside a `clicked` slot with no excepthook → PyQt
  aborts the process. The saved profile survives, which means tax reports keep
  computing from a mapping the user can no longer correct.
- **Coverage:** none for the dialog; `test_profile_persistence.py` exercises the
  map helpers, which are correct, and never builds the tree.
- **Fix:** one line — the helper already exists at `tax_profile_dialog.py:30–31`.

### 1.3 Money is rendered with a hardcoded dollar sign and two decimals

`simple_theme.fmt_money` (`simple_theme.py:18–24`) returns
`f"{sign}${abs(value):,.2f}"`. It is "the one place money becomes text" for the
Simple screens, per its own docstring. The engine supports currencies with zero
and three decimal places (`currency.py:31–34`). A yen balance renders as
`¥1,234.50`; a dinar gets rounded.

- **Consequence:** a wrong number on eight Simple screens, in a finance app.
- **Coverage:** none. There are four money formatters in the tree
  (`ui_main.py:218`, `simple_home_tab.py:37`, `tax_format.py:63` and this one);
  `tax_format.py` is the most complete and already knows about locales and
  symbols.
- **Fix:** one formatter, one owner. Not a one-liner, but the smallest change
  with a user-visible correctness payoff.

### 1.4 The integrity checkers discard the evidence of corruption

Both `integrity_checker.py:58` and `deep_integrity_checker.py:62` skip any output
line containing `hmac check failed`, `error decrypting page` or
`sqlcipher_codec_ctx_set_error`. Both report exit code 0 as success
(`integrity_checker.py:72–74`, `deep_integrity_checker.py:75–77`).

- **Consequence:** the app can tell a user their ledger verified while the
  checker is dropping the lines that say it did not. An audit that cannot fail is
  worse than no audit, because it is trusted.
- **Secondary:** the deep check runs `python -m pytest` from inside the shipped
  application, with the live database path and the live DEK in the child's
  environment (`deep_integrity_checker.py:41–53`). Shipping it means shipping
  pytest and the suite.
- **Decision needed:** fix the filter and the exit-code interpretation, or relabel
  the feature honestly from "integrity audit" to "self-test".
- **Separate defect, same theme — fixed 2026-12-12:** the hash-chain verifier
  `verify_audit_chain_integrity` (`ledger.py:4448`) had no production caller. The
  audit tab now runs it from a "Verify chains now" button and the ledger persists
  the result under `account_last_verify` (`record_chain_verification`), which is
  the key `audit.py` reads. Tests: `test/ui/test_audit_verify.py`.

---

## Tier 2 — silent or latent

| Item | Where | Why it matters |
|---|---|---|
| `medical_expenses_total` defined twice — fixed 2026-12-12 | `ledger.py:3607` (dead) and `:3734` (live) | The dead first definition is deleted. `test/test_code_shape_guards.py` now fails on any method defined twice in one class, so this cannot come back silently. |
| `QGuiApplication` not imported | `ui_main.py:1866` | Third copy of a window clamp, swallowed by a bare `except`, so it never runs. The other two copies (`main.py`, `ui_main.py:696`) already cover most of it; the real loss is that the swallow is how the defect stayed invisible. |
| `Tuple` not imported | `report_builders.py:20`, used at 452/498/499/652 | Latent on Python 3.14 because annotations are lazy, but `typing.get_type_hints` raises `NameError` today, and it is a hard import failure on 3.13. |
| Matcher cleanup — fixed 2026-12-12 | `reconciliation_matcher.py` | The transfer bypass, `TRANSFER_KEYWORDS`, `detect_duplicates`, `filter_duplicates` and the two `MatchCandidate` converters are deleted. The bypass was unreachable even with the RED filter on: it needed a RED match with an exact amount and a gap of 10 days or less, and `classify_match` returns RED only for a different amount, a gap over 14 days, or a gap over 10 days without a merchant match. Candidates without a real id are now skipped instead of given a `tx_N` name, and voided and reversal entries are left out of both candidate pools. Tests: `test/test_reconciliation_matcher.py` (10). |
| Advice that names a control that does not exist | `ledger_messages.py:12–18` | Tells the user to turn on "Show advanced screens" in Settings. The actual checkbox is labelled "Show Reconciliation tab" (`settings_tab.py:188`). The user follows an instruction that cannot be followed. |
| Two DDLs for one table | `ledger.py:790` (`updated_at TEXT`) vs `tax_profile.py:78` (`updated_at TEXT NOT NULL`) | Whichever runs first wins; `IF NOT EXISTS` turns the conflict into a silent no-op, and the module that declares `NOT NULL` cannot enforce it. |
| Duplicate-import detection depends on an open batch | `ledger.py:952` vs `:961` | One path filters `is_voided = 0`, the other does not. Reported by review; verify before acting. |

---

## Tier 3 — delete, don't review

- The local test keys under `test/ui/` are **not** on this list. The author keeps
  them there deliberately (local test fixtures, not uploaded, safe to keep).
- `crypto_utils.py:21–52`: `generate_key`, `load_key`, `encrypt_file`,
  `decrypt_file` write a plaintext Fernet key to `~/.budget_key.key`. Nothing in
  the application imports them — only the two passphrase-string functions are used
  (`passphrase_recovery.py:30`). Thirty lines of dead attack surface in an app
  whose selling point is encryption.
- `main.py:65`: a second, unused copy of `SQLCIPHER_COMPATIBILITY`. The real one
  is `ledger.py:57`; `audit.py:19` imports that one.
- The ten `getattr(..., "account_display_label", None)` shims: the method exists
  (`ledger.py:1160`), the migration guarantees it, and no test passes a fake
  ledger. All ten branches are unreachable.
- The `tax_manager` import at `ui_main.py:41`: never instantiated in production.

---

## What the existing bug list got wrong

| Claim | Correction |
|---|---|
| `investment_engine.py` uses `Any` without importing it, "import fails on 3.13 and earlier" | It is a **local variable annotation**, which CPython never evaluates on any version. Not a defect. |
| `ui_main.py:1827` | Now `ui_main.py:1866`. Every line number in the file has drifted; the list cannot be used as a work queue without re-locating each item. |
| "High: passphrase reset after recovery" | It is two defects. The reported one is currently unreachable because the one before it (`main.py:399`) returns first. |
| Reconciliation matcher "raises `NameError` when reached" | Correct, but it is not reached. The more consequential defect in the same file is `int(candidate.id)`, and the more consequential one in the import path is `import_manager.py:120`, which the list does not mention. |

---

## What this brief does not cover

- The architecture findings (the 5,219-line owner, the missing connection
  handle, the five hand-synced screen registries) are in brief 3.
- The order in which these can be fixed without breaking something else is in
  brief 4.

## Decisions this brief needs from you

1. The two recovery decisions in Tier 0 (guard semantics, escrow-failure
   ordering).
2. Integrity checkers: fix, or relabel.
3. Reconciliation matcher: delete the dead path and the unused conversion, or
   finish the transfer feature. Both are defensible; doing neither is not.
