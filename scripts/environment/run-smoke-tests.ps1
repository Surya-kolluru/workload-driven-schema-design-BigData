<#
.SYNOPSIS
  Runs the complete Phase 1 environment smoke-test suite sequentially:
    1) Spark + Python worker + Parquet round-trip
    2) MySQL 8.4 lifecycle + CRUD + general_log capture + restart persistence
    3) MongoDB 8.0 + mongosh lifecycle + auth + CRUD + $lookup + BSON 16 MiB + restart persistence
    4) Sequential SQL/Spark-log/hand-written-MQL integration equivalence check
  Always stops project-owned MySQL/MongoDB cleanly in finally blocks.
#>
$ErrorActionPreference = "Stop"

$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
. (Join-Path $PSScriptRoot "activate-env.ps1")
$VenvPy = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
$TestDir = Join-Path $ProjectRoot "tests\environment"

Write-Output "=== [1/4] SPARK SMOKE TEST (JDK 17 + Python 3.12.11) ==="
& $VenvPy (Join-Path $TestDir "test_spark_smoke.py")
if ($LASTEXITCODE -ne 0) { throw "Spark smoke test failed ($LASTEXITCODE)" }

Write-Output "=== [2/4] MYSQL 8.4 SMOKE TEST ==="
& (Join-Path $PSScriptRoot "start-mysql.ps1")
try {
    & $VenvPy (Join-Path $TestDir "test_mysql_smoke.py")
    if ($LASTEXITCODE -ne 0) { throw "MySQL smoke test failed ($LASTEXITCODE)" }
} finally {
    & (Join-Path $PSScriptRoot "stop-mysql.ps1")
}

Write-Output "=== [3/4] MONGODB 8.0 + MONGOSH SMOKE TEST ==="
& (Join-Path $PSScriptRoot "start-mongodb.ps1")
try {
    & $VenvPy (Join-Path $TestDir "test_mongodb_smoke.py")
    if ($LASTEXITCODE -ne 0) { throw "MongoDB smoke test failed ($LASTEXITCODE)" }
} finally {
    & (Join-Path $PSScriptRoot "stop-mongodb.ps1")
}

Write-Output "=== [4/4] INTEGRATION SMOKE TEST (MYSQL -> LOG -> SPARK -> MONGODB -> MQL) ==="
& $VenvPy (Join-Path $TestDir "test_integration_smoke.py")
if ($LASTEXITCODE -ne 0) { throw "Integration smoke test failed ($LASTEXITCODE)" }

Write-Output "ALL PHASE 1 SMOKE TESTS PASSED."
exit 0
