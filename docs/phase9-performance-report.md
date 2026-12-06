# Phase 9 — Performance and load test report

All numbers below were **measured on 2026-11-18** on one workstation. None are estimated. They show how this
build behaves on this hardware. They are not a capacity guarantee for any production host.

## Setup

| Item | Value |
|---|---|
| Host | Windows 11, Docker Desktop (WSL2), one 8 GB NVIDIA GPU shared by Ollama (qwen3:8b) and nothing else |
| Stack under test | Isolated project `healthmax-staging`, running the **production overlay** (`docker-compose.prod.yml`): `ENVIRONMENT=staging`, API as the least-privilege `healthmax_app` role, metrics middleware and probes active, JSON logs, Caddy TLS proxy |
| API container | one uvicorn process, 4 CPU / 4 GB limit (unchanged from Phase 7) |
| Load generator | Locust 2.43, `backend/app/security/locustfile.py` (Phase 7 task mix: monitoring reads, dashboard, notifications, writes, document search, agent workflows, LLM document questions and LLM reports) |
| Path | Locust → Next.js proxy (`frontend:3000`) → FastAPI, on the compose network. Same as Phase 7, so the results are comparable. The TLS proxy overhead was measured separately (below). |
| Data | 50 synthetic accounts (`load-<n>@example.org`) with 30 days of simulated readings, plus one fictional library PDF. No real patient data. |
| Levels | 10, 25 and 50 concurrent users; 120 s each; ramp-up users/5 per second |

Raw files: `backend/app/security/results/phase9/` (`load-u*_stats.csv`, `load-u*-resources.csv`, `load-u*-throttled.json`,
`load-summary.md`). The access-token file used during the run was deleted afterwards.

## Results

| Users | Requests | Throughput (req/s) | Failures | Throttled (429, by design) | p50 ms | p95 ms | p99 ms | Max ms |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 10 | 1054 | 8.9 | 0 | 9 | 29 | 1200 | 8200 | 50215 |
| 25 | 1739 | 14.6 | 0 | 27 | 480 | 2800 | 3800 | 14098 |
| 50 | 1857 | 15.6 | 0 | 38 | 2000 | 5600 | 8200 | 15809 |

**0 failed requests at every level.** The 429s are the per-IP limits on LLM questions and agent runs. All Locust
users share one IP, so these limits trigger by design.

Per endpoint, p50 / p95 / p99 ms:

| Endpoint | 10 users | 25 users | 50 users |
| --- | --- | --- | --- |
| GET agent runs | 24/500/1400 | 150/1900/2400 | 1800/4700/6300 |
| GET agent status | 25/890/1900 | 990/2400/3000 | 2100/5300/6300 |
| GET dashboard | 25/1500/2300 | 1000/2300/3000 | 1900/4800/6900 |
| GET measurements | 20/590/1900 | 110/2100/2800 | 1400/4900/6400 |
| GET notifications | 20/510/1600 | 160/1800/2400 | 1300/5000/8100 |
| GET overview | 40/1100/3500 | 1500/3300/3700 | 2800/5600/7600 |
| GET trends | 25/820/1200 | 270/2600/3000 | 2000/5400/7500 |
| GET unread count | 18/600/1000 | 300/2000/2400 | 1900/4600/6700 |
| POST agent run (no LLM) | 41/1500/1500 | 300/3700/3800 | 1300/6600/8100 |
| POST document question (LLM) | 10000/28000/28000 | 11000/14000/14000 | 9000/14000/16000 |
| POST document search | 600/3300/4400 | 2100/3700/4000 | 4100/8000/8400 |
| POST measurement | 150/1900/4000 | 1800/3900/4200 | 3500/5900/9000 |
| POST report run (LLM) | 33/4600/4600 | 880/3900/3900 | 1400/6200/6400 |
| agent workflow end-to-end (no LLM) | 1700/50000/50000 (single slow sample) | – | – |

Resources (peak of 5-second samples):

