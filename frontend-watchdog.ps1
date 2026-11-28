# Keeps the Vite dashboard reachable. Runs from Task Scheduler every minute and
# starts the dev server only when nothing is listening on the dashboard port.
$ErrorActionPreference = 'Stop'
$port = 3001
if (Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue) { exit 0 }

$frontend = Join-Path $PSScriptRoot 'frontend'
$node = 'C:\Program Files\nodejs\node.exe'
if (-not (Test-Path -LiteralPath $node)) { exit 0 }

$env:VITE_COMMAND_CENTRE_API_PORT = if ($env:COMMAND_CENTRE_API_PORT) { $env:COMMAND_CENTRE_API_PORT } else { '8001' }
$env:VITE_COMMAND_CENTRE_FRONTEND_PORT = '3001'
$env:VITE_COMMAND_CENTRE_FRONTEND_HOST = '0.0.0.0'
$logs = Join-Path $PSScriptRoot 'logs'
if (-not (Test-Path -LiteralPath $logs)) { New-Item -ItemType Directory -Path $logs | Out-Null }

# --headless avoids a console window flashing on every restart.
Start-Process -FilePath 'conhost.exe' `
    -ArgumentList @('--headless', "`"$node`"", 'node_modules/vite/bin/vite.js', 'dev') `
    -WorkingDirectory $frontend -WindowStyle Hidden `
    -RedirectStandardOutput (Join-Path $logs 'frontend.out.log') `
    -RedirectStandardError (Join-Path $logs 'frontend.err.log')
