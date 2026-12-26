param(
    [string]$ZipPath = "C:\Users\mazhenping\Desktop\V2.1.5.zip",
    [ValidateSet("on", "off", "any")]
    [string]$ExpectedFlag = "any"
)

$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.IO.Compression.FileSystem

$errors = @()
$warns = @()

# 1) 收款码文件
$payDir = "D:\LongJiang\assets"
$qrs = @{
    "微信" = Join-Path $payDir "pay_wechat.png"
    "支付宝" = Join-Path $payDir "pay_alipay.png"
}
foreach ($k in $qrs.Keys) {
    $p = $qrs[$k]
    if (-not (Test-Path $p)) { $errors += "缺少收款码：$p"; continue }
    $size = (Get-Item $p).Length
    if ($size -lt 10KB) { $errors += "$k 收款码小于 10KB：$p" }
    else { Write-Host ("  [OK] $k 收款码 " + [math]::Round($size/1KB) + " KB") }
}

# 2) 支付开关
$flag = "D:\LongJiang\state\pay_open.flag"
$isOn = Test-Path $flag
Write-Host ("  支付入口: " + $(if ($isOn) { "ON" } else { "OFF" }))
if ($ExpectedFlag -ne "any") {
    if ($ExpectedFlag -eq "on" -and -not $isOn) { $errors += "期望支付入口 ON，但 pay_open.flag 不存在" }
    if ($ExpectedFlag -eq "off" -and $isOn) { $errors += "期望支付入口 OFF，但 pay_open.flag 仍存在" }
}

# 3) zip 内容
if (-not (Test-Path $ZipPath)) {
    $errors += "找不到 zip：$ZipPath"
} else {
    $z = [IO.Compression.ZipFile]::OpenRead($ZipPath)
    try {
        $payEntries = $z.Entries | Where-Object { $_.FullName -like "*pay_*" }
        if ($payEntries) {
            foreach ($e in $payEntries) { $errors += "zip 内含收款码文件：" + $e.FullName }
        } else {
            Write-Host "  [OK] zip 内无收款码文件"
        }
        $html = $z.Entries | Where-Object { $_.FullName -eq "_internal\web\cangqiong.html" } | Select-Object -First 1
        if (-not $html) {
            $errors += "zip 内找不到 _internal\web\cangqiong.html"
        } else {
            $tmp = Join-Path $env:TEMP ("paycheck_" + [guid]::NewGuid().ToString("N") + ".html")
            [IO.Compression.ZipFileExtensions]::ExtractToFile($html, $tmp, $true)
            $txt = [IO.File]::ReadAllText($tmp)
            if ($txt -match "data:image/png;base64,[A-Za-z0-9+/]{500,}") { $warns += "zip 内 HTML 含较大 base64 图片（确认不是收款码）" }
            if ($txt -notmatch "payQrWx") { $warns += "HTML 中未找到充值入口代码（可能被误删）" }
            Remove-Item $tmp -Force -ErrorAction SilentlyContinue
        }
        Write-Host ("  zip 条目数: " + $z.Entries.Count + "  大小: " + [math]::Round((Get-Item $ZipPath).Length/1MB,1) + " MB")
    } finally {
        $z.Dispose()
    }
}

Write-Host ""
if ($errors.Count -gt 0) {
    Write-Host "❌ 打包前自检失败：" -ForegroundColor Red
    $errors | ForEach-Object { Write-Host ("   - " + $_) -ForegroundColor Red }
    exit 1
}
if ($warns.Count -gt 0) {
    $warns | ForEach-Object { Write-Host ("⚠️  " + $_) -ForegroundColor Yellow }
}
Write-Host "✅ 打包前自检通过" -ForegroundColor Green
exit 0
