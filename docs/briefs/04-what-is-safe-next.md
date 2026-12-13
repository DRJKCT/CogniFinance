# Brief 4 — What is safe to change next

**Date:** 2026-12-12
**Question:** what can be changed without breaking something unrecoverably, and
in what order?

---

## First, define "safe"

A change is safe here only if all four hold:

1. a test that fails for the missing behaviour exists **before** the change, and
   was seen to fail;
2. the same test passes after;
3. neither gate (the engine suite and the UI suite) gained an unexplained failure;
4. the change can be undone in under a minute.

Right now (4) is impossible — there is no local rollback — and (3) is impossible
— the gate is red at rest and one set of failures is load-sensitive. So the
honest answer to "what is safe to change next" is: **nothing large, until the
first two steps below are done.** They are not housekeeping. They are the
preconditions that make the word "safe" mean anything.

---

## Step 0 — Decide what this checkout is (half a day)

**Status, 2026-12-12: deferred by the author.** GitHub is managed by hand for now,
and automation is planned later from a server running a Hermes agent. Nothing in
this step is to be executed until that exists. Until then this checkout is Option
B below — a declared scratch copy — and the interim rollback is a dated archive of
the tree taken before the first code fix.

The repository and its history live on GitHub, and `Changelog.md` is the change
record. This checkout's `.git` is a stub — only `hooks/`, no `HEAD`, no objects, no
config — and so is the October copy under `CogniFinance BackUp\`. Nothing on this
machine can diff, bisect or revert against that history. There are two honest
options, and they produce different safety rules.

**Option A — reconnect this checkout** (preferred if you keep working here).
The repository is public and holds 34 commits from 22 August to 8 December, newest
`a515391`. Attach this folder to that history rather than starting a new one:

```
# work on a copy of the folder first; the tree is large
git init
git remote add origin <the GitHub URL>
git fetch origin
git reset origin/main      # mixed, NOT --hard: the working tree is preserved
git branch --set-upstream-to=origin/main
```

`git reset origin/main` moves `HEAD` onto the fetched history and leaves the files
alone, so the repository's 34 commits become this checkout's history. **The one
thing that would fork it is committing before the reset** — `git init` followed by
`git add` and `git commit` creates a parallel root, which is what the earlier draft
of this brief wrongly recommended.

Two facts the first run will show:

- **About four days of unpushed work.** The remote's newest commit is 8 December;
  this tree changed on 11 December. After the reset, `git status` will list local
  changes, and that diff is the first real commit — it is not a mistake.
- **The remote already tracks 26 `.pyc` files.** An ignore file does not untrack
  what is already tracked. After the reset, remove them from the index without
  deleting them from disk — `git rm -r --cached` on the ignored paths (for
  example `git rm -r --cached -- '*.pyc'`), and the same for the pytest cache
  directories — then commit the ignore file.

Write the ignore file for what is generated — `rust_crypto/target/`,
`.pytest_cache/`, `test/.pytest_cache/`, `test/ui/.pytest_cache/`, `.tmp/`,
`pytest_tmp/`, `_pytest_tmp/`, `__pycache__/`, `*.pyc`, `.idea/`, and the generated
`index.json`. The key guard (`test/ui/ssh-key-*.key`) is already in `.gitignore`.

The local test keys under `test/ui/` stay where they are — author decision,
2026-12-12 — and an ignore entry for `test/ui/ssh-key-*.key` was added to
`.gitignore` at the author's instruction on the same day. It is a guard, not a
finding: the key files are untouched, nothing has leaked (the remote history
contains no key files as of 8 December), and the line can be removed if you later
automate uploading them.

**Option B — declare this a scratch copy.** Say it out loud and stop expecting
rollback: take a dated archive of the tree before the first fix, and accept that a
mistake gets repaired by comparing against the GitHub history by hand. Workable,
but slower, and it has to be a decision rather than a habit.

**Proving checks (Option A):**

| Command | Expected |
|---|---|
| `git status` | a branch with an upstream |
| `git log --oneline -1` | a commit from the real history, not a fresh one |
| `git status --porcelain` | only the edits you intend |

**Why this is still first:** whichever option you choose, the tree has no local
rollback today, and everything in brief 2 is a change to working code. The choice
decides whether "revert it" is available.

**If everything after this is abandoned, this step still pays**, because it settles
whether this checkout is the source of truth or a copy of it.

---

## Step 1 — Make the gate nameable and deterministic (half a day)

A gate that is red at rest teaches you to ignore it, and the failures take six
minutes to attribute by hand.

1. **Add the test configuration that does not exist.** A `pytest.ini` (or
   `pyproject.toml`) with `testpaths = test`, a timeout, and the interpreter
   requirement. The Python 3.14 pin currently lives only in a comment inside a
   generated file (`requirements.txt:2`); it should be in the project file.
2. **Split the gate in two** so a UI flake cannot mask a ledger regression:
   ```
   & C:\Users\Jeremy\Project\.venv\Scripts\python.exe -m pytest test -q --ignore=test/ui
   & C:\Users\Jeremy\Project\.venv\Scripts\python.exe -m pytest test/ui -q
   ```
   The venv is outside the project and the system Python has no pytest; that is a
   fact to write down, not to rediscover.
3. **Fix the four false reds — done, and not for the reason the first draft gave.**
   They were not a timing budget. The animation tests failed whenever the whole
   suite ran in one process and passed when `test/ui` ran alone; raising the poll
   budget from 3 s to 10 s changed nothing — the animation never completed. The
   cause is the application object: engine tests build
   `QApplication.instance() or QApplication([])` inside function-scoped fixtures,
   so when that instance is the only reference it dies with the test and a later
   test builds another. Recreating `QApplication` in one process leaves Qt's
   animation driver unable to advance. Fixed with one session-scoped `QApplication`
   in `test/conftest.py`. No assertion was weakened and the 3 s budget stayed.
4. **Quarantine the four uncollectable modules by name — done.** `collect_ignore`
   in `test/conftest.py` now names `test_dialogs.py`, `test_home_tab.py`,
   `test_posters.py` and `test_imports.py`, with the reason: on Windows `/tmp`
   resolves to `C:\tmp`, which does not exist here. Do **not** "fix" them by
   swapping in `tempfile` — they assert at import and define no test functions, so
   making them collect silently would add zero tests.

**Exit criteria:** both commands run twice back-to-back with identical results and
zero failures. Record the counts in a committed file. Until that is true, no
"the suite is green" claim is checkable, and step 2's fixes cannot be proven.

**Recorded baseline, 2026-12-12** (venv Python 3.14.7, `QT_QPA_PLATFORM=offscreen`):

| Command | Result |
|---|---|
| `python -m pytest test -q --ignore=test/ui` | 762 passed, 35 skipped, 67–68 s |
| `python -m pytest test/ui -q` | 538 passed, 312–315 s |
| `python -m pytest test -q` (everything, one process) | 1300 passed, 35 skipped, 350 s |

Two consecutive split runs produced identical counts. The four quarantined modules
sit outside these numbers; three other `/tmp` modules (`test_fx.py`,
`test_pdf.py`, `test_engines.py`) skip themselves at import and are inside the 35
skipped.

**Explicit non-goal:** do not chase total green by deleting tests. The 35 skips
are declared gaps; the four script modules are real coverage that happens to be
invisible to the count.

---

## Step 2 — One mechanical sweep for the whole defect class (one hour) — DONE 2026-12-12

Five of the seven known defects were a name that did not resolve. A linter found
all of them in one pass, and the sweep is now complete.

`ruff 0.17.7` is installed in the venv and added to `requirements.in`. The command
that defines the sweep:

```
python -m ruff check --select F821 --exclude test --exclude "ADR and Housekeeping" .
```

It found 17 undefined names. All are fixed, and the sweep now reports **All checks
passed**:

| File | Fix |
|---|---|
| `import_manager.py:280` | `import simple_mode` |
| `investment_engine.py:2356` | `Any` added to the typing import |
| `main.py:436–437` | the real value: `recovery_dialog.recovery_passphrase_used` |
| `parser_integration.py:521,591` | `GeneralLedger` under `TYPE_CHECKING` (annotation-only; avoids a runtime cycle) |
| `reconciliation_matcher.py:193,240` | the existing `_normalize_description_for_dupes` |
| `reconciliation_matcher.py:455` | `# noqa: F821` — the function is not written yet (see below) |
| `report_builders.py:20` | `Tuple` added to the typing import |
| `tax_profile_dialog.py:169–170` | `acct = entry_account(entry)` |
| `ui_main.py:1866` | `QGuiApplication` added to the QtGui import |

