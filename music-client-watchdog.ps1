# Keeps the Windows snapclient joined to the chill-music container.
# Runs from Task Scheduler every minute; does nothing when the client is healthy.
$ErrorActionPreference = 'Stop'
$exe = Join-Path $PSScriptRoot '.run\music\snapclient\snapclient.exe'
if (-not (Test-Path -LiteralPath $exe)) { exit 0 }

$ip = $env:COMMAND_CENTRE_MUSIC_SERVER
if (-not $ip) {
    $ip = Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue |
        Where-Object { $_.IPAddress -notlike '169.254.*' -and $_.IPAddress -ne '127.0.0.1' -and $_.SkipAsSource -eq $false } |
        Select-Object -First 1 -ExpandProperty IPAddress
}
if (-not $ip) { $ip = '127.0.0.1' }

# The Music tab writes the chosen output here; fall back to the env override,
# then to the Echo Pop. Device GUIDs come from: snapclient.exe --list
$deviceFile = Join-Path $PSScriptRoot 'deploy\music\data\device'
$device = $env:COMMAND_CENTRE_MUSIC_DEVICE
if (Test-Path -LiteralPath $deviceFile) {
    $saved = (Get-Content -LiteralPath $deviceFile -Raw).Trim()
    if ($saved) { $device = $saved }
}
if (-not $device) { $device = '{0.0.0.00000000}.{41784ae4-2e74-467f-adb3-e951b599de1b}' }

if (-not (Get-Process -Name snapclient -ErrorAction SilentlyContinue)) {
    Start-Process -FilePath $exe `
        -ArgumentList @('--hostID', 'this-pc', '-s', $device, '--logsink', 'stderr', '--logfilter', '*:notice', "tcp://${ip}:1704") `
        -WorkingDirectory (Split-Path -LiteralPath $exe) -WindowStyle Hidden
}
