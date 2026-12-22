# Phase 9.4 — Staging performance and reliability (Stage 11)

Date: 2026-11-23. Status: **NOT TESTED.** No staging environment exists. No staging metric is reported here, because
none was measured. The local development machine is not a proxy for staging hardware.

| Metric | Staging value | How it will be measured |
|---|---|---|
| API p50 / p95 / p99 latency | not measured | Prometheus `histogram_quantile` over `healthmax_http_request_duration_seconds` during a controlled synthetic load (Locust profile in `backend/app/security/locustfile.py`, low concurrency) |
| Request error rate | not measured | `healthmax_http_requests_total{status=~"5.."}` ratio |
| Frontend load performance | not measured | Playwright navigation timings against the staging URL |
| Database connection utilization | not measured | `healthmax_db_pool_connections` |
| Redis health | not measured | `healthmax_dependency_up{dependency="redis"}` |
| AI inference and RAG retrieval latency | not measured | `healthmax_llm_call_duration_seconds`, `healthmax_rag_retrieval_duration_seconds` |
| Model loading time | not measured | `healthmax_ml_model_loads_total` plus startup logs |
| CPU, memory, disk | not measured | node-exporter 1.13.1 (Grafana dashboard) |
| Container restart counts | not measured | `docker inspect --format '{{.RestartCount}}'` per service |

Earlier **local** measurements exist (docs/phase9-performance-report.md, Phase 9). They describe the development
machine only and must not be quoted as staging results.

Rules for the staging run:
* synthetic accounts and documents only;
* ramp gradually;
* stop at the first sustained error rate above 1% or p95 above 2 s;
* never exceed the documented capacity of about 10 active users per backend process (P7-19) without the
  multi-replica design.
