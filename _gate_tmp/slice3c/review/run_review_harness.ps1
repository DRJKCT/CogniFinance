# Independent reviewer harness re-runs (rev-slice3) for Slice 3c card t_2cgitpao.
# Reports/logs only under _gate_tmp/slice3c/review/. TMP/TEMP left as inherited (outside repo).
$ErrorActionPreference = 'Continue'
$root = 'C:\Users\Jeremy\Project\CogniFinance_working'
$rev  = Join-Path $root '_gate_tmp\slice3c\review'
$py   = 'C:\Users\Jeremy\Project\.venv\Scripts\python.exe'
Set-Location $root
$env:PYTHONPATH = Join-Path $root '_gate_tmp\compat'
$status = Join-Path $rev 'rerun_status.txt'
"TMP=$env:TMP TEMP=$env:TEMP PYTHONPATH=$env:PYTHONPATH" | Out-File -FilePath $status -Encoding utf8
"START validate $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')" | Out-File -Append -FilePath $status -Encoding utf8

& $py statement_eval.py --synthetic-challenge --validate-corpus 2>&1 | Out-File -FilePath (Join-Path $rev 'rerun_validate_challenge.log') -Encoding utf8
$ev = $LASTEXITCODE
"validate exit=$ev end=$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')" | Out-File -Append -FilePath $status -Encoding utf8

"START 4B $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')" | Out-File -Append -FilePath $status -Encoding utf8
& $py statement_eval.py --synthetic-challenge --producer auto,model,model_only --local-ai-config 'C:\Users\Jeremy\AI\local_model\local_ai_4b.json' --md (Join-Path $rev 'rerun_4b_v2_report.md') --json (Join-Path $rev 'rerun_4b_v2_report.json') 2>&1 | Out-File -FilePath (Join-Path $rev 'rerun_4b_v2_run.log') -Encoding utf8
$e4 = $LASTEXITCODE
"4B exit=$e4 end=$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')" | Out-File -Append -FilePath $status -Encoding utf8

"START 9B $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')" | Out-File -Append -FilePath $status -Encoding utf8
& $py statement_eval.py --synthetic-challenge --producer auto,model,model_only --local-ai-config 'C:\Users\Jeremy\AI\local_model\local_ai_9b.json' --md (Join-Path $rev 'rerun_9b_v2_report.md') --json (Join-Path $rev 'rerun_9b_v2_report.json') 2>&1 | Out-File -FilePath (Join-Path $rev 'rerun_9b_v2_run.log') -Encoding utf8
$e9 = $LASTEXITCODE
"9B exit=$e9 end=$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')" | Out-File -Append -FilePath $status -Encoding utf8

"ALL DONE validate=$ev 4B=$e4 9B=$e9 end=$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')" | Out-File -Append -FilePath $status -Encoding utf8
