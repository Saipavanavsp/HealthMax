"""Guard for commands that write demonstration data: they must only ever touch a database on this machine."""

from __future__ import annotations

from sqlalchemy.engine import make_url

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "db", "host.docker.internal"}  # "db" = the docker-compose service


class NotLocalDatabaseError(RuntimeError):
    pass


def assert_local_database(database_url: str, environment: str) -> None:
    """Raise unless DATABASE_URL points at SQLite or a database on this machine (or the local compose network),
    and the environment is not staging/production."""
    if environment in ("staging", "production"):
        raise NotLocalDatabaseError(f"Refusing to write demo data: ENVIRONMENT is {environment}.")
    url = make_url(database_url)
    if url.get_backend_name() == "sqlite":
        return
    host = (url.host or "").lower()
    if host not in LOCAL_HOSTS:
        raise NotLocalDatabaseError(
            f"Refusing to write demo data to a non-local database host ({host or 'unknown'}). "
            "Point DATABASE_URL at your local database."
        )
