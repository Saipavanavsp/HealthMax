# Two-replica verification environment (P7-19 / P7-23 / PR1-05 / P7-10). LOCAL ONLY, synthetic data.
# Creates hm-mr-* containers, network and volume from the already-built healthmax-backend:local image:
#   PostgreSQL + Redis shared by API replicas A and B (and C, which does not trust the mail sink's certificate),
#   and a Mailpit sink that REQUIRES STARTTLS, with a throwaway CA generated for this run only.
# Every credential below is a disposable test value for these scratch containers; none is used anywhere else.
# Remove everything with teardown.ps1. Nothing here touches the main HealthMax stack or .env.
$ErrorActionPreference = "Continue"
$certs = Join-Path $env:TEMP "hm-mr-certs"   # outside the repository; deleted by teardown.ps1
New-Item -ItemType Directory -Force $certs | Out-Null

docker run --rm -v "${certs}:/out" pgvector/pgvector:pg16 sh -c "cd /out && openssl req -x509 -newkey rsa:2048 -nodes -days 1 -subj '/CN=hm-mr test-only CA' -keyout ca.key -out ca.pem 2>/dev/null && openssl req -newkey rsa:2048 -nodes -subj '/CN=mailpit' -keyout server.key -out server.csr 2>/dev/null && printf 'subjectAltName=DNS:mailpit' > san.ext && openssl x509 -req -in server.csr -CA ca.pem -CAkey ca.key -CAcreateserial -days 1 -extfile san.ext -out server.pem 2>/dev/null && rm ca.key server.csr && chmod 644 *"

docker network create --subnet 172.31.250.0/24 hm-mr-net | Out-Null
docker volume create hm-mr-storage | Out-Null
docker run -d --name hm-mr-pg --network hm-mr-net -e POSTGRES_PASSWORD=mr-test-only -e POSTGRES_DB=healthmax pgvector/pgvector:pg16 | Out-Null
docker run -d --name hm-mr-redis --network hm-mr-net redis:7-alpine redis-server --save '' --appendonly no --requirepass mr-test-only | Out-Null
docker run -d --name hm-mr-mailpit --network hm-mr-net --network-alias mailpit -v "${certs}:/certs:ro" axllent/mailpit --smtp-tls-cert /certs/server.pem --smtp-tls-key /certs/server.key --smtp-require-starttls | Out-Null

for ($i = 0; $i -lt 30; $i++) { docker exec hm-mr-pg pg_isready -U postgres -d healthmax *> $null; if ($?) { break }; Start-Sleep 1 }
Start-Sleep 2

# Short lease and sweep so takeover is observable in seconds (defaults: 90 s lease, 30 s sweep).
$common = @(
  "-e", "ENVIRONMENT=development", "-e", "DATABASE_URL=postgresql+psycopg://postgres:mr-test-only@hm-mr-pg:5432/healthmax",
  "-e", "REDIS_URL=redis://:mr-test-only@hm-mr-redis:6379/0", "-e", "JWT_SECRET_KEY=mr-test-only-jwt-secret-not-for-any-real-use-0001",
  "-e", "RUN_MIGRATIONS=false", "-e", "STORAGE_BACKEND=local", "-e", "STORAGE_LOCAL_DIR=/data", "-e", "LLM_PROVIDER=none",
  "-e", "EMBEDDING_PROVIDER=hash", "-e", "COOKIE_SECURE=false", "-e", "ALLOWED_HOSTS=*", "-e", "LOG_JSON=true",
  "-e", "REQUIRE_EMAIL_VERIFICATION=true", "-e", "MAIL_BACKEND=smtp", "-e", "SMTP_HOST=mailpit", "-e", "SMTP_PORT=1025",
  "-e", "SMTP_SECURITY=starttls", "-e", "APP_PUBLIC_URL=http://localhost:3000", "-e", "WORK_SWEEP_INTERVAL_SECONDS=2",
  "-e", "WORK_LEASE_SECONDS=15", "-e", "AGENT_EXECUTION=background"
)
docker run --rm --network hm-mr-net @common healthmax-backend:local alembic upgrade head
docker run --rm --network hm-mr-net -u 0 -v hm-mr-storage:/data --entrypoint sh healthmax-backend:local -c 'chown -R 999:999 /data && chmod 700 /data'

foreach ($n in @(@("a", "172.31.250.11"), @("b", "172.31.250.12"))) {
  docker run -d --name "hm-mr-api-$($n[0])" --network hm-mr-net --ip $n[1] -v hm-mr-storage:/data -v "${certs}:/certs:ro" `
    -e SSL_CERT_FILE=/certs/ca.pem @common healthmax-backend:local | Out-Null
}
docker run -d --name hm-mr-api-c --network hm-mr-net --ip 172.31.250.13 -v hm-mr-storage:/data @common healthmax-backend:local | Out-Null

foreach ($r in "a", "b", "c") {
  for ($i = 0; $i -lt 60; $i++) {
    $s = docker exec "hm-mr-api-$r" python -c "import urllib.request;print(urllib.request.urlopen('http://localhost:8000/readyz').status)" 2>$null
    if ($s -eq "200") { break }; Start-Sleep 2
  }
  "replica $r ready: $s"
}
