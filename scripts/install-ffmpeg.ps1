# Tai ffmpeg ban static (gyan.dev) vao tools/.
# Bo qua neu ffmpeg.exe da ton tai.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$tools = Join-Path $root 'tools'
$zip = Join-Path $tools 'ffmpeg-release.zip'
$tmp = Join-Path $tools '_ff'

if (Test-Path (Join-Path $tools 'ffmpeg.exe')) {
    Write-Host 'ffmpeg.exe da co san trong tools/, bo qua.'
    exit 0
}

New-Item -ItemType Directory -Force -Path $tools | Out-Null
Write-Host 'Dang tai ffmpeg ban essentials (~110 MB)...'
Invoke-WebRequest -Uri 'https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip' -OutFile $zip
Write-Host 'Dang giai nen...'
Expand-Archive -Path $zip -DestinationPath $tmp -Force
$inner = Get-ChildItem $tmp -Directory | Select-Object -First 1
Copy-Item (Join-Path $inner.FullName 'bin\ffmpeg.exe') $tools -Force
Copy-Item (Join-Path $inner.FullName 'bin\ffprobe.exe') $tools -Force
Remove-Item $tmp -Recurse -Force
Remove-Item $zip -Force
Write-Host 'Xong: tools\ffmpeg.exe va tools\ffprobe.exe'
