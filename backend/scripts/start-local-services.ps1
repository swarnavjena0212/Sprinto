# Starts the portable PostgreSQL and the FastAPI backend in the background, if not already running.
# Registered by register-logon-task.ps1 to run at Windows logon. Safe to run by hand any time.
# Logs: backend\logs\backend.out.log / backend.err.log and local-pg\pg.log.

$ErrorActionPreference = "Stop"
$backend = Split-Path -Parent $PSScriptRoot                       # ...\sprinto-ai-platform\backend
$pgRoot = Join-Path (Split-Path -Parent (Split-Path -Parent $backend)) "local-pg"   # ...\SprintoCase\local-pg
$pgCtl = Join-Path $pgRoot "pg\pgserver\pginstall\bin\pg_ctl.exe"
$pgData = Join-Path $pgRoot "data"
$logs = Join-Path $backend "logs"
New-Item -ItemType Directory -Force $logs | Out-Null

function Write-Log($msg) {
    Add-Content -Path (Join-Path $logs "startup.log") -Value ("{0:yyyy-MM-dd HH:mm:ss}  {1}" -f (Get-Date), $msg)
}

# 1. PostgreSQL (port 55432)
& $pgCtl -D $pgData status *> $null
if ($LASTEXITCODE -ne 0) {
    Write-Log "Starting PostgreSQL"
    # pg_ctl start detaches the server; -w waits until it accepts connections.
    Start-Process -FilePath $pgCtl -WindowStyle Hidden -Wait `
        -ArgumentList @("-D", "`"$pgData`"", "-o", "`"-p 55432 -h 127.0.0.1`"", "-l", "`"$(Join-Path $pgRoot 'pg.log')`"", "-w", "start")
} else {
    Write-Log "PostgreSQL already running"
}

# 2. Backend (port 8000)
$busy = Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue
if ($busy) {
    Write-Log "Port 8000 already in use (PID $($busy[0].OwningProcess)); backend not started"
} else {
    Write-Log "Starting backend"
    Start-Process -FilePath (Join-Path $backend ".venv\Scripts\python.exe") -WorkingDirectory $backend -WindowStyle Hidden `
        -ArgumentList @("-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000") `
        -RedirectStandardOutput (Join-Path $logs "backend.out.log") -RedirectStandardError (Join-Path $logs "backend.err.log")
}
