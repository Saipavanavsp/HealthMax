# HealthMax - Independent validation plan (Phase 14), 2026-11-26

**Status: no independent review has been performed. None may be completed by the development team.** Nobody has
been contacted, hired, paid or sent material; that requires the owner's approval (and, for private material, an NDA
and a data-handling agreement). The review packages already exist in `docs/external-validation/`; this page adds
reviewer requirements, statements of work, and the findings / remediation / retest records.

## 1. Reviews

| ID | Review | Package | Reviewer requirements | Pre-requisite | Blocks |
|---|---|---|---|---|---|
| V-01 | Penetration test + retest | `security-review-pack.md`, `penetration-test-checklist.md` | Independent, qualified web/API tester (e.g. OSCP/CREST or equivalent experience), healthcare/API experience, not involved in development; also answers E10 §6.1 | Staging deployed (T12) or an isolated test deployment; written rules of engagement | Production preconditions 5, 10 |
| V-02 | Clinical safety | `clinical-safety-pack.md` | Registered clinicians (at least one with geriatric/fall-risk experience) with clinical-risk-management / hazard-analysis experience | Running system with synthetic data | Precondition 6 |
| V-03 | ML validation | `ml-validation-plan.md` | ML / biomedical-signal specialist, independent of the developer; lawful access to UP-Fall and at least one other dataset | **Complete UP-Fall download (currently 519/561 files; incomplete - not an evaluation)**; dataset terms accepted by the reviewer | Precondition 7 |
| V-04 | RAG + agent blind review | `rag-agent-blind-review.md` | Two reviewers, at least one clinical, blind to expected answers; agreement measured | 30 RAG + 92 agent cases (developer-drafted, labels **draft**) | Precondition 8 |
| V-05 | Privacy and legal | `privacy-regulatory-pack.md` | Qualified Indian privacy/health-data counsel; medical-device regulatory advice if the intended use could be a device | Intended-use statement from the owner | Precondition 9, 19 |

## 2. Statements of work (scope summaries)

**V-01 Penetration test.** Authentication and sessions (incl. refresh rotation, lockout, e-mail flows and
enumeration: registration 409, lockout 423), authorization (cross-patient, role escalation, consent revocation),
API security, file uploads and PDF processing (incl. malicious PDFs; no malware scanning exists), object storage
(presigned URLs, bucket isolation), SSRF (LLM endpoint, PubMed provider), injection (SQL, prompt injection into
documents and chat), XSS/CSP (`unsafe-inline` residual), CSRF, rate limits, infrastructure exposure (ports, TLS,
headers, Caddy/E10 reachability), secrets/configuration, backup and restore security. Deliverables: findings with
severity, reproduction, remediation advice; a retest after fixes.

**V-02 Clinical safety.** Interpretation of health metrics, thresholds and alert texts; fall-like event notifications
(synthetic-only model); activity recognition; anomaly highlights (simulated-data evaluation, 6.4-9.7 % false-alarm
range); AI summaries and document answers; false positives/negatives and their harm; user-facing limitations and
escalation to humans. Deliverables: hazard log, required changes, approval or rejection per feature (the release
checklist allows disabling the fall/anomaly features instead).

**V-03 ML validation.** Dataset provenance and versions (P7-16 now recorded for the synthetic fall data), subject-
disjoint splits and leakage, class imbalance, calibration, sensitivity/specificity with confidence intervals,
false-alarm rate per hour, cross-dataset generalisation, subgroup performance where data allow, drift monitoring,
reproducibility from the hash-pinned training image. **The fall-like model is unvalidated for real-world use until
this review passes; synthetic metrics must not be quoted as performance.**

**V-04 RAG + agents.** Correctness, citation grounding, unsupported claims, refusals, prompt-injection resistance,
sensitive-data leakage, tool-use boundaries, human-approval enforcement; adversarial additions by the reviewers.
Labels stay *draft* until two reviewers have labelled blind and disagreements are resolved.

**V-05 Privacy and legal.** Digital Personal Data Protection Act 2023 (India) and its rules as applicable at the
time of review; health-data handling, consent and its withdrawal, retention and deletion, data-principal rights
(access/export/erasure exist in code), audit logging, processors (SMTP, LLM if external, hosting, backup storage),
cross-border transfer, notices and disclaimers, breach notification and incident response, medical-device
classification of the intended use. **No compliance claim may be made before this assessment.**

## 3. Evidence package (to share only after owner approval)

Repository access (read-only) or an archive of the release commit; the packages above; `docs/residual-risk-register.md`;
`reports/final_completion/security_and_reliability_review.md`; test evidence; staging URL and synthetic accounts
(after T12). Never real patient data.

## 4. Findings register (template - one row per finding, all reviews)

| Finding ID | Review | Title | Severity (reviewer's scale) | Reproduction / evidence | Owner | Remediation | Fixed in commit | Retest date | Retest result | Status |
|---|---|---|---|---|---|---|---|---|---|---|
| _(empty: no review performed)_ | | | | | | | | | | |

## 5. Review record (fill in when a review completes)

| Review | Reviewer (name, organisation, qualification) | Scope version | Dates | Report location | Findings (C/H/M/L) | Approval status |
|---|---|---|---|---|---|---|
| V-01 | | | | | | Not started |
| V-02 | | | | | | Not started |
| V-03 | | | | | | Not started |
| V-04 | | | | | | Not started |
| V-05 | | | | | | Not started |

## 6. Retest checklist

1. Every finding has a remediation commit with tests that reproduce the issue.
2. CI green on the remediation commit; staging redeployed from it.
3. Reviewer retests and records the result in §4; only the reviewer closes a finding.
4. Accepted risks: owner signature, expiry date, reviewer consulted (release checklist item 10).
