<#
.SYNOPSIS
  First-time setup and updates for Advanced Web Search (Windows PowerShell).

.DESCRIPTION
  Installs the locked backend dependencies into .venv, builds the web UI and
  records the Python interpreter in ".awsearch_env" for .\start.ps1. Safe to run
  again, for example after `git pull`: it only redoes what is out of date.

  Windows blocks downloaded scripts by default. This runs it anyway, for this
  one time, without changing any setting:

    powershell -ExecutionPolicy Bypass -File .\setup.ps1

.PARAMETER Yes
  Ask nothing and use the recommended choices.

.PARAMETER Method
  uv     .venv managed by uv (default when uv is installed)
  venv   .venv made by your own Python (default otherwise)
  conda  a conda environment

.PARAMETER Python
  Python version for a new environment, for example 3.12.

.PARAMETER CondaEnv
  conda environment name (default: advanced-web-search).

.PARAMETER Models
  Also download the embedding + reranker models (~2-3 GB).

.PARAMETER NoUi
  Do not build the web UI.

.EXAMPLE
  .\setup.ps1 -Yes
#>
param(
    [Alias("y")][switch]$Yes,
    [ValidateSet("", "uv", "venv", "conda")][string]$Method = "",
    [string]$Python = "",
    [string]$CondaEnv = "",
    [switch]$Models,
    [switch]$NoUi
)

# This file must stay ASCII: Windows PowerShell 5.1 misreads UTF-8 without a BOM.
$ErrorActionPreference = "Stop"
# Exit codes are checked by Invoke-Native, the same way in PowerShell 5.1 and 7.
$PSNativeCommandUseErrorActionPreference = $false
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Definition
Set-Location $ScriptDir

$OnWindows = $env:OS -eq "Windows_NT"
$VenvPython = if ($OnWindows) { ".venv\Scripts\python.exe" } else { ".venv/bin/python" }
$WebIndex = Join-Path $ScriptDir "backend/advanced_web_search/web/index.html"
$MinNodeMajor = 20

function Stop-Setup([string]$Message) {
    Write-Host "ERROR: $Message" -ForegroundColor Red
    exit 1
}

# Run a native command and throw when it fails: "Stop" does not cover exit codes.
function Invoke-Native([string]$What, [scriptblock]$Command) {
    # With "Stop", PowerShell 5.1 can turn harmless stderr output into an error.
    $ErrorActionPreference = "Continue"
    $global:LASTEXITCODE = 0
    & $Command | Out-Host
    if ($LASTEXITCODE -ne 0) { throw "$What failed with exit code $LASTEXITCODE." }
}

# Run a native command quietly. Returns its output, or $null when it fails.
function Get-Native([scriptblock]$Command) {
    $ErrorActionPreference = "Continue"
    $global:LASTEXITCODE = 0
    try { $out = & $Command 2>$null } catch { return $null }
    if ($LASTEXITCODE -ne 0) { return $null }
    return ($out | Out-String).Trim()
}

function Test-Command([string]$Name) {
    return [bool](Get-Command $Name -CommandType Application -ErrorAction SilentlyContinue)
}

function Read-Answer([string]$Prompt, [string]$Default) {
    if ($Yes) { return $Default }
    $answer = Read-Host "$Prompt [$Default]"
    if ([string]::IsNullOrWhiteSpace($answer)) { return $Default }
    return $answer.Trim()
}

function Confirm-No([string]$Prompt) {
    if ($Yes) { return $false }
    return ((Read-Host "$Prompt [y/N]") -match '^(y|yes)$')
}

# --- Python version, from requires-python in pyproject.toml -------------------
$requires = Select-String -Path "pyproject.toml" -Pattern '^requires-python = ">=([0-9.]+),<([0-9.]+)"' |
    Select-Object -First 1
if (-not $requires) { Stop-Setup "cannot read requires-python from pyproject.toml." }
$PyMin = [version]$requires.Matches[0].Groups[1].Value
$PyEnd = [version]$requires.Matches[0].Groups[2].Value

