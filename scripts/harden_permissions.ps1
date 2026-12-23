# Restrict the FIRELINE 360 database, backups and secrets to the account that runs the service (Windows).
# Default: REPORT ONLY. Re-run with -Apply to change permissions. Review before applying.
#
# Why: on a typical Windows drive these paths inherit "Authenticated Users: Modify" from the drive root, so any local
# account could read password hashes, the audit log, backups and the NASA FIRMS key, or alter the database.
#
#   powershell -ExecutionPolicy Bypass -File scripts\harden_permissions.ps1              # report
#   powershell -ExecutionPolicy Bypass -File scripts\harden_permissions.ps1 -Apply       # restrict
#   -ServiceAccount DOMAIN\svc-fireline   grant that account instead of the current user
param([switch]$Apply, [string]$ServiceAccount = "$env:USERDOMAIN\$env:USERNAME")
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$targets = @(
    @{ Path = (Join-Path $root "backend\data"); Dir = $true },
    @{ Path = (Join-Path $root "backend\.env"); Dir = $false }
)
foreach ($t in $targets) {
    if (-not (Test-Path $t.Path)) { Write-Host "skip (missing): $($t.Path)"; continue }
    Write-Host "== $($t.Path)" -ForegroundColor Cyan
    icacls $t.Path | Select-Object -First 6 | ForEach-Object { Write-Host "   $_" }
    $broad = (icacls $t.Path) -match "Authenticated Users|BUILTIN\\Users|Everyone"
    if (-not $broad) { Write-Host "   OK: no broad user groups" -ForegroundColor Green; continue }
    if (-not $Apply) { Write-Host "   WOULD restrict to: $ServiceAccount, SYSTEM, Administrators (run with -Apply)" -ForegroundColor Yellow; continue }
    $inherit = if ($t.Dir) { "(OI)(CI)" } else { "" }
    icacls $t.Path /inheritance:r | Out-Null
    icacls $t.Path /grant:r "${ServiceAccount}:${inherit}F" "*S-1-5-18:${inherit}F" "*S-1-5-32-544:${inherit}F" | Out-Null
    if ($t.Dir) { icacls $t.Path /T /C /reset | Out-Null }   # children inherit the new, restricted ACL
    Write-Host "   restricted:" -ForegroundColor Green
    icacls $t.Path | Select-Object -First 4 | ForEach-Object { Write-Host "   $_" }
}
if (-not $Apply) { Write-Host "`nReport only. Nothing was changed." }
