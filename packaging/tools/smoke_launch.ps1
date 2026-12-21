<#
.SYNOPSIS
    Launch the packaged CogniFinance.exe offscreen and prove it started.

.DESCRIPTION
    The launch evidence for the Windows artifact, reproducible by anyone:

      * runs dist/CogniFinance/CogniFinance.exe with QT_QPA_PLATFORM=offscreen;
      * gives it a minimal PATH (System32 only, no Python) and clears
        PYTHONHOME/PYTHONPATH/VIRTUAL_ENV, so a dependency on the system or
        virtualenv interpreter would make the launch fail;
      * points COGNIFINANCE_BASE_DIR at a throwaway profile under dist/_smoke,
        so the developer's real ~/CogniSuite data is never touched;
      * sets COGNIFINANCE_PACKAGING_SMOKE_LOG so the opt-in runtime hook
        (packaging/hooks/rthook_smoke.py) records frozen-environment facts and
        per-module import results inside the packaged process;
      * waits, then asserts the process is still alive (no immediate crash),
        that main() created its directories, and that the import probe passed;
      * records stdout/stderr, terminates the process tree, and writes
        dist/_smoke/evidence.txt.

    This script does not build anything and does not modify app code.

.EXAMPLE
    pwsh -File packaging\tools\smoke_launch.ps1 -ExePath dist\CogniFinance\CogniFinance.exe
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$ExePath,
    [int]$WaitSeconds = 8
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$resolvedExe = (Resolve-Path -LiteralPath $ExePath).Path
$bundleDir = Split-Path -Parent $resolvedExe
$distDir = Split-Path -Parent $bundleDir
$smokeRoot = Join-Path $distDir '_smoke'
$profileDir = Join-Path $smokeRoot 'profile'
$logPath = Join-Path $smokeRoot 'smoke.log'
$stdoutPath = Join-Path $smokeRoot 'stdout.txt'
$stderrPath = Join-Path $smokeRoot 'stderr.txt'
$evidencePath = Join-Path $smokeRoot 'evidence.txt'

if (-not (Test-Path -LiteralPath $resolvedExe -PathType Leaf)) {
    throw "packaged launcher not found: $resolvedExe"
}
if (Test-Path -LiteralPath $smokeRoot) { Remove-Item -LiteralPath $smokeRoot -Recurse -Force }
New-Item -ItemType Directory -Path $profileDir -Force | Out-Null

$failures = New-Object System.Collections.Generic.List[string]
$notes = New-Object System.Collections.Generic.List[string]

function Add-Note([string]$Text) {
    Write-Host $Text
    $notes.Add($Text)
}
function Add-Failure([string]$Text) {
    Write-Host "FAIL  $Text"
    $failures.Add($Text)
}
function Stop-ProcessTree([int]$ProcessId) {
    $children = @(Get-CimInstance Win32_Process -Filter "ParentProcessId=$ProcessId" -ErrorAction SilentlyContinue)
    foreach ($child in $children) { Stop-ProcessTree -ProcessId ([int]$child.ProcessId) }
    Stop-Process -Id $ProcessId -Force -ErrorAction SilentlyContinue
}

Write-Host ''
Write-Host 'CogniFinance - packaged launch smoke test'
Write-Host "  exe     : $resolvedExe"
Write-Host "  profile : $profileDir"
Write-Host ''

# ---------------------------------------------------------------------------
# Minimal environment: no Python on PATH, no inherited interpreter settings.
# ---------------------------------------------------------------------------
$savedPath = $env:PATH
$env:PATH = "$env:SystemRoot\System32;$env:SystemRoot"
$env:QT_QPA_PLATFORM = 'offscreen'
$env:COGNIFINANCE_BASE_DIR = $profileDir
$env:COGNIFINANCE_PACKAGING_SMOKE_LOG = $logPath
foreach ($name in @('PYTHONHOME', 'PYTHONPATH', 'VIRTUAL_ENV', 'PYTHONSTARTUP')) {
    Remove-Item -LiteralPath "Env:$name" -ErrorAction SilentlyContinue
}

$systemPython = Get-Command python -ErrorAction SilentlyContinue
if ($null -ne $systemPython) {
    Add-Failure "system python is still on PATH ($($systemPython.Source)); the launch would not prove independence"
} else {
    Add-Note 'environment  : PATH contains no python; PYTHONHOME/PYTHONPATH/VIRTUAL_ENV cleared'
}
Add-Note "environment  : QT_QPA_PLATFORM=offscreen, COGNIFINANCE_BASE_DIR=$profileDir"

# ---------------------------------------------------------------------------
# Launch, wait, inspect.
# ---------------------------------------------------------------------------
$started = Get-Date
$process = Start-Process -FilePath $resolvedExe -WorkingDirectory $bundleDir `
    -RedirectStandardOutput $stdoutPath -RedirectStandardError $stderrPath `
    -WindowStyle Hidden -PassThru
Add-Note "launch       : started pid $($process.Id) at $($started.ToString('o'))"

