# Stream one or more log files to this terminal window, labelled by file name.
# Used by start-command-centre.ps1 so backend/frontend output is visible live.
param(
    [Parameter(Mandatory = $true)][string]$Files,
    [int]$Tail = 60,
    [string]$Title = 'Command Centre logs'
)

$ErrorActionPreference = 'Continue'
try { $Host.UI.RawUI.WindowTitle = $Title } catch {}

$paths = @($Files -split ';' | Where-Object { $_ })
$positions = @{}

function Get-Label([string]$path) {
    return [System.IO.Path]::GetFileNameWithoutExtension($path)
}

Write-Host ("=== {0} ===" -f $Title) -ForegroundColor Magenta
foreach ($path in $paths) {
    Write-Host ("    watching {0}" -f $path) -ForegroundColor DarkGray
}

foreach ($path in $paths) {
    if (-not (Test-Path -LiteralPath $path)) {
        try { New-Item -ItemType File -Force -Path $path | Out-Null } catch {}
    }
    if (-not (Test-Path -LiteralPath $path)) { continue }
    $label = Get-Label $path
    foreach ($line in @(Get-Content -LiteralPath $path -Tail $Tail -ErrorAction SilentlyContinue)) {
        Write-Host ('[{0}] {1}' -f $label, $line)
    }
    $positions[$path] = (Get-Item -LiteralPath $path).Length
}

while ($true) {
    Start-Sleep -Milliseconds 400
    foreach ($path in $paths) {
        if (-not (Test-Path -LiteralPath $path)) { continue }
        $info = Get-Item -LiteralPath $path -ErrorAction SilentlyContinue
        if (-not $info) { continue }
        if (-not $positions.ContainsKey($path)) { $positions[$path] = 0 }
        if ($info.Length -lt $positions[$path]) { $positions[$path] = 0 }
        if ($info.Length -eq $positions[$path]) { continue }

        $chunk = ''
        $stream = $null
        try {
            $stream = [System.IO.File]::Open(
                $path,
                [System.IO.FileMode]::Open,
                [System.IO.FileAccess]::Read,
                [System.IO.FileShare]::ReadWrite
            )
            [void]$stream.Seek($positions[$path], [System.IO.SeekOrigin]::Begin)
            $reader = New-Object System.IO.StreamReader($stream)
            $chunk = $reader.ReadToEnd()
            $positions[$path] = $stream.Position
        }
        catch {
            continue
        }
        finally {
            if ($stream) { $stream.Dispose() }
        }

        $label = Get-Label $path
        foreach ($line in ($chunk -split "`r?`n")) {
            if ($line) { Write-Host ('[{0}] {1}' -f $label, $line) }
        }
    }
}
