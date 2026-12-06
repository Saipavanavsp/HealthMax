| Users | Requests | Throughput (req/s) | Failures | Throttled (429, by design) | p50 ms | p95 ms | p99 ms | Max ms |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 10 | 1054 | 8.9 | 0 | 9 | 29 | 1200 | 8200 | 50215 |
| 25 | 1739 | 14.6 | 0 | 27 | 480 | 2800 | 3800 | 14098 |
| 50 | 1857 | 15.6 | 0 | 38 | 2000 | 5600 | 8200 | 15809 |

Per endpoint: p50 / p95 / p99 ms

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
| agent workflow end-to-end (no LLM) | 1700/50000/50000 | - | - |

Resources (sampled every 5 s)

| Metric | 10 users | 25 users | 50 users |
| --- | --- | --- | --- |
| backend CPU % (peak) | 403 | 450 | 432 |
| backend memory MiB (peak) | 494 | 504 | 517 |
| frontend CPU % (peak) | 8 | 6 | 6 |
| db CPU % (peak) | 13 | 21 | 10 |
| db memory MiB (peak) | 150 | 165 | 194 |
| PostgreSQL connections (peak) | 14 | 23 | 23 |
| Redis clients (peak) | 4 | 4 | 6 |
| Redis memory MiB (peak) | 1.2 | 1.2 | 1.3 |
| GPU utilisation % (peak) | 99 | 98 | 99 |
| GPU memory MiB (peak) | 6896 | 6783 | 6811 |
