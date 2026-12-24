# Slice 2 handoff package — 2026-12-21

Local AI Slice 2 (statement measurement and positional extraction) of CogniFinance. State: design finalised (EGM Stages 5–9), **2a done and approved**, **2b-1 card ready but not started**, 2b-2 not created. The full state, evidence and resume steps are in `slice2_handoff_summary.md`; the contract is `design/measurement_and_positional_extraction.md`.

## Contents

- `slice2_handoff_summary.md` — start here: what was done, what is left, resume steps.
- `slice2_delivery_report.md` — design delivery and implementation status.
- `design/measurement_and_positional_extraction.md` — final design (1,223 lines, SHA-256 `1A8A25EA968AB0B4563F603097B5CC074DC4D49030F8D72D155A8D6E92184F5A`).
- `review/` — EGM stage reports and resolution records (Stages 5, 6, 7, 7 re-audit, 8, 9).
- `deliverables/files/` — the nine 2a files at repo-relative paths (5 new, 4 modified); see `deliverables/MANIFEST.md`.
- `evidence/2a/` — implementer and reviewer gate/focused logs, handoff #210 and approval records.
- `evidence/cli/` — harness CLI evidence: `report.md`, `report.json`, baseline/validate/corpus/refusal outputs.
- `kanban/` — card JSON exports and `recreate_2b1_card.ps1`.
- `SHA256SUMS.txt` — checksums for every file in this package.

## How to use it on the second computer

1. Extract the zip somewhere outside the project (e.g. `C:\Users\Jeremy\Slice2_handoff_2026-12-21`).
2. Copy `deliverables/files/*` over your project root `C:\Users\Jeremy\Project\CogniFinance_working` (or your repo's root), preserving paths: `statement_corpus.py`, `statement_eval.py`, `docs/statement_corpus.md`, `test/test_statement_corpus.py`, `test/test_statement_eval.py` are new; `parser_integration.py`, `worksheet.py`, `test/test_parser_integration.py`, `Changelog.md` are replacements. `deliverables/MANIFEST.md` has sizes and SHA-256 to check.
   - No `.git` exists in the primary workspace, so there is no patch/diff; if your second repo is not at the Slice 1 commit, compare before overwriting the four modified files (the new files are additive).
3. Sanity check (second computer, project root, venv `C:\Users\Jeremy\Project\.venv\Scripts\python.exe`, `QT_QPA_PLATFORM=offscreen`, `QT_API=pyside6`):
   - `python statement_eval.py --synthetic` → the deterministic baseline in `slice2_handoff_summary.md` (attempted 6, 18 label rows, 15 extracted/paired, 13 correct, 2 silent-wrong, ...).
   - `python -m pytest test/test_statement_corpus.py test/test_statement_eval.py -q` → 2 new suites green.
   - Sandbox note (DSH workspace-write, Windows, Python 3.14 `0o700` temp dirs): set `TMP`/`TEMP` to `<workspace>\_gate_tmp\s1tmp` and `PYTHONPATH` to `<workspace>\_gate_tmp\compat` for pytest; run the CLI with TMP/TEMP unset (OS temp outside the repo). No app or test code is changed by this.
4. Kanban: the card ids `t_jfzd1kec` (2a, done) and `t_fm6i0or9` (2b-1, ready) live in the primary machine's `%USERPROFILE%\.agent-kanban\kanban.db`, which is not in this zip. On the second computer either use its own board (the JSON exports in `kanban/` are the reference record) or recreate the 2b-1 card with `kanban/recreate_2b1_card.ps1` (edit `-KanbanCli` if the Kanban repo is not at `C:\Users\Jeremy\Project\Kanban`); use the card id it returns in place of `t_fm6i0or9`.
5. Continue with 2b-1 from `design/measurement_and_positional_extraction.md` (Components 5–11 and 13–14; Detailed Implementation Plan items 8–18; Tests and seams; Verification 2b-1 command and bar). Implementer `impl-slice2b`, reviewer `rev-slice2` (distinct actors). 2b-2 only after the 2b-1 report meets the bar and you approve it. Then the real-corpus hand-off (D15).

## Not in this package

The rest of the repository, the `.venv`, generated PDFs (none are committed), the kanban database, private corpora, and `_gate_tmp` scratch beyond the evidence files listed above. No git commits were made on the primary machine; the user commits manually.
