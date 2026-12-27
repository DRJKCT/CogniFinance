# Reviewer approval record for Local AI Slice 3b (card t_q93ntajp), actor rev-slice3.
$ErrorActionPreference = 'Continue'
$root = 'C:\Users\Jeremy\Project\CogniFinance_working'
$rev  = Join-Path $root '_gate_tmp\slice3b\review'
$log  = Join-Path $rev 'approve.log'
$kanban = 'C:\Users\Jeremy\Project\Kanban\bin\kanban.js'
Set-Location $root

$summary = 'Independent review of Slice 3b: c1-c6 all verified against the finalised design and the current tree; independent model/2b-1/2b-2 focused suites, both gates, 16-doc app-path and harness regression all green (deltas vs 3a exactly the 25 new tests); no blocking defect. pdf_import.py diff vs the 2b-2 baseline is exactly the 3b wiring; scope is pdf_import.py + test/conftest.py + test/test_auto_row_source.py only. Non-blocking notes: first-file stage order Checking->Reading->Loading is consistent with the pinned emission points + lazy start (D17/Component 3); single-file cancel leaves WorksheetData.cancelled False and progress says Import complete (pre-existing prepare_worksheet next-file check; worksheet.py unchanged per D14) - multi-file cancel is cancelled=True/Import cancelled and the run stops; stray dirs are pre-existing and empty. Full report: _gate_tmp/slice3b/review/review_report.md.'

$evidence = 'c1 Met: pdf_import.py vs 2b-2 baseline diff = only 3b hunks (import; _cancelled/_last_fraction 106/110; build_model_row_source(cancel=lambda: self._cancelled, notify=self._activity) -> AutoRowSource 118-125; _progress records fraction 136; _activity emits int(_last_fraction*100) 139-148; run() finally close 165-176; request_cancel/_default_row_source/PDFImportThread untouched). c2 Met: Checking row_source.py:286-287, Loading model_runtime.py:1002, Reading model_extract.py:908-912; stage tests assert exact progress frozen at 50%/0%, 2nd file only Reading, 1 child/2 chats; cancel test <0.6s bound, my probe cancel->child-dead 0.246s. c3 Met: tests 2050-2754 exercise real thread->worksheet->post guard with the fake runtime child + real ledger; CUJ 4-11 all covered (Ready+chain, odd headers, wrapped card joined, cr_dr, abstain/over-cap, unavailable/timeout/memory/cancel, fresh child+port, post-disable, mixed 18 posted, re-import, S->I same ids). c4 Met: 16-doc app test 2760-2862: 14 docs 397 rows Ready 376/Unverified 18/Cannot post 3; scanned_empty NO_TEXT_LAYER; headerless_ambiguous model 3 Unverified; 1 child/1 chat, dead; matches harness auto 14/14 (cross-checked). c5 Met: conftest.py:117-133 autouse fixture; 2b-2 tests unchanged (diff = additions + import lines only); state-dir config probe picked up without fixture, neutralised under pytest (15 + 39 passed). c6 Met: independent runs 96/657/746/184/2173+35 skipped+4 subtests/569 exit 0; scope only pdf_import.py, test/conftest.py, test/test_auto_row_source.py; no docs/deps/commit/real run. Detail: _gate_tmp/slice3b/review/review_report.md'

# sanity: evidence must fit the board limit (<=2000 chars)
"evidence chars: $($evidence.Length)" | Out-File -FilePath $log -Encoding utf8
if ($evidence.Length -gt 2000) { "EVIDENCE TOO LONG" | Out-File -Append -FilePath $log -Encoding utf8; exit 8 }

