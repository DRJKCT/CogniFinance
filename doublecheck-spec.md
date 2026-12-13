# Doublecheck spec

## Goal
Make the non-UI pytest gate able to prove the changed surfaces by adding collected tmp_path tests for Simple Home rendering, OFX import/merge, engine posting and PDF import rejections, plus a gate-integrity ratchet, without changing production code.

## Scope
In scope: new test modules under test/ porting the changed-surface assertions from the quarantined test_home_tab.py, test_imports.py, test_pdf.py and the obsolete test_engines.py; a gate-integrity test with an explicit allowlist of the 11 import-time-skipped modules and the 4 quarantined modules; optional comment-only clarification in test/conftest.py. Out of scope: production files, deletions, porting the remaining 11 legacy modules, UI tests, schema or config changes.

## Acceptance criteria
1) The four new changed-surface test modules are collected and pass under `python -m pytest test -q --ignore=test/ui`. 2) The gate-integrity test fails if any module not in IMPORT_TIME_SKIP_ALLOWLIST calls pytest.skip(allow_module_level=True). 3) The gate-integrity test fails if the collect_ignore list differs from the explicit quarantine allowlist. 4) The changed-surface modules are not skipped and not quarantined. 5) The UI gate `python -m pytest test/ui -q` is unchanged and green. 6) No production file is modified and no legacy test file is deleted.

## Failure modes
If a ported assertion fails because of a real production defect, record it and stop rather than fix production code. If a test requires Qt, PDF bytes, network or a database, use the session QApplication, monkeypatch and tmp_path instead. If the sandbox denies a write, retry the exact write once with the narrowest wider permission. If the collect_ignore regex cannot parse conftest, fail with a clear message rather than silently passing. If a legacy module is added or removed, the allowlist mismatch must fail so the ratchet is updated deliberately.

## Priorities
Correct, non-vacuous gate evidence over speed. Keep all legacy files in place. Do not touch production code. Prefer explicit allowlists over broad globs. The four changed surfaces matter most; additional legacy ports are optional follow-up.

## Non-goals
No bug fixes, no red tests for #1/#2/#15 in this slice, no deletion of legacy test files, no production or schema changes, no porting of unrelated legacy scripts, no changes to test/ui, no new dependencies.
