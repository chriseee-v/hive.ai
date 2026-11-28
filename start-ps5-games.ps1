# Start the PS5 game launcher: a chiaki-ng Remote Play sidecar plus a small
# HTTP bridge that lets the PlayStation tab open games by name.
#
#   .\start-ps5-games.ps1 -NoBrowser   (headless: do not open the web remote tab)
#
# The sidecar's browser remote opens at http://127.0.0.1:8765 - use it to pick
# games visually or to finish manually if name-based launching picks the wrong
# result. The bridge listens on 127.0.0.1:8766 for the dashboard.
# The link keys were migrated from the dashboard's pairing store, so no second
# PIN is needed.
#
# IMPORTANT: this script starts deterministic dashboard automation only - it is
# NOT the AI/MCP bridge. Start an AI/MCP server (tools\ps5-mcp.py or
# tools\ps5-agent-remote\mcp_server.py) ONLY while an AI agent is actually
# connected and supervised; see docs/ps5.md.
param([switch]$NoBrowser)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path $PSScriptRoot).Path
$python = Join-Path $root 'backend\.venv\Scripts\python.exe'
$sidecar = Join-Path $root 'tools\ps5-agent-remote'
$logs = Join-Path $root 'logs'
if (-not (Test-Path -LiteralPath $python)) { throw 'Backend venv is missing. Run .\start-command-centre.ps1 first.' }
if (-not (Test-Path -LiteralPath (Join-Path $sidecar 'native\ps5bridge.dll'))) { throw 'native\ps5bridge.dll is missing in tools\ps5-agent-remote.' }
if (-not (Test-Path -LiteralPath $logs)) { New-Item -ItemType Directory -Path $logs | Out-Null }

function Test-Port([int]$port) {
    $conn = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
    return [bool]$conn
}

if (-not (Test-Port 8765)) {
    # The console gets a DHCP address that can change; read the host the backend
    # last discovered instead of hardcoding an IP that goes stale.
    $ps5State = Join-Path $root '.run\admin\ps5.json'
    if (-not $env:PS5_HOST -and (Test-Path -LiteralPath $ps5State)) {
        try { $env:PS5_HOST = (Get-Content -LiteralPath $ps5State -Raw | ConvertFrom-Json).host } catch {}
    }
    Write-Host "PS5 host: $env:PS5_HOST" -ForegroundColor DarkGray
    Start-Process -FilePath $python -ArgumentList 'server.py' -WorkingDirectory $sidecar -WindowStyle Hidden `
        -RedirectStandardOutput (Join-Path $logs 'ps5-agent-remote.log') `
        -RedirectStandardError (Join-Path $logs 'ps5-agent-remote.err.log')
    Start-Sleep -Seconds 8
    Write-Host 'PS5 Agent Remote started on http://127.0.0.1:8765' -ForegroundColor Cyan
} else {
    Write-Host 'PS5 Agent Remote already running on 8765' -ForegroundColor DarkGray
}

if (-not (Test-Port 8766)) {
    Start-Process -FilePath $python -ArgumentList (Join-Path $root 'tools\ps5-launch-bridge.py') `
        -WorkingDirectory $root -WindowStyle Hidden `
        -RedirectStandardOutput (Join-Path $logs 'ps5-launch-bridge.log') `
        -RedirectStandardError (Join-Path $logs 'ps5-launch-bridge.err.log')
    Start-Sleep -Seconds 3
    Write-Host 'Launch bridge started on http://127.0.0.1:8766' -ForegroundColor Cyan
} else {
    Write-Host 'Launch bridge already running on 8766' -ForegroundColor DarkGray
}

if (-not $NoBrowser) { Start-Process 'http://127.0.0.1:8765' }
Write-Host ''
Write-Host 'Use the web remote to pick games visually (http://127.0.0.1:8765). The PlayStation tab can also open one by name.' -ForegroundColor Cyan
