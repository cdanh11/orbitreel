# Go bo Windows Scheduled Task cua OrbitReel backend.
[CmdletBinding(SupportsShouldProcess = $true)]
param(
    [string]$TaskName = 'OrbitReelBackend'
)

$ErrorActionPreference = 'Stop'
$existing = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue

if (-not $existing) {
    Write-Host "Khong tim thay Scheduled Task '$TaskName', bo qua."
    exit 0
}

if ($PSCmdlet.ShouldProcess($TaskName, 'Unregister Scheduled Task for OrbitReel backend')) {
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
    Write-Host "Da go bo Scheduled Task '$TaskName'."
}
