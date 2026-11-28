$ErrorActionPreference = 'Stop'
$ruleName = 'Hive Orbit T3 LAN 3773'
if (-not (Get-NetFirewallRule -DisplayName $ruleName -ErrorAction SilentlyContinue)) {
    New-NetFirewallRule -DisplayName $ruleName -Direction Inbound -Action Allow -Protocol TCP -LocalPort 3773 -Profile Private -Description 'Allow paired LAN devices to reach the local T3 Code UI.' | Out-Null
    Write-Host "Created Windows Firewall rule: $ruleName" -ForegroundColor Green
} else {
    Write-Host "Windows Firewall rule already exists: $ruleName" -ForegroundColor DarkGray
}
