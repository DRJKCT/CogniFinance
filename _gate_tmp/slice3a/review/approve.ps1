$ErrorActionPreference = 'Stop'
$kanban = 'C:\Users\Jeremy\Project\Kanban\bin\kanban.js'
$rev = 'C:\Users\Jeremy\Project\CogniFinance_working\_gate_tmp\slice3a\review'

$summary = @'
Independent review approved: c1-c10 verified against the real code and the resolved design; all checks re-run by rev-slice3 and green. No blocking defect or contract violation found; non-blocking observations O1-O8 are in _gate_tmp/slice3a/review/review_report.md. Model focused 632 passed, 2b-1 focused 721, 2b-2 focused 159, gate1 2148 passed/35 skipped/4 subtests, gate2 569 passed - all exit 0. --validate-corpus: 16/16 ok and 6/6 ok. Independent fake-runtime challenge run: evaluated=true, decisive=false, status=pass, pass=true, reason=null, census 6/6, value 5/5/5/5/0, 26/26 correct, Ready 12 / Unverified 14 / Cannot post 0, 13/13 checks, bar.pass=null with the challenge reason, auto abstains on all six, model_only 26/26 (doc 6 abstains). 16-doc regression: bar.pass=true (four-key), model.evaluated=false, decisive=false, status=not_evaluated, pass=null, census 16/16, baseline unchanged; model rows identical to auto on the 14 auto-resolved docs. Declared notes (TMP workaround, empty stray dirs, CR/DR nuance, model_only not on 16-doc) checked and acceptable; see report sections 6-8.
'@

$evidence = @'
c1 PROJECT_ROOT=APP_ROOT; inside_project resolves both sides, root=harness PROJECT_ROOT; LOCAL_AI_CONFIG_PATH; positional wrappers in __all__, read_document_lines words unchanged, parse_amount_with_marker tuple, cr_dr_marker; extract_statement/sign loop intact; AutoRowSource step4+close. c2 six MODEL_* messages only in model_runtime; defaults 150/60000/4096/90/300/8192/true; constants 0/0.2/0.2; context bound 24096; streamed sha; commercial_ok; in-repo config None+log vs weights/manifest MODEL_UNAVAILABLE. c3 http.client 127.0.0.1 only; probe accepted->kill/UNAVAILABLE, refused pass; Job KILL_ON_JOB_CLOSE+JOB_MEMORY=ceiling; 0.2s sampler/peak_total; 300s timer; cancel; restart; JSON fallback; 400/413->UNRESOLVED; non-Windows seam. c4 pre-send caps, base-26, line[words], digit/JSON retry then OUTPUT, per-entry ROW_INVALID, first-wins, span/conts/CR-DR, A-run, date rules, census no title clause, NO_TEXT_LAYER. c5 ModelRowSource/build_model_row_source only in row_source, lazy import, not-configured msg, mapping, last_diagnostics, two-start disable, close, import order. c6 odd_headers/_LAYOUTS, aliases; 16-doc digest 36c40f7e..cf12, 16/16; challenge 6 docs/26 rows/1 abstain, 6/6; auto abstains all six. c7 default geometry only; exit 3/2; cached source, sequential, try/finally close; per-doc count+skipped; bar override+reason; D13 block; 16-doc 4-key bar true. c8 fake modes; challenge 26/26, Ready12/Unverified14/CannotPost0, census6/6, value5/5/5/5/0, 13/13; failing modes digit/malformed/sloppy/omitted/wrong amount/slow/hog/crash/over-cap/census/inconclusive; 16-doc model.evaluated false; log privacy; sign-loop equivalence; two-profile ids. c9 reruns 632/721/159/2148/569 exit 0; validate 16/16 & 6/6; docs+Changelog updated; no commit. c10 mtime set=declared files; pdf_import/worksheet/dialog/manager/run-log/parser_integration/import_rules/templates/requirements/packaging/docs-designs untouched; no new dep; no real run. Report: _gate_tmp/slice3a/review/review_report.md
'@

$tests = @(
  @{ c = 'model focused (10 files)'; o = '632 passed, 37 warnings, 304.23s, exit 0 (reviewer rerun)' },
  @{ c = '2b-1 focused (11 files)'; o = '721 passed, 40 warnings, 192.12s, exit 0 (reviewer rerun)' },
  @{ c = '2b-2 focused (5 files)'; o = '159 passed, 20 warnings, 19.04s, exit 0 (reviewer rerun)' },
  @{ c = 'gate1 pytest test -q --ignore=test/ui'; o = '2148 passed, 35 skipped, 4 subtests passed, 373 warnings, 528.25s, exit 0 (reviewer rerun)' },
  @{ c = 'gate2 pytest test/ui -q'; o = '569 passed, 3 warnings, 405.44s, exit 0 (reviewer rerun)' },
  @{ c = 'validate 16/16'; o = '--synthetic --validate-corpus exit 0; digest 36c40f7e8409e44e04c6e49f35ff7953e6a8357688167c41e178c2c2fc4fcf12; census 16/16 ok' },
  @{ c = 'validate 6/6'; o = '--synthetic-challenge --validate-corpus exit 0; digest 789d633ac00866b1f8e3141d42bbdc271b30dce50a8e3072c7559bd9f954b9b4; census 6/6 ok' },
  @{ c = 'challenge run'; o = 'exit 0; evaluated=true decisive=false status=pass pass=true reason=null census 6/6 value 5/5/5/5/0 26/26 Ready12/Unverified14/CannotPost0 13/13 checks bar.pass=null+challenge reason; auto abstains 6/6; model_only 26/26 (doc 6 abstains)' },
  @{ c = 'regression run'; o = 'exit 0; bar.pass=true four-key; model.evaluated=false decisive=false status=not_evaluated pass=null census 16/16; baseline unchanged; model rows identical to auto on 14 auto-resolved docs' }
)

Write-Output "summary length: $($summary.Length) (max 4000)"
Write-Output "evidence length: $($evidence.Length) (max 2000)"
if ($summary.Length -gt 4000 -or $evidence.Length -gt 2000) { throw 'length limit exceeded' }

$cliArgs = @('task', 'approve', 't_9g1hv787', '--actor', 'rev-slice3', '--summary', $summary, '--verification-all', '--evidence', $evidence)
foreach ($t in $tests) { $cliArgs += @('--test', "$($t.c)|pass|$($t.o)") }
$cliArgs += @('--artifact', 'file|_gate_tmp/slice3a/review/review_report.md|independent review report (per-criterion c1-c10, findings, notes)')
$cliArgs += @('--artifact', 'file|_gate_tmp/slice3a/review/challenge_report.json|independent fake challenge report')
$cliArgs += @('--artifact', 'file|_gate_tmp/slice3a/review/regression_report.json|independent 16-doc regression report')
$cliArgs += @('--artifact', 'file|_gate_tmp/slice3a/review/gate1.log|independent gate1 log')
$cliArgs += @('--artifact', 'file|_gate_tmp/slice3a/review/gate2.log|independent gate2 log')

& node $kanban @cliArgs 2>&1 | Tee-Object -FilePath (Join-Path $rev 'approve.log')
Write-Output "approve exit=$LASTEXITCODE"
