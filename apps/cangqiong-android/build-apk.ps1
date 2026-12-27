# Build APK (Windows PowerShell)
# Usage: powershell -ExecutionPolicy Bypass -File .\build-apk.ps1 -Toolchain G:\Downloads\zy\tools -Task assembleRelease
param(
    [string]$Toolchain = "G:\Downloads\zy\tools",
    [string]$Task = "assembleDebug"
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path

$env:JAVA_HOME = Join-Path $Toolchain "jdk\jdk-17.0.2"
$env:ANDROID_HOME = Join-Path $Toolchain "android-sdk"
$env:ANDROID_SDK_ROOT = $env:ANDROID_HOME
$env:ANDROID_USER_HOME = Join-Path $Toolchain "android-user"
$env:GRADLE_USER_HOME = Join-Path $Toolchain "gradle-home"
$env:TEMP = Join-Path $Toolchain "tmp"
$env:TMP = $env:TEMP
$env:PATH = (Join-Path $env:JAVA_HOME "bin") + ";" + $env:PATH

New-Item -ItemType Directory -Force -Path $env:TEMP | Out-Null
New-Item -ItemType Directory -Force -Path $env:ANDROID_USER_HOME | Out-Null

$gradle = Join-Path $Toolchain "gradle\gradle-8.11.1\bin\gradle.bat"
if (-not (Test-Path $gradle)) { throw "Gradle not found: $gradle" }

& $gradle -p $ProjectRoot $Task --console=plain
if ($LASTEXITCODE -ne 0) { throw "Build failed (exit $LASTEXITCODE)" }

Write-Host ""
Write-Host "Output:"
Get-ChildItem (Join-Path $ProjectRoot "app\build\outputs\apk") -Recurse -Filter *.apk | ForEach-Object {
    Write-Host ("  " + $_.FullName + "  (" + [math]::Round($_.Length / 1MB, 2) + " MB)")
}
