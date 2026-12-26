param([string]$Base = "https://desktop-ndrsn54.tail3527b6.ts.net")
$ErrorActionPreference = "Continue"
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$Host.UI.RawUI.WindowTitle = "TFART_AI build"

$token = (Get-Content "D:\LongJiang\state\bridge_token.txt" -Raw).Trim()
Write-Host "=============================================="
Write-Host " TFART_AI release build"
Write-Host (" remote : " + $Base)
Write-Host (" token  : " + $token)
Write-Host "=============================================="

$env:Path = "C:\build\tools;D:\flutter\bin;" + $env:Path
Set-Location "C:\build\TouchFishClient"

Write-Host "[1/4] building..."
$t0 = Get-Date
& flutter.bat build windows --release "--dart-define=BOT_BRIDGE_BASE=$Base" "--dart-define=BOT_BRIDGE_TOKEN=$token" 2>&1 | Select-Object -Last 4 | ForEach-Object { "  $_" }
Write-Host ("[1/4] done in " + [int]((Get-Date)-$t0).TotalSeconds + " s")

Write-Host "[2/4] deploying..."
$src = "C:\build\TouchFishClient\build\windows\x64\runner\Release"
$dst = "D:\LongJiang\TouchFishClient-build"
Get-Process touchfish_client -ErrorAction SilentlyContinue | Stop-Process -Force
Start-Sleep -Seconds 3
Copy-Item (Join-Path $src "*") $dst -Recurse -Force -ErrorAction SilentlyContinue
Write-Host ("[2/4] deployed -> " + $dst)

Write-Host "[3/4] packing zip..."
$stage = "D:\LongJiang\_pkg\TFART_AI"
$zip = "C:\Users\mazhenping\Desktop\TFART_AI.zip"
if (Test-Path "D:\LongJiang\_pkg") { Remove-Item "D:\LongJiang\_pkg" -Recurse -Force -ErrorAction SilentlyContinue }
New-Item -ItemType Directory -Path $stage -Force | Out-Null
Copy-Item (Join-Path $dst "*") $stage -Recurse -Force

$lines = @()
$lines += "TFART_AI - TouchFish client with BOT panel"
$lines += "=========================================="
$lines += ""
$lines += "1. Unzip to any folder"
$lines += "2. Run touchfish_client.exe"
$lines += "3. Default server: touchfish.xin:7001 (main server)"
$lines += "4. Left sidebar: BOT icon between Forum and Account"
$lines += ""
$lines += "BOT panel calls the remote device of ZhouYe."
$lines += "If offline you will see the QQ:3589697324 notice."
$lines += ""
$lines += ("build: " + (Get-Date -Format "yyyy-MM-dd HH:mm"))
$lines += ""
$lines += "SHUOMING:"
$lines += ""
$lines += [char]0x5F88 + [char]0x62B1 + [char]0x6B49 + ", ZhouYe cannot keep LongJiang online 24/7"
[IO.File]::WriteAllLines((Join-Path $stage "README.txt"), $lines, (New-Object Text.UTF8Encoding($true)))

if (Test-Path $zip) { Remove-Item $zip -Force }
Compress-Archive -Path (Join-Path $stage "*") -DestinationPath $zip -CompressionLevel Optimal -Force
Get-Item $zip | ForEach-Object { Write-Host ("[3/4] " + $_.FullName + "  " + [math]::Round($_.Length/1MB,1) + " MB") }

Write-Host "[4/4] launching client..."
Start-Process -FilePath (Join-Path $dst "touchfish_client.exe") -WorkingDirectory $dst | Out-Null
Write-Host "[4/4] done"
Write-Host ""
Write-Host "ALL DONE - upload the zip now"
Start-Sleep -Seconds 300
