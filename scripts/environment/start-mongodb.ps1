<#
.SYNOPSIS
  Starts the project-local portable MongoDB 8.0 server on 127.0.0.1:27017.
  Checks port availability, tracks project-owned PID, and waits for readiness.
#>
param(
    [int]$TimeoutSeconds = 60,
    [switch]$NoAuth
)
$ErrorActionPreference = "Stop"

$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$MongodExe   = Join-Path $ProjectRoot "runtime\mongodb8\bin\mongod.exe"
$ConfigPath  = if ($NoAuth) {
    Join-Path $ProjectRoot "runtime\config\mongod_bootstrap.yml"
} else {
    Join-Path $ProjectRoot "runtime\config\mongod.yml"
}
$PidFile     = Join-Path $ProjectRoot "runtime\tmp\mongod.pid"
$Port        = 27017

if (-not (Test-Path $MongodExe))  { Write-Error "mongod.exe not found: $MongodExe"; exit 1 }
if (-not (Test-Path $ConfigPath)) { Write-Error "MongoDB config not found: $ConfigPath"; exit 1 }

if (Test-Path $PidFile) {
    $existingPid = (Get-Content $PidFile -ErrorAction SilentlyContinue | Select-Object -First 1).Trim()
    if ($existingPid -match '^\d+$') {
        $proc = Get-Process -Id ([int]$existingPid) -ErrorAction SilentlyContinue
        if ($proc -and $proc.Path -eq $MongodExe) {
            Write-Output "Project MongoDB 8.0 already running (PID $existingPid)."
            exit 0
        }
    }
    Remove-Item $PidFile -Force -ErrorAction SilentlyContinue
}

$listener = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
if ($listener) {
    Write-Error "TCP port $Port is already in use by PID $($listener[0].OwningProcess). Refusing to start."
    exit 1
}

$proc = Start-Process -FilePath $MongodExe -ArgumentList "--config `"$ConfigPath`"" -WindowStyle Hidden -PassThru
Set-Content -Path $PidFile -Value $proc.Id -Encoding ASCII

$deadline = (Get-Date).AddSeconds($TimeoutSeconds)
$ready = $false
while ((Get-Date) -lt $deadline) {
    if ($proc.HasExited) {
        Remove-Item $PidFile -Force -ErrorAction SilentlyContinue
        Write-Error "mongod exited unexpectedly with code $($proc.ExitCode). Check runtime\logs\mongod.log."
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
    Write-Error "Timed out waiting for MongoDB 8.0 on 127.0.0.1:$Port after ${TimeoutSeconds}s."
    exit 1
}

Write-Output "MongoDB 8.0 started cleanly on 127.0.0.1:$Port (PID $($proc.Id))."
exit 0
