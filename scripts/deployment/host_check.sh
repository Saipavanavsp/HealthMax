#!/usr/bin/env bash
# HealthMax deployment-host check (Phase 9.4). READ-ONLY: it changes nothing, starts nothing, contacts nothing
# outside the host, and never prints a secret value (only file modes, counts and versions).
#
#   On the staging host, as the deploy user:
#     bash scripts/deployment/host_check.sh --deploy-dir /opt/healthmax --environment staging
#
# Exit: 0 all PASS (warnings allowed), 1 any FAIL. Requirements: docs/phase9-github-environments.md section 4,
# docs/phase9-4-network-security.md, docs/phase9-4-encryption-at-rest.md.
set -u

DEPLOY_DIR=""
ENVIRONMENT="staging"
MIN_FREE_GB=20
while [ $# -gt 0 ]; do
  case "$1" in
    --deploy-dir) DEPLOY_DIR="${2:-}"; shift 2 ;;
    --environment) ENVIRONMENT="${2:-}"; shift 2 ;;
    --min-free-gb) MIN_FREE_GB="${2:-20}"; shift 2 ;;
    *) echo "unknown argument: $1" >&2; exit 2 ;;
  esac
done
case "$ENVIRONMENT" in staging | production) ;; *) echo "--environment must be staging or production" >&2; exit 2 ;; esac

fails=0
report() { # status, check, detail
  printf '  %-8s %-46s %s\n' "$1" "$2" "${3:-}"
  [ "$1" = "FAIL" ] && fails=$((fails + 1))
  return 0
}
ver_ge() { [ "$(printf '%s\n%s\n' "$2" "$1" | sort -V | head -n1)" = "$2" ]; } # ver_ge have want

echo "== Container runtime"
if command -v docker >/dev/null 2>&1; then
  dv=$(docker version --format '{{.Server.Version}}' 2>/dev/null || true)
  if [ -n "$dv" ] && ver_ge "$dv" "24.0"; then report PASS "Docker Engine >= 24" "$dv"; else report FAIL "Docker Engine >= 24" "${dv:-daemon not reachable}"; fi
  cv=$(docker compose version --short 2>/dev/null | sed 's/^v//' || true)
  if [ -n "$cv" ] && ver_ge "$cv" "2.24"; then report PASS "Docker Compose >= 2.24" "$cv"; else report FAIL "Docker Compose >= 2.24" "${cv:-missing}"; fi
else
  report FAIL "Docker Engine >= 24" "docker not installed"
fi

echo "== Deployment directory"
if [ -z "$DEPLOY_DIR" ]; then
  report FAIL "DEPLOY_DIR given" "pass --deploy-dir (the GitHub environment variable)"
