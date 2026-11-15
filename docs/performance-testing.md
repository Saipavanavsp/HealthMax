# Performance and load testing (Phase 7)

Measured on 2026-11-15 against the Docker Compose stack, synthetic accounts and simulated data only. These figures
describe one laptop and this configuration; they are not a capacity guarantee.

## Environment

| Item | Value |
| --- | --- |
| Host | Intel Core Ultra 7 255H (16 cores), 23.4 GB RAM, Windows 11 Home 10.0.26300 |
| GPU | NVIDIA GeForce RTX 5050 Laptop GPU, 8 GB (driver 621.01) running Ollama `qwen3:8b` on the host |
| Docker | Docker Desktop 29.9.2 (WSL 2), 16 CPUs / 11.4 GiB available to containers |
| Container limits | backend 4 CPUs / 4 GiB (one uvicorn process); frontend 1 CPU / 1 GiB; db 2 CPUs / 2 GiB; Redis 0.5 CPU / 256 MiB |
| Path | Locust → Next.js proxy (`frontend:3000`) → FastAPI, on the Compose network |
| Tooling | Locust 2.43 (`backend/app/security/locustfile.py`), seeding `load_seed.py`, report `load_report.py`, live-stream soak `sse_soak.py`, latency baseline `latency_probe.py` |

**Workload** per simulated user (wait 1–3 s between tasks): monitoring reads (overview, trends, measurements) ×8,
dashboard + notifications + agent runs ×6, record a reading ×2, document search ×2, agent workflow without LLM
(start + poll status to completion) ×1, document question answered by the LLM ×1, report with AI overview ×1.
Each level ran 120 s with ramp-up of `users/5` per second. 50 synthetic patients with 30 days of simulated data and
one fictional library PDF.

**Rate limits.** All Locust users share one IP, as every browser behind the local Next.js proxy does, so per-IP
limits (agent runs 10/min, document questions 30/min, search 60/min) throttle some requests by design; those 429s
are counted separately and are not failures.

## Results

| Users | Requests | Throughput (req/s) | Failures | Throttled (429, by design) | p50 ms | p95 ms | p99 ms | Max ms |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 5 | 674 | 5.7 | 0 | 3 | 21 | 500 | 2 300 | 6 314 |
| 10 | 1 191 | 10.0 | 0 | 18 | 68 | 1 000 | 2 700 | 4 814 |
| 25 | 1 595 | 13.5 | 0 | 22 | 920 | 2 800 | 4 200 | 41 206 |
| 50 | 1 917 | 16.1 | 0 | 46 | 1 900 | 6 000 | 8 700 | 42 482 |

Per endpoint (p50 / p95 ms):

| Endpoint | 5 users | 10 users | 25 users | 50 users |
| --- | --- | --- | --- | --- |
| GET overview (dashboard tiles) | 26 / 510 | 140 / 1 100 | 1 400 / 3 000 | 2 900 / 6 400 |
| GET trends | 18 / 240 | 38 / 800 | 890 / 2 100 | 2 000 / 5 100 |
| GET measurements | 14 / 200 | 26 / 690 | 300 / 2 100 | 1 400 / 4 200 |
| GET dashboard summary | 19 / 280 | 140 / 760 | 1 000 / 2 200 | 2 300 / 6 300 |
| GET notifications | 13 / 210 | 51 / 500 | 410 / 1 800 | 1 300 / 4 200 |
| POST measurement | 27 / 500 | 130 / 1 000 | 1 500 / 3 800 | 2 700 / 6 000 |
| POST document search | 260 / 690 | 410 / 1 200 | 2 000 / 3 200 | 3 300 / 7 000 |
| POST document question (LLM) | 2 500 / 6 300 | 2 300 / 3 800 | 3 600 / 5 800 | 5 500 / 10 000 |
| Agent workflow end to end, no LLM | 1 000 / 1 300 | 1 200 / 4 800 | 21 000 / 41 000 | 37 000 / 42 000 |

Resources (peak of 5-second samples):