**The one `# noqa`:** `is_likely_transfer_match` does not exist and must be
written or the branch deleted; that is a design decision, not a rename, so the
sweep leaves it marked rather than guessing.

**What the sweep did not fix, by design:** `main.py:399` calls the wrong unlock
function — a semantic bug that no linter can see (step 3), and
`import_manager.py:120`'s missing attribute, which is also semantic (step 4).

**Exit:** `ruff check --select F821` reports all checks passed, the edited modules
import cleanly, and the gate is unchanged: 1300 passed, 35 skipped.

---

## Step 3 — The recovery pair — DONE 2026-12-12

The recovery feature had never worked end to end, and its two defects were stacked
in the wrong order. Both are fixed, and the ordering now lives in one function.

What changed:

- `main.py` validates the recovered passphrase with `unlock_with_primary`. It was
  calling `unlock_with_recovery`, which can never accept a primary passphrase, so
  everything below it was unreachable.
- The recovery key is a **precondition**, checked before anything is touched:
  missing key → warning, nothing changed, nothing re-escrowed. As a branch
  condition after a successful recovery the value is always set, so keeping it
  there would have been dead code that hid the stale-escrow path.
- The reset is one function, `passphrase_recovery.reset_after_recovery`: change the
  envelope, write the new escrow to `<escrow>.tmp`, then `os.replace` it into
  place. `write_recovery_escrow` gained an optional `target_path`; both writes were
  already atomic, so only the ordering changed.
