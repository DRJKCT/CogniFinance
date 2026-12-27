# Independent reviewer harness runs (rev-slice3) for Slice 3b card t_q93ntajp.
# Fake env and harness auto temp dir live outside the repo (inherited DSH temp).
$ErrorActionPreference = 'Continue'
$root = 'C:\Users\Jeremy\Project\CogniFinance_working'
$rev  = Join-Path $root '_gate_tmp\slice3b\review'
$py   = 'C:\Users\Jeremy\Project\.venv\Scripts\python.exe'
Set-Location $root
$env:PYTHONPATH = Join-Path $root '_gate_tmp\compat'
# Inherited TMP/TEMP is the DSH sandbox temp, outside the repo and writable.
"TMP=$env:TMP" | Out-File -FilePath (Join-Path $rev 'harness_env.txt') -Encoding utf8
$status = Join-Path $rev 'harness_status.txt'
"START harness $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')" | Out-File -FilePath $status -Encoding utf8

$cfgOut = & $py "_gate_tmp\slice3b\review\setup_my_fake_env.py" 2>&1
$cfg = ($cfgOut | Select-Object -Last 1).ToString().Trim()
"fake cfg: $cfg" | Out-File -Append -FilePath $status -Encoding utf8
if (-not (Test-Path $cfg)) { "SETUP FAILED: $cfgOut" | Out-File -Append -FilePath $status -Encoding utf8; exit 9 }
"fake cfg inside repo? $($cfg.StartsWith($root))" | Out-File -Append -FilePath $status -Encoding utf8

& $py statement_eval.py --synthetic --validate-corpus 2>&1 | Out-File -FilePath (Join-Path $rev 'validate_16.log') -Encoding utf8
"validate_16 exit=$LASTEXITCODE" | Out-File -Append -FilePath $status -Encoding utf8

& $py statement_eval.py --synthetic --producer deterministic,template,positional,auto,model --local-ai-config $cfg --md (Join-Path $rev 'regression_report.md') --json (Join-Path $rev 'regression_report.json') 2>&1 | Out-File -FilePath (Join-Path $rev 'regression_run.log') -Encoding utf8
"regression_run exit=$LASTEXITCODE" | Out-File -Append -FilePath $status -Encoding utf8
"ALL DONE $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')" | Out-File -Append -FilePath $status -Encoding utf8