# Full path of the interpreter when it runs and its version is supported, else
# $null. Running it is the only reliable check: without Python, "python" is a
# Microsoft Store stub that exists on PATH and only prints a hint.
function Get-SupportedPython([string]$Exe, [string[]]$Prefix = @()) {
    # Single quotes only: PowerShell 5.1 drops double quotes in native arguments.
    $code = "import sys; print('%d.%d|%s' % (sys.version_info[0], sys.version_info[1], sys.executable))"
    $out = Get-Native { & $Exe @Prefix -c $code }
    if (-not $out -or $out -notmatch '^(\d+\.\d+)\|(.+)$') { return $null }
    $path = $Matches[2]
    $found = [version]$Matches[1]
    if ($found -lt $PyMin -or $found -ge $PyEnd) { return $null }
    return $path
}

function Find-Python {
    $versions = if ($Python) { @($Python) } else { @("3.13", "3.12", "3.14", "3.11") }
    foreach ($version in $versions) {
        if (Test-Command "py") {
            $path = Get-SupportedPython "py" @("-$version")
            if ($path) { return $path }
        }
    }
    if (-not $Python) {
        foreach ($name in @("python", "python3")) {
            if (Test-Command $name) {
                $path = Get-SupportedPython $name
                if ($path) { return $path }
            }
        }
    }
    return $null
}

function Stop-NoPython {
    $need = if ($Python) { $Python } else { "$PyMin or newer, below $PyEnd" }
    Write-Host "ERROR: no suitable Python found (need $need)." -ForegroundColor Red
    Write-Host "The easiest fix is uv, which downloads the right Python by itself:"
    Write-Host ""
    Write-Host "    winget install --id=astral-sh.uv -e"
    Write-Host ""
    Write-Host "Open a new terminal, then run setup again."
    exit 1
}

# Install the exact versions of uv.lock into an interpreter that uv does not manage.
function Install-Locked([string]$Py) {
    $uv = "uv"
    $uvPrefix = @()
    if (-not (Test-Command "uv")) {
        Invoke-Native "Installing uv with pip" { & $Py -m pip install --quiet --upgrade uv }
        $uv = $Py
        $uvPrefix = @("-m", "uv")
    }
    $requirements = [System.IO.Path]::GetTempFileName()
    try {
        Invoke-Native "Reading uv.lock" {
            & $uv @uvPrefix export --quiet --locked --no-dev --no-emit-project --output-file $requirements
        }
        Invoke-Native "Installing the dependencies" { & $uv @uvPrefix pip install --python $Py -r $requirements }
        Invoke-Native "Installing the app" { & $uv @uvPrefix pip install --python $Py --no-deps -e . }
    }
    finally { Remove-Item $requirements -ErrorAction SilentlyContinue }
}

function Get-RecordedValue([string]$Name) {
    if (-not (Test-Path ".awsearch_env")) { return $null }
    $line = Get-Content ".awsearch_env" -Encoding utf8 | Where-Object { $_ -like "$Name=*" } |
        Select-Object -First 1
    if ($line) { return $line.Substring($Name.Length + 1) }
    return $null
}

function Test-UiCurrent {
    if (-not (Test-Path $WebIndex)) { return $false }
    $built = (Get-Item $WebIndex).LastWriteTimeUtc
    # Listed folder by folder: walking node_modules would take minutes.
    $files = @(Get-ChildItem "frontend" -File) + @(Get-ChildItem "frontend/src", "frontend/public" -File -Recurse)
    $changed = $files | Where-Object { $_.Extension -ne ".tsbuildinfo" -and $_.LastWriteTimeUtc -gt $built }
    return (-not $changed)
}

