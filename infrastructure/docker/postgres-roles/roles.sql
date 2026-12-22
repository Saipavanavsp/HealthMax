-- HealthMax least-privilege database roles (Phase 9, Stage 4). Idempotent: safe to run on every deployment.
--
-- Run as the bootstrap superuser (POSTGRES_USER), which is then used only for administration and backups:
--   healthmax_owner  NOSUPERUSER login that owns the schema objects. Runs `alembic upgrade head` and
--                    `python -m app.cli prepare-runtime` (the migration step). Never used by the running API.
--   healthmax_app    NOSUPERUSER login for the running API: SELECT/INSERT/UPDATE/DELETE on tables, sequence use.
--                    No DDL, no TRUNCATE, no ownership, cannot create objects in the schema.
--
-- Passwords come from the environment (psql \getenv); they are never written to this file, echoed or logged
-- (psql runs without -a/-e, and PostgreSQL's default log_statement=none does not log the ALTER ROLE statements).
-- Nothing is dropped or deleted: existing objects only change owner.

\set ON_ERROR_STOP on
\set owner_password ''
\set app_password ''
\set db_name ''
\getenv owner_password POSTGRES_OWNER_PASSWORD
\getenv app_password POSTGRES_APP_PASSWORD
\getenv db_name POSTGRES_DB

SELECT (length(:'owner_password') >= 16 AND length(:'app_password') >= 16 AND length(:'db_name') > 0)
  AS inputs_ok \gset
\if :inputs_ok
\else
  -- Fails the job (ON_ERROR_STOP) without printing any value.
  DO $$ BEGIN RAISE EXCEPTION
    'POSTGRES_OWNER_PASSWORD and POSTGRES_APP_PASSWORD (at least 16 characters) and POSTGRES_DB must be set';
  END $$;
\endif

-- Extensions need a superuser; created here so migrations (run by the owner) only see IF NOT EXISTS no-ops.
CREATE EXTENSION IF NOT EXISTS vector;

SELECT 'CREATE ROLE healthmax_owner' WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'healthmax_owner') \gexec
SELECT 'CREATE ROLE healthmax_app' WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'healthmax_app') \gexec

ALTER ROLE healthmax_owner WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS
  CONNECTION LIMIT 5 PASSWORD :'owner_password';
ALTER ROLE healthmax_app WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS
  CONNECTION LIMIT 60 PASSWORD :'app_password';
-- Server-side guards for the runtime role (the API also sets statement_timeout per connection).
ALTER ROLE healthmax_app SET statement_timeout = '60s';
ALTER ROLE healthmax_app SET idle_in_transaction_session_timeout = '60s';
ALTER ROLE healthmax_app SET lock_timeout = '10s';

-- Database: only the HealthMax roles connect (PUBLIC loses the default CONNECT/TEMP).
SELECT format('REVOKE ALL ON DATABASE %I FROM PUBLIC', :'db_name') \gexec
SELECT format('GRANT CONNECT ON DATABASE %I TO healthmax_owner, healthmax_app', :'db_name') \gexec

-- Schema: the owner may create objects; the app may only use them.
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE, CREATE ON SCHEMA public TO healthmax_owner;
GRANT USAGE ON SCHEMA public TO healthmax_app;

-- Existing objects created earlier by the superuser (pre-Phase 9 databases) move to the owner role. Tables,
-- sequences and views in the public schema only; extension objects are skipped (they belong to the extension).
DO $$
DECLARE
  r record;
BEGIN
  FOR r IN
    SELECT c.relname, c.relkind
    FROM pg_class c
    JOIN pg_namespace n ON n.oid = c.relnamespace
    WHERE n.nspname = 'public'
      AND c.relkind IN ('r', 'p', 'v', 'm', 'S')
      AND pg_get_userbyid(c.relowner) <> 'healthmax_owner'
      AND NOT EXISTS (SELECT 1 FROM pg_depend d WHERE d.objid = c.oid AND d.deptype = 'e')
      -- sequences owned by a table column follow the table
      AND NOT (c.relkind = 'S' AND EXISTS (
        SELECT 1 FROM pg_depend d WHERE d.objid = c.oid AND d.deptype IN ('a', 'i') AND d.refobjsubid > 0))
  LOOP
    EXECUTE format(
      'ALTER %s public.%I OWNER TO healthmax_owner',
      CASE r.relkind WHEN 'S' THEN 'SEQUENCE' WHEN 'v' THEN 'VIEW' WHEN 'm' THEN 'MATERIALIZED VIEW' ELSE 'TABLE' END,
      r.relname
    );
  END LOOP;
END
$$;

-- Runtime privileges on what exists now ...
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO healthmax_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO healthmax_app;
-- ... and on everything the owner creates later (new migrations, LangGraph checkpoint migrations).
ALTER DEFAULT PRIVILEGES FOR ROLE healthmax_owner IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO healthmax_app;
ALTER DEFAULT PRIVILEGES FOR ROLE healthmax_owner IN SCHEMA public
  GRANT USAGE, SELECT ON SEQUENCES TO healthmax_app;
-- The app never needs to modify the migration bookkeeping.
DO $$
BEGIN
  IF to_regclass('public.alembic_version') IS NOT NULL THEN
    REVOKE INSERT, UPDATE, DELETE ON public.alembic_version FROM healthmax_app;
  END IF;
END
$$;

\echo 'HealthMax database roles: ready'
