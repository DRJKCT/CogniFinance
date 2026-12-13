# Brief 1 — State of the program

**Date:** 2026-12-12
**Question:** what is actually here, measured, now that feature work is finished?

Every number below was measured on this checkout. Where a figure comes from a
review rather than from my own count, it says so.

---

## 1. The one sentence

The program is feature-complete and behaves correctly on the paths its tests
cover; it is also a checkout with no usable local history, no reproducible
install, and a health report that can say "verified" while hiding the lines that
would say otherwise.

---

## 2. Measured shape

| Fact | Value | How |
|---|---|---|
| Application modules at the top level | 111 | file count |
| Application lines | 48,429 | line count over those 111 |
| Largest module | `ledger.py`, 5,219 lines | |
| Largest class | `GeneralLedger(PeriodLockMixin)`, `ledger.py:519`, about 140 methods | |
| Next largest | `investment_engine.py` 2,515, `ui_main.py` 2,505, `tax_parser.py` 1,590 | |
| Modules importing the ledger | 39 files (about 34 of them application code) | import scan |
| `except Exception` clauses | 117 in the 111 application modules; 271 across every `.py` including tests and `ADR and Housekeeping/` | regex, both scopes |
| Handlers that end in `pass` or `return` | 158 in application modules | regex, approximate |
| `getattr(obj, "account_display_label", None)` shims | 10, in 7 modules | regex |
| Test result on this machine | **1,296 passed, 32 skipped, 4 failed, 4 modules could not be collected**, 381 s | full run, venv Python 3.14.7, offscreen Qt |
| Native extension required at startup | `cogni_vault` (Rust, pyo3), imported at `crypto_envelope.py:13` | |
| Declared in the dependency files | **no** | neither `requirements.in` nor `requirements.txt` |
| Version control in this checkout | `.git/` is a stub — only `hooks/`, no `HEAD`, no objects, no config; the repository history lives on GitHub, out of reach from here | |
| Package/test/config files | no `pyproject.toml`, `setup.py`, `pytest.ini`, `README.md`, `.gitignore`, no `.github/` | |

The distribution of work is not even. `ledger.py` alone is 11 % of the lines and
owns accounts, the transaction hash chain, budgets, envelopes, category rules,
merchant memory, recurring detection, tax aggregation, FX, statements and
backups. The two presentations sit above it as 12 `simple_*` modules and about 12
Pro tabs.

---

## 3. What is genuinely in good shape

This matters, because the fix list later is long and the diagnosis should be
accurate.

1. **The transaction writer has one owner.** Every posted entry goes through
   `GeneralLedger.record_transaction` (`ledger.py:1520`) and
   `_persist_transaction` (`ledger.py:1727`). Even the investment engine posts
   through it (`investment_engine.py:390`, `_post`), tagging itself rather than
   writing its own rows. That is why the hash chain and the period lock still
   hold together.
2. **Accounts have an owner and their own audit trail.** `create_account`
   (`ledger.py:1061`), `resolve_account_name` (`ledger.py:1164`) and
   `account_display_label` (`ledger.py:1160`), backed by a separate hash-chained
   event table (`_append_account_event`, `ledger.py:382`). The October design got
   built, and the tests came with it.
3. **Notifications are the cleanest thing in the tree**: one module, one
   construction site (`ui_main.py:690`), nothing else touches the store. It is
   the shape the other concepts should copy.
4. **The two-presentation split is deliberate and tested.** Simple does not
   re-implement the investment screens; it imports the same forms and pages and
   restyles the container (`simple_investments_tab.py`), and a parity test drives
   every action on both presentations and compares the resulting ledger
   (`test/ui/test_form_parity.py`). That is the correct way to run two
   presentations, and it is the part of the program I would not touch.
5. **`period_lock.py`, `budget_engine.py` and `shell_config.py` are the models.**
   Small, pure, Qt-free, SQL-free, with the host contract written in the
   docstring. The codebase already knows how to do this; it applied the pattern
   to the smallest concerns only.

---

## 4. What cannot be reproduced

These are the facts that decide whether anything else can be fixed safely.

