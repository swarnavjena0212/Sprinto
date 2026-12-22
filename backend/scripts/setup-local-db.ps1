<#
  One-time local PostgreSQL setup for Sprinto AI.

  Creates (if missing):
    - an application role (least privilege, not a superuser)
    - the development database and the test database, owned by that role

  The role name, password and database names are read from backend/.env
  (DATABASE_URL and TEST_DATABASE_URL). psql will prompt you for the
  `postgres` superuser password — it is never stored by this script.

  Usage (from the backend folder):
    powershell -ExecutionPolicy Bypass -File scripts\setup-local-db.ps1
#>
param(
  [string]$PsqlPath = "C:\Program Files\PostgreSQL\19\bin\psql.exe",
  [string]$SuperUser = "postgres"
)

$ErrorActionPreference = "Stop"
$envFile = Join-Path $PSScriptRoot "..\.env"
if (-not (Test-Path $envFile)) { throw "backend/.env not found. Copy .env.example to .env first." }
if (-not (Test-Path $PsqlPath)) { throw "psql not found at $PsqlPath. Pass -PsqlPath with your PostgreSQL bin path." }

function Get-EnvValue([string]$name) {
  $line = Get-Content $envFile | Where-Object { $_ -match "^\s*$name\s*=" } | Select-Object -First 1
  if (-not $line) { throw "$name is missing from backend/.env" }
  return ($line -split "=", 2)[1].Trim()
}

function Parse-DbUrl([string]$url) {
  # postgresql+psycopg://user:password@host:port/dbname
  if ($url -notmatch "^postgresql(\+\w+)?://([^:]+):([^@]+)@([^:/]+):(\d+)/(\w+)$") {
    throw "Unrecognised database URL format"
  }
  return @{ User = $Matches[2]; Password = $Matches[3]; Host = $Matches[4]; Port = $Matches[5]; Db = $Matches[6] }
}

$main = Parse-DbUrl (Get-EnvValue "DATABASE_URL")
$test = Parse-DbUrl (Get-EnvValue "TEST_DATABASE_URL")
$role = $main.User
$pw = $main.Password.Replace("'", "''")

$sql = @"
DO `$`$
BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '$role') THEN
    CREATE ROLE $role LOGIN PASSWORD '$pw' NOSUPERUSER NOCREATEDB NOCREATEROLE;
  ELSE
    ALTER ROLE $role WITH LOGIN PASSWORD '$pw';
  END IF;
END
`$`$;
SELECT 'CREATE DATABASE $($main.Db) OWNER $role ENCODING ''UTF8'''
  WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = '$($main.Db)')\gexec
SELECT 'CREATE DATABASE $($test.Db) OWNER $role ENCODING ''UTF8'''
  WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = '$($test.Db)')\gexec
"@

Write-Host "Connecting to PostgreSQL as '$SuperUser' on $($main.Host):$($main.Port)..."
Write-Host "You will be asked for the '$SuperUser' password you chose during installation."
$sql | & $PsqlPath -h $main.Host -p $main.Port -U $SuperUser -d postgres -v ON_ERROR_STOP=1
if ($LASTEXITCODE -ne 0) { throw "psql failed (exit $LASTEXITCODE)" }

Write-Host ""
Write-Host "Done. Role '$role' and databases '$($main.Db)', '$($test.Db)' are ready."
