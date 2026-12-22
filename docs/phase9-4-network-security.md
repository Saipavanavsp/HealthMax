# Phase 9.4 — Staging TLS and network security (Stage 4)

Date: 2026-11-23. Status: **proxy behaviour verified locally in `internal` TLS mode; `acme` mode verified as
configuration only. Real certificates, DNS and firewall are BLOCKED (S11).** Grafana and monitoring endpoints were
not exposed.

## 1. Exposure model (production overlay, all profiles)

Taken from `docker compose -f docker-compose.yml -f docker-compose.prod.yml --profile monitoring --profile grafana
config`:

| Service | Published | Reachable from |
|---|---|---|
| proxy (Caddy) | `0.0.0.0:80`, `0.0.0.0:443` | Internet (only public entry point) |
| prometheus | `127.0.0.1:9090` | Host only (SSH tunnel) |
| alertmanager | `127.0.0.1:9093` | Host only |
| grafana | `127.0.0.1:3002` | Host only; login required |
| backend, frontend, db (PostgreSQL), redis, objectstore, node-exporter, migrate, db-roles, storage-init | **none** | Internal Docker network only |

The proxy routes only two hosts:
* `PUBLIC_HOSTNAME` goes to the frontend. The frontend proxies `/api/v1` to the backend server-side.
* `FILES_HOSTNAME` goes to the object store, **GET and HEAD only**, for short-lived presigned downloads. The store's
  admin and filer interfaces (ports 9333 and 8888) are never routed.

## 2. Live proxy test (production proxy image, `TLS_MODE=internal`, `.test` hostnames, local only)

Image `healthmax-proxy:local` (Caddy 2.11.9, patched build), run exactly as the overlay runs it: read-only,
`cap_drop: ALL` plus `NET_BIND_SERVICE`, `no-new-privileges`, the repository Caddyfile, in front of the running local
stack. **19/19 checks passed:**

| Check | Result |
|---|---|
| HTTP → HTTPS | `308 Permanent Redirect`, `Location: https://staging.healthmax.test/dashboard` |
| HTTPS page | 200 |
| HSTS | `Strict-Transport-Security: max-age=31536000; includeSubDomains` |
| `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer` | present |
| Content-Security-Policy | present (set by the frontend, with nonces) |
| `Server` / `Via` headers | removed |
| `/metrics`, `/readyz`, `/docs`, `/openapi.json`, `/redoc` | 404 publicly |
| API through the proxy | `/api/v1/users/me` → 401 (reachable, authentication enforced) |
| Files host, PUT | 405 (writes refused at the proxy) |
| Files host, anonymous bucket and object listing | 403 (refused by the store) |
| TLS 1.0/1.1 | handshake refused |
| Internal-CA certificate | not publicly trusted (curl exit 60): **`internal` must not be used for a real staging hostname** |
| Access log | no cookies, no `Authorization` header |

`acme` and `internal` modes both pass `caddy validate`. `acme` cannot issue a certificate locally: it needs public
DNS and inbound 80/443.

Note: Caddy logs "failed to install root certificate" in `internal` mode. That is its attempt to add its local CA to
the read-only container's trust store, and it has no effect on serving.

## 3. Requirement checklist

| Requirement | Status | Notes |
|---|---|---|
| Valid TLS certificate | **BLOCKED** | `TLS_MODE=acme` with public DNS for `PUBLIC_HOSTNAME` and `files.<PUBLIC_HOSTNAME>` |
| HTTP→HTTPS redirect | PASS (local) | |
| Secure headers | PASS (local) | |
| HSTS only when justified | PASS (configuration) | Sent in both modes. Justified for `acme` on a dedicated staging hostname. Browsers ignore HSTS from untrusted certificates, so `internal` mode cannot pin anything. Do **not** set HSTS on a parent domain that other services share without review (`includeSubDomains` covers only subdomains of the staging hostname) |
| Proxy trust configuration | PASS (configuration) | Caddy `trusted_proxies private_ranges` (accepts forwarded headers only from private ranges, e.g. a provider load balancer); API `TRUSTED_PROXY_HOPS=1`. Verify distinct client IPs in the audit log on the first deployment (L4) |
| Restricted administrative interfaces | PASS | Caddy `admin off`; SeaweedFS master and filer not routed; no admin UI published |
| Restricted Grafana | PASS | 127.0.0.1 only, authenticated (18/18); access through `ssh -L 3002:127.0.0.1:3002` |
| Restricted metrics | PASS | 404 at the proxy; `/metrics` needs a bearer token internally |
| No exposed database or Redis | PASS (configuration) | No published ports in the overlay; confirm on the host with `host_check.sh` |
| No public object-store administration | PASS | Files host GET/HEAD only; bucket admin needs the storage-admin identity, used only by storage-init |
| Firewall rules | **BLOCKED** | Host-level; see section 4 |

## 4. External requirements (operator)

* **DNS:** A/AAAA records for `PUBLIC_HOSTNAME` and `files.<PUBLIC_HOSTNAME>` pointing at the staging host. Add a
  CAA record allowing the chosen ACME CA (recommended).
* **Firewall (host or provider security group):**
  * inbound 80 and 443 from anywhere (ACME HTTP-01 needs 80);
  * inbound 22 **only** from the bastion or the GitHub runner egress ranges;
  * everything else denied;
  * outbound: GHCR (image pulls), the ACME CA, the SMTP provider, the off-host backup endpoint, OS updates.
* **Docker and firewall interaction:** published container ports bypass `ufw`'s INPUT rules. Only the proxy publishes
  on `0.0.0.0`, and the monitoring ports are bound to 127.0.0.1, so this is safe as configured. **Never** publish
  another port without `127.0.0.1:`.
* **Verification on the host:** `bash scripts/deployment/host_check.sh --deploy-dir <DEPLOY_DIR>`. It FAILs if
  anything other than 22, 80 or 443 listens on a public address, or if 5432, 6379, 8333, 9090, 9093, 3002 or 9100
  listen on all interfaces.
