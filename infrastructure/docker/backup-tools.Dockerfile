# syntax=docker/dockerfile:1.7
# Backup encryption tools (Phase 9): age 1.3.2 (https://age-encryption.org). Used by scripts/backup and
# scripts/restore via `docker run`, so the host needs no extra software. Runs as nobody; no network is needed.
FROM alpine:3.24.4@sha256:f59abe656b692d901e184be3445e084786602108599d2a51d229c0f5a48c71bf
RUN apk add --no-cache age=1.3.2-r1 && age --version
USER nobody
ENTRYPOINT ["age"]
