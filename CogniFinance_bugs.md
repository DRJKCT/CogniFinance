# CogniFinance: bugs found

Commit `a515391`. Found by static check (pyflakes) and reading the code. The app and tests were not run. Only top-level `CogniFinance/*.py` files were checked. Line numbers refer to this commit.

## High

- [ ] **Passphrase reset after recovery** (`main.py`, lines 436–437): `recovery_key_used` is never defined. The error occurs after `change_primary_passphrase` succeeds, so the app shows "Could Not Change Passphrase" although it did change, skips rewriting the recovery escrow, and continues with the old passphrase. Fix before beta testing. Add a regression test.

## Medium

- [ ] **Tax profile dialog** (`tax_profile_dialog.py`, lines 169–170): the loop variable is `entry` but the code uses `acct`. Crashes on any bucket that has accounts.
- [ ] **Reconciliation matcher** (`reconciliation_matcher.py`): `normalize_description` (lines 193, 240) and `is_likely_transfer_match` (line 455) are neither defined nor imported. Raises `NameError` when reached.
- [ ] **Simple Mode merchant pattern dialog** (`import_manager.py`, line 280): `simple_mode` is not imported where `simple_mode.ledger_mode` is called.
- [ ] **Window clamping** (`ui_main.py`, line 1827): `QGuiApplication` is not imported, and `try/except` hides the error, so the clamp never runs. Relevant on the 125% Windows display.

## Low

- [ ] **Missing typing imports**: `report_builders.py` uses `Tuple` and `investment_engine.py` uses `Any` without importing them. Tolerated in annotations on Python 3.14, but import fails on 3.13 and earlier.
