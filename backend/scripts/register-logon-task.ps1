# Registers a per-user scheduled task that runs start-local-services.ps1 at logon (no admin needed).
# Remove it with:  Unregister-ScheduledTask -TaskName "Sprinto backend" -Confirm:$false

$script = Join-Path $PSScriptRoot "start-local-services.ps1"
$action = New-ScheduledTaskAction -Execute "powershell.exe" `
    -Argument "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$script`""
$trigger = New-ScheduledTaskTrigger -AtLogOn -User "$env:USERDOMAIN\$env:USERNAME"
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit ([TimeSpan]::Zero) -StartWhenAvailable
Register-ScheduledTask -TaskName "Sprinto backend" -Action $action -Trigger $trigger -Settings $settings `
    -Description "Starts the local PostgreSQL and Sprinto FastAPI backend at logon." -Force |
    Select-Object TaskName, State
