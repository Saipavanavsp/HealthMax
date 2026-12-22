# Phase 9.1 — Grafana security (exception E13)

Date: 2026-11-18. Image in use: `grafana/grafana:13.2.6@sha256:b21409d7…` (local monitoring profile, 127.0.0.1:3002).
Scanner: Trivy 0.69.3 (pinned by digest). Fresh scan and SBOM: `security-reports/phase9-1/grafana-13.2.6.*`.

## Outcome

* **All 19 HIGH findings investigated** (table below). There are no CRITICAL findings.
* **Upgrade evaluated and rejected**: the newest official release, **13.3.1**, has **20** HIGH findings: the same
  plugin versions plus CloudWatch. It is not a remediation.
* **Plugin updates**: these are bundled core plugins. Updating them separately would mean downloading from the
  Grafana catalogue, which Phase 9 deliberately disabled. It is not done.
* **Remediation applied, supported configuration only**: `GF_PLUGINS_DISABLE_PLUGINS` disables the 12 bundled
  backend datasource plugins HealthMax does not use, plus 3 app plugins that depend on them.
  * **Before:** 13 plugin backend processes were running, 11 of them vulnerable.
  * **After:** only `prometheus` runs.
  * 18 of the 19 findings are now in binaries that are **never executed**.
* **Not suppressed**: the files are still in the image, so Trivy still reports all 19. E13 stays **open** in the
  register. It closes only when a Grafana release ships fixed plugins and a fresh scan confirms it.
* **Regression check after the change: 18/18** (authentication, provisioning, all 19 panel queries valid, persistence
  across restart, container hardening). No errors in the Grafana log.

## Findings

Reachability:
* **Not executed**: the plugin is disabled, and its backend binary does not run (checked with `ps` in the container).
* **Running, trusted input only**: the plugin runs and talks only to HealthMax's internal Prometheus.

| # | Vulnerability | Package | Installed | Fixed in | Plugin (bundled) | Enabled now | Reachability now | Affects this deployment | Remediation | Regression risk |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | CVE-2026-78661 (x/net/html DoS) | golang.org/x/net | v0.61.0 | 0.62.0 | grafana-postgresql-datasource | No | Not executed | No | Disabled; await Grafana release | None (unused) |
| 2 | CVE-2026-78661 | golang.org/x/net | v0.61.0 | 0.62.0 | grafana-pyroscope-datasource | No | Not executed | No | Disabled | None |
| 3 | CVE-2026-78661 | golang.org/x/net | v0.60.0 | 0.62.0 | influxdb | No | Not executed | No | Disabled | None |
| 4 | CVE-2026-78661 | golang.org/x/net | v0.61.0 | 0.62.0 | jaeger | No | Not executed | No | Disabled | None |
| 5 | CVE-2026-78661 | golang.org/x/net | v0.60.0 | 0.62.0 | loki | No | Not executed | No | Disabled | None |
| 6 | CVE-2026-78661 | golang.org/x/net | v0.61.0 | 0.62.0 | mssql | No | Not executed | No | Disabled | None |
| 7 | CVE-2026-78661 | golang.org/x/net | v0.58.0 | 0.62.0 | mysql | No | Not executed | No | Disabled | None |
| 8 | CVE-2026-78669 (http2) | golang.org/x/net | v0.58.0 | 0.60.0 | mysql | No | Not executed | No | Disabled | None |
| 9 | CVE-2026-111943 (x509 MITM) | Go stdlib | 1.26.7 | 1.26.10 / 1.27.3 | mysql | No | Not executed | No | Disabled | None |
| 10 | CVE-2026-78667 (net/http DoS) | Go stdlib | 1.26.7 | 1.26.9 / 1.27.2 | mysql | No | Not executed | No | Disabled | None |
| 11 | CVE-2026-78669 (http2) | Go stdlib | 1.26.7 | 1.26.9 / 1.27.2 | mysql | No | Not executed | No | Disabled | None |
| 12 | CVE-2026-97031 (crypto/tls DoS) | Go stdlib | 1.26.7 | 1.26.9 / 1.27.2 | mysql | No | Not executed | No | Disabled | None |
| 13 | CVE-2026-78661 | golang.org/x/net | v0.61.0 | 0.62.0 | opentsdb | No | Not executed | No | Disabled | None |
| 14 | CVE-2026-78661 | golang.org/x/net | v0.61.0 | 0.62.0 | **prometheus** | **Yes (required)** | **Running, trusted input only** | Low: the HTML parser DoS needs crafted HTML from the data source, which is HealthMax's own internal Prometheus. Whether this code path is reachable from the Prometheus API responses was **not proven either way**. | Cannot disable (the dashboard needs it); await Grafana release | n/a |
| 15 | CVE-2026-78661 | golang.org/x/net | v0.60.0 | 0.62.0 | stackdriver | No | Not executed | No | Disabled | None |
| 16 | CVE-2026-21728 (Tempo query DoS) | github.com/grafana/tempo | 1.5.1-0.2026… | 2.8.4 / 2.9.2 / 2.10.2 | tempo | No | Not executed | No | Disabled | None |
| 17 | CVE-2026-28377 (Tempo S3 info disclosure) | github.com/grafana/tempo | 1.5.1-0.2026… | 2.10.3 | tempo | No | Not executed | No | Disabled | None |
| 18 | CVE-2026-78661 | golang.org/x/net | v0.61.0 | 0.62.0 | tempo | No | Not executed | No | Disabled | None |
| 19 | CVE-2026-78661 | golang.org/x/net | v0.61.0 | 0.62.0 | zipkin | No | Not executed | No | Disabled | None |

