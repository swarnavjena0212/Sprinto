<#
  Start / stop / check the portable PostgreSQL used for local development.

  It lives outside the repo in D:\SprintoCase\local-pg (binaries from the
  `pgserver` wheel, data in .\data) and listens on 127.0.0.1:55432 so it does
  not clash with a PostgreSQL service on 5432.

  Usage (any folder):
    powershell -ExecutionPolicy Bypass -File backend\scripts\local-pg.ps1 start
    powershell -ExecutionPolicy Bypass -File backend\scripts\local-pg.ps1 status
    powershell -ExecutionPolicy Bypass -File backend\scripts\local-pg.ps1 stop

  Run `start` again after every reboot.
#>
param(
  [ValidateSet("start", "stop", "status")][string]$Action = "status",
  [string]$Root = "D:\SprintoCase\local-pg",
  [int]$Port = 55432
)

$ErrorActionPreference = "Stop"
$pgCtl = Join-Path $Root "pg\pgserver\pginstall\bin\pg_ctl.exe"
$data = Join-Path $Root "data"
$log = Join-Path $Root "pg.log"
if (-not (Test-Path $pgCtl)) { throw "pg_ctl not found at $pgCtl" }

switch ($Action) {
  "start" { & $pgCtl -D $data -o "-p $Port -h 127.0.0.1" -l $log -w start }
  "stop" { & $pgCtl -D $data -m fast stop }
  "status" { & $pgCtl -D $data status }
}
