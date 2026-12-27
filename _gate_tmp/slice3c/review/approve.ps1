# Reviewer approval record for Local AI Slice 3c (card t_2cgitpao), actor rev-slice3.
$ErrorActionPreference = 'Continue'
$root = 'C:\Users\Jeremy\Project\CogniFinance_working'
$rev  = Join-Path $root '_gate_tmp\slice3c\review'
$log  = Join-Path $rev 'approve.log'
$kanban = 'C:\Users\Jeremy\Project\Kanban\bin\kanban.js'
Set-Location $root

$summary = 'Independent review of Slice 3c: APPROVE. c1-c6 verified against the design, both v2 reports and handoff #219; prompt fix confined to the owner-authorised worked example (v2 diff exact: DSSAB/IA + clarification + PROMPT_VERSION 2) plus version pins and one regression test; every recorded number matches the reports (4B 7/13 fail incl. ORACLE_MISMATCH; 9B 7/13 fail on memory 9135.3, MODEL_MEMORY x2/UNAVAILABLE x4; challenge feasibility FAIL both, real corpus DEFERRED not a pass, model stays off); independent runs 83 / 658 / 2174+35 skipped+4 subtests / 569 all exit 0, validate 6/6, 4B rerun reproduces checks and outcomes exactly (only latency/memory differ), 9B memory failure reproduces (peak 8926.4, 2 kills); scope = exactly the 8 declared files vs 3b-review baseline. Non-blocking notes L1-L4 in _gate_tmp/slice3c/review/review_report.md.'

$evidence = 'c1 Met: independent read-only verify_assets_review.py: load_local_model_config + verify_manifest_and_weights OK for qwen3.5-4b-q4_k_m and qwen3.5-9b-q4_k_m; independent SHA-256 00fe7986... (2,740,937,888 B) and 03b74727... (5,680,522,464 B) match manifests; Apache-2.0, commercial_ok true, context_tokens 32768; all paths outside repo; no weights in repo; on card #219. c2 Met: independent --synthetic-challenge --validate-corpus exit 0, 6 docs, digest 789d633a..., census 6/6 ok (review/rerun_validate_challenge.log); no real run; deferred D15 with >=1 no-shipped-template and >=1 scanned noted. c3 Met: both v2 reports prompt_version 2; 4B/9B evaluated true, decisive false, reason null, census 6/6, status fail/pass false, 7/13 each; all checks, latency, memory, value, reported, partial_geometry_docs and per-doc outcomes match docs (review/review_report.md s4). Independent 4B rerun: identical checks/outcomes; only latency/memory differ (max_chat 2.1987 vs 2.194, cold 7.3387 vs 8.5264, peak 7169.2 vs 7168.7). 9B rerun: same MODEL_MEMORY x2 / MODEL_UNAVAILABLE x4, memory fail reproduces (peak 8926.4 vs 9135.3, 2 kills, still over 8192). c4 Met: no decisive:true report anywhere; DEFERRED not a pass; model stays off; required composition recorded. c5 Met: docs/local_model.md:485-796 and docs/statement_corpus.md:408-481 and handoff #219 record challenge FAIL both, real corpus DEFERRED, next steps; no app enablement (no STATE_DIR/local_ai.json); only model_extract.py prompt fix + version pins/new test changed; design hash 7954596d...; no commit. c6 Met: no weights/real statement text in repo or reports; v1 reports/logs untouched and labelled historical; all numbers re-checked. Notes L1-L4 non-blocking.'

"summary chars: $($summary.Length)" | Out-File -FilePath $log -Encoding utf8
"evidence chars: $($evidence.Length)" | Out-File -Append -FilePath $log -Encoding utf8
if ($evidence.Length -gt 2000) { "EVIDENCE TOO LONG" | Out-File -Append -FilePath $log -Encoding utf8; exit 8 }