function Build-Ui {
    $nodeVersion = Get-Native { node --version }
    if (-not $nodeVersion) { throw "Node.js not found. Install Node.js $MinNodeMajor or newer." }
    if ([int]($nodeVersion.TrimStart("v").Split(".")[0]) -lt $MinNodeMajor) {
        throw "Node.js $nodeVersion is too old. Install Node.js $MinNodeMajor or newer."
    }
    # pnpm 10+ switches to the version pinned in package.json by itself. Without
    # it, npx (part of Node.js) fetches that same version.
    $pnpm = "pnpm"
    $pnpmPrefix = @()
    $pnpmVersion = Get-Native { pnpm --version }
    if ("$pnpmVersion" -notmatch '^(\d+)\.' -or [int]$Matches[1] -lt 10) {
        $manifest = Get-Content "frontend/package.json" -Raw -Encoding utf8 | ConvertFrom-Json
        # npx.cmd, because the default execution policy blocks npx.ps1.
        $pnpm = if ($OnWindows) { "npx.cmd" } else { "npx" }
        $pnpmPrefix = @("--yes", $manifest.packageManager.Split("+")[0])
    }
    elseif ($OnWindows -and (Test-Command "pnpm.cmd")) { $pnpm = "pnpm.cmd" }

    # CI=true: pnpm must not stop to ask whether it may recreate node_modules.
    $oldCi = $env:CI
    $env:CI = "true"
    Push-Location "frontend"
    try {
        Invoke-Native "pnpm install" { & $pnpm @pnpmPrefix install --frozen-lockfile }
        Invoke-Native "pnpm build" { & $pnpm @pnpmPrefix run build }
    }
    finally {
        Pop-Location
        $env:CI = $oldCi
    }
}

Write-Host "=================================================================="
Write-Host "  Advanced Web Search - setup"
Write-Host "=================================================================="
$hasUv = Test-Command "uv"
$systemPython = Find-Python
$nodeFound = Get-Native { node --version }
Write-Host ("  - uv:     {0}" -f $(if ($hasUv) { "found" } else { "not found" }))
Write-Host ("  - python: {0}" -f $(if ($systemPython) { $systemPython } else { "none with a supported version" }))
Write-Host ("  - node:   {0}" -f $(if ($nodeFound) { $nodeFound } else { "not found (needed to build the UI)" }))
Write-Host ""

# conda init replaces "conda" with a function, so ask for the executable.
$condaExe = $env:CONDA_EXE
if (-not $condaExe) {
    $condaExe = Get-Command "conda" -CommandType Application -ErrorAction SilentlyContinue |
        Select-Object -First 1 -ExpandProperty Source
}

# --- Choose how to install ----------------------------------------------------
if (-not $Method) {
    $default = if ($hasUv) { "uv" } else { "venv" }
    # An earlier setup that chose conda stays there when it is run again.
    if ($condaExe -and (Get-RecordedValue "AWSEARCH_ENV_KIND") -eq "conda") {
        $default = "conda"
        if (-not $CondaEnv) { $CondaEnv = Get-RecordedValue "AWSEARCH_CONDA_ENV" }
    }
    if (-not $Yes) {
        Write-Host "How do you want to install?"
        Write-Host "  uv     .venv managed by uv: fast, downloads Python if needed"
        Write-Host "  venv   .venv made by your own Python"
        Write-Host "  conda  a conda environment (advanced)"
    }
    $chosen = Read-Answer "Method" $default
    if ($chosen -notin @("uv", "venv", "conda")) { Stop-Setup "unknown method: $chosen (use uv, venv or conda)." }
    $Method = $chosen
}

