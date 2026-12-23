<#
.SYNOPSIS
    Build CogniFinance's Windows one-directory artifact, zip it, hash it.

.DESCRIPTION
    The reproducible Windows build entry point. It:
      1. regenerates packaging/windows_version_info.txt and CogniFinance.ico
         from config.APP_VERSION / icon.png (single sources of truth);
      2. clears build/ and the previous bundle;
      3. runs PyInstaller against packaging/cognifinance.spec with the
         production venv's Python (never the system Python);
      4. asserts the bundle contains the runtime assets the app opens by path;
      5. optionally runs packaging/tools/smoke_launch.ps1;
      6. writes dist/CogniFinance-<version>-win64.zip and dist/SHA256SUMS.txt.

    This script builds the PyInstaller bundle and portable ZIP. The GitHub
    Actions workflow compiles packaging/installer.iss into a setup executable.

.PARAMETER PythonExe
    Python to build with. Defaults to the production venv interpreter;
    CI passes its own python.

.PARAMETER SkipSmokeTest
    Skip the offscreen launch check (the build script itself never needs it;
    CI still runs it explicitly).

.PARAMETER SkipZip
    Leave the bundle unzipped (debug builds only).

.EXAMPLE
    pwsh -File packaging\build_windows.ps1
#>
# Compatible with Windows PowerShell 5.1 (the build machine has no pwsh);
# CI's windows-latest also has pwsh, where this script works unchanged.
[CmdletBinding()]
param(
    [string]$PythonExe = 'C:\Users\Jeremy\Project\.venv\Scripts\python.exe',
    [switch]$SkipSmokeTest,
    [switch]$SkipZip
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$RepoRoot = Split-Path -Parent $PSScriptRoot
$DistDir = Join-Path $RepoRoot 'dist'
$BuildDir = Join-Path $RepoRoot 'build'
$BundleDir = Join-Path $DistDir 'CogniFinance'
$SpecPath = Join-Path $RepoRoot 'packaging\cognifinance.spec'
$TestRunnerSpecPath = Join-Path $RepoRoot 'packaging\cognifinance_test_runner.spec'
$VerifyScript = Join-Path $RepoRoot 'packaging\tools\verify_dist.py'
$SmokeScript = Join-Path $RepoRoot 'packaging\tools\smoke_launch.ps1'

function Assert-UnderRepo([string]$Path, [string]$What) {
    $resolved = [System.IO.Path]::GetFullPath($Path)
    if (-not $resolved.StartsWith($RepoRoot, [System.StringComparison]::OrdinalIgnoreCase)) {
        throw "refusing to touch '$What' outside the repository: $resolved"
    }
    return $resolved
}

function Invoke-Native([string]$Exe, [string[]]$Arguments, [string]$What) {
    Write-Host "==> $What"
    Write-Host "    $Exe $($Arguments -join ' ')"
    & $Exe @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "$What failed with exit code $LASTEXITCODE"
    }
}

function Assert-File([string]$Path, [string]$What, [int]$MinBytes = 1) {
    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) {
        throw "missing $What`: $Path"
    }
    $length = (Get-Item -LiteralPath $Path).Length
    if ($length -lt $MinBytes) {
        throw "$What is suspiciously small ($length bytes): $Path"
    }
}

Write-Host ''
Write-Host 'CogniFinance - Windows one-directory build'
Write-Host "repository : $RepoRoot"
Write-Host "python     : $PythonExe"
Write-Host ''

