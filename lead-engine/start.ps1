# LEAD ENGINE: starts the API and the web app in two windows, then opens the browser.
# Double-click start.cmd, or from PowerShell:  .\start.ps1
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
$root = $PSScriptRoot
$backend = Join-Path $root "backend"
$frontend = Join-Path $root "frontend"
$python = Join-Path $backend ".venv\Scripts\python.exe"
$apiUrl = "http://127.0.0.1:8000/api/v1/health"
$webUrl = "http://localhost:5173"

# Runs a native command. Its stderr chatter (alembic, npm) is not a failure; only its exit code is.
function Invoke-Step([string]$what, [scriptblock]$cmd) {
    $ErrorActionPreference = "Continue"
    & $cmd
    if ($LASTEXITCODE -ne 0) {
        Write-Host "$what failed (exit code $LASTEXITCODE)." -ForegroundColor Red
        exit 1
    }
}

function Test-Url([string]$url) {
    try {
        Invoke-WebRequest -Uri $url -UseBasicParsing -TimeoutSec 2 | Out-Null
        return $true
    } catch {
        return $false
    }
}

if (-not (Test-Path $python)) {
    Write-Host "Python virtualenv not found. First-time setup:" -ForegroundColor Yellow
    Write-Host "  cd backend; python -m venv .venv; .\.venv\Scripts\pip install -r requirements.txt -c constraints.txt"
    exit 1
}

# Start only what isn't running yet, so running this twice is harmless.
if (-not (Test-Url $apiUrl)) {
    if (-not (Test-Path (Join-Path $backend ".env"))) {
        Write-Host "Creating backend\.env with fresh secret keys..."
        Push-Location $backend; Invoke-Step "Creating .env" { & $python -m app.cli init-env }; Pop-Location
    }
    # Bring the database up to date before the API starts.
    Push-Location $backend; Invoke-Step "Database update" { & $python -m alembic upgrade head }; Pop-Location
    Start-Process powershell -WorkingDirectory $backend -ArgumentList "-NoProfile", "-NoExit", "-Command", "`$host.UI.RawUI.WindowTitle='LEAD ENGINE API'; & '$python' -m uvicorn app.main:app --host 127.0.0.1 --port 8000"
}
if (-not (Test-Url $webUrl)) {
    if (-not (Test-Path (Join-Path $frontend "node_modules"))) {
        Write-Host "Installing web packages (first run only)..."
        Push-Location $frontend; Invoke-Step "npm install" { npm.cmd install }; Pop-Location
    }
    # npx.cmd, not npx: the .ps1 shim is blocked where script execution is restricted.
    Start-Process powershell -WorkingDirectory $frontend -ArgumentList "-NoProfile", "-NoExit", "-Command", "`$host.UI.RawUI.WindowTitle='LEAD ENGINE Web'; npx.cmd vite --port 5173 --strictPort"
}

Write-Host "Starting LEAD ENGINE..."
$deadline = (Get-Date).AddSeconds(60)
while (-not ((Test-Url $apiUrl) -and (Test-Url $webUrl))) {
    if ((Get-Date) -gt $deadline) {
        Write-Host "Not up after 60 seconds. Check the 'LEAD ENGINE API' and 'LEAD ENGINE Web' windows for errors." -ForegroundColor Red
        exit 1
    }
    Start-Sleep -Milliseconds 500
}
Start-Process $webUrl
Write-Host "LEAD ENGINE is running at $webUrl (close the two windows to stop it)." -ForegroundColor Green
