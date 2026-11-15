# Contributing

## Workflow

1. Branch from `main` (`feat/...`, `fix/...`).
2. Keep changes modular. Routes stay thin, logic goes in `services/`, and patient-data access goes through
   `services/access_control.py`.
3. Add or update tests alongside code. A pull request must pass CI: lint, types, backend tests on SQLite and
   PostgreSQL, migration round trip, frontend unit tests, build, dependency audit and Playwright E2E.
4. Model changes need an Alembic migration with a working `downgrade()`. `alembic check` must pass.
5. Update the relevant file in `docs/` when behaviour, endpoints or configuration change.

## Ground rules for a health product

- Never log passwords, tokens, health values or document contents.
- Never present model output as a diagnosis or a confirmed event. Label simulated and estimated data as such.
- Never invent metrics, citations or clinical claims. Report only evaluation results you actually ran.
- Never hard-code secrets. New settings go in `app/core/config.py` and `.env.example`.
- UI: no button without a working action, and no fake credentials or validation badges.

## Style

- Python: ruff (lint + format, line length 120) and mypy. Run `ruff format app migrations` before committing.
- TypeScript: ESLint (`npm run lint`) and `tsc --noEmit`.
- Commit messages: imperative mood, with a short summary line.
