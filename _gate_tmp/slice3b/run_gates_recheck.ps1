$ErrorActionPreference = 'Continue'
$root = 'C:\Users\Jeremy\Project\CogniFinance_working'
$out  = Join-Path $root '_gate_tmp\slice3b'
$py   = 'C:\Users\Jeremy\Project\.venv\Scripts\python.exe'
Set-Location $root
$env:TMP = Join-Path $root '_gate_tmp\s1tmp'
$env:TEMP = $env:TMP
$env:PYTHONPATH = Join-Path $root '_gate_tmp\compat'
$env:QT_QPA_PLATFORM = 'offscreen'
$env:QT_API = 'pyside6'

$status = Join-Path $out 'status.txt'
"RECHECK START $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')" | Out-File -Append -FilePath $status -Encoding utf8

& $py -m pytest test -q --ignore=test/ui 2>&1 | Out-File -FilePath (Join-Path $out 'gate1_recheck.log') -Encoding utf8
$e1 = $LASTEXITCODE
"gate1_recheck exit=$e1 end=$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')" | Out-File -Append -FilePath $status -Encoding utf8

& $py -m pytest test/ui -q 2>&1 | Out-File -FilePath (Join-Path $out 'gate2_recheck.log') -Encoding utf8
$e2 = $LASTEXITCODE
"gate2_recheck exit=$e2 end=$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')" | Out-File -Append -FilePath $status -Encoding utf8

"RECHECK DONE gate1=$e1 gate2=$e2 end=$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')" | Out-File -Append -FilePath $status -Encoding utf8
