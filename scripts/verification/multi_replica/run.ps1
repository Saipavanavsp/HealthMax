# Runs every two-replica scenario against the environment from setup.ps1. Each tester container gets its own IP,
# because the limits are per client IP and must not be relaxed for the test. Prints PASS/FAIL lines.
$d = $PSScriptRoot
function T($ip, [string[]]$a) { docker run --rm --network hm-mr-net --ip $ip -v "${d}:/s:ro" --entrypoint python healthmax-backend:local /s/scenarios.py @a 2>&1 | ForEach-Object { "$_" } }
function Q($sql) { docker exec hm-mr-pg psql -U postgres -d healthmax -tAc $sql }
function Ready($r) { docker exec "hm-mr-api-$r" python -c "import urllib.request,urllib.error`ntry:`n r=urllib.request.urlopen('http://localhost:8000/readyz');print(r.status,r.read().decode())`nexcept urllib.error.HTTPError as e:`n print(e.code,e.read().decode())" 2>&1 | ForEach-Object { "$_" } }
$email = "mail-synthetic-$([guid]::NewGuid().ToString('N').Substring(0,8))@example.org"
$tokens = @()

"== 1. Sliding-window limit shared by replicas";  T "172.31.250.21" @("limit")
"== 2. Concurrent sign-ins over both replicas";    T "172.31.250.22" @("concurrent")
"== 3. Registration race over both replicas";      T "172.31.250.23" @("race")
"== 4. E-mail verification (real SMTP, STARTTLS)"; $o = T "172.31.250.24" @("email", $email); $o; $tokens += ($o | Select-String '^TOKENS ').Line
"== 5. Password reset";                            $o = T "172.31.250.25" @("reset", $email); $o; $tokens += ($o | Select-String '^TOKENS ').Line
"== 6. Per-address cap (3 from one IP, 2 from another; 1 already used by step 5)"
T "172.31.250.26" @("peraddr", $email, "3"); T "172.31.250.27" @("peraddr", $email, "2"); T "172.31.250.27" @("count", $email, "reset", "3")
"== 7. Untrusted mail certificate (replica C)";    T "172.31.250.28" @("untrusted")

"== 8. Redis outage and reconnect"
docker stop hm-mr-redis | Out-Null
"readyz A during outage: $(Ready 'a')"
T "172.31.250.41" @("login_ok", $email, "a"); T "172.31.250.41" @("login_ok", $email, "b")
"fallback events A: $((docker logs hm-mr-api-a 2>&1 | ForEach-Object { "$_" } | Select-String 'rate_limiter.redis_unavailable').Count), B: $((docker logs hm-mr-api-b 2>&1 | ForEach-Object { "$_" } | Select-String 'rate_limiter.redis_unavailable').Count)"
docker start hm-mr-redis | Out-Null; Start-Sleep 4
"readyz A: $(Ready 'a')"; "readyz B: $(Ready 'b')"
T "172.31.250.42" @("concurrent")

"== 9. Lease takeover after a worker stops (its lease row is left behind, as after SIGKILL)"
$o = T "172.31.250.51" @("upload", $email); $o
$doc = (($o | Select-String '^DOC ').Line -split ' ')[1]
if ($doc -and $doc -ne 'None') {
  $chunks = Q "select count(*) from document_chunks where document_id='$doc'"
  $since = (Get-Date).ToUniversalTime().ToString("yyyy-MM-ddTHH:mm:ssZ")
  Q "update documents set status='processing', processing_stage='embedding', lease_owner='crashed-replica-x', lease_expires_at=now()+interval '20 seconds' where id='$doc'" | Out-Null
  Start-Sleep 10
  "live lease respected for 10 s: $(Q "select status, lease_owner from documents where id='$doc'")"
  for ($i = 0; $i -lt 60; $i++) { $st = Q "select status from documents where id='$doc'"; if ($st -eq 'completed') { break }; Start-Sleep 1 }
  "after expiry: $(Q "select status, coalesce(lease_owner,'-') from documents where id='$doc'"); chunks $(Q "select count(*) from document_chunks where document_id='$doc'") (before $chunks)"
  foreach ($r in 'a','b') { $l = docker logs --since $since "hm-mr-api-$r" 2>&1 | ForEach-Object { "$_" }; "replica ${r}: recovered=$(($l | Select-String 'documents.recovered').Count) job_failed=$(($l | Select-String 'documents.job_failed').Count)" }
}

"== 10. Logs: no tokens, passwords, addresses or tracebacks"
$vals = ($tokens | ForEach-Object { ($_ -split ' ')[1] } | Where-Object { $_ -and $_ -ne 'None' }) -join '|'
$pat = "token=|Synthetic-Pass|Synthetic-Reset|wrong-password|@example\.org|mr-test-only" + $(if ($vals) { "|$vals" } else { "" })
foreach ($r in 'a','b','c') { $l = docker logs "hm-mr-api-$r" 2>&1 | ForEach-Object { "$_" }; "replica ${r}: $($l.Count) lines, sensitive hits $(($l | Select-String -Pattern $pat).Count), tracebacks $(($l | Select-String 'Traceback').Count)" }
"replica C mail outcome: $((docker logs hm-mr-api-c 2>&1 | ForEach-Object { "$_" } | Select-String 'mail.unavailable' | Select-Object -First 1).Line)"