- Failure messages are distinct. Steps that change nothing keep "Could Not Change
  Passphrase". The swap cannot use that title, because the passphrase *has*
  changed: it says "Recovery File Not Updated", states that the recovery file was
  not updated, tells the user to regenerate it, and carries the new passphrase
  through the session.

Tests, in `test/test_recovery_reset.py`, all observed red before the implementation:

| Test | Asserts |
|---|---|
| `test_a_missing_recovery_key_aborts_before_any_change` | envelope and old escrow byte-identical, no temp file |
| `test_a_failed_passphrase_change_leaves_the_envelope_and_the_old_escrow_alone` | nothing changed, no temp file |
| `test_a_failed_escrow_write_removes_the_temp_and_keeps_the_old_escrow` | temp gone, old escrow intact, new passphrase already in force |
| `test_a_failed_swap_keeps_the_new_passphrase_and_names_the_recovery_file` | new passphrase opens the envelope, old escrow intact, message says "recovery" and "regenerate" |
| `test_a_successful_reset_changes_the_envelope_and_the_escrow` | both changed, no temp left |

**Exit:** five tests red first, green after; the gate is 1305 passed, 35 skipped.

**Still open, deliberately:** the dialog wiring (buttons and message boxes) is
exercised only through the function these tests call. A Qt-level test of
`UnlockDialog` would be the next net; it is not required to prove the ordering.

---

## Step 4 — The two dialog crashes — DONE 2026-12-12

Both dialogs are now covered by tests that run under the escaped-exception guard in
`test/ui/conftest.py`, and both defects are fixed.

1. **`import_manager.py:122` — the missing mode attribute.** The fix is not a
   defaulted `getattr` on the parent. `SuggestedMatchesDialog` is constructed as
   `SuggestedMatchesDialog(matches, self.gl, self.parent)`, so `parent` is the
   main window, not the import manager; defaulting to `False` there would have sent
   a Simple Mode user down the Pro branch — a quiet wrong answer with no error.
   It now reads the persisted setting: `self.is_simple_mode =
   simple_mode.is_simple_mode()` (the module was already imported for line 280).
2. **`tax_profile_dialog.py:169` — the lost account name.** Fixed earlier in the
   F821 sweep with `acct = entry_account(entry)`; step 4 adds the regression test
   that pins it.

Tests:

| File | Covers |
|---|---|
| `test/ui/test_suggested_matches.py` | the dialog opens in both modes and reports the persisted mode; Simple Mode reads the pooled pattern and Pro Mode does not; `_expand_pattern_simple` reaches its nested window (line 280 is covered, with `QDialog.exec` patched) |
| `test/ui/test_tax_profile_tree.py` | a plain entry and a `{"account": ..., "sign": -1}` entry both render; the text shows the minus sign for the second; the account name is stored in the row's `UserRole` data as well as its text |

