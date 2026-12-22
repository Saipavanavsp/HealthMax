# Removes only the hm-mr-* scratch resources created by setup.ps1 and the throwaway test certificates.
docker rm -f hm-mr-api-a hm-mr-api-b hm-mr-api-c hm-mr-mailpit hm-mr-redis hm-mr-pg 2>$null | Out-Null
docker volume rm hm-mr-storage 2>$null | Out-Null
docker network rm hm-mr-net 2>$null | Out-Null
$certs = Join-Path $env:TEMP "hm-mr-certs"
if (Test-Path $certs) { Get-ChildItem $certs | ForEach-Object { Remove-Item $_.FullName -Force -Confirm:$false } }
"teardown done"
