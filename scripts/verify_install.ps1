# FIRELINE 360 - installation verification. Checks toolchain, dependencies, database integrity, tests and (if running)
# the live API's liveness and readiness. Usage:  powershell -ExecutionPolicy Bypass -File scripts\verify_install.ps1 [-SkipTests]
param([switch]$SkipTests, [int]$Port = 8000)
$root = Resolve-Path (Join-Path $PSScriptRoot "..")
$fail = 0
function Step($name, [scriptblock]$fn) {
    Write-Host "-- $name" -ForegroundColor Cyan
    & $fn
    if ($LASTEXITCODE -ne 0) { Write-Host "   FAIL" -ForegroundColor Red; $script:fail++ } else { Write-Host "   OK" -ForegroundColor Green }
}
$py = Join-Path $root "backend\venv\Scripts\python.exe"
Step "Python environment" { & $py -c "import sys, fastapi, sqlalchemy, sklearn; print(sys.version.split()[0])" }
Step "Node.js" { node -v }
Step "Database integrity (schema, foreign keys, audit chain)" { Push-Location (Join-Path $root "backend"); & $py -m app.platform.cli integrity | Out-Null; Pop-Location }
if (-not $SkipTests) {
    Step "Backend test suite" { Push-Location (Join-Path $root "backend"); & $py -m pytest -q -p no:warnings; Pop-Location }
    Step "Frontend type check" { Push-Location (Join-Path $root "frontend"); npx tsc --noEmit; Pop-Location }
}
try {
    $h = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/api/health" -TimeoutSec 3
    $r = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/api/health/ready" -TimeoutSec 10
    Write-Host "-- Live API: $($h.status), version $($h.version), ready=$($r.ready)" -ForegroundColor Green
    # Public readiness lists states only; details are on the System status page (GET /api/system/status, signed in).
    $r.checks.PSObject.Properties | ForEach-Object { Write-Host ("   {0,-18} {1,-5} {2}" -f $_.Name, $_.Value.status, $(if ($_.Value.critical) { "critical" } else { "non-critical" })) }
    if (-not $r.ready) { $fail++ }
} catch { Write-Host "-- Live API not running on port $Port (start it with scripts\start_fireline.ps1 to check readiness)" -ForegroundColor Yellow }
if ($fail -gt 0) { Write-Host "$fail check(s) failed" -ForegroundColor Red; exit 1 }
Write-Host "All checks passed" -ForegroundColor Green