# ---------------------------------------------------------------------------
# 0. Preconditions: production venv, correct packages.
# ---------------------------------------------------------------------------
Assert-File $PythonExe 'build interpreter'
Push-Location $RepoRoot
try {
    $pythonVersion = & $PythonExe -c "import sys; print(sys.version.split()[0])"
    if ($LASTEXITCODE -ne 0) { throw "could not query $PythonExe" }
    Write-Host "python version: $pythonVersion"
    foreach ($package in @('PyInstaller', 'PySide6', 'sqlcipher3', 'cogni_vault', 'PIL', 'qt_material')) {
        & $PythonExe -c "import $package" 2>$null
        if ($LASTEXITCODE -ne 0) {
            throw "the build interpreter is missing '$package'; use the production venv (C:\Users\Jeremy\Project\.venv)"
        }
    }
    Write-Host 'build dependencies: PyInstaller, PySide6, sqlcipher3, cogni_vault, Pillow, qt_material OK'

    # ------------------------------------------------------------------
    # 1. Derive version + generated build inputs from the app sources.
    # ------------------------------------------------------------------
    $configText = Get-Content -Raw (Join-Path $RepoRoot 'config.py')
    $versionMatch = [regex]::Match($configText, '(?m)^APP_VERSION\s*=\s*"([0-9]+\.[0-9]+\.[0-9]+)"')
    if (-not $versionMatch.Success) { throw 'APP_VERSION not found in config.py' }
    $Version = $versionMatch.Groups[1].Value
    Write-Host "product version: $Version"

    Invoke-Native $PythonExe @((Join-Path $RepoRoot 'packaging\tools\gen_version_info.py')) 'generate windows_version_info.txt'
    Invoke-Native $PythonExe @((Join-Path $RepoRoot 'packaging\tools\make_ico.py')) 'generate CogniFinance.ico'

    # ------------------------------------------------------------------
    # 2. Clean previous outputs (paths verified to be inside the repo).
    # ------------------------------------------------------------------
    foreach ($target in @($BuildDir, $BundleDir)) {
        $safe = Assert-UnderRepo $target 'build output'
        if (Test-Path -LiteralPath $safe) {
            Write-Host "==> removing previous output $safe"
            Remove-Item -LiteralPath $safe -Recurse -Force
        }
    }
    New-Item -ItemType Directory -Path $DistDir -Force | Out-Null

    # ------------------------------------------------------------------
    # 3. PyInstaller (the documented reproducible command).
    # ------------------------------------------------------------------
    $env:PYTHONHASHSEED = '0'
    if (-not $env:SOURCE_DATE_EPOCH) { $env:SOURCE_DATE_EPOCH = '1767225600' } # 2026-01-01T00:00:00Z
    $logPath = Join-Path $BuildDir 'pyinstaller-build.log'
    New-Item -ItemType Directory -Path $BuildDir -Force | Out-Null
    Write-Host '==> PyInstaller one-directory build'
    & $PythonExe -m PyInstaller --noconfirm --clean `
        --distpath $DistDir --workpath $BuildDir `
        --log-level INFO $SpecPath 2>&1 | Tee-Object -FilePath $logPath
    if ($LASTEXITCODE -ne 0) {
        throw "PyInstaller failed with exit code $LASTEXITCODE (log: $logPath)"
    }
    Write-Host "    build log: $logPath"

    # The GUI app is frozen with a windowed bootloader, so it cannot act as
    # ``python -m pytest``. Build a console sidecar with the tests and pytest
    # embedded for the scheduled integrity audits.
    $testRunnerWorkDir = Join-Path $BuildDir 'test-runner'
    Invoke-Native $PythonExe @(
        '-m', 'PyInstaller', '--noconfirm', '--clean',
        '--distpath', $BundleDir, '--workpath', $testRunnerWorkDir,
        '--log-level', 'INFO', $TestRunnerSpecPath
    ) 'build bundled integrity test runner'
    $testRunnerName = if ($env:OS -eq 'Windows_NT') {
        'CogniFinance-test-runner.exe'
    } else {
        'CogniFinance-test-runner'
    }
    $testRunnerPath = Join-Path $BundleDir $testRunnerName
    Assert-File $testRunnerPath 'bundled integrity test runner' 1000000
    Invoke-Native $testRunnerPath @('--self-check') 'verify bundled pytest and integrity tests'
    Invoke-Native $testRunnerPath @('--suite', 'weekly') 'run bundled weekly integrity tests'

    # ------------------------------------------------------------------
    # 4. Structural assertions (bundle contents).
    # ------------------------------------------------------------------
    $exePath = Join-Path $BundleDir 'CogniFinance.exe'
    Assert-File $exePath 'launcher' 1000000
    $info = (Get-Item -LiteralPath $exePath).VersionInfo
    if ($info.ProductVersion -ne $Version) {
        throw "PE ProductVersion is '$($info.ProductVersion)', expected '$Version'"
    }
    Write-Host "version resource: ProductVersion=$($info.ProductVersion) FileVersion=$($info.FileVersion)"
    Write-Host "launcher size    : $([math]::Round((Get-Item -LiteralPath $exePath).Length / 1MB, 2)) MB"

    Invoke-Native $PythonExe @($VerifyScript, '--dist', $BundleDir, '--version', $Version, '--no-zip') 'verify bundle contents'

    # ------------------------------------------------------------------
    # 5. Launch smoke test (offscreen, minimal PATH, isolated profile).
    # ------------------------------------------------------------------
    if (-not $SkipSmokeTest) {
        $hostExe = (Get-Process -Id $PID).Path
        Invoke-Native $hostExe @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', $SmokeScript, '-ExePath', $exePath) 'packaged launch smoke test'
    }

    if ($SkipZip) {
        Write-Host ''
        Write-Host 'bundle ready (zip skipped):'
        Write-Host "  $BundleDir"
        exit 0
    }

    # ------------------------------------------------------------------
    # 6. Zip + SHA256.
    # ------------------------------------------------------------------
    $zipName = "CogniFinance-$Version-win64.zip"
    $zipPath = Join-Path $DistDir $zipName
    $safeZip = Assert-UnderRepo $zipPath 'zip output'
    if (Test-Path -LiteralPath $safeZip) { Remove-Item -LiteralPath $safeZip -Force }
    Write-Host "==> zipping $BundleDir -> $safeZip"
    Compress-Archive -Path $BundleDir -DestinationPath $safeZip -CompressionLevel Optimal

    $hash = (Get-FileHash -LiteralPath $safeZip -Algorithm SHA256).Hash.ToLowerInvariant()
    $sumsPath = Assert-UnderRepo (Join-Path $DistDir 'SHA256SUMS.txt') 'checksum file'
    $lines = @()
    if (Test-Path -LiteralPath $sumsPath) {
        $lines = Get-Content -LiteralPath $sumsPath | Where-Object { $_ -and ($_.Trim() -ne '') -and -not ($_ -match [regex]::Escape($zipName)) }
    }
    $lines += "$hash  $zipName"
    Set-Content -LiteralPath $sumsPath -Value $lines -Encoding ascii

    Invoke-Native $PythonExe @($VerifyScript, '--dist', $BundleDir, '--version', $Version) 'verify bundle, zip and SHA256'

    $zipSize = (Get-Item -LiteralPath $safeZip).Length
    Write-Host ''
    Write-Host 'BUILD OK'
    Write-Host "  bundle : $BundleDir"
    Write-Host "  zip    : $safeZip ($([math]::Round($zipSize / 1MB, 2)) MB)"
    Write-Host "  sha256 : $hash"
    Write-Host "  sums   : $sumsPath"
    Write-Host ''
    Write-Host 'The GitHub Actions Windows installer workflow compiles packaging\installer.iss.'
}
finally {
    Pop-Location
}
