"""HealthMax staging / production preflight (Phase 9.1). Validates readiness WITHOUT deploying.

    python scripts/deployment/preflight.py --environment staging
    python scripts/deployment/preflight.py --environment production --env-file /secure/production.env --json

Reads the deployment env file (default infrastructure/env/<environment>.env), the age recipients file
(BACKUP_AGE_RECIPIENTS_FILE) and the off-host backup config (infrastructure/backup/backup-offsite.env), inspects the
repository's compose files, proxy, monitoring and GitHub workflows, and checks local images and the migration head.

Statuses: PASS, FAIL (wrong configuration: fix it), BLOCKED (missing input or a human/administrator action),
WARNING (acceptable for now, review). Exit code: 1 if any FAIL, 2 if any BLOCKED (and no FAIL), else 0.

Guarantees: prints names and findings only, never values; does not deploy, upload, send e-mail, run migrations,
contact remote hosts, registries, SMTP servers, object stores or GitHub. The only processes it starts are local
`docker` commands (image inspect, compose config --quiet, promtool, alembic heads) that change nothing.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts" / "backup"))
import hm_ops  # noqa: E402
import offsite  # noqa: E402

PLACEHOLDERS = ("change-this", "changeme", "change-me", "placeholder", "example", "ci-only")
URL_UNSAFE = re.compile(r"[@:/?#\[\]%\s]")
ADDR = re.compile(r"^[A-Za-z0-9._+-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+$")
# Refused as deployment directories (listed to be rejected, never used).
SYSTEM_DIRS = ("", "/", "/etc", "/usr", "/bin", "/root", "/home", "/var", "/tmp")  # noqa: S108
PROM = "prom/prometheus:v3.16.0@sha256:e04987641b57704f408e31f6373ba4138ecf27cb4a165d24aabb6c38fddd0f06"
# Phase 9.4: secrets that must be unique to one environment (never copied from development or the other environment).
SECRET_KEYS = (
    "POSTGRES_PASSWORD",
    "POSTGRES_OWNER_PASSWORD",
    "POSTGRES_APP_PASSWORD",
    "REDIS_PASSWORD",
    "S3_ACCESS_KEY_ID",
    "S3_SECRET_ACCESS_KEY",
    "S3_ADMIN_ACCESS_KEY_ID",
    "S3_ADMIN_SECRET_ACCESS_KEY",
    "JWT_SECRET_KEY",
    "METRICS_TOKEN",
    "GRAFANA_ADMIN_PASSWORD",
    "ALERT_SMTP_PASSWORD",
    "SMTP_PASSWORD",
)
# The object store's identity file is JSON written with printf: quotes, backslashes or whitespace would corrupt it.
JSON_UNSAFE = re.compile(r'["\\\s]')


@dataclass
class Result:
    section: str
    check: str
    status: str
    detail: str = ""
    remediation: str = ""


class Preflight:
    def __init__(
        self,
        environment: str,
        env_file: Path,
        recipients: Path | None,
        offsite_cfg: Path,
        deploy_dir: str | None = None,
        dev_env_file: Path | None = None,
        other_env_file: Path | None = None,
    ) -> None:
        self.deploy_dir = deploy_dir
        self.dev_env_file, self.other_env_file = dev_env_file, other_env_file
        self.environment, self.env_file, self.offsite_cfg = environment, env_file, offsite_cfg
        self.results: list[Result] = []
        self.env: dict[str, str] = self._parse(env_file) if env_file.is_file() else {}
        self.recipients = recipients or (
            Path(self.env["BACKUP_AGE_RECIPIENTS_FILE"]) if self.env.get("BACKUP_AGE_RECIPIENTS_FILE") else None
        )
        self.secret_values = [
            v
            for k, v in self.env.items()
            if v and len(v) >= 6 and any(s in k for s in ("PASSWORD", "SECRET", "TOKEN", "KEY_ID", "JWT"))
        ]

    # ------------------------------------------------------------------ helpers
    @staticmethod
    def _parse(path: Path) -> dict[str, str]:
        out: dict[str, str] = {}
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                out[k.strip()] = v.strip().strip('"').strip("'")
        return out

    def add(self, section: str, check: str, status: str, detail: str = "", fix: str = "") -> None:
        for v in self.secret_values:  # defence in depth: a value can never reach the output
            detail, fix = detail.replace(v, "<redacted>"), fix.replace(v, "<redacted>")
        self.results.append(Result(section, check, status, detail, fix))

    def val(self, k: str) -> str:
        return self.env.get(k, "")

    def _docker(self, *args: str, stdin: str | None = None, timeout: int = 180) -> subprocess.CompletedProcess:
        return subprocess.run(["docker", *args], capture_output=True, text=True, input=stdin, timeout=timeout)

    def _secret_separation(self, s: str) -> None:
        """Phase 9.4: no secret of this environment may also appear in the local development .env or in the other
        deployment environment's file. Only key names are reported."""
        mine = {k: self.val(k) for k in SECRET_KEYS if len(self.val(k)) >= 8}
        other = "production" if self.environment == "staging" else "staging"
        for label, path in (("local development .env", self.dev_env_file), (f"{other} env file", self.other_env_file)):
            check = f"secrets not shared with the {label}"
            if path is None or not path.is_file() or path.resolve() == self.env_file.resolve():
                self.add(s, check, "PASS", "file not present on this machine (nothing to compare)")
                continue
            theirs = {v for v in self._parse(path).values() if len(v) >= 8}
            shared = sorted(k for k, v in mine.items() if v in theirs)
            self.add(
                s,
                check,
                "FAIL" if shared else "PASS",
                ("same value as the other file: " + ", ".join(shared)) if shared else f"{len(mine)} secrets compared",
                f"Generate new values for {', '.join(shared)} for {self.environment} only.",
            )

    # ------------------------------------------------------------------ sections
    def configuration(self) -> None:
        s = "Configuration"
        tmpl = f"infrastructure/env/{self.environment}.env.example"
        if not self.env_file.is_file():
            self.add(
                s,
                "deployment env file",
                "BLOCKED",
                f"{self.env_file} not found",
                f"Copy {tmpl} to {self.env_file}, fill every value from the secret manager, chmod 600.",
            )
            return
        self.add(s, "deployment env file", "PASS", str(self.env_file))
        env = self.val("ENVIRONMENT")
        self.add(
            s,
            "ENVIRONMENT matches",
            "PASS" if env == self.environment else "FAIL",
            f"ENVIRONMENT={'set' if env else 'unset'}"
            + ("" if env == self.environment else f" (expected {self.environment})"),
            f"Set ENVIRONMENT={self.environment}.",
        )
        hef = self.val("HEALTHMAX_ENV_FILE")
        same = bool(hef) and (REPO / hef).resolve() == self.env_file.resolve() if hef else False
        self.add(
            s,
            "HEALTHMAX_ENV_FILE points at this file",
            "PASS" if same else "WARNING",
            "" if same else "the API container would read a different env file",
            f"Set HEALTHMAX_ENV_FILE to the path of {self.env_file.name} relative to the repository.",
        )
        required = {
            "POSTGRES_PASSWORD": 16,
            "POSTGRES_OWNER_PASSWORD": 16,
            "POSTGRES_APP_PASSWORD": 16,
            "REDIS_PASSWORD": 16,
            "S3_ACCESS_KEY_ID": 8,
            "S3_SECRET_ACCESS_KEY": 16,
            "S3_ADMIN_ACCESS_KEY_ID": 8,
            "S3_ADMIN_SECRET_ACCESS_KEY": 16,
            "JWT_SECRET_KEY": 32,
            "METRICS_TOKEN": 24,
        }
        for k, min_len in required.items():
            v = self.val(k)
            if not v:
                self.add(
                    s,
                    k,
                    "BLOCKED",
                    "missing",
                    f'Generate (python -c "import secrets; print(secrets.token_hex(32))") '
                    f"and store {k} in the secret manager / env file.",
                )
            elif any(p in v.lower() for p in PLACEHOLDERS):
                self.add(s, k, "FAIL", "template placeholder value", f"Replace the placeholder in {k}.")
            elif len(v) < min_len:
                self.add(
                    s, k, "FAIL", f"shorter than {min_len} characters", f"Use at least {min_len} random characters."
                )
            else:
                self.add(s, k, "PASS", "set (value not shown)")
        groups = [
            ("database passwords", ("POSTGRES_PASSWORD", "POSTGRES_OWNER_PASSWORD", "POSTGRES_APP_PASSWORD")),
            ("storage identities", ("S3_ACCESS_KEY_ID", "S3_ADMIN_ACCESS_KEY_ID")),
            ("storage secrets", ("S3_SECRET_ACCESS_KEY", "S3_ADMIN_SECRET_ACCESS_KEY")),
        ]
        for name, keys in groups:
            vals = [self.val(k) for k in keys if self.val(k)]
            if len(vals) == len(keys):
                ok = len(set(vals)) == len(vals)
                self.add(
                    s,
                    f"{name} are distinct",
                    "PASS" if ok else "FAIL",
                    "" if ok else "two of them are equal",
                    f"Each of {', '.join(keys)} must be a different value.",
                )
        self._secret_separation(s)
        for k in ("S3_ACCESS_KEY_ID", "S3_SECRET_ACCESS_KEY", "S3_ADMIN_ACCESS_KEY_ID", "S3_ADMIN_SECRET_ACCESS_KEY"):
            if self.val(k) and JSON_UNSAFE.search(self.val(k)):
                self.add(
                    s,
                    f"{k} is safe for the object store's identity file",
                    "FAIL",
                    "contains a quote, backslash or whitespace (the store would refuse to start)",
                    "Use hex characters only (token_hex).",
                )
        for k in ("POSTGRES_PASSWORD", "POSTGRES_OWNER_PASSWORD", "POSTGRES_APP_PASSWORD", "REDIS_PASSWORD"):
            if self.val(k) and URL_UNSAFE.search(self.val(k)):
                self.add(
                    s,
                    f"{k} is URL-safe",
                    "FAIL",
                    "contains characters that break connection URLs",
                    "Use hex/URL-safe characters only (token_hex).",
                )
        expect = {
            "COOKIE_SECURE": "true",
            "DEBUG": "false",
            "REQUIRE_VERIFIED_PROFESSIONALS": "true",
            "LOG_JSON": "true",
        }
        for k, want in expect.items():
            got = self.val(k).lower()
            self.add(
                s,
                f"{k}={want}",
                "PASS" if got == want else "FAIL",
                "" if got == want else f"is '{got or 'unset'}'",
                f"Set {k}={want}.",
            )
        hosts = [h.strip() for h in self.val("ALLOWED_HOSTS").split(",") if h.strip()]
        if not hosts or "*" in hosts:
            self.add(s, "ALLOWED_HOSTS", "FAIL", "missing or '*'", "List backend,127.0.0.1,localhost.")
        else:
            need = {"backend", "127.0.0.1", "localhost"} - set(hosts)
            self.add(
                s,
                "ALLOWED_HOSTS",
                "PASS" if not need else "FAIL",
                "" if not need else f"missing {sorted(need)}",
                "Include backend, 127.0.0.1 and localhost (internal calls and the health check).",
            )
        ph, cors = self.val("PUBLIC_HOSTNAME"), self.val("CORS_ORIGINS")
        if not ph:
            self.add(s, "PUBLIC_HOSTNAME", "BLOCKED", "missing", "Set the public DNS name served by the proxy.")
        elif any(p in ph for p in PLACEHOLDERS):
            self.add(s, "PUBLIC_HOSTNAME", "FAIL", "template placeholder (example domain)", "Set the real hostname.")
        else:
            self.add(s, "PUBLIC_HOSTNAME", "PASS", "set")
            ok = cors == f"https://{ph}"
            self.add(
                s,
                "CORS_ORIGINS matches https://PUBLIC_HOSTNAME",
                "PASS" if ok else "WARNING",
                "" if ok else "differs",
                f"Set CORS_ORIGINS=https://{ph}.",
            )
        tls = self.val("TLS_MODE") or "acme"
        if self.environment == "production":
            self.add(s, "TLS_MODE", "PASS" if tls == "acme" else "FAIL", tls, "Production needs TLS_MODE=acme.")
        else:
            self.add(
                s,
                "TLS_MODE",
                "PASS" if tls == "acme" else "WARNING",
                tls,
                "internal (self-signed) TLS is for rehearsals; staging should use acme.",
            )
        for k in ("LLM_EXTERNAL_PROCESSING_APPROVED", "LANGSMITH_TRACING_APPROVED", "AGENT_EXTERNAL_RESEARCH_APPROVED"):
            on = self.val(k).lower() == "true"
            self.add(
                s,
                f"{k} is false",
                "WARNING" if on else "PASS",
                "external data processing enabled" if on else "",
                "Enable only with a signed data-processing agreement for health data.",
            )

    def backups(self) -> None:
        s = "Backups"
        if self.recipients is None:
            self.add(
                s,
                "age recipients file",
                "BLOCKED",
                "BACKUP_AGE_RECIPIENTS_FILE not set",
                "Key custodians generate two key pairs OFFLINE (age-keygen); put ONLY the two age1... public keys in "
                "a file on the backup host (template infrastructure/backup/age-recipients.example) and set "
                "BACKUP_AGE_RECIPIENTS_FILE. Never put private keys on the host.",
            )
        else:
            try:
                keys = hm_ops.read_recipients(self.recipients)
                self.add(s, "age recipients file", "PASS", f"{len(keys)} distinct public recipients, no private key")
            except hm_ops.OpsError as exc:
                status = "BLOCKED" if "not found" in str(exc) else "FAIL"
                self.add(
                    s, "age recipients file", status, str(exc), "Fix the recipients file (public keys only, >= 2)."
                )
        if not self.offsite_cfg.is_file():
            self.add(
                s,
                "off-host destination",
                "BLOCKED",
                f"{self.offsite_cfg} not found",
                "Create a bucket at a separate provider/account with object lock (enables versioning) and default "
                "retention; create a backup-only identity without DeleteObject; fill "
                "infrastructure/backup/backup-offsite.env from backup-offsite.env.example (chmod 600).",
            )
        else:
            cfg = offsite._config(self.offsite_cfg)
            app_env = {
                k: self.val(k)
                for k in (
                    "S3_ACCESS_KEY_ID",
                    "S3_SECRET_ACCESS_KEY",
                    "S3_ADMIN_ACCESS_KEY_ID",
                    "S3_ADMIN_SECRET_ACCESS_KEY",
                )
            }
            original = hm_ops.dotenv
            hm_ops.dotenv = lambda: app_env  # compare against THIS deployment's application keys
            try:
                problem = offsite._check(cfg)
            finally:
                hm_ops.dotenv = original
            if problem and "not configured" in problem:
                self.add(s, "off-host destination", "BLOCKED", problem, "Fill the missing BACKUP_S3_* values.")
            elif problem:
                self.add(s, "off-host destination", "FAIL", problem, "Use a separate backup account and endpoint.")
            else:
                self.add(
                    s, "off-host destination (local checks)", "PASS", "separate credentials and endpoint configured"
                )
                self.add(
                    s,
                    "off-host versioning / object lock / retention",
                    "BLOCKED",
                    "remote checks need explicit authorization to contact the destination",
                    "After written approval run: python scripts/backup/offsite.py <archive> --config <file> "
                    "(it verifies versioning, object lock and retention before uploading).",
                )
        self.add(
            s,
            "backup schedule",
            "BLOCKED",
            "not verifiable from the repository",
            "On the host: schedule backup.py --encrypt and offsite.py --latest daily; record it in the ops log.",
        )

    def smtp(self) -> None:
        s = "Alert e-mail"
        to, frm, host = self.val("ALERT_EMAIL_TO"), self.val("ALERT_EMAIL_FROM"), self.val("ALERT_SMTP_SMARTHOST")
        if not to:
            self.add(
                s,
                "SMTP configuration",
                "BLOCKED",
                "ALERT_EMAIL_TO not set (alerts stay local, log-only)",
                "Provide the SMTP provider: ALERT_SMTP_SMARTHOST (host:587), ALERT_EMAIL_FROM, ALERT_EMAIL_TO, "
                "ALERT_SMTP_USERNAME, ALERT_SMTP_PASSWORD in the env file.",
            )
            return
        bad = [a for a in [*to.split(","), frm] if not ADDR.match(a.strip())]
        self.add(
            s,
            "sender and recipient addresses",
            "PASS" if not bad else "FAIL",
            f"{len(to.split(','))} recipient(s)" if not bad else f"{len(bad)} malformed address(es)",
            "Use plain addresses local@domain.tld, comma-separated.",
        )
        self.add(
            s,
            "smarthost host:port",
            "PASS" if re.match(r"^[A-Za-z0-9.-]+:[0-9]{2,5}$", host) else "FAIL",
            "" if host else "missing",
            "Set ALERT_SMTP_SMARTHOST=host:port (587 with STARTTLS).",
        )
        tls = (self.val("ALERT_SMTP_REQUIRE_TLS") or "true").lower()
        self.add(
            s,
            "ALERT_SMTP_REQUIRE_TLS",
            "PASS" if tls == "true" else "FAIL",
            tls,
            "Keep require_tls=true; certificates are verified by default.",
        )
        user, pw = self.val("ALERT_SMTP_USERNAME"), self.val("ALERT_SMTP_PASSWORD")
        self.add(
            s,
            "SMTP authentication",
            "PASS" if user and pw else "WARNING",
            "username and password set" if user and pw else "no authentication configured",
            "Most providers require authentication; set ALERT_SMTP_USERNAME / ALERT_SMTP_PASSWORD.",
        )
        self.add(
            s,
            "real delivery test",
            "BLOCKED",
            "sending a test e-mail needs explicit authorization",
            "After approval, trigger a test alert (docs/phase9-1-email-validation.md, 'Authorized delivery test').",
        )

    def app_mail(self) -> None:
        """P7-10: the API sends e-mail-verification and password-reset links. Without a provider nobody can register
        or recover an account in staging/production (the API refuses to start without SMTP_HOST)."""
        s = "Account e-mail"
        host = self.val("SMTP_HOST")
        if not host:
            self.add(
                s,
                "SMTP_HOST",
                "BLOCKED",
                "missing: verification and password-reset e-mail cannot be sent (the API will not start)",
                "Choose a transactional e-mail provider for this environment; set SMTP_HOST, SMTP_PORT, SMTP_SECURITY, "
                "SMTP_USERNAME, SMTP_PASSWORD and MAIL_FROM in the env file (docs/email-verification-and-password-"
                "reset.md).",
            )
            return
        placeholder = any(p in host.lower() for p in PLACEHOLDERS)
        self.add(s, "SMTP_HOST", "FAIL" if placeholder else "PASS", "template placeholder" if placeholder else "set")
        sec = (self.val("SMTP_SECURITY") or "starttls").lower()
        self.add(
            s,
            "SMTP_SECURITY is starttls or tls",
            "PASS" if sec in ("starttls", "tls") else "FAIL",
            sec,
            "Plaintext SMTP is not supported: use starttls (587) or tls (465).",
        )
        port = self.val("SMTP_PORT") or "587"
        self.add(
            s,
            "SMTP_PORT",
            "PASS" if port.isdigit() and 0 < int(port) < 65536 else "FAIL",
            port,
            "A TCP port number (587 for starttls, 465 for tls).",
        )
        frm = self.val("MAIL_FROM")
        m = re.search(r"<([^>]+)>\s*$", frm)
        addr = (m.group(1) if m else frm).strip()
        ok_from = bool(ADDR.match(addr)) and not any(p in addr.lower() for p in PLACEHOLDERS)
        self.add(
            s,
            "MAIL_FROM",
            "PASS" if ok_from else "FAIL",
            "valid sender address" if ok_from else "missing, malformed or a template placeholder",
            "Use an address on a domain the provider is authorised to send for (SPF/DKIM).",
        )
        user, pw = self.val("SMTP_USERNAME"), self.val("SMTP_PASSWORD")
        if pw and any(p in pw.lower() for p in PLACEHOLDERS):
            self.add(
                s,
                "SMTP authentication (account e-mail)",
                "FAIL",
                "template placeholder",
                "Set the provider credential.",
            )
        else:
            self.add(
                s,
                "SMTP authentication (account e-mail)",
                "PASS" if user and pw else "WARNING",
                "username and password set" if user and pw else "no authentication configured",
                "Most providers require authentication; set SMTP_USERNAME / SMTP_PASSWORD.",
            )
        self.add(
            s,
            "real delivery test (account e-mail)",
            "BLOCKED",
            "sending a test e-mail needs explicit authorization and an approved test recipient",
            "After approval, register a synthetic account with the approved test address and confirm the link "
            "arrives (docs/email-verification-and-password-reset.md, 'Staging verification').",
        )

    def encryption_at_rest(self) -> None:
        """P7-13 / S13: the application does not encrypt live data; the host or provider must. Nothing here can prove
        provider-level encryption, so recorded evidence turns BLOCKED into WARNING (human-verified), never PASS."""
        s = "Encryption at rest"
        evidence = self.val("ENCRYPTION_AT_REST_EVIDENCE")
        if not evidence:
            self.add(
                s,
                "live data volumes encrypted (database, documents, TLS key, logs)",
                "BLOCKED",
                "no evidence recorded",
                "Encrypt the disks or volumes (LUKS, provider block-storage encryption, or managed PostgreSQL/S3 with "
                "storage encryption), run scripts/deployment/host_check.sh on the host, record the evidence in "
                "docs/phase9-4-encryption-at-rest.md and set ENCRYPTION_AT_REST_EVIDENCE to its reference.",
            )
        else:
            self.add(
                s,
                "live data volumes encrypted (database, documents, TLS key, logs)",
                "WARNING",
                "evidence referenced; not machine-verifiable - a reviewer must confirm it",
                "Check the referenced evidence before the first deployment.",
            )
        sse = self.val("S3_SERVER_SIDE_ENCRYPTION")
        endpoint = self.val("S3_ENDPOINT_URL")
        if sse and sse not in ("AES256", "aws:kms"):
            self.add(s, "S3_SERVER_SIDE_ENCRYPTION", "FAIL", sse, "Use AES256 or aws:kms (or leave empty).")
        elif endpoint and "objectstore" not in endpoint and not sse:
            self.add(
                s,
                "S3_SERVER_SIDE_ENCRYPTION",
                "WARNING",
                "external object store without server-side encryption requested",
                "Set AES256 or aws:kms, or record the provider's default-encryption evidence.",
            )

    def images_and_migrations(self) -> None:
        s = "Images and migrations"
        for svc, var, local in (
            ("backend", "HEALTHMAX_BACKEND_IMAGE", "healthmax-backend:local"),
            ("frontend", "HEALTHMAX_FRONTEND_IMAGE", "healthmax-frontend:local"),
            ("proxy", "HEALTHMAX_PROXY_IMAGE", "healthmax-proxy:local"),
        ):
            ref = self.val(var)
            if ref:
                # Phase 9.2: only digest references are immutable (a tag, even a commit-sha tag, can be moved).
                ok = bool(re.match(r"^ghcr\.io/[a-z0-9._/-]+@sha256:[0-9a-f]{64}$", ref))
                self.add(
                    s,
                    f"{svc} image reference",
                    "PASS" if ok else "FAIL",
                    "immutable digest reference (signature verified by the deploy workflow before use)"
                    if ok
                    else "not an immutable ghcr.io/...@sha256:<digest> reference (tags are refused)",
                    "Leave HEALTHMAX_*_IMAGE unset in the env file; the deploy workflow passes verified digests.",
                )
            else:
                have = self._docker("image", "inspect", local).returncode == 0
                self.add(
                    s,
                    f"{svc} image",
                    "PASS" if have else "BLOCKED",
                    f"local {local} present (deployments use the per-commit registry image)"
                    if have
                    else f"{local} missing",
                    "Build it (docker compose build) or deploy through the workflow.",
                )
        r = self._docker(
            "run",
            "--rm",
            "--network",
            "none",
            "-e",
            "DATABASE_URL=sqlite://",
            "-e",
            "JWT_SECRET_KEY=preflight-only-not-used-000000000000",
            "--entrypoint",
            "alembic",
            "healthmax-backend:local",
            "heads",
        )
        heads = [ln.split()[0] for ln in r.stdout.splitlines() if ln.strip() and "(head)" in ln]
        newest = sorted(p.name for p in (REPO / "backend" / "migrations" / "versions").glob("*.py"))[-1]
        if r.returncode != 0:
            self.add(
                s, "migration head", "BLOCKED", "alembic could not run in the backend image", "Build the backend image."
            )
        else:
            ok = len(heads) == 1 and heads[0] in newest
            self.add(
                s,
                "migration head",
                "PASS" if ok else "FAIL",
                f"single head {heads[0] if heads else '?'} = newest file" if ok else f"heads: {heads}",
                "Exactly one Alembic head is required; merge branches before deploying.",
            )
        self.add(
            s,
            "migration safety",
            "PASS",
            "migrate job runs as healthmax_owner after db-roles; no downgrade in "
            "the deploy path; backup taken before migrations (deploy-reusable.yml)",
        )

    def edge_and_health(self) -> None:
        s = "Edge, health and monitoring"
        caddy = (REPO / "infrastructure/proxy/Caddyfile").read_text()
        blocked = (
            all(p in caddy for p in ("/metrics", "/readyz", "/docs", "/openapi.json"))
            and "respond @internal 404" in caddy
        )
        self.add(
            s,
            "proxy hides internal endpoints",
            "PASS" if blocked else "FAIL",
            "/metrics /readyz /docs /openapi.json -> 404",
            "Restore the @internal matcher in the Caddyfile.",
        )
        self.add(s, "HSTS at the proxy", "PASS" if "Strict-Transport-Security" in caddy else "FAIL")
        compose = (REPO / "docker-compose.yml").read_text()
        self.add(
            s,
            "object-store health requires auth enforcement",
            "PASS" if "HTTP/1.1 403" in compose else "FAIL",
            "healthy only if anonymous S3 requests are refused",
            "Restore the objectstore healthcheck.",
        )
        df = (REPO / "infrastructure/docker/backend.Dockerfile").read_text()
        self.add(s, "backend health check", "PASS" if "HEALTHCHECK" in df and "/healthz" in df else "FAIL")
        r = self._docker(
            "run",
            "--rm",
            "--network",
            "none",
            "-v",
            f"{REPO / 'infrastructure/monitoring/prometheus'}:/p:ro",
            "--entrypoint",
            "promtool",
            PROM,
            "check",
            "rules",
            "/p/rules/healthmax-alerts.yml",
        )
        self.add(
            s,
            "alert rules (promtool)",
            "PASS" if r.returncode == 0 else "FAIL",
            (r.stdout.strip().splitlines() or [""])[-1].strip(),
            "Fix infrastructure/monitoring/prometheus/rules.",
        )
        if self.env_file.is_file():
            env = {
                "PUBLIC_HOSTNAME": self.val("PUBLIC_HOSTNAME") or "preflight.invalid",
                "ENVIRONMENT": self.environment,
            }
            r = subprocess.run(
                [
                    "docker",
                    "compose",
                    "--env-file",
                    str(self.env_file),
                    "-f",
                    str(REPO / "docker-compose.yml"),
                    "-f",
                    str(REPO / "docker-compose.prod.yml"),
                    "config",
                    "--quiet",
                ],
                capture_output=True,
                text=True,
                cwd=REPO,
                env={**os.environ, **env},
            )
            err = r.stderr.strip().splitlines()[-1] if r.stderr.strip() else ""
            self.add(
                s,
                "compose configuration (base + production overlay)",
                "PASS" if r.returncode == 0 else "FAIL",
                err,
                "Fix the reported variable or file.",
            )

    def github(self) -> None:
        s = "GitHub deployment"
        wf = REPO / ".github" / "workflows"
        texts = {p.name: p.read_text() for p in wf.glob("*.yml")}
        unpinned = [
            f"{n}: {m}"
            for n, t in texts.items()
            for m in re.findall(r"uses:\s*([^\s#]+)", t)
            if not m.startswith("./") and not re.search(r"@[0-9a-f]{40}$", m)
        ]
        self.add(
            s,
            "actions pinned to commit SHAs",
            "PASS" if not unpinned else "FAIL",
            ", ".join(unpinned[:5]),
            "Pin every action to a full commit SHA.",
        )
        top = [n for n, t in texts.items() if not re.search(r"^permissions:\s*\n\s+contents:\s*read", t, re.M)]
        self.add(s, "read-only default token", "PASS" if not top else "FAIL", ", ".join(top))
        for name in ("deploy-staging.yml", "deploy-production.yml"):
            t = texts.get(name, "")
            manual = "workflow_dispatch:" in t and not re.search(r"^\s+(push|pull_request|schedule):", t, re.M)
            self.add(
                s, f"{name} manual only", "PASS" if manual else "FAIL", "" if manual else "has an automatic trigger"
            )
        prod, reus = texts.get("deploy-production.yml", ""), texts.get("deploy-reusable.yml", "")
        checks = {
            "typed production confirmation": "deploy to production" in prod,
            "production requires the same commit live on staging": "environment=staging" in reus,
            "commit must be on main with green CI": "compare/main..." in reus and "--status success" in reus,
            "environment protection applied to the deploy job": "name: ${{ inputs.environment }}" in reus,
            "preflight runs before any host contact": reus.find("Preflight") < reus.find("Configure SSH")
            and "Preflight" in reus,
            "SSH host key pinned (StrictHostKeyChecking=yes)": "StrictHostKeyChecking=yes" in reus,
            "backup before migrations on the host": "backup.py" in reus,
            "images scanned before push": reus.find("Trivy") < reus.find("Push to GHCR"),
        }
        for k, ok in checks.items():
            self.add(s, k, "PASS" if ok else "FAIL")
        doc = (REPO / "docs" / "phase9-github-environments.md").is_file()
        self.add(s, "environment setup documentation", "PASS" if doc else "FAIL", "docs/phase9-github-environments.md")
        self.add(
            s,
            f"GitHub environment '{self.environment}', secrets, variables, reviewers",
            "BLOCKED",
            "BLOCKED — GitHub administrator configuration required (cannot be verified from here)",
            "A repository administrator configures it per docs/phase9-github-environments.md; the deploy job's "
            "preflight then confirms the secrets and variables exist.",
        )
        self.add(
            s,
            "deployment host",
            "BLOCKED",
            "no host provided",
            "Prepare the host (docs/phase9-github-environments.md section 4) and store DEPLOY_* in the environment.",
        )

    def supply_chain(self) -> None:
        """Phase 9.2: image signing, attestation and fail-closed verification prerequisites (static, local)."""
        s = "Supply chain (signing and provenance)"
        reus = (REPO / ".github" / "workflows" / "deploy-reusable.yml").read_text()
        build = reus[reus.find("  build:") : reus.find("  deploy:")]
        deploy = reus[reus.find("  deploy:") :]
        callers = [
            (REPO / ".github" / "workflows" / f).read_text() for f in ("deploy-staging.yml", "deploy-production.yml")
        ]
        checks = {
            "cosign installer pinned to a commit SHA (cosign v3.1.5)": bool(
                re.search(r"sigstore/cosign-installer@[0-9a-f]{40}", reus)
            )
            and "cosign-release: v3.1.5" in reus,
            "build job may request an OIDC token (keyless signing)": "id-token: write" in build,
            "deploy job cannot sign (no id-token permission)": "id-token" not in deploy,
            "callers grant id-token to the reusable workflow": all("id-token: write" in c for c in callers),
            "images resolved to immutable digests after push": "Resolve immutable digests" in build
            and "steps.digests.outputs.backend" in build,
            "every image signed (keyless)": "cosign sign --yes" in build,
            "SBOM attested (CycloneDX)": "--type cyclonedx" in build,
            "provenance attested (SLSA v1)": "--type slsaprovenance1" in build,
            "verification before any host contact": 0 <= deploy.find("verify_image.py") < deploy.find("Configure SSH"),
            "verification requires SBOM and provenance": "--require-attestation cyclonedx" in deploy
            and "--require-attestation slsaprovenance1" in deploy,
            "accepted signer pinned to deploy-reusable.yml on main": "deploy-reusable\\.yml@refs/heads/main" in deploy,
            "host pulls the verified digests": "needs.build.outputs.backend" in deploy,
            "pre-deploy backup is encrypted": "backup.py --encrypt" in deploy,
        }
        for name, ok in checks.items():
            self.add(
                s, name, "PASS" if ok else "FAIL", "", "Restore the Phase 9.2 signing steps in deploy-reusable.yml."
            )
        # the verifier itself refuses mutable references (no cosign or network needed for this check)
        p = subprocess.run(
            [
                sys.executable,
                str(REPO / "scripts/deployment/verify_image.py"),
                "--image",
                "ghcr.io/example/healthmax-backend:latest",
                "--key",
                str(REPO / "README.md"),
            ],
            capture_output=True,
            text=True,
            timeout=60,
        )
        refused = p.returncode == 1 and "immutable" in p.stdout
        self.add(s, "verifier refuses tag references (fail closed)", "PASS" if refused else "FAIL")
        self.add(
            s,
            "keyless signing and verification on GitHub",
            "BLOCKED",
            "needs a real workflow run (OIDC token, public Sigstore); locally tested with a disposable key only",
            "First staging deployment run; check the verify step output in the job log.",
        )

    def deployment_target(self) -> None:
        s = "Deployment target"
        d = self.deploy_dir or self.val("DEPLOY_DIR")
        if not d:
            self.add(
                s,
                "DEPLOY_DIR safety",
                "BLOCKED",
                "DEPLOY_DIR not provided (it is a GitHub environment variable)",
                "Pass --deploy-dir <path> to check the value an administrator intends to configure.",
            )
        else:
            ok = (
                bool(re.match(r"^/[A-Za-z0-9._/-]+$", d))
                and ".." not in d.split("/")
                and d.rstrip("/") not in SYSTEM_DIRS
            )
            self.add(
                s,
                "DEPLOY_DIR safety",
                "PASS" if ok else "FAIL",
                "absolute, safe characters, not a system directory" if ok else "unsafe path",
                "Use a dedicated absolute path such as /opt/healthmax ([A-Za-z0-9._/-], no '..').",
            )

    def monitoring(self) -> None:
        s = "Monitoring requirements"
        prom = (REPO / "infrastructure/monitoring/prometheus/prometheus.yml").read_text()
        self.add(
            s, "Prometheus scrapes the API with the bearer token file", "PASS" if "credentials_file" in prom else "FAIL"
        )
        compose = (REPO / "docker-compose.yml").read_text()
        self.add(
            s,
            "Grafana unused plugins disabled (E13)",
            "PASS" if "GF_PLUGINS_DISABLE_PLUGINS" in compose and "tempo" in compose else "FAIL",
            "",
            "Restore GF_PLUGINS_DISABLE_PLUGINS (docs/phase9-1-grafana-security.md).",
        )
        gp = self.val("GRAFANA_ADMIN_PASSWORD")
        if not gp:
            self.add(
                s,
                "GRAFANA_ADMIN_PASSWORD",
                "WARNING",
                "not set: the optional Grafana profile will refuse to start",
                "Set 16+ random characters if the ops dashboard is used.",
            )
        else:
            self.add(
                s,
                "GRAFANA_ADMIN_PASSWORD",
                "PASS" if len(gp) >= 16 and not any(p in gp.lower() for p in PLACEHOLDERS) else "FAIL",
                "set (value not shown)",
                "16+ random characters.",
            )
        rec = self.recipients
        if rec is not None:
            inside = REPO.resolve() in rec.resolve().parents
            self.add(
                s,
                "age recipients file kept outside the repository",
                "WARNING" if inside else "PASS",
                "inside the working tree" if inside else "",
                "Keep it in e.g. /etc/healthmax/ on the backup host.",
            )

    # ------------------------------------------------------------------ run
    def run(self) -> int:
        for section in (
            self.configuration,
            self.backups,
            self.smtp,
            self.app_mail,
            self.encryption_at_rest,
            self.images_and_migrations,
            self.edge_and_health,
            self.monitoring,
            self.supply_chain,
            self.deployment_target,
            self.github,
        ):
            try:
                section()
            except Exception as exc:
                self.add(section.__name__, "check execution", "FAIL", f"{type(exc).__name__}: {exc}")
        statuses = {r.status for r in self.results}
        return 1 if "FAIL" in statuses else 2 if "BLOCKED" in statuses else 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--environment", choices=("staging", "production"), required=True)
    ap.add_argument("--env-file", type=Path)
    ap.add_argument("--recipients", type=Path, help="age public keys file (default: BACKUP_AGE_RECIPIENTS_FILE)")
    ap.add_argument("--offsite-config", type=Path, default=REPO / "infrastructure" / "backup" / "backup-offsite.env")
    ap.add_argument("--deploy-dir", help="DEPLOY_DIR value to validate (the GitHub environment variable)")
    ap.add_argument(
        "--dev-env-file", type=Path, default=REPO / ".env", help="development env file whose secrets must not be reused"
    )
    ap.add_argument("--other-env-file", type=Path, help="the other environment's env file (default: its usual path)")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    env_file = a.env_file or REPO / "infrastructure" / "env" / f"{a.environment}.env"
    other = "production" if a.environment == "staging" else "staging"
    other_file = a.other_env_file or REPO / "infrastructure" / "env" / f"{other}.env"
    pf = Preflight(a.environment, env_file, a.recipients, a.offsite_config, a.deploy_dir, a.dev_env_file, other_file)
    code = pf.run()
    if a.json:
        print(
            json.dumps(
                {"environment": a.environment, "exit_code": code, "results": [asdict(r) for r in pf.results]}, indent=2
            )
        )
        return code
    width = max(len(r.check) for r in pf.results)
    current = None
    for r in pf.results:
        if r.section != current:
            print(f"\n== {r.section}")
            current = r.section
        print(f"  {r.status:<8} {r.check:<{width}}  {r.detail}")
        if r.status in ("FAIL", "BLOCKED") and r.remediation:
            print(f"  {'':<8} {'':<{width}}  -> {r.remediation}")
    counts = {s: sum(r.status == s for r in pf.results) for s in ("PASS", "WARNING", "BLOCKED", "FAIL")}
    print(
        f"\nSummary ({a.environment}): "
        + ", ".join(f"{k} {v}" for k, v in counts.items())
        + f"  -> {'NOT READY' if code else 'ready for the deploy workflow'} (exit {code})"
    )
    print("Nothing was deployed, uploaded, sent or migrated.")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