Disabled plugin IDs (`docker-compose.yml`, `GF_PLUGINS_DISABLE_PLUGINS`):
* backend datasources: `elasticsearch`, `grafana-postgresql-datasource`, `grafana-pyroscope-datasource`, `influxdb`,
  `jaeger`, `loki`, `mssql`, `mysql`, `opentsdb`, `stackdriver`, `tempo`, `zipkin`;
* dependent app plugins: `grafana-exploretraces-app`, `grafana-lokiexplore-app`, `grafana-pyroscope-app`.

`elasticsearch` had no finding but is unused. It is disabled to reduce the attack surface.

## Evidence

| Check | Before (2026-11-18 start) | After |
|---|---|---|
| Plugin backend processes (`ps` in the container) | 13: elasticsearch, postgresql, pyroscope, influxdb, jaeger, loki, mssql, mysql, opentsdb, prometheus, stackdriver, tempo, zipkin | **1: prometheus** |
| Plugins registered (`/api/plugins`) | 51 | 36 (datasources: only `prometheus` among external plugins) |
| Grafana verification script | 18/18 | **18/18**: all 22 queries of the 19 panels valid, 19 returned data; the 3 empty queries are the 5xx ratio and LLM-failure/circuit panels, because no such events occurred |
| Grafana log errors after restart | 0 | 0 |
| Trivy HIGH / CRITICAL (13.2.6) | 19 / 0 | 19 / 0 (files still present: **not suppressed**) |
| Trivy, candidate 13.3.1 | n/a | **20** / 0 → rejected |
| SBOM (CycloneDX) | 1,784 components | regenerated: `security-reports/phase9-1/grafana-13.2.6.cdx.json` |

Container hardening re-verified:
* uid 472, read-only root filesystem, `cap_drop: ALL`, `no-new-privileges`, 512 MB limit, health check;
* bound to **127.0.0.1:3002** only;
* plugin downloads and plugin admin disabled;
* anonymous access and sign-up off;
* the only datasource is Prometheus, and Grafana has no access to patient data.

## Residual risk (E13)

* One HIGH (x/net/html DoS) is in the running Prometheus plugin.
* Exposure is low:
  * the service is local-only and needs authentication;
  * the plugin's only input comes from HealthMax's internal Prometheus;
  * the effect is denial of service of the ops dashboard, not data access.
* 18 HIGH findings sit in on-disk binaries that are not executed.
* **Action:** upgrade when a Grafana release bundles `x/net` ≥ 0.62.0, the fixed Go stdlib and Tempo ≥ 2.10.3, and a
  fresh scan confirms it. The weekly `security-rescan.yml` reports it when that happens. Until then, keep Grafana
  local-only, and never route it through the public proxy.

## Phase 9.2 update (2026-11-19)

* **Release check:** 13.3.1 is still the newest release, and it scans worse (35 HIGH); 13.2.6 is retained.
* **New advisory:** the database added **CVE-2026-97054** (Go stdlib `net/http` `MaxBytesReader`, HTTP/1 servers),
  so the count is now **33 HIGH** (+14), all fixable only in a future Grafana release. **Not suppressed.**
* **Where the findings are:**
  * 30 are in the 15 disabled plugins, which are never executed;
  * **3 are in running code**: the Grafana server binary (CVE-2026-97054) and the Prometheus plugin (CVE-2026-97054
    and CVE-2026-78661).
* **Exposure:** the server binary's finding is reachable by anyone who can reach 127.0.0.1:3002. That is
  local-only, not proxied, and the dashboard sits behind authentication. The effect is DoS-class.
* **Re-verified:** 18/18 checks; only the `prometheus` plugin process runs; 36 plugins registered; container
  hardened and local-only.