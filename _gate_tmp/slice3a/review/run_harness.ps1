$ErrorActionPreference = 'Continue'
$root = 'C:\Users\Jeremy\Project\CogniFinance_working'
$rev  = Join-Path $root '_gate_tmp\slice3a\review'
$py   = 'C:\Users\Jeremy\Project\.venv\Scripts\python.exe'
Set-Location $root
$env:PYTHONPATH = Join-Path $root '_gate_tmp\compat'
$status = Join-Path $rev 'harness_status.txt'
"START harness $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')" | Out-File -FilePath $status -Encoding utf8

# 1) fake env in the DSH sandbox temp dir OUTSIDE the repo.  The inherited
# TMP/TEMP (C:\Users\Jeremy\AppData\Local\Temp\dsh-*) is writable and outside
# the project root; unsetting it would make tempfile.gettempdir() fall back to
# the cwd (the repository), so it is left inherited for this step only.
$cfgOut = & $py "_gate_tmp\slice3a\setup_fake_env.py" 2>&1
$cfg = ($cfgOut | Select-Object -Last 1).ToString().Trim()
"fake cfg: $cfg" | Out-File -Append -FilePath $status -Encoding utf8
if (-not (Test-Path $cfg)) { "SETUP FAILED: $cfgOut" | Out-File -Append -FilePath $status -Encoding utf8; exit 9 }

# 2) harness runs; TMP/TEMP inside the repo so mkdtemp works under the sandbox
$env:TMP = Join-Path $root '_gate_tmp\s1tmp'
$env:TEMP = $env:TMP

& $py statement_eval.py --synthetic --validate-corpus 2>&1 | Out-File -FilePath (Join-Path $rev 'validate_16.log') -Encoding utf8
"validate_16 exit=$LASTEXITCODE" | Out-File -Append -FilePath $status -Encoding utf8

& $py statement_eval.py --synthetic-challenge --validate-corpus 2>&1 | Out-File -FilePath (Join-Path $rev 'validate_challenge.log') -Encoding utf8
"validate_challenge exit=$LASTEXITCODE" | Out-File -Append -FilePath $status -Encoding utf8

& $py statement_eval.py --synthetic-challenge --producer auto,model,model_only --local-ai-config $cfg --md (Join-Path $rev 'challenge_report.md') --json (Join-Path $rev 'challenge_report.json') 2>&1 | Out-File -FilePath (Join-Path $rev 'challenge_run.log') -Encoding utf8
"challenge_run exit=$LASTEXITCODE" | Out-File -Append -FilePath $status -Encoding utf8

& $py statement_eval.py --synthetic --producer deterministic,template,positional,auto,model --local-ai-config $cfg --md (Join-Path $rev 'regression_report.md') --json (Join-Path $rev 'regression_report.json') 2>&1 | Out-File -FilePath (Join-Path $rev 'regression_run.log') -Encoding utf8
"regression_run exit=$LASTEXITCODE" | Out-File -Append -FilePath $status -Encoding utf8
"ALL DONE $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')" | Out-File -Append -FilePath $status -Encoding utf8
