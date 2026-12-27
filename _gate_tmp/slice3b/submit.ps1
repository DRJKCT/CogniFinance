$ErrorActionPreference = 'Continue'
$root = 'C:\Users\Jeremy\Project\CogniFinance_working'
$cli = 'C:\Users\Jeremy\Project\Kanban\bin\kanban.js'
$out = Join-Path $root '_gate_tmp\slice3b'
Set-Location $root
$summary = Get-Content -Raw -Encoding UTF8 (Join-Path $out 'submit_summary_short.txt')

$tests = @(
  'pytest model focused (10 files)|pass|657 passed, 45 warnings, 321.71s, exit 0; log _gate_tmp/slice3b/focused_model.log',
  'pytest 2b-1 focused (11 files)|pass|746 passed, 48 warnings, 211.74s, exit 0; log _gate_tmp/slice3b/focused_2b1.log',
  'pytest 2b-2 focused (5 files)|pass|184 passed, 28 warnings, 49.01s, exit 0; log _gate_tmp/slice3b/focused_2b2.log',
  'pytest test -q --ignore=test/ui|pass|2173 passed, 35 skipped, 381 warnings, 4 subtests passed, 555.93s, exit 0; log _gate_tmp/slice3b/gate1.log',
  'pytest test/ui -q|pass|569 passed, 3 warnings, 392.23s, exit 0; log _gate_tmp/slice3b/gate2.log',
  'pytest test/test_auto_row_source.py -q (25 new + 71 existing)|pass|96 passed, 12 warnings, 41.99s, exit 0; log _gate_tmp/slice3b/dev_auto_row_source.log',
  'pytest test/test_auto_row_source.py::test_app_path_16_document_regression_with_the_model_enabled -q|pass|1 passed, 2 warnings, 5.24s, exit 0; 16-doc app path: 14 auto-resolved docs 397 rows Ready 376/Unverified 18/Cannot post 3; scanned_empty NO_TEXT_LAYER; headerless_ambiguous model rows 3 Unverified; 1 child, 0 orphan; log _gate_tmp/slice3b/app_path_16.log',
  'python statement_eval.py --synthetic --validate-corpus|pass|exit 0; 16 documents, digest 36c40f7e8409e44e04c6e49f35ff7953e6a8357688167c41e178c2c2fc4fcf12, census 16/16 ok; log _gate_tmp/slice3b/validate_16.log',
  'python statement_eval.py --synthetic --producer deterministic,template,positional,auto,model --local-ai-config <fake cfg> --md _gate_tmp/slice3b/regression_report.md --json _gate_tmp/slice3b/regression_report.json|pass|exit 0; four-key bar.pass=true; model.evaluated=false, decisive=false, status=not_evaluated, pass=null, census 16/16; auto 14 attempted/397 rows/Ready 376/Unverified 18/Cannot post 3; deterministic baseline unchanged; model rows identical to auto 14/14; log _gate_tmp/slice3b/regression_run.log'
)

$artifacts = @(
  'file|_gate_tmp/slice3b/focused_model.log|model focused: 657 passed, exit 0',
  'file|_gate_tmp/slice3b/focused_2b1.log|2b-1 focused: 746 passed, exit 0',
  'file|_gate_tmp/slice3b/focused_2b2.log|2b-2 focused: 184 passed, exit 0',
  'file|_gate_tmp/slice3b/gate1.log|gate 1: 2173 passed, 35 skipped, 4 subtests, exit 0',
  'file|_gate_tmp/slice3b/gate2.log|gate 2: 569 passed, exit 0',
  'file|_gate_tmp/slice3b/dev_auto_row_source.log|3b test file: 96 passed (25 new + 71 existing), exit 0',
  'file|_gate_tmp/slice3b/app_path_16.log|16-document app-path regression test: 1 passed, exit 0',
  'file|_gate_tmp/slice3b/validate_16.log|--synthetic --validate-corpus: 16/16 ok, exit 0',
  'file|_gate_tmp/slice3b/regression_run.log|16-doc harness regression console: bar.pass=true; model.evaluated=false',
  'file|_gate_tmp/slice3b/regression_report.json|16-doc harness regression report',
  'file|_gate_tmp/slice3b/regression_report.md|16-doc harness regression markdown',
  'file|_gate_tmp/slice3b/harness_summary.txt|harness regression summary (bar/model/auto/deterministic/14-14)',
  'file|_gate_tmp/slice3b/cuj_map.md|CUJ 4-11 and acceptance map to test names',
  'file|_gate_tmp/slice3b/verification_summary.md|commands, counts, 16-doc outcomes, files changed, notes',
  'file|_gate_tmp/slice3b/scope_check.txt|scope/mtime check: only pdf_import.py, test/conftest.py, test/test_auto_row_source.py changed',
  'file|_gate_tmp/slice3b/status.txt|chronological exit codes',
  'file|_gate_tmp/slice3b/setup_fake_env.py|fake env helper outside the repo',
  'file|_gate_tmp/slice3b/run_focused_and_gates.ps1|commands run',
  'file|_gate_tmp/slice3b/submit_summary_short.txt|card summary text',
  'file|pdf_import.py|product wiring (PdfWorksheetThread model source/activity/close)',
  'file|test/test_auto_row_source.py|25 new 3b tests',
  'file|test/conftest.py|autouse config isolation fixture'
)

$cliArgs = @('task', 'submit', 't_q93ntajp', '--actor', 'impl-slice3b', '--acceptance-all', '--summary', $summary, '--url', 'http://127.0.0.1:4777')
foreach ($t in $tests) { $cliArgs += @('--test', $t) }
foreach ($a in $artifacts) { $cliArgs += @('--artifact', $a) }
& node $cli @cliArgs 2>&1 | Tee-Object -FilePath (Join-Path $out 'submit.log')
Write-Output "submit exit=$LASTEXITCODE"

