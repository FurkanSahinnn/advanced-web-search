<#
.SYNOPSIS
  Starts Advanced Web Search (Windows PowerShell).

.DESCRIPTION
  Uses the environment that .\setup.ps1 recorded in .awsearch_env. Arguments go
  to the app. If Windows says that running scripts is disabled, use:

    powershell -ExecutionPolicy Bypass -File .\start.ps1

.EXAMPLE
  .\start.ps1
  .\start.ps1 --port 9000 --no-browser
#>

# Not "Stop": PowerShell 5.1 would turn the app's log on stderr into an error.
$ErrorActionPreference = "Continue"
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Definition
Set-Location $ScriptDir

if (-not (Test-Path ".awsearch_env")) {
    Write-Host "Not set up yet. Run .\setup.ps1 first." -ForegroundColor Red
    exit 1
}

# The value may contain spaces: keep everything after '='.
$py = Get-Content ".awsearch_env" -Encoding utf8 | Where-Object { $_ -like "AWSEARCH_PY=*" } |
    Select-Object -First 1
if ($py) { $py = $py.Substring("AWSEARCH_PY=".Length) }
if (-not $py -or -not (Test-Path $py)) {
    Write-Host "The Python recorded by setup is gone: '$py'. Run .\setup.ps1 again." -ForegroundColor Red
    exit 1
}

& $py -c "import advanced_web_search"
if ($LASTEXITCODE -ne 0) {
    Write-Host "The app is not installed in $py. Run .\setup.ps1 again." -ForegroundColor Red
    exit 1
}

if (-not (Test-Path "backend/advanced_web_search/web/index.html")) {
    Write-Warning "The web UI is not built, only the API will work. Run .\setup.ps1 again."
}
elseif ((Get-Item "uv.lock").LastWriteTimeUtc -gt (Get-Item ".awsearch_env" -Force).LastWriteTimeUtc) {
    Write-Warning "Dependencies changed since the last setup. Run .\setup.ps1 again."
}

& $py -m advanced_web_search @args
exit $LASTEXITCODE
