#!/bin/sh
# Apply database migrations before starting the API (set RUN_MIGRATIONS=false to skip,
# e.g. when migrations run as a separate release job in production).
set -e
if [ "${RUN_MIGRATIONS:-true}" = "true" ]; then
  echo "Running database migrations..."
  alembic upgrade head
fi
exec "$@"
