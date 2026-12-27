$ErrorActionPreference = 'Continue'
$root = 'C:\Users\Jeremy\Project\CogniFinance_working'
$rev  = Join-Path $root '_gate_tmp\slice3a\review'
$py   = 'C:\Users\Jeremy\Project\.venv\Scripts\python.exe'
Set-Location $root
$env:TMP = Join-Path $root '_gate_tmp\s1tmp'
$env:TEMP = $env:TMP
$env:PYTHONPATH = Join-Path $root '_gate_tmp\compat'
$env:QT_QPA_PLATFORM = 'offscreen'
$env:QT_API = 'pyside6'

$stamp = Get-Date -Format 'yyyy-MM-dd HH:mm:ss'
"START gates $stamp" | Out-File -FilePath (Join-Path $rev 'gates_status.txt') -Encoding utf8
& $py -m pytest test -q --ignore=test/ui 2>&1 | Out-File -FilePath (Join-Path $rev 'gate1.log') -Encoding utf8
$e1 = $LASTEXITCODE
"gate1 exit=$e1 end=$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')" | Out-File -Append -FilePath (Join-Path $rev 'gates_status.txt') -Encoding utf8

& $py -m pytest test/ui -q 2>&1 | Out-File -FilePath (Join-Path $rev 'gate2.log') -Encoding utf8
$e2 = $LASTEXITCODE
"gate2 exit=$e2 end=$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')" | Out-File -Append -FilePath (Join-Path $rev 'gates_status.txt') -Encoding utf8
"ALL DONE gate1=$e1 gate2=$e2" | Out-File -Append -FilePath (Join-Path $rev 'gates_status.txt') -Encoding utf8
