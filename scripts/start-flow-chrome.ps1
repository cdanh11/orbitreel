# 1-Click Chrome/Edge CDP Launcher for Google Flow (gflow-cli)
$ErrorActionPreference = "Stop"

$Port = 9222
$UserDataDir = "D:\Projects\video-tool\data\flow-chrome-profile"
$TargetUrl = "https://flow.google.com"

New-Item -ItemType Directory -Force -Path $UserDataDir | Out-Null

$Candidates = @(
    "$env:ProgramFiles\Google\Chrome\Application\chrome.exe",
    "${env:ProgramFiles(x86)}\Google\Chrome\Application\chrome.exe",
    "$env:LocalAppData\Google\Chrome\Application\chrome.exe",
    "$env:ProgramFiles\Microsoft\Edge\Application\msedge.exe",
    "${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe"
)

$BrowserExe = $null
foreach ($path in $Candidates) {
    if ($path -and (Test-Path $path)) {
        $BrowserExe = $path
        break
    }
}

if (-not $BrowserExe) {
    $cmd = Get-Command chrome.exe, msedge.exe -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($cmd) {
        $BrowserExe = $cmd.Source
    }
}

if (-not $BrowserExe) {
    Write-Error "Khong tim thay Google Chrome hoac Microsoft Edge. Vui long cai dat Chrome roi thu lai."
    exit 1
}

Write-Host "Dang khoi dong trinh duyet CDP tai cong $Port ..." -ForegroundColor Cyan
Write-Host "Browser: $BrowserExe" -ForegroundColor DarkGray
Write-Host "Profile: $UserDataDir" -ForegroundColor DarkGray
Write-Host ""
Write-Host "Đăng nhập flow.google.com xong giữ cửa sổ này mở để OrbitReel tự dùng 45/50 credit/ngày" -ForegroundColor Green

Start-Process -FilePath $BrowserExe -ArgumentList @(
    "--remote-debugging-port=$Port",
    "--user-data-dir=$UserDataDir",
    "--no-first-run",
    "--no-default-browser-check",
    $TargetUrl
)