| Metric | 5 | 10 | 25 | 50 users |
| --- | --- | --- | --- | --- |
| Backend CPU (limit 400%) | 402% | 412% | 420% | 419% |
| Backend memory | 491 MiB | 487 MiB | 500 MiB | 516 MiB |
| Frontend CPU | 3% | 7% | 5% | 5% |
| PostgreSQL CPU / memory | 8% / 358 MiB | 11% / 369 MiB | 24% / 367 MiB | 15% / 381 MiB |
| PostgreSQL connections | 8 | 11 | 18 | 18 |
| Redis clients / memory | 3 / 1.2 MiB | 3 / 1.2 MiB | 6 / 1.3 MiB | 7 / 1.3 MiB |
| GPU utilisation / memory | 96% / 6.3 GB | 95% / 6.3 GB | 96% / 6.3 GB | 100% / 6.3 GB |

**Interpretation.** No request failed at any level. The single backend process is the bottleneck: it reaches its
4-CPU limit already at 5 users during document search, LLM and anomaly work, throughput plateaus at 13–16 req/s,
and latency rises steeply beyond 10 users. PostgreSQL, Redis and the proxy are far from their limits. Agent
workflows queue behind the 3-run worker pool and the single LLM slot (by design, for one 8 GB GPU), so end-to-end
times grow to 20–40 s at 25–50 users. Practical capacity on this machine: **about 10 concurrently active users with
p95 ≤ 1 s** for ordinary pages. Scaling needs more backend processes or replicas (Redis already carries rate limits
and live events across processes; the LLM concurrency limit is per process and would need a shared semaphore).

## Live stream (Server-Sent Events) soak

50 concurrent streams through the Next.js proxy for 90 s while a writer recorded one reading per second for a
rotating user: **50/50 connected, 0 dropped, 74/74 events delivered, delivery latency p50 18 ms, max 23 ms**.

Finding **P7-18 (High, fixed)**: before the fix the same soak dropped every stream and stalled the API. Each open
stream held the request's database session for its whole lifetime (FastAPI closes `yield` dependencies after the
response ends), so ~15 open tabs exhausted the default pool (5 + 10) — reproduced by `test_stream_capacity.py`
(`QueuePool limit of size 5 overflow 10 reached`). The stream now authenticates with a short-lived session and holds
no connection; the test opens 20 streams and requires an ordinary request to succeed in under 5 s.

Finding **P7-17 (Low, fixed)**: one `500` at 5 users came from the Next.js proxy (`read ECONNRESET`): uvicorn's 5 s
keep-alive closed sockets the proxy was about to reuse. uvicorn now keeps connections alive for 75 s; no proxy errors
in the later runs.

## Sequential latency baseline (no contention)

| Operation | p50 | min | max |
| --- | --- | --- | --- |
| Document question answered by qwen3:8b | 1 270 ms | 1 037 ms | 5 282 ms (first call) |
| Document search (embedding + hybrid retrieval) | 201 ms | 110 ms | 300 ms |
| Activity recognition inference (ONNX CNN, 3 000 samples) | 299 ms | 200 ms | 2 291 ms (first call loads the model) |
| Fall-like event detection (300 samples) | 18 ms | 17 ms | 1 896 ms (first call) |
| Anomaly analysis (z-score, Isolation Forest, autoencoder) | 183 ms | 163 ms | 291 ms |

## Reproduce

```bash
# per level (users 5, 10, 25, 50): seed tokens, then Locust through the proxy
docker compose --profile test run --rm --no-deps -e DATABASE_URL=... -e JWT_SECRET_KEY=... backend-test \
  python -m app.security.load_seed --users 50 --api http://backend:8000
docker compose --profile test run --rm --no-deps backend-test sh -c \
  "pip install locust && locust -f app/security/locustfile.py --host http://frontend:3000 --headless -u 25 -r 5 -t 120s --csv app/security/results/load-u25"
python -m app.security.load_report           # summary table
python -m app.security.load_seed --cleanup   # remove the synthetic accounts and the shared library PDF (needs S3_* env)
```

Raw results: `backend/app/security/results/` (`load-u*_stats.csv`, `load-u*-resources.csv`, `sse-soak.json`,
`latency.json`, `load-summary.md`).