All three import-manager tests were observed red with the real `AttributeError` at
`import_manager.py:122` before the fix. The tax test was already green because the
sweep fixed the line; it stands as the pin.

**Exit:** four new tests pass, the gate is 1309 passed, 35 skipped.

---

## Step 5 — Money that is wrong for non-dollar currencies — DONE 2026-12-12

There were four money formatters, and only some of them knew that JPY has no
minor unit and KWD has three. There is now one owner: `currency.format_money`.

- `currency.format_money(value, code=None, *, signed, show_code, decimal_point,
  group_separator)` decides the decimals from the currency, rounds half-up, groups
  by thousands, and either leads with a symbol, leads with the ISO code when there
  is no symbol, or trails the code when `show_code` is set. `code=None` keeps the
  historical "$" look for callers with no currency at hand.
- `ui_main.format_money` (the code-suffix form) delegates with `show_code=True`.
- `tax_format.format_money` delegates and keeps its locale separators;
  `tax_format.currency_minor_units` now calls `currency.currency_decimals`, so the
  duplicate ISO tables in `tax_format` are gone.
- `simple_theme.fmt_money` takes an optional `code` and delegates, defaulting to
  `DEFAULT_BASE_CURRENCY` (the old "$" output for CAD is unchanged).
- `simple_home_tab._fmt_native` delegates with `show_code=True`.

Tests in `test/test_money_formatting.py` (7): JPY renders no decimals (`¥1,235`),
KWD keeps three (`KWD 1.235`), an unknown code falls back to the code, the UI and
tax forms agree, Simple Mode can be told another currency, and the native form is
unchanged. Four were red before the consolidation; three were pins on behaviour
that already agreed.

The old pinned test in `test/test_simple_home_tab.py` still passes: with the base
currency CAD, `fmt_money` still produces `$1,234.50`.

Residual, stated plainly: the Simple screens call `fmt_money` without a currency,
so they show the base currency, not a per-account one. That is correct while the
base is CAD; if the base is ever set to JPY or KWD, those call sites need the
ledger's base currency passed in. They do not need it today because a foreign
account's own rows use `_fmt_native`.

**Exit:** 1316 passed, 35 skipped.

---

## Step 6 — The honesty decision — FIXED 2026-12-12

Both integrity checkers used to filter out the three strings that mean the database
is damaged, and treated exit code 0 as success. They now share one interpretation,
`integrity_checker.evaluate_run(lines, exit_code, label="")`, and neither drops a
line on the way to the screen.

What it decides, in order: a corruption marker in the output is a failure; "no
tests ran" is a failure even with exit code 0; any "N failed" or "N error" line is a
failure; a nonzero exit is a failure; and an exit 0 with no passing line is a
failure. Only a run that reported passing tests counts as success. The success
message now says what actually happened — the self-test suite ran and passed —
instead of claiming that security and structural invariants were "verified".

Tests in `test/test_integrity_checker_output.py` (7): a corruption line is a
failure; no tests ran is a failure; a reported failure is a failure; a clean pass is
a success; a nonzero exit without a failure line is a failure; no output with a
crash is a failure; and the deep checker uses the same rule with its label. All were
red before the function existed.

**The verifier is now wired into the audit tab.** `AuditTab` takes the live ledger,
and its "Verify chains now" button calls `verify_now()`: the ledger runs
`verify_audit_chain_integrity()` (both chains), then `record_chain_verification()`
writes the outcome to `sql_ledger_meta['account_last_verify']` — the key the audit
reader has always read and until now nothing wrote. The tab opens no second
connection, `rebind` carries the ledger across a practice swap, and with no ledger
the button is disabled rather than silently doing nothing. Tests in
`test/ui/test_audit_verify.py`: a sound chain reports and records "passed"; a
tampered chain (head keys deleted) reports and records "failed". Both were red
before the wiring (`AuditTab` did not take a ledger).

**One residual, and it is intentional:** the checkers run pytest from inside the
shipped application. Phase 1 is personal use and ships the checkers from day one;
the subset each runs is already narrow, and the phase-4 gate is where packaging is
revisited.

