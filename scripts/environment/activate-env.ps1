<#
.SYNOPSIS
  Activates project-local environment variables strictly for the current PowerShell process.
  Never modifies user or system PATH, JAVA_HOME, or registry settings.
#>
$ErrorActionPreference = "Stop"

$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$VenvDir     = Join-Path $ProjectRoot ".venv"
$VenvScripts = Join-Path $VenvDir "Scripts"
$VenvPython  = Join-Path $VenvScripts "python.exe"
$JdkDir      = Join-Path $ProjectRoot "runtime\jdk17"
$JdkBin      = Join-Path $JdkDir "bin"
$SparkScratch = Join-Path $ProjectRoot "data\spark_scratch"
$TmpDir      = Join-Path $ProjectRoot "runtime\tmp"
$UvCache     = Join-Path $ProjectRoot "runtime\cache\uv"

foreach ($p in @($VenvPython, (Join-Path $JdkBin "java.exe"))) {
    if (-not (Test-Path $p)) {
        Write-Error "Missing required runtime component: $p"
        exit 1
    }
}

New-Item -ItemType Directory -Force -Path $SparkScratch, $TmpDir, $UvCache | Out-Null

$env:PROJECT_ROOT          = $ProjectRoot
$env:VIRTUAL_ENV           = $VenvDir
$env:JAVA_HOME             = $JdkDir
$env:PYSPARK_PYTHON        = Join-Path $PSScriptRoot "pyspark_worker_win.cmd"
$env:PYSPARK_DRIVER_PYTHON = $VenvPython
$env:SPARK_LOCAL_DIRS      = $SparkScratch
$env:UV_CACHE_DIR          = $UvCache
$env:TMP                   = $TmpDir
$env:TEMP                  = $TmpDir
$env:SPARK_LOCAL_IP        = "127.0.0.1"

$prepend = @($VenvScripts, $JdkBin)
$current = $env:PATH -split ';' | Where-Object { $_ -ne '' -and ($prepend -notcontains $_) }
$env:PATH = (($prepend + $current) -join ';')

Write-Output "Activated project-local environment (process scope only):"
Write-Output "  PROJECT_ROOT : $env:PROJECT_ROOT"
Write-Output "  VIRTUAL_ENV  : $env:VIRTUAL_ENV"
Write-Output "  JAVA_HOME    : $env:JAVA_HOME"
Write-Output "  SPARK_LOCAL  : $env:SPARK_LOCAL_DIRS"
Write-Output "  TMP/TEMP     : $env:TMP"
