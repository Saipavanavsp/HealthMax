# Privacy and regulatory review pack (14.5)

Nothing in this pack is legal advice, and HealthMax claims **no** regulatory compliance. It collects the facts a
qualified privacy or regulatory professional needs.

## 1. Data inventory

Full table and column list: [api-and-data-inventory.md](api-and-data-inventory.md). Purpose, access and retention per
category: [../privacy.md](../privacy.md) (data map). Summary:

| Category | Examples | Special category? |
|---|---|---|
| Account | e-mail, name, role, password hash, e-mail verification time, login/lockout data | No (personal data) |
| Profile | date of birth, sex at birth, height, time zone, consents | Partly |
| Health measurements and imports | 11 metrics with source labels | **Yes (health)** |
| ML outputs | activity results, fall-like events and reviews, anomaly findings | **Yes** |
| Documents | uploaded PDFs, extracted text, embeddings | **Yes** (if medical) |
| AI interactions | document questions/answers, agent requests, results, reports, memory snapshots | **Yes** |
| Security records | sessions (IP, user agent), audit log, single-use account tokens (hashes only) | No |
| Notifications | titles, links, read state | May reference health events |

## 2. Data flows

Browser -> proxy -> frontend/API -> PostgreSQL, object store, Redis (no health values in pub/sub messages - tested),
local LLM. Optional and **off by default**: external LLM providers and external research
(`LLM_EXTERNAL_PROCESSING_APPROVED`, `AGENT_EXTERNAL_RESEARCH_APPROVED`, refused unless explicitly approved), OTLP
traces (to an operator-run collector). New: the mail provider receives the recipient address and a link (no health
data). Backups: age-encrypted, off-host copy (planned).

## 3. Retention and deletion (implemented)

* Account deletion erases health data, documents, AI records and notifications; the account row is anonymised to
  keep the audit log consistent.
* Finished agent runs: 180 days; crashed-run checkpoints: 24 h; read notifications: 90 days; sessions: 7 days
  (30 absolute); account tokens: expire in 24 h / 30 min (rows are kept until account deletion - a purge job is a
  possible improvement).
* Backups contain everything at the time of backup; their retention and deletion schedule must be set by the
  controller.

## 4. Consent and access control

Separate patient consents for data sharing, AI processing and AI memory; withdrawing AI memory consent deletes the
snapshots; AI processing consent gates ML, LLM use and uploads. Care-team access is granted and revoked by the
patient; revocation takes effect on the next request and on live streams (tested). Administrators cannot read
health data.

## 5. Audit logging

Append-only `audit_logs` for authentication, account recovery, care-team changes, approvals, sharing and
administration. Records exclude tokens, passwords and health values (tests check this).

## 6. Data-subject rights (implemented locally)

Access/export (`GET /api/v1/users/me/export`), rectification (profile updates), erasure (account deletion), restriction
(consent withdrawal). Not implemented: formal request tracking, identity verification for requests made outside the
app, portability formats beyond JSON.

## 7. Third parties and their threats

| Party | Data | Status |
|---|---|---|
| Hosting / block storage | Everything (encrypted at rest required, P7-13) | Not selected |
| Off-host backup storage | Encrypted backups | Not selected |
| Mail provider | E-mail addresses, link tokens in transit | Not selected |
| LLM provider (optional) | Prompts may contain health data | Off; needs a data-processing agreement before enabling |
| Container registry (GHCR) | Images (no data) | In use for CI only |

## 8. Questions for the privacy and regulatory professionals

1. Which jurisdictions and user groups are in scope, and who is the controller (and any processors)?
2. Lawful basis and the special-category condition for health data; is explicit consent appropriate, and is the
   current consent wording adequate?
3. Is a DPIA required (very likely for health data); what must it cover?
4. Does any function (fall-like events, anomaly flags, reports) make the software a medical device under the target
   rules (e.g. EU MDR Rule 11, UK MDR, FDA device software functions / CDS guidance, India CDSCO)? What would a
   non-device intended use require the product to remove or change?
5. Retention periods for each category, including backups and audit logs.
6. Cross-border transfer constraints for hosting, mail and any LLM provider.
7. Breach-notification duties and timelines; incident runbook adequacy.
8. Requirements for caregivers and professionals (professional verification, confidentiality duties).
