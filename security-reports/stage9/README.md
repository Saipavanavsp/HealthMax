# Phase 7 Stage 9 scan evidence (2026-11-15)

Raw, machine-readable output of the supply-chain scans summarised in
[docs/supply-chain.md](../../docs/supply-chain.md). No secret values: Gitleaks ran with `--redact`, and every report,
document and result file was checked against the real `.env` values (0 occurrences).

| File | Content |
| --- | --- |
| `*-freeze.txt` | exact installed Python packages of the backend runtime, backend dev and ML images (input to pip-audit and the lockfiles) |
| `pip-audit-*.json`, `pip-audit.sh` | pip-audit 2.9.0 results and the script that produced them (first round, before pip/setuptools were removed or upgraded) |
| `npm-audit.json` | npm audit, all dependencies |
| `bandit.json`, `bandit.sh` | Bandit 1.8.6, before the B613/B614/B310 fixes |
| `before/trivy-*.json` | Trivy image scans before remediation |
| `trivy-*.json` | Trivy image scans after remediation (pinned digests) |
| `trivy-config*.json` | Trivy misconfiguration scan of the Dockerfiles (Trivy has no Compose rules; Compose was reviewed manually) |
| `trivy-secrets-*.json` | Trivy secret scan of image layers |
| `trivy-sbomscan-*.json` | vulnerability scans of the Python lockfile SBOMs |
| `gitleaks-*.json`, `gitleaks.toml` | Gitleaks 8.30.1: working tree (incl. ignored files) and git index, redacted. The configuration used from Stage 11 on (and by CI) is the repository's `.gitleaks.toml`; this copy is kept as the Stage 9 record |
| `sbom/*.cdx.json` | CycloneDX SBOMs: every image of the stack, the frontend lockfile (all and production), the Python lockfiles |
| `scanner-digests.txt` | image digests of the Trivy and Gitleaks versions used |
