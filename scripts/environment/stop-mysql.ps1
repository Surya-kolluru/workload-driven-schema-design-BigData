<#
.SYNOPSIS
  Gracefully stops ONLY the project-owned MySQL 8.4 server process.
  Never terminates unrelated MySQL processes.
#>
param(
    [int]$TimeoutSeconds = 30
)
$ErrorActionPreference = "Stop"

$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$MysqldExe   = Join-Path $ProjectRoot "runtime\mysql8\bin\mysqld.exe"
$MysqlAdmin  = Join-Path $ProjectRoot "runtime\mysql8\bin\mysqladmin.exe"
$SecretsFile = Join-Path $ProjectRoot "runtime\secrets\mysql_credentials.json"
$PidFile     = Join-Path $ProjectRoot "runtime\tmp\mysqld.pid"

if (-not (Test-Path $PidFile)) {
    Write-Output "No project mysqld.pid found; MySQL 8.4 is not tracked as running."
    exit 0
}

$targetPidStr = (Get-Content $PidFile -ErrorAction SilentlyContinue | Select-Object -First 1).Trim()
if ($targetPidStr -notmatch '^\d+$') {
    Remove-Item $PidFile -Force -ErrorAction SilentlyContinue
    Write-Output "Cleaned invalid PID file."
    exit 0
}
$targetPid = [int]$targetPidStr
$proc = Get-Process -Id $targetPid -ErrorAction SilentlyContinue
if (-not $proc) {
    Remove-Item $PidFile -Force -ErrorAction SilentlyContinue
    Write-Output "Stale PID file removed (PID $targetPid already exited)."
    exit 0
}
if ($proc.Path -ne $MysqldExe) {
    Write-Error "PID $targetPid executable ($($proc.Path)) does not match project mysqld.exe. Refusing to stop."
    exit 1
}

# Graceful shutdown via mysqladmin with temporary defaults-extra-file (never logs password)
if ((Test-Path $SecretsFile) -and (Test-Path $MysqlAdmin)) {
    $creds = Get-Content $SecretsFile -Raw | ConvertFrom-Json
    $tmpOpt = Join-Path $ProjectRoot "runtime\tmp\mysqladmin_stop.cnf"
    try {
        $cnf = "[client]`nuser=$($creds.root_user)`npassword=`"$($creds.root_password)`"`nhost=127.0.0.1`nport=3306`n"
        Set-Content -Path $tmpOpt -Value $cnf -Encoding ASCII -NoNewline
        & $MysqlAdmin "--defaults-extra-file=$tmpOpt" shutdown 2>&1 | Out-Null
    } finally {
        if (Test-Path $tmpOpt) { Remove-Item $tmpOpt -Force -ErrorAction SilentlyContinue }
    }
}

$deadline = (Get-Date).AddSeconds($TimeoutSeconds)
while ((Get-Date) -lt $deadline) {
    if (-not (Get-Process -Id $targetPid -ErrorAction SilentlyContinue)) {
        Remove-Item $PidFile -Force -ErrorAction SilentlyContinue
        Write-Output "MySQL 8.4 (PID $targetPid) stopped gracefully."
        exit 0
    }
    Start-Sleep -Milliseconds 500
}

Write-Error "Timed out waiting for project MySQL 8.4 (PID $targetPid) to stop cleanly."
exit 1
