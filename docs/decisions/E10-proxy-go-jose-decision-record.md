# Decision record E10 - Internet-facing proxy carries go-jose v3 HIGH without an upstream fix

| | |
|---|---|
| Status | **OPEN - owner decision required.** Not accepted, not suppressed. |
| Prepared | 2026-11-25 (evidence below re-collected that day) |
| Decision owner | Project owner, with the security reviewer |
| Blocks | Production release (public exposure). Not a blocker for an access-restricted staging rehearsal. |

## 1. Finding

| | |
|---|---|
| Image | `healthmax-proxy` (built from `infrastructure/docker/proxy.Dockerfile`) |
| Component | Caddy 2.11.9 (patched build: `golang.org/x/net` v0.62.0) |
| Vulnerable module | `github.com/go-jose/go-jose/v3` **v3.0.5** |
| Advisory | CVE-2026-116587, rated HIGH by the scanner database |
| Scanner | Trivy 0.69.3 (pinned), full-severity scan 2026-11-25: proxy 0 CRITICAL, **1 HIGH (no fix)**, 12 MEDIUM, 4 LOW before this pass's Alpine upgrade |

## 2. Upstream status (checked 2026-11-25 against the Go module proxy)

| Module | Newest release | Fix available? |
|---|---|---|
| `github.com/go-jose/go-jose/v3` | v3.0.5 (the version in the build) | **No** |
| `github.com/go-jose/go-jose/v4` | v4.1.9 | Different major version; Caddy's dependency would have to migrate |
| `github.com/caddyserver/caddy/v2` | v2.11.9 (the version in the build) | **No newer Caddy release** |
| `golang.org/x/net` | v0.63.0 (build uses v0.62.0; no open finding on v0.62.0) | n/a |

## 3. Where go-jose v3 is used (reachability evidence)

`go mod why -m github.com/go-jose/go-jose/v3` on a standard Caddy 2.11.9 build (2026-11-25):

```
github.com/caddyserver/caddy/v2/modules/standard
github.com/caddyserver/caddy/v2/modules/caddypki
github.com/smallstep/certificates/authority
go.step.sm/crypto/jose
github.com/go-jose/go-jose/v3
```

The only importing package in the build is `go.step.sm/crypto/jose`, reached through **`caddypki`** - Caddy's internal
certificate authority (used by `tls internal` and the `acme_server` directive).

* HealthMax staging/production run with `TLS_MODE=acme`: certificates come from a public CA through CertMagic/ACMEz,
  which **do not import** go-jose v3 in this build.
* `TLS_MODE=internal` (self-signed rehearsals) **does** use `caddypki`.
* The Caddyfile defines no `acme_server` and no `pki` block.

**Correction:** earlier register text said E10 "affects ACME message handling". The import chain above does not
support that; the dependency sits in the internal-CA path. The register is updated accordingly. Whether the
vulnerable functions are *reachable* in `TLS_MODE=acme` still has to be confirmed against the advisory's affected
functions (step 6.1); the import chain alone shows where the code is, not that it is unreachable.

## 4. Exposure and existing mitigations

* Internet-facing on 80/443 in production; the only public component.
* Read-only root filesystem, all capabilities dropped except `NET_BIND_SERVICE`, admin API off, no plugins beyond the
  standard build, internal endpoints (`/metrics`, `/readyz`, `/docs`, `/openapi.json`) answer 404 at the proxy.
* Image digest-pinned, signed and attested by the deploy workflow; weekly `security-rescan.yml` reports when a fix
  appears.

## 5. Options

| Option | Effect on risk | Cost / risk of the option |
|---|---|---|
| A. **Wait** for a go-jose v3 or Caddy release with the fix; no production exposure until then | Removes the finding | Delays production indefinitely (no date from upstream) |
| B. **Accept with conditions** for production: `TLS_MODE=acme` only, re-scan weekly, re-pin within 7 days of a fix, review the advisory's affected functions and record that they are not reachable in ACME mode | Residual HIGH remains in the binary; exposure limited if 6.1 confirms unreachability | Needs a signed acceptance by the owner and the security reviewer, with an expiry date |
| C. **Custom build without `caddypki`** (and therefore without `tls internal`) for production | Removes the module from the production binary | Non-standard Caddy build to maintain; staging rehearsals with `TLS_MODE=internal` would need a second image; must be tested |
| D. **Replace the edge proxy** (e.g. a managed load balancer terminating TLS, or another proxy) | Removes the finding | Architecture change: re-test TLS, headers, internal-endpoint blocking, ACME, logging |
| E. **Fork-patch go-jose v3** with a backported fix (`--replace`) | Removes the finding if the patch is correct | Unreviewed cryptographic code in the edge; strongly discouraged |

## 6. Evidence required before a decision

1. The advisory text for CVE-2026-116587 (affected functions/versions) and a note, by the security reviewer, on
   whether those functions are reachable in `TLS_MODE=acme` with this Caddyfile.
2. A fresh Trivy scan of the exact production image digest.
3. For option C: a test build, the full proxy test set (TLS, HSTS, headers, internal 404s), and a re-scan.
4. The penetration test's view of the edge (Phase 14.1).

## 7. Recommendation (for the owner; not a decision)

For a restricted staging rehearsal, proceed with `TLS_MODE=acme` and the existing mitigations. For production, do
not expose the proxy publicly until either a fixed release exists (A) or the reviewer has completed 6.1 and the owner
signs option B with an expiry of at most 90 days. Option C is the most effective code-owned mitigation if upstream
stays silent; it should be evaluated during staging.

## 8. Decision

| Field | Value |
|---|---|
| Option chosen | _(owner)_ |
| Conditions / expiry | _(owner)_ |
| Signed by owner | _(name, date)_ |
| Signed by security reviewer | _(name, date)_ |
