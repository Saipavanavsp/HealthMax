# Architecture

## Components (Phase 1)

```
┌──────────────┐  same-origin   ┌─────────────────────┐   rewrite /api/v1/*   ┌───────────────────────┐
│   Browser    │ ─────────────► │  Next.js 16 server  │ ────────────────────► │  FastAPI (uvicorn)    │
│ React Query  │                │  static app shell   │                       │  api/v1 routers       │
│ access token │◄── HttpOnly ── │  (standalone build) │                       │  services (domain)    │
│  in memory   │  refresh cookie└─────────────────────┘                       │  SQLAlchemy models    │
└──────────────┘                                                              └──────┬─────────┬──────┘
                                                                                     │         │
                                                                         PostgreSQL 16 +    Redis 7
                                                                         pgvector           (rate limits)
```

Planned services (ML inference, RAG, agent orchestration, alerts, reports, object storage) plug in behind the
same API using the layering below.

## Backend layering

| Layer | Path | Responsibility |
| --- | --- | --- |
| API | `app/api/v1/*.py` | HTTP only: parse/validate, call a service, shape the response. No business rules. |
| Dependencies | `app/api/deps.py` | DB session, current user (JWT + live session check), role guards. |
| Services | `app/services/*.py` | Business logic and transactions. Each service owns its `commit()`. |
| Access policy | `app/services/access_control.py` | The **single** place that decides who may see a patient's data. |
| Models | `app/models/*.py` | SQLAlchemy 2 typed ORM models. |
| Schemas | `app/schemas/*.py` | Pydantic request/response contracts (also drive OpenAPI). |
| Core | `app/core/*.py` | Settings, security primitives, logging, rate limiting, error types. |

`app/monitoring/` (Phase 2) holds the **pure** health-data logic: the metric catalogue and unit conversion,
CSV parsing, trend aggregation and the simulator. It has no database or HTTP code, so it is unit-tested in
isolation. `app/services/measurement_service.py` applies the access policy and handles persistence.

Future module directories (`agents/`, `rag/`, `ml/`, `alerts/`, `reports/`) follow the same pattern. Each one depends on services and the access policy, never on another module's internals.

## Key design decisions

1. **PostgreSQL + pgvector instead of a separate vector DB.** This gives one database to operate, back up and
   secure. Vectors can share transactions and row-level access rules with documents. Qdrant is only worth
   adding if retrieval scale requires it.
2. **Sync SQLAlchemy.** FastAPI runs sync endpoints in a threadpool. That is simpler and well supported, and
   it is fast enough for this workload. Long-running ML/LLM work will run outside the request path.
3. **Opaque, rotating refresh tokens and short-lived JWT access tokens.** Access tokens carry a session id
   (`sid`) that is checked against the database on every request, so logout, password change and admin
   deactivation take effect immediately rather than when the JWT expires. Replaying an already-rotated refresh
   token revokes the whole session family, which is the standard theft signal.
4. **Same-origin API via Next.js rewrites.** The refresh cookie is `HttpOnly; SameSite=Strict; Path=/api/v1/auth`
   and first-party, so the browser never needs CORS or third-party cookies. CORS is still configured for
   direct API clients.
5. **Care relationships drive data access.** A patient explicitly grants a caregiver or professional access,
   and can revoke it at any time. Members who lack access get `404` (not `403`) for a patient ID, so patient
   existence is not leaked.
6. **Portable schema.** Enums are stored as constrained `VARCHAR`, all timestamps are timezone-aware UTC, and
   JSON uses `JSONB` on PostgreSQL. The same models run on SQLite for fast unit tests, and CI runs the suite on
   PostgreSQL too.
7. **Audit log is append-only and PHI-free.** It records action, actor, resource id, outcome, IP and request
   id. For profile updates it records changed *field names*, never values.

## Request lifecycle

1. The middleware assigns or propagates `X-Request-ID` and binds it to structured logs.
2. The route dependency validates the JWT, loads the user, confirms the session is live and enforces roles.
3. The service applies the access policy, performs the work and writes audit entries in the same transaction.
4. Errors map to one envelope: `{"error": {"code", "message", "request_id", "details"}}`. Validation errors
   never echo submitted values.
5. The response gets security headers. API responses are `Cache-Control: no-store`.

## Frontend structure

| Path | Purpose |
| --- | --- |
| `app/` | Routes. `(auth)` = login/register, `(app)` = authenticated shell (dashboard, settings, admin). |
| `components/` | UI primitives (`ui/`), feature components, providers. |
| `lib/api-client.ts` | Fetch wrapper: in-memory access token, de-duplicated refresh, typed `ApiError`. |
| `services/` | Typed calls per backend area. |
| `types/api.ts` | TypeScript mirror of backend response schemas. |
