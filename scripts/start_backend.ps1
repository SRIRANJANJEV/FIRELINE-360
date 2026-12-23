# FIRELINE 360 - start the FastAPI backend natively on Windows.
# Usage:  powershell -ExecutionPolicy Bypass -File scripts\start_backend.ps1 [-Port 8000] [-NoReload]
param(
    [int]$Port = 8000,
    [switch]$NoReload
)
$ErrorActionPreference = "Stop"
$backend = Resolve-Path (Join-Path $PSScriptRoot "..\backend")
Set-Location $backend
Write-Host "FIRELINE 360 backend ($backend)" -ForegroundColor Cyan

# Locate or create the virtual environment (existing installs use 'venv'; '.venv' also accepted).
$venv = @("venv", ".venv") | Where-Object { Test-Path (Join-Path $_ "Scripts\python.exe") } | Select-Object -First 1
if (-not $venv) {
    $py = Get-Command python -ErrorAction SilentlyContinue
    if (-not $py) { Write-Host "ERROR: Python 3.11+ not found on PATH." -ForegroundColor Red; exit 1 }
    Write-Host "Creating virtual environment 'venv'..." -ForegroundColor Yellow
    & python -m venv venv
    if ($LASTEXITCODE -ne 0) { Write-Host "ERROR: venv creation failed." -ForegroundColor Red; exit 1 }
    $venv = "venv"
}
$python = Join-Path $backend "$venv\Scripts\python.exe"

# Install dependencies only if imports fail (checks the exit code, not exceptions).
& $python -c "import fastapi, uvicorn, sqlalchemy, sklearn, pandas, slowapi, httpx, joblib" 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Host "Installing backend dependencies..." -ForegroundColor Yellow
    & $python -m pip install -r requirements.txt
    if ($LASTEXITCODE -ne 0) { Write-Host "ERROR: pip install failed." -ForegroundColor Red; exit 1 }
}

if (-not (Test-Path ".env")) {
    if (Test-Path ".env.example") {
        Copy-Item ".env.example" ".env"
        Write-Host "Created backend\.env from .env.example. Add NASA_FIRMS_MAP_KEY to enable satellite data." -ForegroundColor Yellow
    } else {
        Write-Host "WARNING: backend\.env not found; defaults are used and FIRMS data is disabled." -ForegroundColor Yellow
    }
}

$inUse = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
if ($inUse) { Write-Host "ERROR: port $Port is already in use (PID $($inUse[0].OwningProcess))." -ForegroundColor Red; exit 1 }

Write-Host "API:  http://127.0.0.1:$Port/api/health" -ForegroundColor Green
Write-Host "Docs: http://127.0.0.1:$Port/docs" -ForegroundColor Green
$uvArgs = @("-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "$Port", "--timeout-graceful-shutdown", "20")
if (-not $NoReload) { $uvArgs += @("--reload", "--reload-dir", "app") }
& $python @uvArgs
exit $LASTEXITCODE
