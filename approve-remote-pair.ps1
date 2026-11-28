param(
    [Parameter(Mandatory = $true)]
    [ValidatePattern('^\d{6}$')]
    [string]$Code,
    [int]$ApiPort = 8001
)

$ErrorActionPreference = 'Stop'
$body = @{ code = $Code } | ConvertTo-Json
$result = Invoke-RestMethod -Method Post -Uri ("http://127.0.0.1:{0}/api/remote/pair/approve" -f $ApiPort) -ContentType 'application/json' -Body $body
Write-Host ("Paired {0} ({1}). The requesting browser will receive its session token." -f $result.device_name, $result.request_id) -ForegroundColor Green
