<#
.SYNOPSIS
    Builds the one-file FOTP_Logger.exe and copies it to the shared deploy folder.

.DESCRIPTION
    1. Runs PyInstaller on fotp_logger.spec using the project's .venv interpreter
       -> dist\FOTP_Logger.exe (one-file build; see fotp_logger.spec for why
       one-file only).
    2. Copies dist\FOTP_Logger.exe to $DeployDir, overwriting any existing copy,
       and checks that the copied file has the same size.

    Stops on the first error. The copy fails if FOTP_Logger.exe is currently
    running from the deploy folder (Windows locks running executables) - close
    it and re-run with -SkipBuild to retry only the copy.

    The .venv must exist. Create it once with:
        py -3.13 -m venv .venv
        .venv\Scripts\python.exe -m pip install -r requirements-dev.txt

.PARAMETER DeployDir
    Destination folder for the copy. Created if it does not exist.

.PARAMETER SkipBuild
    Skip PyInstaller and only copy the existing dist\FOTP_Logger.exe.

.PARAMETER SkipCopy
    Build only; do not copy to DeployDir.

.EXAMPLE
    .\build.ps1
    .\build.ps1 -SkipCopy
    .\build.ps1 -SkipBuild
#>
param(
    [string]$DeployDir = 'O:\Permanent\Fischer_J\Software\FOTP_Logger',
    [switch]$SkipBuild,
    [switch]$SkipCopy
)

$ErrorActionPreference = 'Stop'
$ProjectDir = $PSScriptRoot
$Python     = Join-Path $ProjectDir '.venv\Scripts\python.exe'
$SpecFile   = Join-Path $ProjectDir 'fotp_logger.spec'
$ExePath    = Join-Path $ProjectDir 'dist\FOTP_Logger.exe'

if (-not $SkipBuild) {
    if (-not (Test-Path $Python)) {
        throw ("Python venv not found at $Python. Create it first:`n" +
               "    py -3.13 -m venv .venv`n" +
               "    .venv\Scripts\python.exe -m pip install -r requirements-dev.txt")
    }

    Write-Host "Building FOTP_Logger.exe with PyInstaller..." -ForegroundColor Cyan
    Push-Location $ProjectDir
    # PyInstaller logs INFO lines to stderr. Windows PowerShell 5.1 turns
    # redirected native stderr into error records, which 'Stop' would make
    # fatal on the first log line; success is judged by the exit code instead.
    $ErrorActionPreference = 'Continue'
    try {
        & $Python -m PyInstaller $SpecFile --noconfirm
        if ($LASTEXITCODE -ne 0) {
            throw "PyInstaller failed with exit code $LASTEXITCODE."
        }
    }
    finally {
        $ErrorActionPreference = 'Stop'
        Pop-Location
    }
}

if (-not (Test-Path $ExePath)) {
    throw "Build output not found: $ExePath (run without -SkipBuild to build it)."
}

$exe = Get-Item $ExePath
Write-Host ("Built: {0} ({1:N1} MB, {2})" -f $exe.FullName, ($exe.Length / 1MB), $exe.LastWriteTime) -ForegroundColor Green

if (-not $SkipCopy) {
    if (-not (Test-Path $DeployDir)) {
        New-Item -ItemType Directory -Path $DeployDir -Force | Out-Null
    }

    $target = Join-Path $DeployDir 'FOTP_Logger.exe'
    Write-Host "Copying to $target (overwriting)..." -ForegroundColor Cyan
    try {
        Copy-Item -Path $ExePath -Destination $target -Force
    }
    catch {
        throw "Copy failed - is FOTP_Logger.exe running from ${DeployDir}? Close it and re-run with -SkipBuild. ($($_.Exception.Message))"
    }

    $copied = Get-Item $target
    if ($copied.Length -ne $exe.Length) {
        throw "Size mismatch after copy: $($copied.Length) vs $($exe.Length) bytes."
    }
    Write-Host ("Deployed: {0} ({1:N1} MB, sizes match)" -f $target, ($copied.Length / 1MB)) -ForegroundColor Green
}
