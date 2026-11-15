# Developer setup

## Prerequisites

| Tool | Version | Notes |
| --- | --- | --- |
| Docker Desktop / Engine | Compose v2 | Runs PostgreSQL, Redis, and optionally the whole stack |
| Python | 3.11+ | Containers and CI use 3.11 |
| Node.js | 20.9+ (24 LTS recommended) | Required by Next.js 16 |
| Git | any recent | |

Recommended on Windows: WSL2 with Ubuntu 24.04, with the repository cloned inside the WSL filesystem.

## 1. Configure environment

```bash
cp .env.example .env
python -c "import secrets; print(secrets.token_urlsafe(48))"   # paste as JWT_SECRET_KEY
# choose POSTGRES_PASSWORD and use the same value in DATABASE_URL
```

## 2. Start infrastructure

```bash
docker compose up -d db redis
```

A fresh volume also creates the `healthmax_test` database, which the containerised test runner uses. With an
existing volume, create it once:

```bash
docker compose exec db psql -U healthmax -c "CREATE DATABASE healthmax_test;"
```

## 3. Backend

```bash
cd backend
python -m venv .venv
source .venv/bin/activate            # Windows PowerShell: .\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
alembic upgrade head
uvicorn app.main:app --reload
```

Checks:

```bash
ruff check app migrations && ruff format --check app migrations
mypy app
pytest                                # SQLite in-memory
TEST_DATABASE_URL=postgresql+psycopg://healthmax:<pw>@localhost:5432/healthmax_test pytest
```

### Windows hosts with Application Control (Smart App Control / WDAC)

Some Windows policies block unsigned native extensions such as psycopg's bundled `libpq`, mypy's compiled
modules and `pip.exe`. Symptoms include `An Application Control policy has blocked this file`. Workarounds:

- Use `python -m pip` instead of `pip`.
- Run Postgres-bound tooling and mypy in the dev container. The source is bind-mounted:
  ```bash
  docker compose --profile test build backend-test
  docker compose --profile test run --rm backend-test pytest      # against PostgreSQL
  docker compose --profile test run --rm backend-test mypy app
  docker compose --profile test run --rm backend-test alembic upgrade head
  ```
- Or develop inside WSL2, where none of this applies.

The SQLite test suite and ruff work natively on Windows.

## 4. Frontend

```bash
cd frontend
npm install
npm run dev            # http://localhost:3000 (proxies /api/v1 to BACKEND_INTERNAL_URL, default :8000)
npm run lint && npm run typecheck && npm test
npx playwright install chromium && npm run test:e2e   # needs backend + frontend running
```

Next.js 16 note: `frontend/AGENTS.md` points to the version-matched docs in `node_modules/next/dist/docs/`.
Read those before using framework APIs, because v16 changed several conventions (for example `proxy.ts`
replaces `middleware.ts`, and request APIs are async).

## 5. GPU (from Phase 3)

The target laptop's RTX 5050 (8 GB) needs a CUDA build of PyTorch that matches the driver. Check
`python -c "import torch; print(torch.cuda.is_available())"` before training. All inference has a CPU fallback,
and the app does not require a GPU.
