# Run as Administrator (right-click -> Run with PowerShell as Administrator)
# Removes the WinZip Folding@Home auto-start that pins the CPU/fan at 100%.
$ErrorActionPreference = 'Stop'

if (-not ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
        [Security.Principal.WindowsBuiltInRole]::Administrator)) {
    Write-Host 'ERROR: This script must be run as Administrator.' -ForegroundColor Red
    exit 1
}

$runKey = 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Run'
$name = 'WinZip FAH'

if (Get-ItemProperty -Path $runKey -Name $name -ErrorAction SilentlyContinue) {
    Remove-ItemProperty -Path $runKey -Name $name -Force
    Write-Host "Removed startup entry: $runKey\$name" -ForegroundColor Green
} else {
    Write-Host "Startup entry '$name' was already absent." -ForegroundColor Yellow
}

# Stop any Folding@Home workers that may be running
Stop-Process -Name 'WzBGTools64','WzBGTToolsManager64','FAHWindow64','FAHConsole','FAH' -Force -ErrorAction SilentlyContinue
Write-Host 'Stopped any running WinZip Folding@Home processes.' -ForegroundColor Green

Write-Host ''
Write-Host 'Done. The fan should now idle. You may also want to disable "WinZip Preloader"' -ForegroundColor Cyan
Write-Host 'in Task Manager > Startup if WinZip keeps relaunching background tools.' -ForegroundColor Cyan
