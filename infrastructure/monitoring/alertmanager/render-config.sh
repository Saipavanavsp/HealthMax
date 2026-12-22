#!/bin/sh
# Renders the Alertmanager config at container start (Alertmanager does not expand environment variables).
#   ALERT_EMAIL_TO unset  -> log-only config (no notifications leave the host): alertmanager.yml as committed
#   ALERT_EMAIL_TO set    -> e-mail receiver for all HealthMax alerts, using:
#     ALERT_EMAIL_TO, ALERT_EMAIL_FROM, ALERT_SMTP_SMARTHOST (host:port), ALERT_SMTP_USERNAME (optional),
#     ALERT_SMTP_PASSWORD (optional; written to a tmpfs file, never into the config), ALERT_SMTP_REQUIRE_TLS (true)
# Values are validated against a strict character set so they cannot inject YAML. Nothing secret is printed.
set -eu
OUT=/tmp/alertmanager.yml
safe() { printf '%s' "$1" | grep -Eq '^[A-Za-z0-9@._+:,=-]+$'; }

if [ -z "${ALERT_EMAIL_TO:-}" ]; then
  cp /etc/alertmanager/alertmanager.yml "$OUT"
  echo "alertmanager: no ALERT_EMAIL_TO configured - log-only receiver (notifications stay local)"
else
  for v in ALERT_EMAIL_TO ALERT_EMAIL_FROM ALERT_SMTP_SMARTHOST; do
    eval "val=\${$v:-}"
    [ -n "$val" ] || { echo "alertmanager: $v is required for e-mail alerts" >&2; exit 1; }
    safe "$val" || { echo "alertmanager: $v contains unsupported characters" >&2; exit 1; }
  done
  [ -z "${ALERT_SMTP_USERNAME:-}" ] || safe "$ALERT_SMTP_USERNAME" || { echo "alertmanager: bad ALERT_SMTP_USERNAME" >&2; exit 1; }
  # Phase 9.1: every address must be well-formed (local@domain.tld); the smarthost must be host:port.
  addr='^[A-Za-z0-9._+-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+$'
  for a in $(printf '%s' "$ALERT_EMAIL_TO" | tr ',' ' ') "$ALERT_EMAIL_FROM"; do
    printf '%s' "$a" | grep -Eq "$addr" || { echo "alertmanager: not a valid e-mail address in ALERT_EMAIL_TO/FROM" >&2; exit 1; }
  done
  printf '%s' "$ALERT_SMTP_SMARTHOST" | grep -Eq '^[A-Za-z0-9.-]+:[0-9]{2,5}$' ||
    { echo "alertmanager: ALERT_SMTP_SMARTHOST must be host:port" >&2; exit 1; }
  tls="${ALERT_SMTP_REQUIRE_TLS:-true}"
  [ "$tls" = "true" ] || [ "$tls" = "false" ] || { echo "alertmanager: ALERT_SMTP_REQUIRE_TLS must be true|false" >&2; exit 1; }
  auth=""
  if [ -n "${ALERT_SMTP_PASSWORD:-}" ]; then
    umask 077
    printf '%s' "$ALERT_SMTP_PASSWORD" > /tmp/smtp_password
    auth="  smtp_auth_username: '${ALERT_SMTP_USERNAME:-}'
  smtp_auth_password_file: /tmp/smtp_password"
  fi
  cat > "$OUT" <<EOF
# Rendered at start by render-config.sh (e-mail delivery). Source: infrastructure/monitoring/alertmanager/.
global:
  smtp_smarthost: '${ALERT_SMTP_SMARTHOST}'
  smtp_from: '${ALERT_EMAIL_FROM}'
  smtp_require_tls: ${tls}
${auth}
templates:
  - /etc/alertmanager/email.tmpl
route:
  receiver: ops-email
  group_by: [alertname, component]
  group_wait: 30s
  group_interval: 5m
  repeat_interval: 4h
  routes:
    - matchers: [severity="critical"]
      receiver: ops-email
      repeat_interval: 1h
inhibit_rules:
  - source_matchers: [alertname="HealthMaxBackendDown"]
    target_matchers: [component=~"api|database|redis|storage|workers|agents|llm|rag|ml"]
receivers:
  - name: ops-email
    email_configs:
      - to: '${ALERT_EMAIL_TO}'
        send_resolved: true
        headers:
          Subject: '{{ template "healthmax.subject" . }}'
        text: '{{ template "healthmax.text" . }}'
        html: ''
EOF
  echo "alertmanager: e-mail receiver configured (recipient count: $(printf '%s\n' "$ALERT_EMAIL_TO" | tr ',' '\n' | grep -c .))"
fi
unset ALERT_SMTP_PASSWORD
/bin/amtool check-config "$OUT" >/dev/null
[ "${RENDER_ONLY:-}" != "1" ] || { echo "alertmanager: rendered config is valid"; exit 0; }  # CI check
exec /bin/alertmanager --config.file="$OUT" --storage.path=/alertmanager
