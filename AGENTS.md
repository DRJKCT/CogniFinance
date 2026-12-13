Project Overview
CogniFinance is a personal-finance desktop application (PyQt6) built on a strict double-entry ledger with full-database encryption. It has two presentations over the same engines: Pro Mode (the full set of tabs) and Simple Mode (a smaller Home / Money / Plans / Reports surface). Feature work is considered complete; the current phase is tightening, and the review record for that work lives in docs/briefs/.

Key Architectural Pillars
Core accounting (ledger.py, period_lock.py, schema_migrations.py):
- Every transaction must balance; money is Decimal, never float.
- SQLCipher encrypts the database; the DEK/KEK envelope lives in crypto_envelope.py and the Rust core cogni_vault.
- The transaction history and the account-event log are append-only, hash-chained and tamper-evident. They are not immutable against a holder of the key: the chain proves edits made after a head was adopted, not before.
Security and encapsulation (crypto_envelope.py, crypto_utils.py):
- The database is keyed by a primary passphrase, escrowed under a recovery key.
- The OS keyring is optional and is never consulted while the app is locked.
Integrity checks (integrity_checker.py, deep_integrity_checker.py, audit_tab.py):
- Both checkers run a pytest subset in a child process and judge it from the output: a corruption line, "no tests ran", a reported failure or a nonzero exit all count as failure. Neither drops an output line.
- The audit tab's "Verify chains now" button runs ledger.verify_audit_chain_integrity and records the result under sql_ledger_meta['account_last_verify'].
Presentation (ui_main.py, shell_config.py, simple_mode.py):
- PyQt6, sidebar navigation, light and dark themes. The presentations share engines and forms, and a parity test asserts that the same action leaves the same ledger on both.

How to run and test
- Interpreter: C:\Users\Jeremy\Project\.venv\Scripts\python.exe (Python 3.14). The system Python has no pytest.
- cogni_vault must be importable: it is the Rust extension built from rust_crypto/ and installed into that venv. It is not in requirements.txt.
- App: python main.py
- Gate (both commands must be green):
    python -m pytest test -q --ignore=test/ui
    python -m pytest test/ui -q
  A single-process run also works but is slower, and one set of UI tests is timing-sensitive.
- Four modules hardcode /tmp paths and are quarantined in test/conftest.py with the reason written beside them; three others skip themselves at import.

Core Component Map
main.py: entry point; secure startup, lockout, unlock dialog and the recovery reset.
ui_main.py: BudgetApp, the shell that builds and wires both presentations.
ledger.py: owner of transactions, accounts and their chains, budgets, FX and reports.
period_lock.py, schema_migrations.py: the two small pure modules the ledger builds on.
investment_engine.py, crypto_engine.py: holdings, lots and valuation; both post through the ledger.
import_manager.py, ofx_import.py, pdf_import.py, csv_transaction_import.py: statement import.
reconciliation_matcher.py: pure matching logic (tiers and suggestions); no Qt, no SQL.
backup_manager.py: encrypted backups and restoration.
audit.py, audit_tab.py: audit history and the chain verifier.
tax_parser.py, tax_calculator.py, tax_profile.py: tax templates, computation and profile storage.
tax_manager.py: legacy template manager with no production caller; tax_parser is the live loader.
docs/briefs/: the four-brief review of 2026-12-12 and the change order.
index.json: generated call-site index (code_index.py); stale unless regenerated.