else
  case "$DEPLOY_DIR" in
    /etc | /usr | /bin | /root | /home | /var | /tmp | / | */../* | *..) report FAIL "DEPLOY_DIR is a safe path" "system directory or '..'" ;;
    /*) report PASS "DEPLOY_DIR is a safe path" "$DEPLOY_DIR" ;;
    *) report FAIL "DEPLOY_DIR is a safe path" "not absolute" ;;
  esac
  if [ -d "$DEPLOY_DIR/.git" ]; then report PASS "repository checked out" ""; else report FAIL "repository checked out" "no git checkout at DEPLOY_DIR"; fi
  envf="$DEPLOY_DIR/infrastructure/env/$ENVIRONMENT.env"
  if [ -f "$envf" ]; then
    mode=$(stat -c '%a' "$envf" 2>/dev/null || echo "?")
    if [ "$mode" = "600" ] || [ "$mode" = "400" ]; then report PASS "env file mode 600/400" "$mode"; else report FAIL "env file mode 600/400" "$mode"; fi
    owner=$(stat -c '%U' "$envf" 2>/dev/null || echo "?")
    if [ "$owner" = "$(id -un)" ]; then report PASS "env file owned by the deploy user" "$owner"; else report FAIL "env file owned by the deploy user" "$owner"; fi
    if git -C "$DEPLOY_DIR" check-ignore -q "infrastructure/env/$ENVIRONMENT.env" 2>/dev/null; then
      report PASS "env file ignored by git" ""
    else
      report FAIL "env file ignored by git" "would be committed"
    fi
  else
    report FAIL "env file present" "$envf missing"
  fi
  free_kb=$(df -Pk "$DEPLOY_DIR" 2>/dev/null | awk 'NR==2 {print $4}')
  if [ -n "${free_kb:-}" ] && [ "$free_kb" -ge $((MIN_FREE_GB * 1024 * 1024)) ]; then
    report PASS "free disk >= ${MIN_FREE_GB} GB" "$((free_kb / 1024 / 1024)) GB"
  else
    report FAIL "free disk >= ${MIN_FREE_GB} GB" "$(( ${free_kb:-0} / 1024 / 1024 )) GB"
  fi
fi

echo "== Encryption at rest (evidence only; the provider's statement is still required)"
docker_root=$(docker info --format '{{.DockerRootDir}}' 2>/dev/null || echo /var/lib/docker)
crypt=$(lsblk -rno TYPE 2>/dev/null | grep -c '^crypt$' || true)
src=$(df -P "$docker_root" 2>/dev/null | awk 'NR==2 {print $1}')
if [ "${crypt:-0}" -gt 0 ] && lsblk -rno NAME,TYPE -s "$src" 2>/dev/null | grep -q ' crypt$'; then
  report PASS "Docker data on an encrypted (dm-crypt) device" "$docker_root"
elif [ "${crypt:-0}" -gt 0 ]; then
  report WARNING "Docker data on an encrypted (dm-crypt) device" "crypt devices exist, but not under $docker_root"
else
  report WARNING "Docker data on an encrypted (dm-crypt) device" "none found: provider-level disk encryption must be documented"
fi
if swapon --noheadings 2>/dev/null | grep -q .; then
  report WARNING "swap disabled or encrypted" "swap is active: confirm it is encrypted"
else
  report PASS "swap disabled or encrypted" "no active swap"
fi

echo "== Network exposure"
if command -v ss >/dev/null 2>&1; then
  public=$(ss -Hltn 2>/dev/null | awk '{print $4}' | grep -Ev '^(127\.|\[::1\]|::1)' | sed 's/.*://' | sort -un | tr '\n' ' ')
  bad=""
  for p in $public; do case "$p" in 22 | 80 | 443) ;; *) bad="$bad $p" ;; esac; done
  if [ -z "$bad" ]; then report PASS "only 22/80/443 listen publicly" "${public:-none}"; else report FAIL "only 22/80/443 listen publicly" "also:$bad"; fi
else
  report WARNING "only 22/80/443 listen publicly" "ss not available"
fi
for p in 5432 6379 8333 9090 9093 3002 9100; do
  if ss -Hltn 2>/dev/null | awk '{print $4}' | grep -Eq "^(0\.0\.0\.0|\*|\[::\]):$p$"; then
    report FAIL "port $p not on a public address" "listening on all interfaces"
  fi
done

echo "== Time and registry"
if command -v timedatectl >/dev/null 2>&1 && timedatectl show -p NTPSynchronized --value 2>/dev/null | grep -q yes; then
  report PASS "clock synchronised (TLS, tokens, backups)" ""
else
  report WARNING "clock synchronised (TLS, tokens, backups)" "not confirmed"
fi
if [ -f "$HOME/.docker/config.json" ] && grep -q 'ghcr.io' "$HOME/.docker/config.json" 2>/dev/null; then
  report PASS "logged in to ghcr.io (read-only token expected)" ""
else
  report FAIL "logged in to ghcr.io (read-only token expected)" "docker login ghcr.io with a read:packages token"
fi

echo
if [ "$fails" -eq 0 ]; then echo "host check: no FAIL (review WARNING lines)"; exit 0; fi
echo "host check: $fails FAIL"
exit 1