$tests = @(
  @('python statement_eval.py --synthetic-challenge --validate-corpus', 'pass', 'reviewer rerun exit 0; 6 documents, digest 789d633a..., census 6/6 ok; log _gate_tmp/slice3c/review/rerun_validate_challenge.log'),
  @('4B v2 challenge rerun: --synthetic-challenge --producer auto,model,model_only --local-ai-config local_ai_4b.json', 'pass', 'harness exit 0; evaluated=true, decisive=false, census 6/6, status=fail, pass=false; 7/13 checks, same failing checks; deterministic fields and outcomes identical to recorded challenge_4b_v2_report.json; only latency/memory differ (max_chat 2.1987 vs 2.194, cold 7.3387 vs 8.5264, peak 7169.2 vs 7168.7, 0 kills); report _gate_tmp/slice3c/review/rerun_4b_v2_report.json'),
  @('9B v2 challenge rerun: --synthetic-challenge --producer auto,model,model_only --local-ai-config local_ai_9b.json', 'pass', 'harness exit 0; evaluated=true, decisive=false, census 6/6, status=fail, pass=false; 7/13 checks; MODEL_MEMORY x2 then MODEL_UNAVAILABLE x4 (model and model_only), auto all LAYOUT_UNRESOLVED; memory check FAIL reproduces: peak_total_mb 8926.4 vs recorded 9135.3, 2 kills, both over 8192; cold 9.7023 vs 9.542; report _gate_tmp/slice3c/review/rerun_9b_v2_report.json'),
  @('pytest test/test_model_extract.py -q', 'pass', '83 passed, 1 warning in 3.02s, exit 0; log _gate_tmp/slice3c/review/test_model_extract.log; new regression test alone 1 passed, exit 0 (review/new_regression_test.log)'),
  @('model focused (10 files)', 'pass', '658 passed, 45 warnings in 313.38s, exit 0; log _gate_tmp/slice3c/review/focused_model.log'),
  @('gate 1: pytest test -q --ignore=test/ui', 'pass', '2174 passed, 35 skipped, 381 warnings, 4 subtests passed in 527.14s, exit 0; log _gate_tmp/slice3c/review/gate1.log'),
  @('gate 2: pytest test/ui -q', 'pass', '569 passed, 3 warnings in 377.00s, exit 0; log _gate_tmp/slice3c/review/gate2.log')
)
$testArgs = @()
foreach ($t in $tests) { $testArgs += @('--test', ("{0}|{1}|{2}" -f $t[0], $t[1], $t[2])) }

$artifacts = @(
  @('file', '_gate_tmp/slice3c/review/review_report.md', 'independent review report: verdict APPROVE, per-criterion evidence c1-c6, findings L1-L4'),
  @('file', '_gate_tmp/slice3c/review/compare_4b_recorded_vs_rerun.txt', 'recorded vs rerun 4B model block/producers diff: deterministic fields identical, only latency/memory differ'),
  @('file', '_gate_tmp/slice3c/review/compare_9b_recorded_vs_rerun.txt', 'recorded vs rerun 9B diff: outcomes identical, memory failure reproduces'),
  @('file', '_gate_tmp/slice3c/review/assets_check_review.log', 'independent read-only asset check: both configs load, manifest/weights verify, sha/size/licence/context OK'),
  @('file', '_gate_tmp/slice3c/review/rerun_4b_v2_report.json', 'reviewer rerun 4B v2 report'),
  @('file', '_gate_tmp/slice3c/review/rerun_9b_v2_report.json', 'reviewer rerun 9B v2 report'),
  @('file', '_gate_tmp/slice3c/review/rerun_validate_challenge.log', 'reviewer validate-corpus: 6/6 ok, exit 0'),
  @('file', '_gate_tmp/slice3c/review/gate1.log', 'reviewer gate 1: 2174 passed, 35 skipped, 4 subtests, exit 0'),
  @('file', '_gate_tmp/slice3c/review/gate2.log', 'reviewer gate 2: 569 passed, exit 0'),
  @('file', '_gate_tmp/slice3c/review/focused_model.log', 'reviewer model focused: 658 passed, exit 0'),
  @('file', '_gate_tmp/slice3c/review/scope_vs_3b_review.txt', 'independent scope check vs 3b-review baseline: exactly 8 declared files changed, 0 added, 0 removed')
)
$artArgs = @()
foreach ($a in $artifacts) { $artArgs += @('--artifact', ("{0}|{1}|{2}" -f $a[0], $a[1], $a[2])) }

$nodeArgs = @($kanban, 'task', 'approve', 't_2cgitpao', '--url', 'http://127.0.0.1:4777', '--actor', 'rev-slice3',
  '--summary', $summary, '--verification-all', '--evidence', $evidence) + $testArgs + $artArgs
& node @nodeArgs *>&1 | Tee-Object -FilePath $log -Append | Select-Object -Last 14
"APPROVE_EXIT=$LASTEXITCODE" | Tee-Object -FilePath $log -Append
