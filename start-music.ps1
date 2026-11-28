# Synced music for the Command Centre (deploy/music): snapserver + the URL player.
#   .\start-music.ps1                 build (first run) and start the container
#   .\start-music.ps1 -NoBuild        start it again without rebuilding
#   .\start-music.ps1 -InstallClient  also download and run the Windows snapclient
#   docker compose -f deploy/music/docker-compose.yml down   stop it
param(
    [switch]$NoBuild,
    [switch]$InstallClient
)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path $PSScriptRoot).Path
$dir = Join-Path $root 'deploy\music'
$data = Join-Path $dir 'data'
New-Item -ItemType Directory -Force -Path $data | Out-Null

$token = Join-Path $data 'token'
if (-not (Test-Path -LiteralPath $token) -or -not (Get-Item -LiteralPath $token).Length) {
    $bytes = [byte[]]::new(32)
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try { $rng.GetBytes($bytes) } finally { $rng.Dispose() }
    $value = [Convert]::ToBase64String($bytes).TrimEnd('=').Replace('/', 'x').Replace('+', 'y')
    [IO.File]::WriteAllText($token, $value)
    Write-Host "Created a new music token at $token" -ForegroundColor Green
}

docker info --format '{{.ServerVersion}}' | Out-Null
if ($LASTEXITCODE -ne 0) { throw 'Docker is not running. Start Docker Desktop, then rerun this script.' }

$arguments = @('-f', (Join-Path $dir 'docker-compose.yml'), 'up', '-d')
if (-not $NoBuild) { $arguments += '--build' }
& docker compose @arguments
if ($LASTEXITCODE -ne 0) { throw 'docker compose failed.' }

$ip = Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue |
    Where-Object { $_.IPAddress -notlike '169.254.*' -and $_.IPAddress -ne '127.0.0.1' -and $_.SkipAsSource -eq $false } |
    Select-Object -First 1 -ExpandProperty IPAddress
if (-not $ip) { $ip = '127.0.0.1' }

Write-Host ''
Write-Host 'Music is up:' -ForegroundColor Cyan
Write-Host "  Browser player : http://${ip}:1780"
Write-Host "  Snapclient     : tcp://${ip}:1704"
Write-Host "  Player API     : http://127.0.0.1:1791 (host loopback only)"
Write-Host "  Token file     : $token"
Write-Host '  Deck tab       : Music (the backend reads the token above)'
Write-Host ''

if ($InstallClient) {
    $device = $env:COMMAND_CENTRE_MUSIC_DEVICE
    if (-not $device) { $device = '{0.0.0.00000000}.{41784ae4-2e74-467f-adb3-e951b599de1b}' } # Echo Pop
    $clientDir = Join-Path $root '.run\music\snapclient'
    New-Item -ItemType Directory -Force -Path $clientDir | Out-Null
    $exe = Join-Path $clientDir 'snapclient.exe'
    if (-not (Test-Path -LiteralPath $exe)) {
        $zip = Join-Path $env:TEMP 'snapclient_win64.zip'
        $url = 'https://github.com/snapcast/snapcast/releases/download/v0.34.0/snapclient_win64.zip'
        Write-Host "Downloading $url" -ForegroundColor Cyan
        Invoke-WebRequest -UseBasicParsing -Uri $url -OutFile $zip
        Expand-Archive -LiteralPath $zip -DestinationPath $clientDir -Force
        Remove-Item -LiteralPath $zip -ErrorAction SilentlyContinue
    }
    if (-not (Test-Path -LiteralPath $exe)) { throw "snapclient.exe was not found in $clientDir after extraction." }
    $running = Get-Process -Name snapclient -ErrorAction SilentlyContinue
    if ($running) { $running | Stop-Process -Force }
    Start-Process -FilePath $exe -ArgumentList @('--hostID', 'this-pc', '-s', $device, '--logsink', 'stderr', '--logfilter', '*:notice', "tcp://${ip}:1704") -WorkingDirectory $clientDir -WindowStyle Hidden
    Write-Host "Windows snapclient started as 'this-pc' (PID $((Get-Process -Name snapclient -ErrorAction SilentlyContinue | Select-Object -First 1).Id))." -ForegroundColor Green
    Write-Host 'It plays through the Echo Pop (or COMMAND_CENTRE_MUSIC_DEVICE) in sync with every other snapclient.' -ForegroundColor DarkGray
}