**Exit:** 1325 passed, 35 skipped.

---

## The matcher cleanup — DONE 2026-12-12

The last open defect was the reconciliation matcher. The plan changed once the tier
logic was read properly: the transfer bypass could never fire, so it needed no
keyword decision and was deleted rather than finished.

- **Deleted:** the transfer bypass, `TRANSFER_KEYWORDS`, `detect_duplicates`,
  `filter_duplicates`, and the two `MatchCandidate` converters (`from_ledger_tx`,
  `from_parsed_dict`). The converters went with `detect_duplicates`, which was their
  only caller, so the duplicate conversion disappeared with the dead path.
- **Fixed:** a ledger transaction with no id is skipped instead of being given a
  `tx_N` name that `int()` could not parse; voided entries and their reversals are
  left out of both candidate pools (the ledger flags them `is_voided` and
  `reverses_tx_id`).
- **Unchanged, and now pinned:** an equal-amount pair a few days apart is suggested
  as YELLOW with the real similarity, which is review-only. The fake 1.0 GREEN
  promotion is gone. The transfer tag was left out; it can ride with a later dialog
  pass.

Tests in `test/test_reconciliation_matcher.py` (10): the tier boundaries (GREEN,
YELLOW at a few days, RED past 10 days, RED past 14 days, RED on a different
amount), the YELLOW equal-amount pair, a split transaction's total, a missing id
skipped, a voided entry excluded, a reversal excluded. The missing-id, voided and
reversal tests were red before the fix; the rest are pins.

**Exit:** 1335 passed, 35 skipped.

---

## The stage-1 shell smoke — DONE 2026-12-13

Nothing drove `BudgetApp` end to end: every screen had tests, the assembly did not.
`test/ui/test_app_smoke.py` now builds the real shell on a real ledger and asserts
two things:

- the stacked widget holds exactly the declared tab list, and every expected tab
  widget exists;
- `_refresh_current_tab` runs for every index without raising.

The background audit is stubbed out so a smoke test cannot spawn a pytest child.

**What it does not prove:** `main()`'s own `exec()` loop and the hand-off from the
unlock dialog to the window. The dialog itself is now covered separately (below).

---

## The unlock dialog — DONE 2026-12-13

The stage-1 startup path had no Qt-level test. `test/ui/test_unlock_dialog.py` drives
the real `UnlockDialog` against a sandboxed envelope and lockout file:

- the right passphrase is accepted and becomes `dialog.passphrase`;
- a wrong one is refused, increments `attempts` and starts the lockout with the
  "Wrong passphrase" status;
- a recovery with the key present resets the passphrase and re-escrows it through
  the dialog (the recovered value opens the envelope and the escrow decrypts to the
  new passphrase);
- a recovery with no key aborts before anything changes: envelope and escrow are
  byte-identical and the user is told the recovery key is missing.

**What remains uncovered:** `main()`'s top-level hand-off (unlock accepted → window
shown) and the real recovery dialog's own typing, which is covered at the escrow
function level. Both are noted rather than claimed.

**Exit:** 1346 passed, 35 skipped.

**Exit:** 1342 passed, 35 skipped.

---

## Step 7 — Only now: the architecture seams

**Done 2026-12-12 (the cheap half):**

- **The two structural guards** are in `test/test_code_shape_guards.py`: no method
  defined twice in one class, and no table created by two different `CREATE TABLE`
  statements. Both were red first: the guard caught `medical_expenses_total` defined
  twice in `GeneralLedger` and `tax_profile` created by both `ledger.py` and
  `tax_profile.py`.
- **The fixes those guards required:** the dead first `medical_expenses_total` is
  deleted; `tax_profile._ensure_schema` no longer creates the table the ledger owns,
  so the `NOT NULL` that was never enforced cannot mislead again.
- **Dead branches deleted:** nine `getattr(..., "account_display_label", None)` shims
  in `add_edit_tab`, `plans_dialogs` (two), `reconcile_tab`, `quick_add`,
  `tax_profile_dialog` and `ui_transactions_tab` (three) now call the ledger method
  directly; the unused `TaxTemplateManager` import and the duplicate
  `SQLCIPHER_COMPATIBILITY` constant are gone; `_default_amount_fn` is gone, with
  `_fallback_amount` kept because a test injects it.
