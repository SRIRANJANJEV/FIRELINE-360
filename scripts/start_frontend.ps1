# FIRELINE 360 - start the React/Vite frontend natively on Windows.
# Usage:  powershell -ExecutionPolicy Bypass -File scripts\start_frontend.ps1 [-Port 5173]
param([int]$Port = 5173)
$ErrorActionPreference = "Stop"
$frontend = Resolve-Path (Join-Path $PSScriptRoot "..\frontend")
Set-Location $frontend
Write-Host "FIRELINE 360 frontend ($frontend)" -ForegroundColor Cyan

if (-not (Get-Command npm -ErrorAction SilentlyContinue)) {
    Write-Host "ERROR: Node.js/npm not found on PATH (Node 18+ required)." -ForegroundColor Red; exit 1
}
if (-not (Test-Path "node_modules")) {
    Write-Host "Installing frontend dependencies (npm ci)..." -ForegroundColor Yellow
    npm ci
    if ($LASTEXITCODE -ne 0) { Write-Host "ERROR: npm ci failed." -ForegroundColor Red; exit 1 }
}
$inUse = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
if ($inUse) { Write-Host "ERROR: port $Port is already in use (PID $($inUse[0].OwningProcess))." -ForegroundColor Red; exit 1 }

Write-Host "Frontend: http://localhost:$Port  (proxies /api to http://127.0.0.1:8000)" -ForegroundColor Green
npm run dev -- --port $Port --strictPort
exit $LASTEXITCODE