**4.1 This checkout has no usable local history.** The `.git` directory here
contains only `hooks/` — no `HEAD`, no objects, no config — and the October copy
under `CogniFinance BackUp\Oct_5_2026\` is the same stub. The repository and its
history are maintained on GitHub — 34 commits from 22 August to 8 December, newest
`a515391` — and `Changelog.md` is the change record, so the history exists; it just
is not available from the machine you are working on. This tree is roughly four
days ahead of the newest public commit.

The consequence is narrower than "the project has no history" and still real: you cannot
diff this tree against the last commit, cannot bisect, and cannot revert here. The
bug list shows the cost — it cites `main.py:1827` for code now at `main.py:1866`,
and cites commit `a515391`, which this checkout cannot resolve. Sixteen review
documents sit at the root with nothing saying which one describes the code you are
reading.

**4.2 The install is not declared.** The program cannot start without
`cogni_vault`, a Rust extension. The binary exists at
`rust_crypto/target/release/cogni_vault.dll` (and a Linux `.so`), and the module
is installed in the venv at `C:\Users\Jeremy\Project\.venv\...\site-packages\`,
but there is no build recipe that turns `rust_crypto/` into an importable module
and no line in either requirements file that would make a fresh machine work.
The venv itself lives outside the project, and the system Python has no pytest.
"All features are done" currently means "done on one machine".

**4.3 The test gate was red at rest; since 2026-12-12 it is green and deterministic.**
- Four tests failed whenever the whole suite ran in one process and passed when
  `test/ui` ran alone: the animation waits in `test/ui/test_slide_cards.py`. The
  cause was not a timing budget — raising it from 3 s to 10 s changed nothing.
  Engine tests build `QApplication.instance() or QApplication([])` in
  function-scoped fixtures, so the only instance dies with the test and a later
  test builds another; recreating `QApplication` in one process leaves Qt's
  animation driver unable to advance. Fixed with one session-scoped application in
  `test/conftest.py` (brief 4, step 1).
- Four modules aborted at collection because they hardcode `/tmp` paths:
  `test_dialogs.py`, `test_home_tab.py`, `test_posters.py`, `test_imports.py`. They
  are now named in `collect_ignore` with the reason. Three more modules hardcode
  `/tmp` but skip themselves cleanly at import (`test_fx.py`, `test_pdf.py`,
  `test_engines.py`), so they contribute nothing rather than failing.
- Four test modules are scripts, not tests: they assert at import time and define
  no test functions. `test_fx.py` even ends an assertion with `or True`, which
  can never fail.
- Baseline after the fix: 1300 passed, 35 skipped in one process; the split gates
  are 762 and 538, repeatable.

**4.4 The app's own health report was not trustworthy; fixed 2026-12-12.** Both
integrity checkers used to drop the lines that matter — any output containing
`hmac check failed`, `error decrypting page` or `sqlcipher_codec_ctx_set_error` —
and report `exit_code == 0` as "verified". They now share one interpreter,
`integrity_checker.evaluate_run`, which treats a corruption line, "no tests ran", a
reported failure or a nonzero exit as a failure, and neither checker filters a line
out of the log. The hash-chain verifier now has a production caller: the audit
tab's "Verify chains now" button, whose result the ledger persists under
`account_last_verify` for the reader to show. What remains is intentional: the
checkers run pytest from inside the shipped app, which phase 1 accepts.

**4.5 Nothing catches the defect class that keeps happening.** Five of the seven
known defects are a name that does not resolve at runtime. No linter, no type
check, and no test constructs the two dialogs where three of them live. The one
existing mechanism that would have caught them — the UI fixture that turns an
escaped Qt-slot exception into a failure (`test/ui/conftest.py:57–68`) — is never
aimed at those dialogs.

---

## 5. What is stale

- **The board disagrees with the tree.** Card `t_qv2qttcz` "Simple Mode account
  labels and append-only account events" is still `ready`; the feature, its
  migration, its audit reader and about twenty tests are in the code
  (`ledger.py:1119`, `audit_tab.py:138`, `test/test_account_events.py`).
- **`index.json` is four days older than the code** (2026-12-08 18:52 against
  `ledger.py` 2026-12-11 18:06). It is 4.6 MB of generated call-site data, and by
  construction it cannot see the coupling that matters — the roughly 220
  `gl._connect()` calls made by modules that never import `ledger`.
- **`MEMORY.md` points at a `memory/` folder that does not exist.**
- **Sixteen documents at the root** describe one design, including three copies
  of the brief (`concepts_brief.md`, `(1)`, `(2)`), with no statement of which is
  current. `AGENTS.md` names `tax_manager.py` as a key component; nothing in
  production instantiates it.
- **Root clutter that any re-connect to the repository would sweep in**: 311
  `.pyc` files, `.tmp/`, `pytest_tmp/`, `_pytest_tmp/`, `rust_crypto/target/`
  (about 1,500 build artefacts). The local test keys under `test/ui/` are
  deliberate fixtures and are not part of this list.

---

## 6. What is broken right now

Detail is in brief 2. In one line: the passphrase-recovery path is unreachable
today and has a second, half-committing defect behind the first; the suggested-
matches dialog crashes after an import has already been written; the tax profile
editor crashes on first use; and Simple Mode formats every non-dollar currency
with a `$` and two decimals.

---

## 7. Release stages

The plan is four stages, and only the last one puts someone else's books on the
line. That changes which findings are gates and which are cleanups.

| Stage | Whose data | What it changes about this brief set |
|---|---|---|
| 1 — Personal | yours | The defects that can damage your own ledger rank first: the recovery pair, the import dialog, the tax editor. Reproducibility and packaging do not block a one-machine release; a deterministic gate does, because you will change code between stages. |
| 2 — Investment and crypto | yours, then early testers | The best-tested area already. The currency formatter becomes visible the first time a holding is priced in something other than dollars. The price-fetch network path has no coverage in the suite today. |
| 3 — SMB | small businesses | Accounts, period locks, backups and schema upgrades start carrying other people's numbers. One migration mechanism and one tested upgrade path stop being cleanups. |
| 4 — Professionals (accountants) | other people's books | Everything "not needed yet" becomes a gate: a reproducible install (`cogni_vault` declared and buildable), an entry point, a schema upgrade with a backup, an audit that can actually fail, and a checkout that can be rolled back. |

The practical consequence: **stage 4 is the only stage that needs the full
reproducibility programme; stages 1–3 need it to be impossible to lose your own
ledger.** That is why brief 4 puts the checkout decision and the gate first — they
serve every stage — and treats packaging, the honest audit and the upgrade path as
gates that come due at stage 4 rather than as next steps.

---

## 8. Decisions this brief needs from you

1. ~~Is the target "my own books" or "another person's machine"?~~ Answered: your
   books through stage 3, other people's at stage 4. Ranked accordingly above.
2. ~~Do you want this checkout reconnected to its GitHub history, or treated as a
   declared scratch copy?~~ Deferred: GitHub is managed by hand for now, and
   automation is planned from a server running a Hermes agent. Until then this
   checkout is a declared scratch copy, and the interim rollback is a dated
   archive of the tree taken before the first code fix.
3. ~~Is "the suite must be green and deterministic" a requirement, or is a known
   red list acceptable?~~ Answered by doing it: as of 2026-12-12 the gate is green
   and repeatable, and brief 4's step 1 records how (brief 4).
