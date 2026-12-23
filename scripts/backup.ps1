# FIRELINE 360 - verified database backup + pruning (safe while the server runs).
# Usage:  powershell -ExecutionPolicy Bypass -File scripts\backup.ps1 [-Label nightly]
# Exit code 0 = backup written AND verified; non-zero = investigate (suitable for Task Scheduler alerts).
param([string]$Label = "manual")
$ErrorActionPreference = "Stop"
$backend = Resolve-Path (Join-Path $PSScriptRoot "..\backend")
Set-Location $backend
$python = Join-Path $backend "venv\Scripts\python.exe"
if (-not (Test-Path $python)) { Write-Host "ERROR: backend\venv not found. Run scripts\start_backend.ps1 once first." -ForegroundColor Red; exit 1 }
& $python -m app.platform.cli backup --label $Label
if ($LASTEXITCODE -ne 0) { Write-Host "BACKUP FAILED VERIFICATION" -ForegroundColor Red; exit $LASTEXITCODE }
& $python -m app.platform.cli prune-backups
exit $LASTEXITCODE
