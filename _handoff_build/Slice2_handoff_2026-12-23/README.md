# Slice 2 handoff package — FINAL (2026-12-23)

Local AI Slice 2 (statement measurement and positional extraction) of CogniFinance. **All three cards are done and approved** (2a, 2b-1, 2b-2); remaining work is owner-side (commit, manual visual checks) plus the real-corpus hand-off (D15) and Slice 3. Full state, evidence and resume steps: `slice2_handoff_summary.md`. Contract: `design/measurement_and_positional_extraction.md`.

## Contents

- `slice2_handoff_summary.md` — start here: final state, evidence, what is left.
- `slice2_delivery_report.md` — design delivery and final implementation status.
- `design/measurement_and_positional_extraction.md` — final design (1,223 lines, SHA-256 `1A8A25EA968AB0B4563F603097B5CC074DC4D49030F8D72D155A8D6E92184F5A`).
- `review/` — ten EGM stage reports and resolution records (Stages 5, 6, 7, 7 re-audit, 8, 9).
- `deliverables/files/` — 31 Slice 2 files at repo-relative paths (18 new, 13 modified; full copies); see `deliverables/MANIFEST.md` for status, size and SHA-256.
- `evidence/2a/`, `evidence/2b1/`, `evidence/2b2/` — focused/gate logs, harness reports (`report.md`, `report.json`), probe result, CAD-ledger evidence, handoff/approval records and reviewer logs.
- `kanban/` — JSON exports of the three cards (`t_jfzd1kec` 2a, `t_fm6i0or9` 2b-1, `t_ksa0u1st` 2b-2; all `done`).
- `SHA256SUMS.txt` — checksums for every file in this package.

## How to use it on the second computer

1. Extract the zip somewhere outside the project (e.g. `C:\Users\Jeremy\Slice2_handoff_2026-12-23`).
2. Copy `deliverables/files/*` over your project root `C:\Users\Jeremy\Project\CogniFinance_working` (or your repo root), preserving paths. The 18 new files are additive; the 13 modified files replace their counterparts. `deliverables/MANIFEST.md` has sizes and SHA-256 to check. (The previous 2026-12-21 zip contained only the 2a state; this package supersedes it and includes the final state of all overlapping files.)
3. Sanity checks (project root, venv `C:\Users\Jeremy\Project\.venv\Scripts\python.exe`, `QT_QPA_PLATFORM=offscreen`, `QT_API=pyside6`):
   - `python statement_eval.py --synthetic` → deterministic baseline (attempted 6, 18 label rows, 15 extracted/paired, 13 correct, 2 silent-wrong, ...).
   - `python statement_eval.py --synthetic --producer deterministic,template,positional,auto --md <outside-repo tmp>/report.md --json <outside-repo tmp>/report.json` → `Bar: pass=true`; `template`/`positional`/`auto` 397/397 correct, 0 silent-wrong, states `Ready` 376 / `Unverified` 18 / `Cannot post` 3; `auto` census 13 ok / 1 unknown.
   - Focused suites and both gates: see the commands in `slice2_handoff_summary.md` (expected 2b-1 focused 673, 2b-2 focused 136, Gate 1 1931 passed / 35 skipped / 4 subtests, Gate 2 569 passed).
   - Sandbox note (DSH workspace-write, Windows, Python 3.14 `0o700` temp dirs): set `TMP`/`TEMP` to `<workspace>\_gate_tmp\s1tmp` and `PYTHONPATH` to `<workspace>\_gate_tmp\compat` for pytest; run the harness CLI with TMP/TEMP unset (OS temp outside the repo). No app or test code is changed by this.
4. Kanban: the three card ids live in the primary machine's `%USERPROFILE%\.agent-kanban\kanban.db`, which is not in this zip; the JSON exports under `kanban/` are the reference record.
5. Remaining work: owner manual checks (900×600 visual pass for CUJ 4/5; manual re-import UI; manual CUJ 3–11 walkthrough), commit, then the real-corpus hand-off (D15) per `docs/statement_corpus.md`, then Slice 3.

## Not in this package

The rest of the repository, the `.venv`, generated PDFs (none are committed), the kanban database, private corpora, and `_gate_tmp` scratch beyond the evidence files listed above. No git commits were made on the primary machine (the `.git` there is an empty stub); the user commits from their repo checkout.
