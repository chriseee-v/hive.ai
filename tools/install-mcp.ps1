# Hivedeck MCP server installer (Windows)
#
#   $env:HIVEDECK_PASSWORD = 'hub-admin-password'
#   irm https://raw.githubusercontent.com/chriseee-v/hive.ai/main/tools/install-mcp.ps1 | iex
#
# Options (environment):
#   HIVEDECK_API       hub API base (default https://hivedeck.perch-kingsnake.ts.net/api;
#                      automatically switched to http://127.0.0.1:8787/api when a
#                      local hub is present)
#   HIVEDECK_USER      hub username (default admin)
#   HIVEDECK_PASSWORD  hub password (required for first run)

$ErrorActionPreference = 'Stop'

$raw = 'https://raw.githubusercontent.com/chriseee-v/hive.ai/main/tools/hivedeck-mcp.py'
$dir = Join-Path $env:USERPROFILE '.hivedeck'
$target = Join-Path $dir 'hivedeck-mcp.py'

Write-Host '=== Hivedeck MCP server installer ===' -ForegroundColor Cyan

$py = $null
foreach ($cand in @('python3', 'python', 'py')) {
    $cmd = Get-Command $cand -ErrorAction SilentlyContinue
    if (-not $cmd) { continue }
    $ver = & $cand --version 2>&1
    if ("$ver" -match 'Python 3') { $py = $cand; break }
}
if (-not $py) {
    Write-Host 'ERROR: Python 3.8+ is required. Install it from python.org and re-run.' -ForegroundColor Red
    exit 1
}
Write-Host "python: $py ($(& $py --version 2>&1))"

New-Item -ItemType Directory -Force -Path $dir | Out-Null
Write-Host 'downloading server...'
try {
    Invoke-WebRequest -Uri $raw -OutFile $target -UseBasicParsing
} catch {
    Write-Host "ERROR: could not download $raw" -ForegroundColor Red
    Write-Host "       (private repo? copy tools\hivedeck-mcp.py to $target manually)"
    exit 1
}

if (-not $env:HIVEDECK_API) { $env:HIVEDECK_API = 'https://hivedeck.perch-kingsnake.ts.net/api' }
if (-not $env:HIVEDECK_USER) { $env:HIVEDECK_USER = 'admin' }
if (-not $env:HIVEDECK_PASSWORD) {
    $secure = Read-Host "hub password for $env:HIVEDECK_USER" -AsSecureString
    $env:HIVEDECK_PASSWORD = [Runtime.InteropServices.Marshal]::PtrToStringAuto(
        [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure))
}

Write-Host ''
Write-Host 'registering with local MCP clients...'
& $py $target --install-config

Write-Host ''
Write-Host 'checking connectivity...'
& $py $target --selftest

Write-Host ''
Write-Host 'Done. Restart your MCP client (T3 Code, Claude Desktop, Cursor, opencode).' -ForegroundColor Green
