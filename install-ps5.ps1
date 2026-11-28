# Install the optional PlayStation 5 console client into the backend venv.
#
#   .\install-ps5.ps1
#
# The rest of the Command Centre runs without this. Without it the PlayStation
# tab reports that the console client is missing instead of failing.
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path $PSScriptRoot).Path
$python = Join-Path $root 'backend\.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) {
    throw "The backend venv is missing. Run .\start-command-centre.ps1 once, then retry."
}
$requirements = Join-Path $root 'backend\requirements-ps5.txt'
Write-Host "Installing ps5-remoteplay and psnawp into backend\.venv ..." -ForegroundColor Cyan
& $python -m pip install --upgrade --ignore-requires-python -r $requirements
if ($LASTEXITCODE -ne 0) { throw "pip install failed with exit code $LASTEXITCODE." }
& $python -c "import ps5_remoteplay, psnawp_api; print('PS5 client ready')"
Write-Host ''
Write-Host 'Next steps:' -ForegroundColor Cyan
Write-Host '  1. Restart the backend (.\run-backend.ps1).'
Write-Host '  2. Open the PlayStation tab and press Refresh to find the console.'
Write-Host '  3. Turn the PS5 on, open Settings > System > Remote Play > Pair Device, then pair from the tab.'
