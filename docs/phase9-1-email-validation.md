# Phase 9.1 — E-mail alert validation

Date: 2026-11-18. Component: Alertmanager 0.35.0 with `infrastructure/monitoring/alertmanager/render-config.sh` and
`email.tmpl`.

**Real delivery: BLOCKED.** No SMTP provider, credentials, sender or recipients have been provided, and no e-mail
was sent to any real address. Everything below was verified against **local Mailpit test servers** on isolated
Docker networks. Addresses are fixtures on the reserved `.test` domain, and the TLS material came from a throwaway
test CA that was deleted after the run.

## Results

| Property | How it was tested | Result |
|---|---|---|
| No plaintext fallback | `require_tls=true`; server without STARTTLS | **Not delivered**: "'require_tls' is true (default) but "mailpit:1025" does not advertise the STARTTLS extension" |
| Certificate validation | STARTTLS with a certificate from an **untrusted** CA | **Not delivered**: "tls: failed to verify certificate: x509: certificate signed by unknown authority" |
| Authentication: wrong password | Trusted TLS, server requires authentication | **Not delivered**: "535 5.7.8 Authentication credentials invalid" |
| Authentication: correct password | Trusted TLS (test CA trusted via `SSL_CERT_FILE` for this test only), authentication | **Delivered** |
| Password redaction | Searched logs and rendered config in all four scenarios, for the correct **and** the wrong test password | Never present. The password is written to a tmpfs file (`smtp_auth_password_file`), and the rendered config holds only the file path. |
| Retry behaviour | Failing scenarios | Each failure is logged as "Notify attempt failed, will retry later" with an attempt counter. Alertmanager retries with back-off until delivery succeeds or the alert resolves. A failing receiver does not block evaluation or other alerts. |
| Timeouts | Observed | Each failed attempt ended within seconds. Alertmanager 0.35's e-mail notifier has no separate SMTP timeout setting; attempts are bounded by the notification pipeline's per-attempt context. No hung attempts were observed. |
| Firing and resolution messages | Two synthetic alerts posted to Alertmanager | Firing e-mails for both alerts; "RESOLVED" e-mails for both after the alerts ended (see the fresh run below) |
| Operational content only | Automated content rules on every captured message | Subject `[HealthMax FIRING:n] <alert> (<component>)`. Body: alert, severity, component, status, times, summary, details, runbook. No UUIDs, no e-mail addresses in the body, no health-value units, plain text only (no HTML part). |
| Recipient validation (new in 9.1) | Render-only mode | `not-an-address` refused. Each sender and recipient must match `local@domain.tld`; the smarthost must be `host:port`. |
| Configuration injection | A recipient containing a quote plus YAML | Refused ("contains unsupported characters"). Both valid modes, log-only and e-mail, pass `amtool check-config`. |
| Default with nothing configured | Live stack | Log-only receiver. No notification leaves the host. |

What alert e-mails never contain: patient readings, document contents, tokens, credentials or user identifiers.
Alert labels come from `/metrics`, which carries route templates and component names only.

## Preflight

`python scripts/deployment/preflight.py --environment staging` checks the e-mail settings without showing any
value:
* the `ALERT_*` settings are present;
* addresses are well formed;
* the smarthost is `host:port`;
* `ALERT_SMTP_REQUIRE_TLS=true`;
* authentication is configured.

It reports **BLOCKED** while no recipient is configured, and keeps "real delivery test" **BLOCKED** until an
authorized test is run.

## Authorized delivery test (to run only after written approval)

1. The operator puts the provider's `ALERT_*` values in the deployment env file, from the secret manager.
2. `python scripts/deployment/preflight.py --environment staging` must show the e-mail section as PASS.
3. Run `docker compose --profile monitoring up -d alertmanager`. The log must show
   `e-mail receiver configured (recipient count: N)`.
4. Post one synthetic test alert (the same JSON as in this document's test, `alertname=HealthMaxDeliveryTest`) to
   `http://127.0.0.1:9093/api/v2/alerts`. Confirm receipt at the approved recipient, and check the sender, the TLS
   header (`Received: … with ESMTPS`) and the content.
5. Resolve the alert, confirm the "RESOLVED" e-mail, and record the date, provider and result here.

**Do not** send test messages to addresses other than the approved operations recipients.
