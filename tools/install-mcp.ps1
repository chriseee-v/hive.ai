# Hivedeck MCP Server installer for Windows
# Run: powershell -ExecutionPolicy Bypass -File install-mcp.ps1
$ErrorActionPreference = 'Stop'
$api = if ($env:HIVEDECK_API) { $env:HIVEDECK_API } else { "http://127.0.0.1:8787/api" }

Write-Host "=== Hivedeck MCP Server installer ===" -ForegroundColor Cyan

# Find Python
$python = $null
foreach ($p in @("python","python3")) {
    $cmd = Get-Command $p -ErrorAction SilentlyContinue
    if ($cmd) { $python = $cmd.Source; break }
}
if (-not $python) {
    $common = @(
        "C:\Users\$env:USERNAME\AppData\Local\Programs\Python\Python312\python.exe",
        "C:\Users\$env:USERNAME\AppData\Local\Programs\Python\Python311\python.exe",
        "C:\Python312\python.exe",
        "C:\Python311\python.exe"
    )
    foreach ($p in $common) { if (Test-Path $p) { $python = $p; break } }
}
if (-not $python) { Write-Host "ERROR: Python 3.10+ required" -ForegroundColor Red; exit 1 }
Write-Host "Python: $python"

# Check/install mcp
& $python -c "import mcp, httpx" 2>&1 | Out-Null
if ($LASTEXITCODE -ne 0) {
    Write-Host "Installing mcp and httpx..."
    & $python -m pip install mcp httpx --quiet 2>&1 | Out-Null
}

# Download MCP server
$installDir = Join-Path $env:USERPROFILE ".hivedeck"
New-Item -ItemType Directory -Force -Path $installDir | Out-Null
$url = "https://raw.githubusercontent.com/chriseee-v/hive.ai/main/tools/hivedeck-mcp.py"
Invoke-WebRequest -Uri $url -OutFile (Join-Path $installDir "hivedeck-mcp.py") -UseBasicParsing

# Create wrapper .cmd
$wrapper = "@echo off`nset HIVEDECK_API=$api`n`"$python`" `"%USERPROFILE%\.hivedeck\hivedeck-mcp.py`" %*"
$wrapper | Out-File -FilePath (Join-Path $installDir "hivedeck-mcp.cmd") -Encoding ascii

# Add to PATH
$userPath = [Environment]::GetEnvironmentVariable("Path", "User")
if ($userPath -notlike "*$installDir*") {
    [Environment]::SetEnvironmentVariable("Path", "$userPath;$installDir", "User")
    Write-Host "Added $installDir to PATH (restart terminal to apply)"
}

Write-Host ""
Write-Host "Installed! Test with: hivedeck-mcp" -ForegroundColor Green
Write-Host ""
Write-Host "MCP config for Claude Desktop / Cursor / etc:"
Write-Host '  {'
Write-Host '    "mcpServers": {'
Write-Host '      "hivedeck": {'
Write-Host '        "command": "hivedeck-mcp",'
Write-Host '        "args": [],'
Write-Host "        `"env`": { `"HIVEDECK_API`": `"$api`" }"
Write-Host '      }'
Write-Host '    }'
Write-Host '  }'
Write-Host ""
Write-Host "For Claude Desktop: add to %APPDATA%\Claude\claude_desktop_config.json"
Write-Host "For Cursor: add to ~/.cursor/mcp.json"