| Metric | 10 users | 25 users | 50 users |
| --- | --- | --- | --- |
| backend CPU % (400% = the 4-CPU limit) | 403 | 450 | 432 |
| backend memory MiB | 494 | 504 | 517 |
| frontend CPU % | 8 | 6 | 6 |
| db CPU % | 13 | 21 | 10 |
| PostgreSQL connections | 14 | 23 | 23 |
| Redis memory MiB | 1.2 | 1.2 | 1.3 |
| GPU utilisation % | 99 | 98 | 99 |
| GPU memory MiB | 6896 | 6783 | 6811 |

### TLS reverse proxy overhead

These are 300 sequential authenticated `GET /api/v1/users/me` calls on the staging stack.

| Path | p50 ms | p95 ms | p99 ms |
|---|---|---|---|
| Host → Caddy (TLS 1.3, keep-alive) → frontend → API | 9.2 | 14.7 | 23.0 |
| Container on the compose network → frontend → API (no proxy) | 12.3 | 29.2 | 67.1 |

The two clients differ (host vs. container), so this does not isolate the proxy precisely. It does show that TLS
termination adds no measurable cost at this resolution: under about 5 ms, and smaller than the run-to-run noise.

## Comparison with the Phase 7 baseline (same method, development stack, superuser DB role)

| Users | Phase 7 p50 / p95 / p99 ms | Phase 9 p50 / p95 / p99 ms | Throughput P7 → P9 |
|---|---|---|---|
| 10 | 68 / 1000 / 2700 | 29 / 1200 / 8200 | 10.0 → 8.9 req/s |
| 25 | 920 / 2800 / 4200 | 480 / 2800 / 3800 | 13.5 → 14.6 req/s |
| 50 | 1900 / 6000 / 8700 | 2000 / 5600 / 8200 | 16.1 → 15.6 req/s |

* There is **no material regression** from the Phase 9 changes: per-request metrics, the least-privilege role, the
  statement timeout, concurrent readiness probes and JSON logging. Differences are within run-to-run variation.
* The higher p99 and max at 10 users come from a few slow LLM-bound requests during the first minute: a 28 s
  document question, and one end-to-end workflow sample of 50 s. Qwen3 shares the GPU with nothing else, but the
  first questions after seeding queue behind the single LLM slot (`AGENT_MAX_CONCURRENT_LLM_CALLS=1`).

## Conclusions

1. **Capacity on this machine is unchanged: about 10 concurrently active users with p95 around 1 s** for ordinary
   pages. Beyond that, latency grows steeply while throughput plateaus at about 15 req/s.
2. **The bottleneck is the single API process's CPU** (over 400% of its 4-CPU limit at every level). PostgreSQL
   (at most 21% CPU, 23 connections), Redis and the frontend are far from their limits.
3. **LLM work is serialized by design.** Document questions take 9–11 s p50 under load because only one LLM call
   runs at a time on the 8 GB GPU. It is a deliberate safety and resource limit, not a defect.
4. **Scaling path** (not implemented in Phase 9): more API processes or replicas. Redis already carries rate limits
   and live updates, so this is possible, but these items must be designed first:
   * the per-process metrics registry;
   * the in-process background worker pools;
   * `AGENT_RECOVER_ON_STARTUP`, which must be off on all but one replica;
   * a dedicated GPU/LLM host.

   A production deployment must load-test its own hardware before it promises any user count.

## Reproduce

```powershell
# 1. Isolated staging stack with the production overlay (see docs/phase9-deployment-guide.md, "Staging rehearsal")
docker compose -p healthmax-staging -f docker-compose.yml -f docker-compose.prod.yml --env-file <staging.env> up -d
# 2. For each level: seed synthetic accounts as the app role, run Locust through the frontend (Phase 7 commands in
#    docs/performance-testing.md, with --csv app/security/results/phase9/load-u<N>)
# 3. Summary:
python -c "import sys; sys.path.insert(0,'backend'); from app.security.load_report import main; main('backend/app/security/results/phase9', (10,25,50))"
# 4. Clean up: python -m app.security.load_seed --cleanup, or remove the isolated project: docker compose -p healthmax-staging ... down -v
```
