# HealthMax AI

**[Open the live app](https://healthmax-saipavanavsp.vercel.app/) &middot; [See the screenshot tour](#screenshot-tour) &middot; [Check API health](https://healthmax-api-saipavanavsp.onrender.com/healthz)**

HealthMax brings vital signs, activity and sleep into one dashboard. Patients can track changes over time and choose who can view their readings. Caregivers can switch between the patients who have granted them access.

> **Portfolio demo with simulated data.** You can view the tour below without signing in. The live dashboard requires an account. Use fictional data only. HealthMax has not been clinically validated and cannot diagnose conditions or provide emergency monitoring.

## Screenshot tour

These screenshots come from the live app. The demo dataset covers **50 synthetic patients**, each with **730 days** of readings across **11 metrics**.

### 1. Review today's readings

The dashboard places oxygen saturation, blood pressure and heart rate beside the anatomy view. The selected patient's latest heart rate was 62 bpm.

![HealthMax patient dashboard showing 97% oxygen saturation, blood pressure of 124/82 and heart rate of 62 bpm](docs/tour/dashboard.png)

### 2. Compare the last 30 days

The daily heart rate averaged 63 bpm, up from 61 bpm in the previous 30 days. The chart shows the daily values and the patient's display thresholds.

![Heart rate chart for 30 days of simulated readings, ranging from 58 to 69 bpm](docs/tour/monitoring.png)

### 3. Check the readings behind the chart

The newest entry matches the dashboard's 62 bpm. The table shows all 730 daily heart rate readings across 49 pages, with a timestamp and source for each value.

![Dated heart rate readings marked Simulated, with a form for new readings and display thresholds](docs/tour/readings.png)

### 4. Explore the anatomy view

Select a body region to find linked readings and open its trends. The diagram and list views are available alongside the 3D view.

![Body explorer showing the selected heart with linked heart rate and blood pressure readings](docs/tour/body.png)

## Running the demo

The [live frontend](https://healthmax-saipavanavsp.vercel.app/) runs on Vercel and forwards API calls to FastAPI on Render. The first request after an idle period can take a minute. [Backend readiness](https://healthmax-api-saipavanavsp.onrender.com/readyz) checks the database, Redis, storage, model files and workflow checkpoints.

The hosted build uses the [integration branch](https://github.com/Saipavanavsp/HealthMax/tree/phase9-integration). Local language-model features require a separately configured provider. The public demo does not run the local Ollama model.

## Architecture

```
Browser ──► Next.js (3000) ── /api/v1/* rewrite ──► FastAPI (8000) ──► PostgreSQL 16 + pgvector
             app router,                             auth, users,        Redis 7 (rate limits)
             React Query                             admin, dashboard
```

The browser only talks to the Next.js origin. API calls are proxied, so the HttpOnly refresh cookie stays
first-party and no CORS is needed in the default setup. See [docs/architecture.md](docs/architecture.md).

| Layer | Technology |
| --- | --- |
| Frontend | Next.js 16 (App Router, Turbopack), React 19, TypeScript, Tailwind CSS v4, shadcn-style components (Radix), React Query, react-hook-form + Zod |
| Backend | Python 3.11, FastAPI, Pydantic v2, SQLAlchemy 2, Alembic, Argon2id, PyJWT, structlog |
| Data | PostgreSQL 16 (`pgvector/pgvector:pg16` image), Redis 7 |
| Tests | pytest, Vitest + Testing Library, Playwright |
| Ops | Docker, Docker Compose, GitHub Actions |

## Run locally

Install Docker with Compose v2 and copy `.env.example` to `.env`. Set unique local values following the [setup guide](docs/setup.md). Keep the local configuration out of version control.

```bash
docker compose up -d --build --wait
```

Open [the local app](http://localhost:3000) or [the API documentation](http://localhost:8000/docs). The backend applies database migrations on startup.

## Tests

Run these commands from the repository root. The browser tests need the running Compose stack.

```bash
docker compose --profile test run --rm backend-test pytest
cd frontend
npm ci
npm run lint
npm run typecheck
npm test
npm run test:e2e
```

## Further reading

- [Architecture](docs/architecture.md) and [developer setup](docs/setup.md)
- [Model card](docs/MODEL_CARD.md) with evaluation results and limitations
- [Document retrieval](docs/rag-architecture.md) and [agent evaluation](docs/agent-evaluation.md)
- [Contributing](CONTRIBUTING.md) and [GitHub Actions](https://github.com/Saipavanavsp/HealthMax/actions)

Activity recognition depends on sensor placement. The fall model uses synthetic training examples and requires human review. Document answers can contain extraction errors. The evaluation labels still need human review.
