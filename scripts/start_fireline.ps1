# FIRELINE 360 - start backend and frontend in two separate PowerShell windows.
# Usage:  powershell -ExecutionPolicy Bypass -File scripts\start_fireline.ps1
$ErrorActionPreference = "Stop"
$backendScript = Join-Path $PSScriptRoot "start_backend.ps1"
$frontendScript = Join-Path $PSScriptRoot "start_frontend.ps1"

Write-Host "Starting FIRELINE 360 backend window..." -ForegroundColor Cyan
Start-Process powershell -ArgumentList @("-NoExit", "-ExecutionPolicy", "Bypass", "-File", "`"$backendScript`"")

# Wait for the backend health endpoint (up to ~60 s; first run may install packages).
$healthy = $false
for ($i = 0; $i -lt 60; $i++) {
    Start-Sleep -Seconds 1
    try {
        $r = Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/health" -TimeoutSec 2
        if ($r.status -eq "healthy") { $healthy = $true; break }
    } catch { }
}
if ($healthy) {
    Write-Host "Backend healthy at http://127.0.0.1:8000" -ForegroundColor Green
} else {
    Write-Host "Backend not healthy yet - check its window. Starting frontend anyway." -ForegroundColor Yellow
}

Write-Host "Starting FIRELINE 360 frontend window..." -ForegroundColor Cyan
Start-Process powershell -ArgumentList @("-NoExit", "-ExecutionPolicy", "Bypass", "-File", "`"$frontendScript`"")
Write-Host ""
Write-Host "Open http://localhost:5173  (API docs: http://127.0.0.1:8000/docs)" -ForegroundColor Green
Write-Host "Close the two service windows (or press Ctrl+C in them) to stop FIRELINE 360." -ForegroundColor Gray
