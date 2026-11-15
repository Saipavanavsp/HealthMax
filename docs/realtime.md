# Live updates (Phase 6)

Pages update without reloading through one Server-Sent Events stream per browser tab.

```
service write ──(same DB transaction)──► queue_event ──after commit──► broker.publish
                                                                         │ REDIS_URL set: Redis pub/sub (all processes)
                                                                         │ otherwise: in-process fan-out
GET /api/v1/stream ◄── subscriber per tab, filters by audience ◄──────────┘
      │ fetch + Authorization header (not EventSource: no token in URLs)
browser LiveProvider ──► React Query invalidation ──► pages refetch through the normal REST API
```

## Events

Events are **signals**, not data: ids, kinds, counts and statuses. Clients refetch through the authorised REST
endpoints, so no health values or document text travel over the stream.

| Event | Audience | Payload |
| --- | --- | --- |
| `ready` | the subscriber | number of patients followed, seconds until reconnect |
| `notification`, `notification_read` | the recipient | notification id, kind, severity |
| `measurements` | everyone who can read that patient's data | patient id, metric names, count |
| `agent_step` | the run's requester and patient | run id, agent, step name, status |
| `agent_run` | the run's requester and patient | run id, new status |
| `care_team` | the patient and the member | relationship status; the stream re-reads accessible patients at once |
| `bye` | the subscriber | `token_expiring` (reconnect) or `session_ended` (stop) |

A comment line is sent every 15 s as a keep-alive.

## Security

- Authentication: the normal bearer token in the `Authorization` header (`fetch`), never in a URL.
- Patient events reach a subscriber only while it has read access to that patient. Each stream re-reads its set of
  accessible patients every 30 s and immediately on a `care_team` event; administrators get no patient events.
- The stream closes when the access token expires (the client reconnects with a refreshed token) and when the
  session is revoked or the account disabled.
- At most 5 open streams per user per backend process.

## Client

`frontend/lib/event-stream.ts` parses the stream, reconnects with exponential back-off (0.5 s to 30 s), and
refreshes the session on 401. `components/providers/live-provider.tsx` maps events to React Query invalidations
(`overview`, `trend`, `measurements`, `care-overview`, `notifications`, `agent-status`, ...). Polling remains as a
fallback while the stream is down (for example agent progress every second instead of every 5 s). Users can turn
live updates off in notification settings.

The assistant streams **real workflow progress** (each step as its trace event opens and closes), not raw LLM
tokens: generated text is released only after the safety agent has checked it (Phase 5 rule).

## Deployment notes

- Proxies must not buffer `text/event-stream`. The backend sends `Cache-Control: no-cache, no-transform` and
  `X-Accel-Buffering: no` (nginx). The Next.js rewrite proxy streams it (verified by the Playwright suite).
- With more than one backend process or replica, set `REDIS_URL` so every process receives every event. Docker
  Compose already does.
- Idle timeouts on load balancers must exceed the 15 s keep-alive.
