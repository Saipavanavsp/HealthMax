# syntax=docker/dockerfile:1.7
# HealthMax reverse proxy: Caddy 2.11.9 rebuilt with patched Go dependencies (Phase 9, exception E10).
# The upstream caddy:2.11.9 binary bundles golang.org/x/net v0.60.0 (CVE-2026-78661, HIGH); no Caddy release with
# the fix exists yet, so the same Caddy version is compiled with newer modules. Drop this file and use the upstream
# image again once a Caddy release ships the fixes (re-scan with Trivy to confirm).
# 2026-12-28: builder re-pinned to the 2026-12-13 rebuild (Go 1.27.4 -> 1.27.5: CVE-2026-97044, -97048, -97049,
# -97050, -97053 in the standard library) and x/net v0.62.0 -> v0.64.0 (CVE-2026-97044), klauspost/compress
# v1.20.1 -> v1.20.2 (CVE-2026-116591, zstd DoS). Trivy then reports 0 fixable HIGH/CRITICAL for this image.
FROM caddy:2.11.9-builder-alpine@sha256:9b3b78b3c3217d80a9c3b1ed0bef225f88a08b13b6ab49d2acb9c25236ce2d8b AS build
RUN xcaddy build v2.11.9 --output /usr/bin/caddy-patched \
      --replace golang.org/x/net=golang.org/x/net@v0.64.0 \
      --replace github.com/klauspost/compress=github.com/klauspost/compress@v1.20.2 \
 && /usr/bin/caddy-patched version

FROM caddy:2.11.9-alpine@sha256:003a97808e781aa9f7e75cc2f43d34d461099031faf5e20faefb9f61126836f0
# Alpine security updates at build time, as in the frontend and backend images (2026-11-25 re-scan: OpenSSL 3.5.9-r1
# and zlib 1.4 fix five MEDIUM / two LOW findings that the pinned base image still carries).
RUN apk upgrade --no-cache
COPY --from=build /usr/bin/caddy-patched /usr/bin/caddy
