# Doublecheck spec

## Goal
Close the last stage-1 coverage gap by driving the real UnlockDialog: accept the right passphrase, refuse and lock out on the wrong one, reset and re-escrow through a recovery with its key, and change nothing when the key is missing.

## Scope
In scope: test/ui/test_unlock_dialog.py (four tests), the sandboxed envelope/lockout setup, and the brief-4 note on what remains uncovered. Out of scope: main()'s own exec() hand-off, the real recovery dialog's typing (covered at escrow level), application changes, packaging, key handling, git.

## Acceptance criteria
1) The right passphrase is accepted and stored on the dialog. 2) A wrong passphrase is refused, attempts becomes 1 and the status says "Wrong passphrase". 3) A recovery with its key resets the passphrase and re-escrows it: the new value opens the envelope and the escrow decrypts to it, with no warning recorded. 4) A recovery without its key leaves the envelope and escrow byte-identical and warns "Recovery Key Missing". 5) The gate is green: 1346 passed, 35 skipped, zero failures.

## Failure modes
A test touches the real user state: DB_PATH, LOCKOUT_STATE_PATH and main's by-value ENVELOPE_PATH are all patched into the sandbox. A countdown timer leaks: it is stopped in teardown. A message box blocks: the ui_env recorders answer question() and record the rest. A test claims more than it proves: the main() hand-off is named as still uncovered.

## Priorities
Cover the path the user meets first; keep it fast and side-effect free; the gate stays green.

## Non-goals
No main() exec-loop test; no change to the dialogs; no key or git actions.
