# Keeps the Hivedeck API reachable. Task Scheduler runs this every minute;
# it starts Uvicorn only when nothing is listening on the API port.
$ErrorActionPreference = 'Stop'
$port = 8001
if (Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue) { exit 0 }

$root = $PSScriptRoot
$python = Join-Path $root 'backend\.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) { exit 0 }
$logs = Join-Path $root 'logs'
if (-not (Test-Path -LiteralPath $logs)) { New-Item -ItemType Directory -Path $logs | Out-Null }

$env:COMMAND_CENTRE_PROJECT_ROOT = $root
$env:COMMAND_CENTRE_API_HOST = '0.0.0.0'
$env:COMMAND_CENTRE_API_PORT = '8001'
$env:COMMAND_CENTRE_MUSIC_API = 'http://100.100.248.8:1791'
$env:COMMAND_CENTRE_MUSIC_SERVER = '100.100.248.8'

# --headless prevents a console window flashing on every restart.
Start-Process -FilePath 'conhost.exe' `
    -ArgumentList @('--headless', "`"$python`"", '-m', 'uvicorn', 'app.main:app', '--host', '0.0.0.0', '--port', '8001') `
    -WorkingDirectory (Join-Path $root 'backend') -WindowStyle Hidden `
    -RedirectStandardOutput (Join-Path $logs 'backend.out.log') `
    -RedirectStandardError (Join-Path $logs 'backend.err.log')
