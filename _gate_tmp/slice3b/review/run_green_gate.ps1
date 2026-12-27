# Reviewer green-gate re-run after approval (card t_q93ntajp), actor rev-slice3.
# Runs both full gates on the current tree; logs only under _gate_tmp/slice3b/review/.
$ErrorActionPreference = 'Continue'
$root = 'C:\Users\Jeremy\Project\CogniFinance_working'
$rev  = Join-Path $root '_gate_tmp\slice3b\review'
$py   = 'C:\Users\Jeremy\Project\.venv\Scripts\python.exe'
Set-Location $root
$env:TMP = Join-Path $root '_gate_tmp\s1tmp'
$env:TEMP = $env:TMP
$env:PYTHONPATH = Join-Path $root '_gate_tmp\compat'
$env:QT_QPA_PLATFORM = 'offscreen'
$env:QT_API = 'pyside6'
$status = Join-Path $rev 'green_gate_status.txt'
"GREEN GATE START $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')" | Out-File -FilePath $status -Encoding utf8

& $py "_gate_tmp\slice3b\review\fingerprint_tree.py" (Join-Path $rev 'tree_fingerprint_before.txt') 2>&1 | Out-File -Append -FilePath $status -Encoding utf8

& $py -m pytest test -q --ignore=test/ui 2>&1 | Out-File -FilePath (Join-Path $rev 'gate1_green_gate.log') -Encoding utf8
$e1 = $LASTEXITCODE
"gate1_green_gate exit=$e1 end=$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')" | Out-File -Append -FilePath $status -Encoding utf8

& $py -m pytest test/ui -q 2>&1 | Out-File -FilePath (Join-Path $rev 'gate2_green_gate.log') -Encoding utf8
$e2 = $LASTEXITCODE
"gate2_green_gate exit=$e2 end=$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')" | Out-File -Append -FilePath $status -Encoding utf8

& $py "_gate_tmp\slice3b\review\fingerprint_tree.py" (Join-Path $rev 'tree_fingerprint_after.txt') 2>&1 | Out-File -Append -FilePath $status -Encoding utf8
"GREEN GATE DONE gate1=$e1 gate2=$e2 end=$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')" | Out-File -Append -FilePath $status -Encoding utf8
