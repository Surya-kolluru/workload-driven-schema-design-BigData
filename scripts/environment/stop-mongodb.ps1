<#
.SYNOPSIS
  Gracefully stops ONLY the project-owned MongoDB 8.0 server process via shutdownServer.
  Never terminates unrelated MongoDB processes.
#>
param(
    [int]$TimeoutSeconds = 30
)
$ErrorActionPreference = "Stop"

$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$MongodExe   = Join-Path $ProjectRoot "runtime\mongodb8\bin\mongod.exe"
$MongoshExe  = Join-Path $ProjectRoot "runtime\mongosh\bin\mongosh.exe"
$SecretsFile = Join-Path $ProjectRoot "runtime\secrets\mongo_credentials.json"
$PidFile     = Join-Path $ProjectRoot "runtime\tmp\mongod.pid"

if (-not (Test-Path $PidFile)) {
    Write-Output "No project mongod.pid found; MongoDB 8.0 is not tracked as running."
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
if ($proc.Path -ne $MongodExe) {
    Write-Error "PID $targetPid executable ($($proc.Path)) does not match project mongod.exe. Refusing to stop."
    exit 1
}

# Graceful shutdown via PyMongo admin.command("shutdown") (avoids shell-quoting issues & never prints secrets)
$VenvPy = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
if ((Test-Path $VenvPy) -and (Test-Path $SecretsFile)) {
    @'
import json, sys
from pathlib import Path
from urllib.parse import quote_plus
from pymongo import MongoClient
from pymongo.errors import AutoReconnect, NetworkTimeout, OperationFailure

creds = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
uri = (
    f"mongodb://{quote_plus(creds['admin_user'])}:{quote_plus(creds['admin_password'])}"
    "@127.0.0.1:27017/admin?authSource=admin"
)
client = MongoClient(uri, serverSelectionTimeoutMS=4000, socketTimeoutMS=4000)
try:
    client["admin"].command("shutdown", force=False)
except (AutoReconnect, NetworkTimeout):
    pass
except OperationFailure:
    # Fall back only if running unauthenticated bootstrap
    try:
        u = MongoClient("mongodb://127.0.0.1:27017/admin", serverSelectionTimeoutMS=2000)
        u["admin"].command("shutdown", force=False)
    except Exception:
        pass
finally:
    client.close()
'@ | & $VenvPy - $SecretsFile 2>&1 | Out-Null
}

$deadline = (Get-Date).AddSeconds($TimeoutSeconds)
while ((Get-Date) -lt $deadline) {
    if (-not (Get-Process -Id $targetPid -ErrorAction SilentlyContinue)) {
        Remove-Item $PidFile -Force -ErrorAction SilentlyContinue
        Write-Output "MongoDB 8.0 (PID $targetPid) stopped gracefully."
        exit 0
    }
    Start-Sleep -Milliseconds 500
}

# Fallback only if still running during bootstrap without auth
if (Test-Path $MongoshExe) {
    & $MongoshExe "mongodb://127.0.0.1:27017/admin" --quiet --eval 'try { db.shutdownServer({force:false}); } catch (e) {}' 2>&1 | Out-Null
    Start-Sleep -Seconds 3
    if (-not (Get-Process -Id $targetPid -ErrorAction SilentlyContinue)) {
        Remove-Item $PidFile -Force -ErrorAction SilentlyContinue
        Write-Output "MongoDB 8.0 (PID $targetPid) stopped gracefully (bootstrap)."
        exit 0
    }
}

Write-Error "Timed out waiting for project MongoDB 8.0 (PID $targetPid) to stop cleanly."
exit 1
