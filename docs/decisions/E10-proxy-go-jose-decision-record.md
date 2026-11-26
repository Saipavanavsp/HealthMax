# Decision record E10 - Internet-facing proxy carries go-jose v3 HIGH without an upstream fix

| | |
|---|---|
| Status | **OPEN - owner decision required.** Not accepted, not suppressed. |
| Prepared | 2026-11-25 (evidence below re-collected that day); **re-checked and extended 2026-11-26** (§9) |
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
| C. **Custom build without `caddypki`** (and therefore without `tls internal`) for production | Would remove the module from the production binary | **Not feasible as stated (2026-11-26, §9.2):** Caddy's TLS module `caddytls` itself imports `caddypki` (`internalissuer.go`, `capools.go`), so dropping `caddypki` means forking `caddytls` - a much larger, security-sensitive change |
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
signs option B with an expiry of at most 90 days. ~~Option C is the most effective code-owned mitigation~~
(2026-11-26: option C is not feasible without forking Caddy's TLS module; see §9.2). If upstream stays silent and B
is not signed, option D (a managed TLS-terminating load balancer in front of, or instead of, Caddy) is the remaining
route; it is an architecture change and must be re-tested end to end.

## 8. Decision

| Field | Value |
|---|---|
| Option chosen | _(owner)_ |
| Conditions / expiry | _(owner)_ |
| Signed by owner | _(name, date)_ |
| Signed by security reviewer | _(name, date)_ |

## 9. Decision report (re-checked 2026-11-26)

Prepared for the owner and the security reviewer. **This is not a decision and does not accept the risk.**

### 9.1 Upstream, re-checked 2026-11-26 (Go module proxy)

| Module | Newest | Relevant `go.mod` requirement |
|---|---|---|
| `github.com/go-jose/go-jose/v3` | v3.0.5 (2026-03-31) | - (no fix) |
| `github.com/caddyserver/caddy/v2` | v2.11.9 (2026-11-04) | `go.step.sm/crypto v0.91.0`, `smallstep/certificates v0.30.2`, go-jose v3 v3.0.5 (indirect) |
| `github.com/smallstep/certificates` | v0.30.2 (2026-03-19) | `go.step.sm/crypto v0.77.1`, go-jose v3 v3.0.4 |
| `go.step.sm/crypto` | **v0.92.1 (2026-11-21)** | **go-jose v4 v4.1.9, no v3**; v0.91.0 (the version in Caddy 2.11.9) still requires v3 v3.0.5 |

**New signal:** smallstep has moved `go.step.sm/crypto` to go-jose v4. A real fix needs (1) a `smallstep/certificates`
release built on it and (2) a Caddy release that adopts that. Watch both (§9.8).

**Tested, does not work (scratch build, not committed, no image kept):** `xcaddy build v2.11.9` with
`--replace go.step.sm/crypto=go.step.sm/crypto@v0.92.1` fails to compile: `smallstep/certificates@v0.30.2`
`authority/provisioner` uses APIs that changed (`CompactSerialize` on the v4 JWT builder; `Audience` in
`jose.Expected`). So a dependency bump cannot remove go-jose v3 today without patching smallstep code.

### 9.2 Affected code path (tidied module of Caddy 2.11.9 + `modules/standard`, `go list -deps`)

* The **only** package in the binary that imports go-jose v3 is `go.step.sm/crypto/jose` (plus go-jose's own
  sub-packages `jwt` and `cryptosigner`).
* Chain: `modules/standard` -> `modules/caddypki` -> `smallstep/certificates/authority` -> `go.step.sm/crypto/jose`
  -> go-jose v3.
* **Correction to §3/option C:** `modules/caddytls` (Caddy's HTTPS module, needed in every mode) itself imports
  `modules/caddypki` (`internalissuer.go`, `capools.go`), and its dependency closure contains go-jose v3. The code is
  therefore **linked into every Caddy build that serves HTTPS**, not only into `tls internal` builds.

### 9.3 Does production invoke it?

* Production uses `TLS_MODE=acme`: certificates come from the public CA via CertMagic/ACMEz, which do not import
  go-jose v3. The Caddyfile has no `acme_server`, no `pki` block and no `tls internal` in that mode.
* go-jose v3 is used by smallstep's CA code (JWT/JWK handling for provisioners and the ACME **server**). Caddy runs
  that code when it acts as a CA (`tls internal`, `acme_server`). **Developer assessment:** not invoked in
  `TLS_MODE=acme`. **Not yet confirmed** against the advisory's affected functions by a security reviewer (§6.1).

### 9.4 Is the exposure reachable?

The proxy is the only internet-facing component (80/443). Untrusted input reaches go-jose v3 only if Caddy parses
attacker-supplied JWS/JWE/JWK, which in this build happens in the CA/ACME-server paths. With those paths unconfigured,
the developer assessment is **not reachable from the network**. Confidence: medium. The binary still carries the code,
so a future configuration change (for example, enabling `acme_server`) would make it reachable.

### 9.5 Fixes available upstream

None released (§9.1). go-jose v4 is not a drop-in replacement for v3.

### 9.6 Safe mitigation options

| Option | Status after 2026-11-26 |
|---|---|
| A. Wait for upstream | Possible; no date. The 2026-11-21 `go.step.sm/crypto` release is the first sign of movement |
| B. Accept with conditions (ACME only, no `acme_server`/`pki`, weekly re-scan, re-pin within 7 days of a fix, expiry <= 90 days) | Possible; needs owner **and** security reviewer signatures (§8) |
| C. Build without `caddypki` | **Not feasible** without forking `caddytls` (§9.2) |
| D. Managed TLS-terminating load balancer or a different edge proxy | Possible; architecture change, full edge re-test |
| E. Fork-patch go-jose v3 or smallstep | **Not recommended**: unreviewed changes to cryptographic code at the edge |

Already in place for all options: the Caddyfile has no CA features; read-only root filesystem; capabilities dropped;
admin API off; internal endpoints answer 404; digest-pinned, signed image; weekly `security-rescan.yml`.

### 9.7 Custom-build risks

A custom build (C or E) creates a non-standard binary that no upstream reviewer has seen. It adds maintenance on every
Caddy release, needs its own provenance (SBOM, signature, re-scan), and changes TLS code paths, which a regression may
not reveal. For E, a wrong backport of a JOSE fix can create a worse vulnerability than the one it removes.

### 9.8 Monitoring requirements (any option)

* Weekly `security-rescan.yml` on the exact proxy digest (already scheduled), plus a manual check of new releases of
  go-jose v3, `smallstep/certificates` (one built on `go.step.sm/crypto` >= v0.92) and Caddy.
* An alert or ticket within 24 h of a fixed release; re-pin and re-test within 7 days.
* A config guard in review: any `acme_server`, `pki` or `tls internal` in the production Caddyfile re-opens this record.

### 9.9 Consequences of waiting

Production cannot go live with a public edge until upstream ships, possibly for months. Staging (access-restricted)
is not blocked. No new exposure is created while waiting.

### 9.10 Consequences of accepting

A known HIGH finding stays in the internet-facing binary for the acceptance period. If the reachability assessment
(§9.3-9.4) is wrong, an attacker could exploit the go-jose flaw at the edge. Acceptance must name an expiry, owner and
reviewer; it is evidence an auditor will read.

### 9.11 Recommendation (unchanged in substance)

Staging: proceed with `TLS_MODE=acme`. Production: do not expose publicly until **A** (fixed release) or a reviewer-
confirmed **B** with an expiry of at most 90 days. If neither happens before a required go-live date, evaluate **D**.
Do not pursue C or E. **The decision in §8 remains the owner's.**
