param(
    [int]$ApiPort = 8001
)

$ErrorActionPreference = 'Stop'
$uri = "http://127.0.0.1:$ApiPort/api/remote/pair/revoke-all"
$result = Invoke-RestMethod -Method Post -Uri $uri -ContentType 'application/json' -Body '{}'
Write-Host ("Revoked {0} paired browser token(s) and cancelled {1} pending request(s)." -f $result.revoked_tokens, $result.cancelled_requests) -ForegroundColor Green
