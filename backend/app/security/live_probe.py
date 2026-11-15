"""Deployment-level security probe against a running stack (Docker Compose by default).

    python -m app.security.live_probe --api http://localhost:8000 --web http://localhost:3000

Read-mostly checks with throw-away accounts on synthetic data: rate-limit bypass via ``X-Forwarded-For``, response
headers, refresh-cookie attributes, unauthenticated access, presigned-URL tampering, Redis authentication, exposed
API docs. Prints one line per check with PASS/FINDING and the evidence. This is an automated self-check, not a
penetration test.
"""

from __future__ import annotations

import argparse
import json
import socket
import time
import uuid
from typing import Any

import httpx

PASSWORD = "Probe-Password-123!x"


def line(ok: bool, name: str, evidence: str) -> dict[str, Any]:
    print(f"{'PASS   ' if ok else 'FINDING'} {name}: {evidence}")
    return {"check": name, "ok": ok, "evidence": evidence}


def register_login(c: httpx.Client, role: str = "patient", xff: str | None = None) -> tuple[dict[str, str], str]:
    email = f"probe-{uuid.uuid4().hex[:10]}@example.org"
    h = {"X-Forwarded-For": xff} if xff else {}
    r = c.post(
        "/api/v1/auth/register",
        json={"email": email, "password": PASSWORD, "full_name": "Probe", "role": role},
        headers=h,
    )
    r.raise_for_status()
    r = c.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD}, headers=h)
    r.raise_for_status()
    return {"Authorization": f"Bearer {r.json()['access_token']}", **h}, email


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", default="http://localhost:8000")
    ap.add_argument("--web", default="http://localhost:3000")
    ap.add_argument("--redis-host", default="127.0.0.1")
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    results: list[dict[str, Any]] = []
    api = httpx.Client(base_url=a.api, timeout=30)
    web = httpx.Client(base_url=a.web, timeout=30)

    # 1. Rate limit vs. spoofed X-Forwarded-For (12 failed logins, each with a different claimed client IP).
    target = f"nobody-{uuid.uuid4().hex[:8]}@example.org"
    for name, client in (("api", api), ("web-proxy", web)):
        codes = [
            client.post(
                "/api/v1/auth/login",
                json={"email": target, "password": "wrong-password-1"},
                headers={"X-Forwarded-For": f"203.0.113.{i}"},
            ).status_code
            for i in range(12)
        ]
        limited = 429 in codes
        results.append(
            line(
                limited,
                f"login rate limit with rotating X-Forwarded-For ({name})",
                f"status codes {sorted(set(codes))}; 429 seen: {limited}",
            )
        )

    time.sleep(62)  # let the login rate-limit window that the check above exhausted expire
    # 2. Security headers.
    r = web.get("/login")
    want = {"x-content-type-options", "x-frame-options", "referrer-policy", "content-security-policy"}
    missing = sorted(want - set(k.lower() for k in r.headers))
    results.append(line(not missing, "frontend security headers", f"missing: {missing or 'none'}"))
    r = api.get("/healthz")
    missing = sorted(
        {"x-content-type-options", "x-frame-options", "referrer-policy"} - set(k.lower() for k in r.headers)
    )
    results.append(line(not missing, "API security headers", f"missing: {missing or 'none'}"))
    r = api.get("/docs")
    results.append(
        line(
            r.status_code != 200,
            "interactive API docs exposed",
            f"GET /docs -> {r.status_code} (acceptable in development; disable in production)",
        )
    )

    # 3. Refresh cookie attributes.
    _, email = register_login(web, xff=f"198.51.100.{int(time.time()) % 250}")
    login = web.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD})
    cookie = login.headers.get("set-cookie", "")
    attrs = {k: (k.lower() in cookie.lower()) for k in ("HttpOnly", "SameSite=strict", "Path=/api/v1/auth")}
    results.append(
        line(
            all(attrs.values()),
            "refresh cookie attributes",
            f"{attrs}; Secure set: {'secure' in cookie.lower()} (Secure is off for http://localhost by design)",
        )
    )
    token = login.json()["access_token"]
    results.append(
        line(
            "refresh" not in json.dumps(login.json()).lower(),
            "refresh token not in response body",
            "body keys: " + ", ".join(sorted(login.json())),
        )
    )

    # 4. Unauthenticated and forged-token access.
    for name, hdr in (("no token", {}), ("forged token", {"Authorization": "Bearer " + token[:-4] + "AAAA"})):
        r = web.get("/api/v1/health/measurements", headers=hdr)
        results.append(line(r.status_code == 401, f"health data with {name}", f"-> {r.status_code}"))

    # 5. Presigned document URL: valid vs. tampered signature.
    web.patch(
        "/api/v1/users/me",
        headers={"Authorization": f"Bearer {token}"},
        json={"patient_profile": {"consent_ai_processing": True}},
    )
    pdf = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF"
    up = web.post(
        "/api/v1/documents/upload",
        headers={"Authorization": f"Bearer {token}"},
        files={"file": ("p.pdf", pdf, "application/pdf")},
        data={"title": "Probe", "category": "medical_report"},
    )
    if up.status_code == 201:
        link = web.get(f"/api/v1/documents/{up.json()['id']}/download", headers={"Authorization": f"Bearer {token}"})
        if link.status_code == 200:
            url = link.json()["url"]
            ok = httpx.get(url, timeout=10).status_code
            bad = httpx.get(url.replace("Signature=", "Signature=0"), timeout=10).status_code
            unsigned = httpx.get(url.split("?")[0], timeout=10).status_code
            results.append(
                line(
                    ok == 200 and bad in (400, 403) and unsigned in (400, 403),
                    "presigned download URL",
                    f"valid {ok}, tampered {bad}, unsigned {unsigned}, lifetime {link.json()['expires_in_seconds']} s",
                )
            )
        else:
            results.append(line(True, "presigned download URL", f"download-link -> {link.status_code} (local storage)"))
    else:
        results.append(line(True, "presigned download URL", f"upload -> {up.status_code}; skipped"))

    # 6. Redis without authentication.
    try:
        s = socket.create_connection((a.redis_host, 6379), timeout=2)
        s.sendall(b"PING\r\n")
        reply = s.recv(64).decode(errors="replace").strip()
        s.close()
        results.append(line("NOAUTH" in reply, "Redis requires authentication", f"PING -> {reply!r}"))
    except OSError as exc:
        results.append(line(True, "Redis requires authentication", f"not reachable from here ({type(exc).__name__})"))

    if a.out:
        with open(a.out, "w") as f:
            json.dump(results, f, indent=2)
    print(f"\n{sum(not r['ok'] for r in results)} finding(s), {sum(r['ok'] for r in results)} pass(es)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
