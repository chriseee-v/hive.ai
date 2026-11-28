param(
    [int]$Port = 3773,
    [switch]$UseNpx
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$t3Home = Join-Path $root '.run\t3-code-command-centre'
$logDir = Join-Path $root 'logs\t3'
New-Item -ItemType Directory -Force -Path $t3Home, $logDir | Out-Null

function Clear-Port {
    param(
        [Parameter(Mandatory = $true)]
        [int[]]$Ports,

        [int]$WaitMs = 800
    )

    foreach ($port in $Ports) {
        $pids = Get-NetTCPConnection -LocalPort $port -ErrorAction SilentlyContinue |
            Select-Object -ExpandProperty OwningProcess -Unique

        if ($pids) {
            Write-Host "Port $port is in use by PID(s): $($pids -join ', '). Killing..." -ForegroundColor Yellow
            foreach ($processId in $pids) {
                try {
                    Stop-Process -Id $processId -Force -ErrorAction Stop
                    Write-Host "  -> Killed PID $processId" -ForegroundColor Green
                }
                catch {
                    Write-Host "  -> Could not kill PID $processId : $_" -ForegroundColor Red
                }
            }
            Start-Sleep -Milliseconds $WaitMs
        }
        else {
            Write-Host "Port $port is free." -ForegroundColor DarkGray
        }
    }
}

Clear-Port -Ports @($Port)
$outLog = Join-Path $logDir 't3.out.log'
$errLog = Join-Path $logDir 't3.err.log'
$arguments = @(
    'serve',
    '--host', '0.0.0.0',
    '--port', "$Port",
    '--lan',
    '--no-browser',
    '--base-dir', $t3Home
)

$cachedT3 = Join-Path $env:USERPROFILE '.t3\runtime\versions\0.1.9\t3.exe'
$command = Get-Command t3 -ErrorAction SilentlyContinue
if ((Test-Path -LiteralPath $cachedT3) -and (-not $UseNpx)) {
    Write-Host "Starting cached T3 Code runtime from $cachedT3"
    Start-Process -FilePath $cachedT3 -ArgumentList $arguments -WorkingDirectory $root -RedirectStandardOutput $outLog -RedirectStandardError $errLog | Out-Null
}
elseif ($command -and -not $UseNpx) {
    Write-Host "Starting T3 Code from $($command.Source)"
    Start-Process -FilePath $command.Source -ArgumentList $arguments -WorkingDirectory $root -RedirectStandardOutput $outLog -RedirectStandardError $errLog | Out-Null
}
else {
    $npx = (Get-Command npx.cmd -ErrorAction SilentlyContinue).Source
    if (-not $npx) {
        throw 'Neither t3 nor npx.cmd was found. Install Node.js or T3 Code first.'
    }
    Write-Host 'Starting T3 Code with npx (first run may download the package).'
    # Start-Process does not reliably execute .cmd shims directly on every
    # Windows PowerShell version, so run the shim through cmd.exe.
    $quotedArguments = ($arguments | ForEach-Object { '"{0}"' -f $_ }) -join ' '
    $cmdLine = 'call "{0}" --yes t3@latest {1}' -f $npx, $quotedArguments
    Start-Process -FilePath 'cmd.exe' -ArgumentList @('/d', '/c', $cmdLine) -WorkingDirectory $root -RedirectStandardOutput $outLog -RedirectStandardError $errLog | Out-Null
}

Write-Host "T3 Code -> http://127.0.0.1:$Port"
Write-Host "LAN clients can use the address printed by T3 or the machine's LAN IP on port $Port."
Write-Host "Logs -> $logDir"
for ($attempt = 0; $attempt -lt 30; $attempt++) {
    Start-Sleep -Seconds 1
    if (Test-Path -LiteralPath $outLog) {
        $pairing = Select-String -LiteralPath $outLog -Pattern 'Pairing URL:' -SimpleMatch -ErrorAction SilentlyContinue | Select-Object -Last 1
        if ($pairing) {
            Write-Host "T3 pairing details: $($pairing.Line.Trim())" -ForegroundColor Yellow
            break
        }
    }
}