$tests = @(
  @('pytest test/test_auto_row_source.py -q', 'pass', '96 passed, 12 warnings, 44.61s, exit 0; log _gate_tmp/slice3b/review/dev_auto_row_source.log'),
  @('pytest test/test_auto_row_source.py::test_app_path_16_document_regression_with_the_model_enabled -q', 'pass', '1 passed, 2 warnings, 7.19s, exit 0; log _gate_tmp/slice3b/review/app_path_16.log'),
  @('model focused (10 files)', 'pass', '657 passed, 45 warnings, 325.39s, exit 0; log _gate_tmp/slice3b/review/focused_model.log'),
  @('2b-1 focused (11 files)', 'pass', '746 passed, 48 warnings, 220.04s, exit 0; log _gate_tmp/slice3b/review/focused_2b1.log'),
  @('2b-2 focused (5 files)', 'pass', '184 passed, 28 warnings, 53.47s, exit 0; log _gate_tmp/slice3b/review/focused_2b2.log'),
  @('gate 1: pytest test -q --ignore=test/ui', 'pass', '2173 passed, 35 skipped, 4 subtests passed, 381 warnings, 539.75s, exit 0; log _gate_tmp/slice3b/review/gate1.log'),
  @('gate 2: pytest test/ui -q', 'pass', '569 passed, 3 warnings, 380.39s, exit 0; log _gate_tmp/slice3b/review/gate2.log'),
  @('python statement_eval.py --synthetic --validate-corpus', 'pass', 'exit 0; 16 documents, digest 36c40f7e8409e44e04c6e49f35ff7953e6a8357688167c41e178c2c2fc4fcf12, census 16/16 ok; log _gate_tmp/slice3b/review/validate_16.log'),
  @('16-doc harness regression: --synthetic --producer deterministic,template,positional,auto,model --local-ai-config <fake cfg>', 'pass', 'exit 0; four-key bar.pass=true (no reason); model.evaluated=false, decisive=false, status=not_evaluated, pass=null, census 16/16, value 14/14/0/0/0; auto 14 attempted/397 rows/Ready 376/Unverified 18/Cannot post 3; deterministic baseline 6/18/15/13/2 silent-wrong, ORACLE_MISMATCH=1, Ready 6/Unverified 9; model rows identical to auto 14/14; report fingerprint identical to implementer (15/15 groups); log _gate_tmp/slice3b/review/regression_run.log'),
  @('isolation under a real-looking STATE_DIR/local_ai.json', 'pass', '15 passed (2.83s) + test_import_manager_pdf_worksheet.py 39 passed (5.03s), exit 0; state config picked up without fixture (probe), neutralised by the autouse fixture; logs _gate_tmp/slice3b/review/isolation_state_config.log, isolation_manager_state_config.log')
)
$testArgs = @()
foreach ($t in $tests) { $testArgs += @('--test', ("{0}|{1}|{2}" -f $t[0], $t[1], $t[2])) }

$artifacts = @(
  @('file', '_gate_tmp/slice3b/review/review_report.md', 'independent review report: verdict APPROVE, per-criterion evidence, residual observations'),
  @('file', '_gate_tmp/slice3b/review/focused_model.log', 'model focused: 657 passed, exit 0'),
  @('file', '_gate_tmp/slice3b/review/focused_2b1.log', '2b-1 focused: 746 passed, exit 0'),
  @('file', '_gate_tmp/slice3b/review/focused_2b2.log', '2b-2 focused: 184 passed, exit 0'),
  @('file', '_gate_tmp/slice3b/review/gate1.log', 'gate 1: 2173 passed, 35 skipped, 4 subtests, exit 0'),
  @('file', '_gate_tmp/slice3b/review/gate2.log', 'gate 2: 569 passed, exit 0'),
  @('file', '_gate_tmp/slice3b/review/regression_report.json', 'independent 16-document harness regression report'),
  @('file', '_gate_tmp/slice3b/review/validate_16.log', 'validate-corpus: 16/16 ok, exit 0'),
  @('file', '_gate_tmp/slice3b/review/isolation_state_config.log', 'state-dir config isolation check')
)
$artArgs = @()
foreach ($a in $artifacts) { $artArgs += @('--artifact', ("{0}|{1}|{2}" -f $a[0], $a[1], $a[2])) }

$nodeArgs = @($kanban, 'task', 'approve', 't_q93ntajp', '--actor', 'rev-slice3',
  '--summary', $summary, '--verification-all', '--evidence', $evidence) + $testArgs + $artArgs
& node @nodeArgs *>&1 | Tee-Object -FilePath $log -Append | Select-Object -Last 12
"APPROVE_EXIT=$LASTEXITCODE" | Tee-Object -FilePath $log -Append
