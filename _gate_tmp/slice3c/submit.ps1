$ErrorActionPreference = 'Continue'
$root = 'C:\Users\Jeremy\Project\CogniFinance_working'
$cli = 'C:\Users\Jeremy\Project\Kanban\bin\kanban.js'
$out = Join-Path $root '_gate_tmp\slice3c'
Set-Location $root
$summary = Get-Content -Raw -Encoding UTF8 (Join-Path $out 'submit_summary.txt')

$tests = @(
  'python statement_eval.py --synthetic-challenge --validate-corpus|pass|exit 0; 6 documents, digest 789d633a..., census 6/6 ok; log _gate_tmp/slice3c/validate_challenge_v2.log (v1 tree: validate_challenge.log)',
  'python statement_eval.py --synthetic-challenge --producer auto,model,model_only --local-ai-config local_ai_4b.json (prompt v2)|pass|harness exit 0; model evaluated=true, decisive=false, census 6/6, status=fail, pass=false; 7/13 checks passed (failed silent_wrong_rows=4, row_accuracy=0.294, abstention_unexpected=2, shortfall=17/5, forbidden_codes=[ORACLE_MISMATCH], value=3/5); reports _gate_tmp/slice3c/challenge_4b_v2_report.json/.md; log challenge_4b_v2_run.log',
  'python statement_eval.py --synthetic-challenge --producer auto,model,model_only --local-ai-config local_ai_9b.json (prompt v2)|pass|harness exit 0; model evaluated=true, decisive=false, census 6/6, status=fail, pass=false; 7/13 checks passed (failed row_accuracy=null, abstention_unexpected=5, failed_expected_abstain=1, shortfall=26/6, memory peak_total_mb=9135.3>8192 kills=2, value=0/5); reports _gate_tmp/slice3c/challenge_9b_v2_report.json/.md; log challenge_9b_v2_run.log',
  'pytest test/test_model_extract.py -q|pass|83 passed, 1 warning, 2.30s, exit 0; log _gate_tmp/slice3c/test_model_extract_v2.log (new regression test red on v1 prompt: test_worked_example_red_v1.log)',
  'pytest model focused (10 files)|pass|658 passed, 45 warnings, 323.16s, exit 0; log _gate_tmp/slice3c/focused_model_v2.log',
  'pytest test -q --ignore=test/ui|pass|2174 passed, 35 skipped, 381 warnings, 4 subtests passed, 549.78s, exit 0; log _gate_tmp/slice3c/gate1_v2.log',
  'pytest test/ui -q|pass|569 passed, 3 warnings, 382.49s, exit 0; log _gate_tmp/slice3c/gate2_v2.log'
)

