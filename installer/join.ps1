# Hivedeck device join (Windows) — run from an invite link.
#   irm https://raw.githubusercontent.com/chriseee-v/hive.ai/main/installer/join.ps1 | iex
# Requires: the invitation pairing code is passed via HIVEDECK_PAIRING_CODE.
$ErrorActionPreference = 'Stop'
$code = $env:HIVEDECK_PAIRING_CODE
if (-not $code) { throw "HIVEDECK_PAIRING_CODE is not set" }

$hub = if ($env:HIVEDECK_HUB_URL) { $env:HIVEDECK_HUB_URL } else { "https://hivedeck.perch-kingsnake.ts.net:8787" }
$root = Join-Path $env:USERPROFILE "hivedeck"
$app = Join-Path $root "app"

Write-Host "=== Joining Hivedeck ===" -ForegroundColor Cyan
if (-not (Test-Path (Join-Path $app ".git"))) {
    New-Item -ItemType Directory -Force -Path $root | Out-Null
    git clone --depth 1 https://github.com/chriseee-v/hive.ai.git $app
} else {
    git -C $app pull --ff-only
}

$agentDir = Join-Path $app "hub\agent"
New-Item -ItemType Directory -Force -Path $agentDir | Out-Null

$lines = @(
    "HUB_URL=$hub",
    "PAIRING_CODE=$code",
    "DEVICE_NAME=$env:COMPUTERNAME",
    "DEVICE_CAPABILITIES=status,shell,windows,hivedeck,ps5,music,lights",
    "AGENT_LOG_FILE=$(Join-Path $agentDir 'logs\hive-agent.log')",
    "DEVICE_TOKEN_FILE=$(Join-Path $agentDir '.device_token')"
)
$lines | Set-Content -Path (Join-Path $agentDir ".env") -Encoding ascii

$python = (Get-Command python -ErrorAction SilentlyContinue).Source
if (-not $python) { $python = (Get-Command py -ErrorAction SilentlyContinue).Source }
if (-not $python) { throw "Python 3 is required" }
& $python -m pip install --quiet httpx psutil websockets python-dotenv 2>&1 | Out-Null

$pyw = $python -replace 'python\.exe$', 'pythonw.exe'
Start-Process -FilePath $pyw -ArgumentList "agent.py" -WorkingDirectory $agentDir -WindowStyle Hidden
Write-Host "Joined. This device will appear in the Machines map." -ForegroundColor Green
