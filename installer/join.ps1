# Hivedeck device join (Windows) — run from an invite link.
#   irm https://raw.githubusercontent.com/chriseee-v/hive.ai/main/installer/join.ps1 | iex
# Requires: the invitation pairing code is passed via HIVEDECK_PAIRING_CODE.
$ErrorActionPreference = 'Stop'
$code = $env:HIVEDECK_PAIRING_CODE
if (-not $code) { throw "HIVEDECK_PAIRING_CODE is not set" }

$hub = if ($env:HIVEDECK_HUB_URL) { $env:HIVEDECK_HUB_URL } else { "https://hivedeck.perch-kingsnake.ts.net:8787" }
$root = Join-Path $env:USERPROFILE "hivedeck"
$app = Join-Path $root "app"
$venv = Join-Path $root ".venv"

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

Write-Host "Installing local Hivedeck node dependencies..." -ForegroundColor DarkCyan
if (-not (Test-Path (Join-Path $venv "Scripts\python.exe"))) {
    & $python -m venv $venv
}
$nodePython = Join-Path $venv "Scripts\python.exe"
$nodePythonw = Join-Path $venv "Scripts\pythonw.exe"
& $nodePython -m pip install --quiet --upgrade pip 2>&1 | Out-Null
& $nodePython -m pip install --quiet `
    fastapi uvicorn pydantic pydantic-settings jinja2 h2 importlib-metadata `
    httpx psutil websockets python-dotenv bleak pycaw comtypes 2>&1 | Out-Null

$userToken = if ($env:HIVEDECK_USER_TOKEN) { $env:HIVEDECK_USER_TOKEN } else { "" }
$mcpEnv = Join-Path $root "mcp-environment.ps1"
$mcpLines = @(
    "`$env:HIVEDECK_API = '$hub/api'",
    "`$env:HIVEDECK_MACHINE = '$env:COMPUTERNAME'"
)
if ($userToken) { $mcpLines += "`$env:HIVEDECK_USER_TOKEN = '$userToken'" }
$mcpLines | Set-Content -Path $mcpEnv -Encoding utf8

# Register the local MCP server in clients already installed on this PC.
$env:HIVEDECK_API = "$hub/api"
$env:HIVEDECK_MACHINE = $env:COMPUTERNAME
if ($userToken) { $env:HIVEDECK_USER_TOKEN = $userToken }
& $nodePython (Join-Path $app "tools\hivedeck-mcp.py") --install-config 2>&1 | ForEach-Object { Write-Host $_ }

# Start only for this session. Nothing is registered as a Windows service or
# scheduled task. The user can stop both processes with stop-hivedeck.ps1.
$backend = Start-Process -FilePath $nodePythonw -ArgumentList "-m uvicorn app.main:app --host 127.0.0.1 --port 8001" -WorkingDirectory (Join-Path $app "backend") -WindowStyle Hidden -PassThru
$agent = Start-Process -FilePath $nodePythonw -ArgumentList "agent.py" -WorkingDirectory (Join-Path $app "hub\agent") -WindowStyle Hidden -PassThru
Set-Content -Path (Join-Path $root "backend.pid") -Value $backend.Id -Encoding ascii
Set-Content -Path (Join-Path $root "agent.pid") -Value $agent.Id -Encoding ascii
@"
`$root = '$root'
foreach (`$name in @('backend.pid', 'agent.pid')) {
  `$file = Join-Path `$root `$name
  if (Test-Path `$file) {
    `$id = Get-Content `$file | Select-Object -First 1
    Stop-Process -Id ([int]`$id) -Force -ErrorAction SilentlyContinue
    Remove-Item `$file -Force -ErrorAction SilentlyContinue
  }
}
Write-Host 'Hivedeck connector stopped.'
"@ | Set-Content -Path (Join-Path $root "stop-hivedeck.ps1") -Encoding utf8

Write-Host "Joined for this session. Local backend, Boji support, MCP, and device agent are installed." -ForegroundColor Green
Write-Host "Stop it with: powershell -ExecutionPolicy Bypass -File $root\stop-hivedeck.ps1" -ForegroundColor DarkCyan
Write-Host "Configure the lights once with: $nodePython $app\bojia_control.py --scan" -ForegroundColor DarkCyan
Write-Host "MCP is configured for the Hivedeck hub, but no OpenCode account credentials were copied." -ForegroundColor DarkCyan