$artifacts = @(
  'file|_gate_tmp/slice3c/challenge_4b_v2_report.json|v2 official 4B challenge report (prompt_version 2; status fail)',
  'file|_gate_tmp/slice3c/challenge_4b_v2_report.md|v2 official 4B challenge report Markdown',
  'file|_gate_tmp/slice3c/challenge_4b_v2_run.log|v2 official 4B harness console log (exit 0)',
  'file|_gate_tmp/slice3c/challenge_9b_v2_report.json|v2 official 9B challenge report (prompt_version 2; status fail; memory)',
  'file|_gate_tmp/slice3c/challenge_9b_v2_report.md|v2 official 9B challenge report Markdown',
  'file|_gate_tmp/slice3c/challenge_9b_v2_run.log|v2 official 9B harness console log (exit 0)',
  'file|_gate_tmp/slice3c/challenge_4b_report.json|v1 historical 4B report (prompt worked-example defect, instrument invalid; unchanged)',
  'file|_gate_tmp/slice3c/challenge_4b_report.md|v1 historical 4B report Markdown (unchanged)',
  'file|_gate_tmp/slice3c/challenge_4b_run.log|v1 historical 4B console log (unchanged)',
  'file|_gate_tmp/slice3c/challenge_9b_report.json|v1 historical 9B report (memory ceiling; unchanged)',
  'file|_gate_tmp/slice3c/challenge_9b_report.md|v1 historical 9B report Markdown (unchanged)',
  'file|_gate_tmp/slice3c/challenge_9b_run.log|v1 historical 9B console log (unchanged)',
  'file|_gate_tmp/slice3c/validate_challenge_v2.log|census pre-screen on v2 tree: exit 0, census 6/6 ok',
  'file|_gate_tmp/slice3c/validate_challenge.log|census pre-screen on v1 tree: exit 0, census 6/6 ok',
  'file|_gate_tmp/slice3c/assets_check.log|read-only asset check: load + manifest/weights verification OK for both, sha/size match, licence/context OK',
  'file|_gate_tmp/slice3c/test_model_extract_v2.log|pytest test/test_model_extract.py: 83 passed, exit 0',
  'file|_gate_tmp/slice3c/test_worked_example_red_v1.log|new regression test on the v1 prompt: 1 failed (red)',
  'file|_gate_tmp/slice3c/focused_model_v2.log|model focused 10 files: 658 passed, exit 0',
  'file|_gate_tmp/slice3c/gate1_v2.log|gate 1: 2174 passed, 35 skipped, 4 subtests passed, exit 0',
  'file|_gate_tmp/slice3c/gate2_v2.log|gate 2: 569 passed, exit 0',
  'file|_gate_tmp/slice3c/prompt_v2_check.log|read-only check: SYSTEM_PROMPT worked example exact match to authorised text, digit-free, PROMPT_VERSION 2',
  'file|_gate_tmp/slice3c/v2_model_blocks.txt|v2 bar + full model blocks (4B, 9B) extracted from the reports',
  'file|_gate_tmp/slice3c/outcomes_v2_summary.txt|v2 per-document outcomes and producer summaries (4B, 9B)',
  'file|_gate_tmp/slice3c/challenge_v2_summary.txt|v2 report summaries (4B, 9B)',
  'file|_gate_tmp/slice3c/outcomes_summary.txt|v1 per-document outcomes and producer summaries (historical)',
  'file|_gate_tmp/slice3c/challenge_4b_summary.txt|v1 4B report summary (historical)',
  'file|_gate_tmp/slice3c/challenge_9b_summary.txt|v1 9B report summary (historical)',
  'file|_gate_tmp/slice3c/diag_variants_summary.txt|compliant 9B diagnostic variants summary (not recorded results)',
  'file|_gate_tmp/slice3c/diag/v2_4b.log|lead diagnostic: 4B with corrected example in-process (not a recorded result)',
  'file|_gate_tmp/slice3c/diag/v2_9b_diag.log|lead diagnostic: 9B with diagnostic-only 12288 MB ceiling (not a recorded result)',
  'file|_gate_tmp/slice3c/diag/variants/report_mmap_c32k.json|compliant diagnostic variant mmap/32k: peak_total_mb 8319.1, memory fail (not recorded)',
  'file|_gate_tmp/slice3c/diag/variants/report_mmap_c32k_kvq8.json|compliant diagnostic variant mmap/32k+KV q8: peak_total_mb 8529.7, memory fail (not recorded)',
  'file|_gate_tmp/slice3c/diag/variants/report_mmap_c24k.json|compliant diagnostic variant mmap/24k: peak_total_mb 8662.6, memory fail (not recorded)',
  'file|_gate_tmp/slice3c/diag/variants/report_none_c24k.json|compliant diagnostic variant none/24k: peak_total_mb 8840.8, memory fail (not recorded)',
  'file|_gate_tmp/slice3c/scope_check.txt|hash scope check vs baseline: 8 changed files only; no new root/docs/test files; no large model files in repo',
  'file|_gate_tmp/slice3c/docs_encoding_check.log|edited docs clean UTF-8, markers present, old pending text removed',
  'file|_gate_tmp/slice3c/status.txt|chronological exit codes / timestamps',
  'file|_gate_tmp/slice3c/submit_summary.txt|card summary text',
  'file|model_extract.py|prompt worked-example fix (roles DSSAB / IA + clarifying sentence) and PROMPT_VERSION 1 -> 2',
  'file|test/test_model_extract.py|three version assertions -> 2; new regression test test_system_prompt_worked_example_obeys_the_one_letter_per_word_rule',
  'file|test/test_statement_eval.py|pinned prompt_version expectation -> 2 (consequence of the version bump)',
  'file|test/test_statement_challenge.py|pinned prompt_version expectations -> 2 (consequence of the version bump)',
  'file|docs/local_model.md|Decision record (Slice 3c) rewritten for v2 + stale guide facts corrected',
  'file|docs/statement_corpus.md|Model decision record (Slice 3c) rewritten for v2',
  'file|Changelog.md|[Unreleased] Slice 3c real-model challenge paragraph',
  'file|docs/designs/local_model_extraction.md|lead-owned amendment: PROMPT_VERSION 2 in Component 2 + extended Review Record row (not edited by implementer)'
)

$missing = @()
foreach ($a in $artifacts) {
  $parts = $a -split '\|', 3
  if ($parts[0] -eq 'file' -and -not (Test-Path -LiteralPath (Join-Path $root $parts[1]))) { $missing += $parts[1] }
}
if ($missing.Count -gt 0) { Write-Output ('MISSING ARTIFACTS: ' + ($missing -join ', ')); exit 9 }

$cliArgs = @('task', 'submit', 't_2cgitpao', '--actor', 'impl-slice3c', '--acceptance-all', '--summary', $summary, '--url', 'http://127.0.0.1:4777')
foreach ($t in $tests) { $cliArgs += @('--test', $t) }
foreach ($a in $artifacts) { $cliArgs += @('--artifact', $a) }
& node $cli @cliArgs 2>&1 | Tee-Object -FilePath (Join-Path $out 'submit.log')
Write-Output "submit exit=$LASTEXITCODE"
