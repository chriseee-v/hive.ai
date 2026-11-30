# Quick check: does this LWA token + vendorId work against the Add-on API?
param(
  [Parameter(Mandatory = $true)][string]$VendorId,
  [string]$TokenFile = "$env:USERPROFILE\aapi-token.txt"
)
$ErrorActionPreference = "Stop"
if (-not (Test-Path $TokenFile)) { throw "Token file not found: $TokenFile" }
$token = (Get-Content $TokenFile -Raw).Trim()
$headers = @{ Authorization = "Bearer $token"; Accept = "application/json" }
try {
  $r = Invoke-RestMethod -Method Get `
    -Uri "https://api.amazonalexa.com/v1/addons?vendorId=$VendorId&maxResults=10" `
    -Headers $headers
  Write-Host "SUCCESS - token works with AAPI"
  $r | ConvertTo-Json -Depth 6
} catch {
  Write-Host "FAILED: $($_.Exception.Message)"
  if ($_.ErrorDetails.Message) { Write-Host $_.ErrorDetails.Message }
}
