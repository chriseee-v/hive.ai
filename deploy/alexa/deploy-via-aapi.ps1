# Deploy the Hivedeck add-on directly through Amazon's Add-on API (AAPI).
# Bypasses the private @alexa-ai/cli. Needs an LWA token authorised for AAPI
# and your Amazon developer vendorId (M2...).
param(
  [Parameter(Mandatory = $true)][string]$VendorId,
  [string]$TokenFile = "$env:USERPROFILE\aapi-token.txt",
  [string]$PackageDir = "$PSScriptRoot\addon-package"
)

$ErrorActionPreference = "Stop"
if (-not (Test-Path $TokenFile)) { throw "Token file not found: $TokenFile" }
$Token = (Get-Content $TokenFile -Raw).Trim()
$base = "https://api.amazonalexa.com"
$headers = @{
  "Authorization" = "Bearer $Token"
  "Content-Type"  = "application/json"
  "Accept"        = "application/json"
}

function Wait-Status([string]$Uri, [string]$Field, [string[]]$Success, [string[]]$Failure, [int]$Tries = 60) {
  for ($i = 0; $i -lt $Tries; $i++) {
    $state = Invoke-RestMethod -Method Get -Uri $Uri -Headers $headers
    Write-Host "  $Field = $($state.status)"
    if ($Success -contains $state.status) { return $state }
    if ($Failure -contains $state.status) { throw "$Field failed: $($state | ConvertTo-Json -Depth 10)" }
    Start-Sleep -Seconds 5
  }
  throw "Timed out waiting for $Uri"
}

Write-Host "=== packing add-on ==="
$zip = Join-Path $env:TEMP "hivedeck-addon.zip"
Compress-Archive -Path (Join-Path $PackageDir "*") -DestinationPath $zip -Force
Write-Host "zip: $zip ($((Get-Item $zip).Length) bytes)"

Write-Host "=== requesting upload URL ==="
$upload = Invoke-RestMethod -Method Post -Uri "$base/v1/addons/uploads" -Headers $headers `
  -Body (@{ vendorId = $VendorId } | ConvertTo-Json)

Write-Host "=== uploading ZIP ==="
Invoke-WebRequest -Method Put -Uri $upload.uploadUrl `
  -Body ([System.IO.File]::ReadAllBytes($zip)) -ContentType "application/zip" | Out-Null

Write-Host "=== triggering build ==="
$package = Invoke-WebRequest -Method Post -Uri "$base/v1/addons/packages" -Headers $headers `
  -Body (@{ vendorId = $VendorId; location = $upload.uploadUrl } | ConvertTo-Json)
$parts = $package.Headers.Location.Trim("/") -split "/"
$addOnId = $parts[2]
$packageId = $parts[4]
Write-Host "addOnId: $addOnId"
Write-Host "packageId: $packageId"

Write-Host "=== waiting for build ==="
Wait-Status "$base/v1/addons/$addOnId/packages/$packageId" "build" @("BUILT") @("FAILED") | Out-Null

Write-Host "=== deploying to development ==="
$deployment = Invoke-WebRequest -Method Post -Uri "$base/v1/addons/$addOnId/deployments" -Headers $headers `
  -Body (@{ builtPackageId = $packageId; stage = "development" } | ConvertTo-Json)
$deploymentId = ($deployment.Headers.Location.Trim("/") -split "/")[-1]

Write-Host "=== waiting for deployment ==="
$done = Wait-Status "$base/v1/addons/$addOnId/deployments/$deploymentId" "deployment" @("SUCCEEDED") @("FAILED")

Write-Host ""
Write-Host "DEPLOYED"
Write-Host "addOnId  : $addOnId"
Write-Host "version  : $($done.version)"
Write-Host "status   : $($done.status)"
