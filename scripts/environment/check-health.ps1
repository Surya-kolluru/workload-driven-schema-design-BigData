<#
.SYNOPSIS
  Checks health, versions, disk free space, RAM, and port state for the project environment.
  Does not modify files or start/stop services.
#>
$ErrorActionPreference = "Continue"

$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$failures = 0

function Check-Item([string]$Label, [bool]$Ok, [string]$Detail) {
    $tag = if ($Ok) { "PASS" } else { "FAIL" }
    Write-Output ("[{0}] {1,-28} {2}" -f $tag, $Label, $Detail)
    if (-not $Ok) { $script:failures++ }
}

$os = Get-CimInstance Win32_OperatingSystem
$freeRamGB = [math]::Round($os.FreePhysicalMemory / 1MB, 2)
$dFreeGB = [math]::Round((Get-PSDrive D).Free / 1GB, 2)
$cFreeGB = [math]::Round((Get-PSDrive C).Free / 1GB, 2)
Check-Item "RAM Free" ($freeRamGB -ge 1.0) "$freeRamGB GB free"
Check-Item "Disk D: Free" ($dFreeGB -ge 10.0) "$dFreeGB GB free (min 10 GB)"
Check-Item "Disk C: Free" ($cFreeGB -ge 10.0) "$cFreeGB GB free (min 10 GB)"

$venvPy = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
$pyVer = if (Test-Path $venvPy) { (& $venvPy --version 2>&1) -join " " } else { "MISSING" }
Check-Item "Python .venv" ($pyVer -eq "Python 3.12.11") $pyVer

$javaExe = Join-Path $ProjectRoot "runtime\jdk17\bin\java.exe"
$jVer = if (Test-Path $javaExe) { ((& $javaExe -version 2>&1 | Select-Object -First 1) -as [string]) } else { "MISSING" }
Check-Item "Portable JDK 17" ($jVer -match '17\.') $jVer

$mysqld = Join-Path $ProjectRoot "runtime\mysql8\bin\mysqld.exe"
$mVer = if (Test-Path $mysqld) { ((& $mysqld --version 2>&1) -join " ") } else { "MISSING" }
Check-Item "Portable MySQL 8.4" ($mVer -match '8\.4\.') $mVer

$mongod = Join-Path $ProjectRoot "runtime\mongodb8\bin\mongod.exe"
$mgVer = if (Test-Path $mongod) { ((& $mongod --version 2>&1 | Select-Object -First 1) -as [string]) } else { "MISSING" }
Check-Item "Portable MongoDB 8.0" ($mgVer -match 'v8\.0\.') $mgVer

$mongosh = Join-Path $ProjectRoot "runtime\mongosh\bin\mongosh.exe"
$msVer = if (Test-Path $mongosh) { ((& $mongosh --version 2>&1) -join " ") } else { "MISSING" }
Check-Item "Portable mongosh" ($msVer -match '^\d+\.\d+') $msVer

foreach ($p in @(3306, 27017)) {
    $l = Get-NetTCPConnection -LocalPort $p -State Listen -ErrorAction SilentlyContinue
    if ($l) {
        Write-Output ("[INFO] Port {0,-23} LISTENING on {1} (PID {2})" -f $p, $l[0].LocalAddress, $l[0].OwningProcess)
    } else {
        Write-Output ("[INFO] Port {0,-23} STOPPED (free)" -f $p)
    }
}

if ($failures -gt 0) {
    Write-Output "HEALTH CHECK FAILED ($failures issue(s))."
    exit 1
}
Write-Output "HEALTH CHECK PASSED."
exit 0
