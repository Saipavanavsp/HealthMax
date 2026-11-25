"""Tests for preflight.py with SYNTHETIC fixtures (run: python scripts/deployment/test_preflight.py).

No real configuration is used and no key pairs are generated: the recipients fixtures are random strings in the
age public-key format (they cannot decrypt anything). Asserts statuses and that no fixture value is ever printed.
"""

from __future__ import annotations

import json
import secrets
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
PRE = [sys.executable, str(REPO / "scripts" / "deployment" / "preflight.py")]
BECH32 = "qpzry9x8gf2tvdw0s3jn54khce6mua7l"


def fake_age_recipient() -> str:
    return "age1" + "".join(secrets.choice(BECH32) for _ in range(58))


def hx(n: int = 24) -> str:
    return secrets.token_hex(n)


def write(path: Path, values: dict[str, str]) -> Path:
    path.write_text("".join(f"{k}={v}\n" for k, v in values.items()), encoding="utf-8")
    return path


def run(*args: str) -> tuple[int, dict]:
    p = subprocess.run([*PRE, *args, "--json"], capture_output=True, text=True)
    return p.returncode, json.loads(p.stdout)


def status(report: dict, check: str) -> str:
    return next(r["status"] for r in report["results"] if r["check"] == check)


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="p9-preflight-"))
    good = {
        "ENVIRONMENT": "staging",
        "HEALTHMAX_ENV_FILE": "infrastructure/env/staging.env",
        "POSTGRES_USER": "healthmax",
        "POSTGRES_DB": "healthmax",
        "POSTGRES_PASSWORD": hx(),
        "POSTGRES_OWNER_PASSWORD": hx(),
        "POSTGRES_APP_PASSWORD": hx(),
        "REDIS_PASSWORD": hx(),
        "S3_ACCESS_KEY_ID": "app" + hx(8),
        "S3_SECRET_ACCESS_KEY": hx(),
        "S3_ADMIN_ACCESS_KEY_ID": "adm" + hx(8),
        "S3_ADMIN_SECRET_ACCESS_KEY": hx(),
        "JWT_SECRET_KEY": hx(32),
        "METRICS_TOKEN": hx(),
        "COOKIE_SECURE": "true",
        "DEBUG": "false",
        "REQUIRE_VERIFIED_PROFESSIONALS": "true",
        "LOG_JSON": "true",
        "ALLOWED_HOSTS": "backend,127.0.0.1,localhost",
        "PUBLIC_HOSTNAME": "staging.healthmax.test",
        "CORS_ORIGINS": "https://staging.healthmax.test",
        "TLS_MODE": "acme",
        "ALERT_EMAIL_TO": "ops-oncall@healthmax-alerts.test",
        "ALERT_EMAIL_FROM": "alertmanager@healthmax-alerts.test",
        "ALERT_SMTP_SMARTHOST": "smtp.healthmax-alerts.test:587",
        "ALERT_SMTP_USERNAME": "am",
        "ALERT_SMTP_PASSWORD": hx(),
        "ALERT_SMTP_REQUIRE_TLS": "true",
        # P7-10 account e-mail (synthetic provider)
        "SMTP_HOST": "smtp.healthmax-mail.test",
        "SMTP_PORT": "587",
        "SMTP_SECURITY": "starttls",
        "SMTP_USERNAME": "apimail",
        "SMTP_PASSWORD": hx(),
        "MAIL_FROM": "HealthMax <no-reply@healthmax-mail.test>",
    }
    recipients = tmp / "recipients.txt"
    recipients.write_text(f"{fake_age_recipient()}\n{fake_age_recipient()}\n")
    good["BACKUP_AGE_RECIPIENTS_FILE"] = str(recipients)
    good["HEALTHMAX_ENV_FILE"] = str(tmp / "staging.env")  # the file points at itself, as on a real host
    env = write(tmp / "staging.env", good)
    offsite_vals = {
        "BACKUP_S3_BUCKET": "healthmax-backups-test",
        "BACKUP_S3_ACCESS_KEY_ID": "bk" + hx(8),
        "BACKUP_S3_SECRET_ACCESS_KEY": hx(),
        "BACKUP_S3_ENDPOINT_URL": "https://s3.backup-provider.test",
        "BACKUP_S3_REGION": "eu-test-1",
    }
    offsite = write(tmp / "backup-offsite.env", offsite_vals)
    failures = []

    def expect(name: str, cond: bool) -> None:
        print(("PASS " if cond else "FAIL ") + name)
        if not cond:
            failures.append(name)

    # 1) complete synthetic configuration
    code, rep = run("--environment", "staging", "--env-file", str(env), "--offsite-config", str(offsite))
    sts = {r["status"] for r in rep["results"] if r["section"] in ("Configuration", "Alert e-mail", "Account e-mail")}
    expect("complete config: no FAIL in configuration or e-mail", "FAIL" not in sts)
    expect("complete config: recipients PASS", status(rep, "age recipients file") == "PASS")
    expect("complete config: off-host local checks PASS", status(rep, "off-host destination (local checks)") == "PASS")
    expect(
        "complete config: remote lock/versioning stays BLOCKED (needs authorization)",
        status(rep, "off-host versioning / object lock / retention") == "BLOCKED",
    )
    expect("complete config: real e-mail delivery stays BLOCKED", status(rep, "real delivery test") == "BLOCKED")
    expect("complete config: account e-mail settings PASS", status(rep, "SMTP_HOST") == "PASS")
    expect(
        "complete config: account e-mail delivery test stays BLOCKED",
        status(rep, "real delivery test (account e-mail)") == "BLOCKED",
    )
    expect(
        "complete config: GitHub environment BLOCKED",
        status(rep, "GitHub environment 'staging', secrets, variables, reviewers") == "BLOCKED",
    )
    fails = [r["check"] for r in rep["results"] if r["status"] == "FAIL"]
    expect(f"complete config: exit 2 (blocked, not failed) {fails or ''}", code == 2)
    leaks = [
        k
        for k, v in {**good, **offsite_vals}.items()
        if len(v) >= 8
        and k
        not in (
            "ENVIRONMENT",
            "HEALTHMAX_ENV_FILE",
            "POSTGRES_USER",
            "POSTGRES_DB",
            "ALLOWED_HOSTS",
            "PUBLIC_HOSTNAME",
            "CORS_ORIGINS",
            "COOKIE_SECURE",
            "BACKUP_AGE_RECIPIENTS_FILE",
            "BACKUP_S3_BUCKET",
            "BACKUP_S3_ENDPOINT_URL",
            "BACKUP_S3_REGION",
            "ALERT_EMAIL_TO",
            "ALERT_EMAIL_FROM",
            "ALERT_SMTP_SMARTHOST",
            "TLS_MODE",
            "LOG_JSON",
            "REQUIRE_VERIFIED_PROFESSIONALS",
            "SMTP_HOST",
            "SMTP_SECURITY",
            "MAIL_FROM",
        )
        and v in json.dumps(rep)
    ]
    text = subprocess.run(
        [*PRE, "--environment", "staging", "--env-file", str(env), "--offsite-config", str(offsite)],
        capture_output=True,
        text=True,
    ).stdout
    leaks += [k for k, v in good.items() if "PASSWORD" in k or "SECRET" in k or "TOKEN" in k or "JWT" in k if v in text]
    expect("no secret value in JSON or text output", not leaks)

    # 2) misconfigurations
    bad = {
        **good,
        "S3_ADMIN_ACCESS_KEY_ID": good["S3_ACCESS_KEY_ID"],
        "ALLOWED_HOSTS": "*",
        "COOKIE_SECURE": "false",
        "JWT_SECRET_KEY": "change-this-jwt-secret-at-least-48-chars",
        "POSTGRES_APP_PASSWORD": good["POSTGRES_PASSWORD"],
        "ALERT_EMAIL_TO": "not-an-address",
        "ALERT_SMTP_REQUIRE_TLS": "false",
        "TLS_MODE": "internal",
        "ENVIRONMENT": "production",
        "SMTP_SECURITY": "none",
        "MAIL_FROM": "no-reply@example.org",
        "SMTP_PASSWORD": "change-this-smtp-password",
    }
    code, rep = run(
        "--environment",
        "production",
        "--env-file",
        str(write(tmp / "bad.env", bad)),
        "--offsite-config",
        str(write(tmp / "bad-offsite.env", {**offsite_vals, "BACKUP_S3_ACCESS_KEY_ID": good["S3_ACCESS_KEY_ID"]})),
    )
    for check in (
        "storage identities are distinct",
        "ALLOWED_HOSTS",
        "COOKIE_SECURE=true",
        "JWT_SECRET_KEY",
        "database passwords are distinct",
        "sender and recipient addresses",
        "ALERT_SMTP_REQUIRE_TLS",
        "TLS_MODE",
        "off-host destination",
        "SMTP_SECURITY is starttls or tls",
        "MAIL_FROM",
        "SMTP authentication (account e-mail)",
    ):
        expect(f"misconfiguration detected: {check}", status(rep, check) == "FAIL")
    expect("misconfiguration: exit 1", code == 1)
    enc = "live data volumes encrypted (database, documents, TLS key, logs)"
    code, rep = run("--environment", "staging", "--env-file", str(env), "--offsite-config", str(offsite))
    expect("encryption at rest without evidence -> BLOCKED", status(rep, enc) == "BLOCKED")
    attested = write(tmp / "attested.env", {**good, "ENCRYPTION_AT_REST_EVIDENCE": "OPS-123 host_check 2026-12-01"})
    code, rep = run("--environment", "staging", "--env-file", str(attested), "--offsite-config", str(offsite))
    expect("encryption at rest with evidence -> WARNING, never PASS", status(rep, enc) == "WARNING")
    sse = write(tmp / "sse.env", {**good, "S3_SERVER_SIDE_ENCRYPTION": "rot13"})
    code, rep = run("--environment", "staging", "--env-file", str(sse), "--offsite-config", str(offsite))
    expect("unknown S3 server-side encryption -> FAIL", status(rep, "S3_SERVER_SIDE_ENCRYPTION") == "FAIL")
    nomail = write(tmp / "nomail.env", {k: v for k, v in good.items() if k != "SMTP_HOST"})
    code, rep = run("--environment", "staging", "--env-file", str(nomail), "--offsite-config", str(offsite))
    expect("no SMTP provider -> account e-mail BLOCKED", status(rep, "SMTP_HOST") == "BLOCKED")

    # 2a) Phase 9.4: secrets never reused from development or the other environment; object-store keys JSON-safe
    dev = write(tmp / "dev.env", {"JWT_SECRET_KEY": good["JWT_SECRET_KEY"], "POSTGRES_PASSWORD": hx()})
    prod = write(tmp / "production.env", {"REDIS_PASSWORD": good["REDIS_PASSWORD"], "METRICS_TOKEN": hx()})
    unrelated = write(tmp / "unrelated.env", {"JWT_SECRET_KEY": hx(32), "REDIS_PASSWORD": hx()})
    base = ["--environment", "staging", "--env-file", str(env), "--offsite-config", str(offsite)]
    code, rep = run(*base, "--dev-env-file", str(dev), "--other-env-file", str(prod))
    expect(
        "development secret reused in staging -> FAIL",
        status(rep, "secrets not shared with the local development .env") == "FAIL",
    )
    expect(
        "secret shared with the production env file -> FAIL",
        status(rep, "secrets not shared with the production env file") == "FAIL",
    )
    shared = json.dumps(rep)
    expect(
        "reuse is reported by key name only (values never printed)",
        "JWT_SECRET_KEY" in shared and good["JWT_SECRET_KEY"] not in shared and good["REDIS_PASSWORD"] not in shared,
    )
    code, rep = run(*base, "--dev-env-file", str(unrelated), "--other-env-file", str(unrelated))
    expect(
        "no shared secrets -> PASS",
        status(rep, "secrets not shared with the local development .env") == "PASS"
        and status(rep, "secrets not shared with the production env file") == "PASS",
    )
    quoted = write(tmp / "quoted.env", {**good, "S3_SECRET_ACCESS_KEY": hx() + '"x'})
    code, rep = run("--environment", "staging", "--env-file", str(quoted), "--offsite-config", str(offsite))
    expect(
        "object-store secret with a quote -> FAIL",
        status(rep, "S3_SECRET_ACCESS_KEY is safe for the object store's identity file") == "FAIL",
    )

    # 2b) Phase 9.2: supply chain, image references, deployment directory
    sc = [r for r in rep["results"] if r["section"].startswith("Supply chain")]
    expect(
        "supply chain: every static signing/verification check PASS",
        bool(sc) and all(r["status"] == "PASS" for r in sc if not r["check"].startswith("keyless")),
    )
    expect(
        "supply chain: keyless run on GitHub stays BLOCKED",
        status(rep, "keyless signing and verification on GitHub") == "BLOCKED",
    )
    digest = "ghcr.io/healthmax-test/healthmax-backend@sha256:" + "a" * 64
    code, rep = run(
        "--environment",
        "staging",
        "--env-file",
        str(
            write(
                tmp / "tag.env",
                {
                    **good,
                    "HEALTHMAX_BACKEND_IMAGE": "ghcr.io/x/healthmax-backend:latest",
                    "HEALTHMAX_FRONTEND_IMAGE": digest.replace("backend", "frontend"),
                },
            )
        ),
        "--offsite-config",
        str(offsite),
    )
    expect("mutable tag image reference -> FAIL", status(rep, "backend image reference") == "FAIL")
    expect("digest image reference -> PASS", status(rep, "frontend image reference") == "PASS")
    for d, want in (
        ("/opt/healthmax", "PASS"),
        ("/opt/x'; touch /tmp/pwned; '", "FAIL"),
        ("/", "FAIL"),
        ("/opt/../etc", "FAIL"),
        ("relative/path", "FAIL"),
        ("/etc", "FAIL"),
    ):
        code, rep = run(
            "--environment", "staging", "--env-file", str(env), "--offsite-config", str(offsite), "--deploy-dir", d
        )
        expect(f"DEPLOY_DIR {d!r} -> {want}", status(rep, "DEPLOY_DIR safety") == want)
    code, rep = run("--environment", "staging", "--env-file", str(env), "--offsite-config", str(offsite))
    expect("DEPLOY_DIR not provided -> BLOCKED", status(rep, "DEPLOY_DIR safety") == "BLOCKED")

    # 3) a private key in the recipients file is refused
    bad_rec = tmp / "with-private.txt"
    bad_rec.write_text(f"{fake_age_recipient()}\nAGE-SECRET-KEY-1{'Q' * 58}\n")
    code, rep = run("--environment", "staging", "--env-file", str(env), "--recipients", str(bad_rec))
    expect("private key in recipients file -> FAIL", status(rep, "age recipients file") == "FAIL")
    one = tmp / "one.txt"
    one.write_text(f"{fake_age_recipient()}\n")
    code, rep = run("--environment", "staging", "--env-file", str(env), "--recipients", str(one))
    expect("single recipient -> FAIL", status(rep, "age recipients file") == "FAIL")

    for p in tmp.iterdir():
        p.unlink()
    tmp.rmdir()
    print(f"RESULT {'pass' if not failures else 'fail'} ({len(failures)} failures)")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
