# E-mail verification and password reset (P7-10)

**Status (2026-11-25):** implemented and tested **locally** (unit, API and security tests on SQLite and PostgreSQL;
frontend unit tests). **No real e-mail has been sent**: delivery through a real provider is BLOCKED until a provider,
credentials and an approved test recipient exist (staging prerequisite S7, [staging-prerequisites-checklist.md](staging-prerequisites-checklist.md)).

## What it does

| Flow | Endpoint | Answer |
|---|---|---|
| Registration | `POST /api/v1/auth/register` | 201. When e-mail is configured, a confirmation link is sent after the response |
| Resend confirmation | `POST /api/v1/auth/verify-email/request` `{email}` | **202, same text for every address** |
| Confirm address | `POST /api/v1/auth/verify-email/confirm` `{token}` | 200, or 400 `invalid_or_expired_link` |
| Request reset | `POST /api/v1/auth/password-reset/request` `{email}` | **202, same text for every address** |
| Set new password | `POST /api/v1/auth/password-reset/confirm` `{token, new_password}` | 200 (every session revoked), 400 `invalid_or_expired_link`, 422 weak password |
| Request an e-mail change (signed in) | `POST /api/v1/auth/email-change/request` `{new_email, current_password}` | **202, same text whether or not the new address is in use**; 400 `invalid_password`; 409 if it is already the account's address |
| Confirm an e-mail change | `POST /api/v1/auth/email-change/confirm` `{token}` | 200 (address changed and verified, every session revoked, notice to the old address), or 400 `invalid_or_expired_link` |
| Sign-in while unconfirmed | `POST /api/v1/auth/login` | 403 `email_not_verified`, **only after the correct password** |
| Any authenticated request while unconfirmed | all `CurrentUser` endpoints and `GET /stream` | 403 `email_not_verified` |

Frontend pages (same-origin, no account needed): `/forgot-password`, `/reset-password`, `/verify-email`,
`/confirm-email-change`; the sign-in page links to password reset; sign-in and registration send an unconfirmed
account to `/verify-email`. The e-mail change is requested under **Settings -> E-mail address**.

## E-mail change (2026-11-26)

1. The signed-in user enters the new address and the **current password** (re-authentication; a wrong password is
   audited as `failure` and sends nothing).
2. If no other account uses the address, a single-use link (`/confirm-email-change#token=...`, valid
   `EMAIL_CHANGE_TTL_MINUTES`, default 60) is sent **to the new address**. Nothing changes yet; the old address keeps
   working. If the address belongs to another account, the answer is **identical** and no message is sent to anyone
   (audited as `ignored`, reason `address_in_use`, without the address), so the endpoint cannot be used to find
   registered addresses.
3. Opening the link shows a **Confirm** button (no automatic confirmation: a link scanner that runs the page must not
   sign the user out). Confirming, in one transaction: changes the address, marks it verified, invalidates every
   other outstanding link of the account (all were issued for the old address), and **revokes every session**.
   The old address receives a notice without any link.
4. The token is bound to the account's address at request time; if the address changed meanwhile, or another
   account registered the new address before confirmation (checked, and enforced by the unique constraint for a
   race), the link fails with the generic 400 and nothing changes.

The pending new address is stored only in `account_tokens.new_email` (migration `0011`) and is cleared when the link
is used or superseded; account deletion removes every outstanding link. Limits: the per-IP limit of the request
endpoints, plus 3 per window per account and per target address, dropped silently with the same answer.

Verification is enforced only when `REQUIRE_EMAIL_VERIFICATION=true`. It is **mandatory in staging and production**:
the API refuses to start there without it. Local development and the test suite keep it off, so the existing demo and
E2E flows (sign-up signs in immediately) are unchanged.

## Security design

* **Tokens:** `secrets.token_urlsafe(32)` (256 bits). Only the SHA-256 hash is stored (`account_tokens.token_hash`,
  unique). Raw tokens exist only in the e-mail.
* **Single use, atomic:** redemption is one conditional `UPDATE ... SET used_at WHERE used_at IS NULL AND expires_at >
  now`; exactly one concurrent request can succeed (tested with four concurrent redemptions on PostgreSQL).
