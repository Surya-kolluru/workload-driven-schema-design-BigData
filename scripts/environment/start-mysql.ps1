<#
.SYNOPSIS
  Starts the project-local portable MySQL 8.4 LTS server on 127.0.0.1:3306.
  Checks port availability, tracks project-owned PID, and waits for readiness.
#>
param(
    [int]$TimeoutSeconds = 60
)
$ErrorActionPreference = "Stop"

$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$MysqldExe   = Join-Path $ProjectRoot "runtime\mysql8\bin\mysqld.exe"
$MysqlAdmin  = Join-Path $ProjectRoot "runtime\mysql8\bin\mysqladmin.exe"
$MyIni       = Join-Path $ProjectRoot "runtime\config\my.ini"
$PidFile     = Join-Path $ProjectRoot "runtime\tmp\mysqld.pid"
$Port        = 3306

if (-not (Test-Path $MysqldExe)) { Write-Error "mysqld.exe not found: $MysqldExe"; exit 1 }
if (-not (Test-Path $MyIni))     { Write-Error "my.ini not found: $MyIni"; exit 1 }

# Already running?
if (Test-Path $PidFile) {
    $existingPid = (Get-Content $PidFile -ErrorAction SilentlyContinue | Select-Object -First 1).Trim()
    if ($existingPid -match '^\d+$') {
        $proc = Get-Process -Id ([int]$existingPid) -ErrorAction SilentlyContinue
        if ($proc -and $proc.Path -eq $MysqldExe) {
            Write-Output "Project MySQL 8.4 already running (PID $existingPid)."
            exit 0
        }
    }
    Remove-Item $PidFile -Force -ErrorAction SilentlyContinue
}

# Port conflict check
$listener = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
if ($listener) {
    Write-Error "TCP port $Port is already in use by PID $($listener[0].OwningProcess). Refusing to start."
    exit 1
}

$proc = Start-Process -FilePath $MysqldExe -ArgumentList "--defaults-file=`"$MyIni`"" -WindowStyle Hidden -PassThru
Set-Content -Path $PidFile -Value $proc.Id -Encoding ASCII

$deadline = (Get-Date).AddSeconds($TimeoutSeconds)
$ready = $false
while ((Get-Date) -lt $deadline) {
    if ($proc.HasExited) {
        Remove-Item $PidFile -Force -ErrorAction SilentlyContinue
        Write-Error "mysqld exited unexpectedly with code $($proc.ExitCode). Check runtime\logs\mysql-error.log."
        exit 1
    }
    $listen = Get-NetTCPConnection -LocalAddress "127.0.0.1" -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
    if ($listen) {
        $ready = $true
        break
    }
    Start-Sleep -Milliseconds 500
}

if (-not $ready) {
    Write-Error "Timed out waiting for MySQL 8.4 on 127.0.0.1:$Port after ${TimeoutSeconds}s."
    exit 1
}

Write-Output "MySQL 8.4 started cleanly on 127.0.0.1:$Port (PID $($proc.Id))."
exit 0