# --- Create the environment and install the backend ---------------------------
$py = $null
try {
    switch ($Method) {
        "uv" {
            if (-not $hasUv) { throw "uv is not installed. See https://docs.astral.sh/uv/ or use -Method venv." }
            Write-Host "==> Installing into .venv from uv.lock (uv)" -ForegroundColor Cyan
            # inexact: keep extras installed by hand
            $uvArgs = @("--locked", "--no-dev", "--inexact")
            if ($Python) { $uvArgs += @("--python", $Python) }
            $oldEnvironment = $env:UV_PROJECT_ENVIRONMENT
            $env:UV_PROJECT_ENVIRONMENT = Join-Path $ScriptDir ".venv"
            try { Invoke-Native "uv sync" { uv sync @uvArgs } }
            finally { $env:UV_PROJECT_ENVIRONMENT = $oldEnvironment }
            $py = Join-Path $ScriptDir $VenvPython
        }
        "venv" {
            $py = Join-Path $ScriptDir $VenvPython
            # Keep a working .venv; replace one that is broken, too old or without pip.
            $usable = (Test-Path $py) -and (Get-SupportedPython $py) -and (Get-Native { & $py -m pip --version })
            if ($Python -or -not $usable) {
                if (-not $systemPython) { Stop-NoPython }
                Write-Host "==> Creating .venv with $systemPython" -ForegroundColor Cyan
                Invoke-Native "Creating .venv" { & $systemPython -m venv --clear .venv }
            }
            Write-Host "==> Installing into .venv from uv.lock" -ForegroundColor Cyan
            Install-Locked $py
        }
        "conda" {
            if (-not $condaExe) { throw "conda is not installed. Install it first, or use -Method uv or venv." }
            $CondaEnv = Read-Answer "conda environment name" $(if ($CondaEnv) { $CondaEnv } else { "advanced-web-search" })
            $findPython = { & $condaExe run -n $CondaEnv python -c "import sys; print(sys.executable)" }
            if (-not (Get-Native $findPython)) {
                Write-Host "==> Creating the conda environment '$CondaEnv'" -ForegroundColor Cyan
                $condaPython = if ($Python) { $Python } else { "3.12" }
                Invoke-Native "conda create" { & $condaExe create -y -n $CondaEnv "python=$condaPython" pip }
            }
            $py = Get-Native $findPython
            if (-not $py) { throw "conda environment '$CondaEnv' has no working Python." }
            if (-not (Get-SupportedPython $py)) { throw "the Python in '$CondaEnv' is not a supported version." }
            Write-Host "==> Installing into conda environment '$CondaEnv' from uv.lock" -ForegroundColor Cyan
            Install-Locked $py
        }
    }
    Invoke-Native "Importing the backend" { & $py -c "import advanced_web_search" }
}
catch { Stop-Setup $_.Exception.Message }
Write-Host "==> Python: $py" -ForegroundColor Green

# Recorded before the UI build, so that a failed build still leaves a working API.
$lines = @(
    "# Advanced Web Search environment - written by setup. Machine-specific; do not commit.",
    "AWSEARCH_PY=$py",
    "AWSEARCH_ENV_KIND=$Method"
)
if ($Method -eq "conda") { $lines += "AWSEARCH_CONDA_ENV=$CondaEnv" }
$lines | Set-Content -Encoding utf8 ".awsearch_env"

# --- Build the web UI ---------------------------------------------------------
$uiReady = $true
if ($NoUi) { Write-Host "==> Skipping the web UI (-NoUi)" }
elseif (Test-UiCurrent) { Write-Host "==> Web UI is up to date" }
else {
    Write-Host "==> Building the web UI" -ForegroundColor Cyan
    try { Build-Ui }
    catch {
        Write-Warning $_.Exception.Message
        $uiReady = $false
    }
}

# --- Optional: pre-download the models ----------------------------------------
if ($Models -or (Confirm-No "Download the embedding + reranker models now (~2-3 GB)?")) {
    Write-Host "==> Downloading models (this can take a while)..."
    try {
        Invoke-Native "Model download" {
            & $py -c "from advanced_web_search.embeddings import embedder, reranker; embedder.warm_up(); reranker.warm_up()"
        }
    }
    catch { Write-Warning "$($_.Exception.Message) The models download on the first run instead." }
}

Write-Host ""
Write-Host "=================================================================="
if ($uiReady) {
    Write-Host "  Setup complete. Start the app with:   .\start.ps1" -ForegroundColor Green
    Write-Host "  If Windows says that running scripts is disabled, use:"
    Write-Host "    powershell -ExecutionPolicy Bypass -File .\start.ps1"
}
else {
    Write-Host "  Setup finished WITHOUT the web UI (see the warning above)." -ForegroundColor Yellow
    Write-Host "  Fix the problem and run setup again. The API works already."
}
Write-Host "=================================================================="
exit 0