* **Expiry:** verification 24 h (`EMAIL_VERIFICATION_TTL_HOURS`), reset 30 min (`PASSWORD_RESET_TTL_MINUTES`),
  e-mail change 60 min (`EMAIL_CHANGE_TTL_MINUTES`).
* **Superseding:** a new link of the same purpose invalidates older unused ones; a successful reset also invalidates
  every other outstanding reset link.
* **Bound to the address:** each token stores the SHA-256 of the address it was sent to; it stops working if the
  account's address changes.
* **Purpose-separated:** a reset token is refused by the verification endpoint and vice versa.
* **No oracle:** unknown, expired, used, superseded and malformed tokens all return the same 400 message.
* **Enumeration:** the two request endpoints answer identically (status and body) for existing, verified, disabled
  and unknown addresses, and when the mail provider fails. The message is sent in a background task after the
  response, so timing does not depend on the provider. Remaining enumeration surface: `POST /auth/register` still
  answers 409 for a registered address (existing behaviour, rate-limited; see "Limitations").
* **Sessions:** a reset revokes every refresh-token family of the account; access tokens stop working immediately
  because every request re-checks its session. It also clears a sign-in lockout.
* **Passwords:** Argon2id via the existing `hash_password`; the same strength rule as registration.
* **Links:** `APP_PUBLIC_URL` + path + `#token=...`. The token is in the **URL fragment**, which browsers never send
  to a server (no proxy/access-log or Referer exposure). The pages read it with `useSyncExternalStore` and remove it
  from the address bar and history once used; the pages set `referrer: no-referrer`.
* **E-mail content:** a fixed notice and the link; no health data, no password, no name.
* **Audit:** `auth.email_verification_requested`, `auth.email_verified`, `auth.password_reset_requested`,
  `auth.password_reset`, `auth.email_change_requested`, `auth.email_changed`, and `auth.login` failures with reason `email_not_verified`. Records carry the user id (when
  an account exists), the outcome and a reason - never the token, password or address (tested).
* **Logs:** `mail.sent` / `mail.unavailable` with the purpose and an exception type only - never the recipient,
  subject or body (tested).

## Rate limits

| Limit | Default | Behaviour |
|---|---|---|
| Request endpoints, per client IP | 5 per 900 s (`RATE_LIMIT_EMAIL_REQUESTS`, `RATE_LIMIT_EMAIL_WINDOW_SECONDS`) | 429 with `Retry-After` |
| Per target address and purpose | 3 per window | **silently dropped** (same 202), so one inbox cannot be flooded from many IPs and the answer never changes |
| Token confirmation, per client IP | `RATE_LIMIT_AUTH_REQUESTS` per `RATE_LIMIT_AUTH_WINDOW_SECONDS` (10/60 s) | 429; a 256-bit token cannot be guessed in any case |

All limits use the sliding-window limiter (PR1-05), shared across replicas through Redis.

## Configuration

| Setting | Development default | Staging / production |
|---|---|---|
| `REQUIRE_EMAIL_VERIFICATION` | `false` | `true` (set by `docker-compose.prod.yml`; startup refuses `false`) |
| `MAIL_BACKEND` | `none` | `smtp` (set by the overlay; startup refuses anything else) |
| `APP_PUBLIC_URL` | `http://localhost:3000` | `https://PUBLIC_HOSTNAME` (overlay; startup refuses non-HTTPS) |
| `SMTP_HOST`, `SMTP_PORT` (587), `SMTP_SECURITY` (`starttls` or `tls`; no plaintext option), `SMTP_USERNAME`, `SMTP_PASSWORD`, `MAIL_FROM` | unset | env file, from the secret manager (template: `infrastructure/env/*.env.example`); `SMTP_PASSWORD` placeholders are refused |
| `MAIL_FILE_DIR` | `storage/mail-sink` | not used (the `file` backend is refused) |

Backends: `none` (accept requests, send nothing, log `mail.unavailable`), `memory` (tests), `file` (local development
sink: one `.eml` per message, directory 0700, files 0600 - set `MAIL_BACKEND=file` and, in the read-only container,
`MAIL_FILE_DIR=/tmp/mail-sink`), `smtp` (certificate and host name verified; STARTTLS is required, never skipped).

