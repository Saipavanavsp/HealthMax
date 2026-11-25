# syntax=docker/dockerfile:1.7
# HealthMax reverse proxy: Caddy 2.11.9 rebuilt with patched Go dependencies (Phase 9, exception E10).
# The upstream caddy:2.11.9 binary bundles golang.org/x/net v0.60.0 (CVE-2026-78661, HIGH); no Caddy release with
# the fix exists yet, so the same Caddy version is compiled with x/net v0.62.0. Drop this file and use the upstream
# image again once a Caddy release ships the fix (re-scan with Trivy to confirm).
FROM caddy:2.11.9-builder-alpine@sha256:646fee578e680989ca5c7fd1ce6f1de574d19fd71ef2221810cc0510a9f40c86 AS build
RUN xcaddy build v2.11.9 --output /usr/bin/caddy-patched \
      --replace golang.org/x/net=golang.org/x/net@v0.62.0 \
 && /usr/bin/caddy-patched version

FROM caddy:2.11.9-alpine@sha256:003a97808e781aa9f7e75cc2f43d34d461099031faf5e20faefb9f61126836f0
# Alpine security updates at build time, as in the frontend and backend images (2026-11-25 re-scan: OpenSSL 3.5.9-r1
# and zlib 1.4 fix five MEDIUM / two LOW findings that the pinned base image still carries).
RUN apk upgrade --no-cache
COPY --from=build /usr/bin/caddy-patched /usr/bin/caddy