- **`AGENTS.md` rewritten** to describe both presentations, the real component map,
  the run and test commands, the `cogni_vault` prerequisite, and a tamper-evident (not
  "immutable") chain.

**Done in this slice too:** one connection owner,
`ledger.open_ledger_connection(db_path, dek_hex)`. The ledger's `_connect` and
`AuditLogReader` both delegate to it, and audit.py's drifted copy is deleted — a
wrong key now raises the same `ValueError` from both. Tests:
`test/test_connection_policy.py` (3, red first).

**Still to do:** make the ledger's method public and repoint the ~90 external
`._connect(` sites, then the registry collapse and the `ledger.py` extractions.
Those are stage-3 work.

Each of these is a change to working code. None of them should start until steps 0–2
exist, because they are the first changes large enough that "revert it" needs to be
a real option.

---

## Stage gates

The four release stages decide when each step comes due. Steps 0–2 serve every
stage and come first regardless; the rest are scheduled by stage.

| Before... | Must be true |
|---|---|
| **Stage 1 — personal** | Steps 0–2 done: the checkout decided, the gate deterministic, the `F821` sweep clean. The recovery pair (step 3) and the two dialog crashes (step 4) fixed, because those lose or half-write your own data. A shell smoke test that builds `BudgetApp` on a real ledger and refreshes every screen — done 2026-12-12. The money formatter is optional here unless you hold a non-dollar account. |
| **Stage 2 — investment and crypto** | Step 5 done. This is the stage where a yen or dinar holding is visible, and where the untested price-fetch network path first runs against real providers. |
| **Stage 3 — SMB** | One schema-migration mechanism with a tested upgrade from an existing database and a backup path, the registry collapse (step 7) before adding SMB screens, and backup/restore exercised by a test rather than assumed. |
| **Stage 4 — professionals** | The items in "What is not safe yet" become gates: a build recipe for `cogni_vault` and a declared dependency list, an install entry point, a schema upgrade the previous version can survive, an audit that can actually fail (true since 2026-12-12), and a checkout whose history works. |

Only stage 4 is someone else's books, so only stage 4 requires the reproducibility
programme in full. Stages 1–3 require that your own ledger cannot be lost.

---

## What is not safe yet, and why

| Tempting change | Why not yet |
|---|---|
| Splitting `ledger.py` | It is the only owner of transactions and accounts. With no local rollback in this checkout, a mistake in the split cannot be reverted from here, and the connection seam it needs is not extracted. |
| Packaging / `pyproject.toml` | It changes nothing about safety for one machine. It becomes a gate at stage 4, when the install has to work on someone else's machine, so it is deliberately outside the stage 1–3 steps. |
| Any schema change | Three migration mechanisms and five un-versioned tables; there is no test that an old database upgrades and no backup path for the ones created outside `schema_migrations`. |
| Deleting `index.json`, the brief copies, `_legacy.py` files | Do it after the checkout is reconnected or declared scratch, with a dated archive in hand. Deletions are the one kind of change that history living elsewhere cannot restore to this folder. |
| "While I'm in there" fixes | The gate is not yet deterministic. Any extra change makes a red run ambiguous. |

---

## The smallest first change, stated plainly

- **Smallest change that makes everything else possible:** step 0. Decide whether
  this checkout is reconnected to the real repository or declared a scratch copy.
  Half a day, and it converts the rest of the list from advice into diffs.
- **Smallest code change that exercises the whole loop** (red test, fix, green,
  gate unchanged): `report_builders.py:20`, adding `Tuple` to the typing import.
  `typing.get_type_hints` raises `NameError` on this interpreter today, so the
  test can be observed red. It is also the lowest-value change on the list —
  which is exactly why it makes a good first rehearsal.

---

## Decisions this brief needs from you

1. Do you accept that steps 0–2 come before any of the fixes in brief 2? The
   alternative is fixing the defects first, with no local rollback while you do.
2. ~~`C:\tmp` or `collect_ignore`?~~ Answered: `collect_ignore`, with the reason
   written next to it in `test/conftest.py`.
3. ~~Fix the animation tests by budget or by signal?~~ Answered: neither. The
   budget was not the cause; one session-wide `QApplication` was.