**When e-mail is unavailable** (no provider, provider down): requests still get the same 202 and nothing is revealed;
operators see `mail.unavailable` in the logs. In staging/production the API does not start without an SMTP host, so
"no provider" cannot happen silently there.

The deployment preflight checks the settings (`scripts/deployment/preflight.py`, section "Account e-mail"): missing
provider -> BLOCKED, plaintext / malformed sender / placeholder password -> FAIL, real delivery -> BLOCKED until
authorised.

## Database

Migration `0009` adds `users.email_verified_at` and `account_tokens` (hash, purpose, address hash, expiry, used).
**Existing accounts are marked verified as of the migration** (they predate verification; the only data so far is
synthetic). Accounts created with the CLI (`create-admin`) are verified by the operator. Downgrade drops both.
Migration `0011` adds the `change_email` purpose (replaces the CHECK constraint) and the nullable
`account_tokens.new_email`; downgrade deletes `change_email` tokens first. It only widens the schema, so the previous
release keeps working on it (rollback without a schema downgrade).

## Tests

* Backend `app/tests/test_account_recovery.py` (33 tests, parametrised cases included): registration and sign-in gating, single use, expiry,
  superseding, address binding, purpose separation, enforcement on every authenticated path (API and stream), CLI
  admins, session revocation on reset, concurrent redemption (PostgreSQL), disabled accounts, lockout cleared,
  identical answers for every address, mail failure invisible and not logged, per-address and per-IP limits, hashed
  storage, audit hygiene, e-mail content, the file sink, deployed-configuration validation.
* Frontend `tests/unit/account-recovery.test.tsx` (11 tests): fragment handling, generic answers, expired links,
  missing tokens, confirmation, sign-in redirect, reset link.
* Preflight `scripts/deployment/test_preflight.py`: complete, misconfigured and missing provider.
* **End to end over real SMTP, two replicas (local, 2026-11-26):** STARTTLS with certificate verification against a
  local Mailpit sink that requires STARTTLS; register, gated sign-in, confirm, replay refusal, reset with session
  revocation seen on the other replica, identical answers, per-address cap of 3, refusal of an untrusted certificate,
  and no token, password or address in any log. Scenarios 4-7 and 10 in
  [multi-replica.md](multi-replica.md#local-two-replica-verification-2026-11-26); scripts in
  `scripts/verification/multi_replica/`.
* E-mail change: backend `app/tests/test_email_change.py` (15 tests: link required, all sessions revoked, notice to
  the old address, re-authentication, same address, unauthenticated, identical answer for an address in use, single
  use and newest only, expiry, address taken before confirmation, purpose separation, old-address links revoked,
  disabled account, per-account throttle, pending address cleared, account deletion, audit and log hygiene);
  frontend `tests/unit/email-change.test.tsx` (6 tests: generic answer, validation, wrong password, click-to-confirm
  with fragment cleared, expired link, missing token). Migration `0011` upgrade / `alembic check` / downgrade /
  upgrade on PostgreSQL, CHECK constraint verified on the migrated database (local, 2026-11-26). Not yet run in CI.

## Staging verification (BLOCKED until S7 is supplied and a test is approved)

1. Provider account and domain authentication (SPF, DKIM, DMARC) for `MAIL_FROM`'s domain.
2. Fill the SMTP settings in the staging env file from the secret manager; run the preflight.
3. With written approval, register a synthetic account using the approved test recipient; confirm the link arrives,
   works once, and expires; request a reset and confirm all sessions end.
4. Record the evidence (dates, provider, message headers showing TLS) in the staging report.

## Limitations

* `POST /auth/register` answers 409 for an existing address (account enumeration through registration, rate-limited
  to 10 per minute per IP). Removing it needs a product decision: e.g. always answer 202 "check your inbox" and send
  "you already have an account" mail instead.
* E-mail change: there is no "undo" link in the notice to the old address; a user who did not make the change must
  contact the operator (an administrator can disable the account). Real delivery of both messages is untested (S7).
* Delivery through a real provider, spam placement, SPF/DKIM/DMARC and the provider's TLS have not been tested (the
  SMTP client path itself, including STARTTLS and certificate verification, has been - against a local sink).
