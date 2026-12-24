# Dang ky Windows Scheduled Task chay OrbitReel backend khi dang nhap.
[CmdletBinding(SupportsShouldProcess = $true)]
param(
    [string]$TaskName = 'OrbitReelBackend'
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$backendDir = Join-Path $root 'backend'
$pythonExe = Join-Path $backendDir '.venv\Scripts\python.exe'

if (-not (Test-Path $pythonExe)) {
    throw "Khong tim thay Python venv tai $pythonExe"
}

$action = New-ScheduledTaskAction `
    -Execute $pythonExe `
    -Argument '-m uvicorn app.main:app --host 127.0.0.1 --port 8000' `
    -WorkingDirectory $backendDir

$trigger = New-ScheduledTaskTrigger -AtLogOn
$settings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -StartWhenAvailable

if ($PSCmdlet.ShouldProcess($TaskName, 'Register Scheduled Task for OrbitReel backend')) {
    Register-ScheduledTask `
        -TaskName $TaskName `
        -Action $action `
        -Trigger $trigger `
        -Settings $settings `
        -Description 'OrbitReel FastAPI Backend Auto-Start (127.0.0.1:8000)' `
        -Force | Out-Null
    Write-Host "Da dang ky Scheduled Task '$TaskName' chay tai $backendDir"
}
