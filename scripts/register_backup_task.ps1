# FIRELINE 360 - register a daily Windows Task Scheduler job that runs scripts\backup.ps1 (optional; run once, as the
# Windows user that owns the installation). Review before running; remove with:
#   Unregister-ScheduledTask -TaskName "FIRELINE360-Backup" -Confirm:$false
param([string]$At = "02:30")
$script = Resolve-Path (Join-Path $PSScriptRoot "backup.ps1")
$action = New-ScheduledTaskAction -Execute "powershell.exe" -Argument "-NoProfile -ExecutionPolicy Bypass -File `"$script`" -Label nightly"
$trigger = New-ScheduledTaskTrigger -Daily -At $At
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Hours 1)
Register-ScheduledTask -TaskName "FIRELINE360-Backup" -Action $action -Trigger $trigger -Settings $settings -Description "FIRELINE 360 verified database backup"
Write-Host "Registered daily backup at $At. Check results in Task Scheduler history and backend\data\backups." -ForegroundColor Green