$alive = $false
$elapsed = 0
for ($second = 1; $second -le $WaitSeconds; $second++) {
    Start-Sleep -Seconds 1
    $process.Refresh()
    if ($process.HasExited) {
        $elapsed = $second
        break
    }
    $elapsed = $second
}
$process.Refresh()
$alive = -not $process.HasExited

if ($alive) {
    Add-Note "alive        : process still running after $elapsed s (no immediate crash)"
} else {
    Add-Failure "process exited after $elapsed s with exit code $($process.ExitCode)"
}

# main() runs ensure_directories() before Qt starts; these prove app code ran.
$expectedDirs = @('BudgetData', 'BackupData', 'SystemState', 'TaxTemplates', '.SecurityBackup')
$created = @()
foreach ($dirName in $expectedDirs) {
    if (Test-Path -LiteralPath (Join-Path $profileDir $dirName)) { $created += $dirName }
}
if ($created.Count -eq $expectedDirs.Count) {
    Add-Note "startup      : main() created the profile directories: $($created -join ', ')"
} else {
    Add-Failure "main() directory bootstrap incomplete: created [$($created -join ', ')] of [$($expectedDirs -join ', ')]"
}

# The opt-in runtime hook records the frozen environment and import probe.
$logText = if (Test-Path -LiteralPath $logPath) { Get-Content -Raw -LiteralPath $logPath } else { '' }
if ($logText -match 'smoke hook\s*: armed') {
    Add-Note 'hook         : runtime hook armed inside the packaged process'
} else {
    Add-Failure 'runtime hook marker missing from smoke log (packaged process did not reach the hook)'
}
$okImports = @([regex]::Matches($logText, '(?m)^import OK\s+:\s+(.+)$') | ForEach-Object { $_.Groups[1].Value.Trim() })
$failedImports = @([regex]::Matches($logText, '(?m)^import FAILED\s+:\s+(.+)$') | ForEach-Object { $_.Groups[1].Value.Trim() })
Add-Note "imports      : $($okImports.Count) OK, $($failedImports.Count) failed"
if ($failedImports.Count -gt 0) {
    Add-Failure "modules failed to import in the frozen process: $($failedImports -join ', ')"
}
foreach ($required in @('sqlcipher3.dbapi2', 'cogni_vault', 'PySide6.QtWidgets', 'matplotlib.backends.backend_qtagg', 'ui_main')) {
    if ($okImports -contains $required) {
        Add-Note "import OK    : $required"
    } else {
        Add-Failure "required module was not confirmed importable: $required"
    }
}
if ($logText -match 'UNHANDLED EXCEPTION') {
    Add-Failure 'the packaged process logged an unhandled exception'
}

# ---------------------------------------------------------------------------
# Terminate and preserve evidence.
# ---------------------------------------------------------------------------
if (-not $process.HasExited) {
    $tree = @(Get-CimInstance Win32_Process -Filter "ParentProcessId=$($process.Id)" -ErrorAction SilentlyContinue)
    Add-Note "children     : $($tree.Count) child process(es) before termination"
    Stop-ProcessTree -ProcessId $process.Id
    $process.WaitForExit(5000) | Out-Null
    Add-Note 'terminate    : process tree terminated after the check window'
} else {
    Add-Note 'terminate    : process had already exited'
}

foreach ($path in @($stdoutPath, $stderrPath, $logPath)) {
    if ((Test-Path -LiteralPath $path) -and ((Get-Item -LiteralPath $path).Length -gt 0)) {
        Add-Note "captured     : $path ($((Get-Item -LiteralPath $path).Length) bytes)"
    } elseif (Test-Path -LiteralPath $path) {
        Add-Note "captured     : $path (empty - windowed GUI build has no console stdout)"
    }
}

$env:PATH = $savedPath

$verdict = if ($failures.Count -eq 0) { 'PASS' } else { 'FAIL' }
$summary = @()
$summary += "CogniFinance packaged launch smoke test: $verdict"
$summary += "exe: $resolvedExe"
$summary += "wait: $WaitSeconds s; alive at check: $alive; exit code: $(if ($process.HasExited) { $process.ExitCode } else { 'n/a (terminated)' })"
$summary += ''
$summary += $notes
$summary += ''
foreach ($failure in $failures) { $summary += "FAILURE: $failure" }
Set-Content -LiteralPath $evidencePath -Value $summary -Encoding utf8

Write-Host ''
if ($failures.Count -eq 0) {
    Write-Host "SMOKE PASS - evidence: $evidencePath"
    exit 0
}
Write-Host "SMOKE FAIL - $($failures.Count) failure(s); evidence: $evidencePath"
foreach ($path in @($stderrPath, $logPath)) {
    if ((Test-Path -LiteralPath $path) -and ((Get-Item -LiteralPath $path).Length -gt 0)) {
        Write-Host "--- tail $(Split-Path -Leaf $path) ---"
        Get-Content -LiteralPath $path -Tail 40
    }
}
exit 1
