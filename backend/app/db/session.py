"""Engine and session management."""

from __future__ import annotations

from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import Engine, create_engine, event, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings


def build_engine(url: str, echo: bool = False) -> Engine:
    if url.startswith("sqlite"):
        from sqlalchemy.pool import StaticPool

        kwargs: dict = {"echo": echo, "connect_args": {"check_same_thread": False}}
        if ":memory:" in url or url in ("sqlite://", "sqlite:///"):
            kwargs["poolclass"] = StaticPool
        engine = create_engine(url, **kwargs)

        @event.listens_for(engine, "connect")
        def _fk_on(dbapi_conn, _):  # type: ignore[no-untyped-def]
            dbapi_conn.execute("PRAGMA foreign_keys=ON")

        return engine

    s = get_settings()
    connect_args: dict = {"connect_timeout": s.db_connect_timeout_seconds}
    if s.db_statement_timeout_ms:
        # Server-side guard against a runaway query holding a connection (and its locks) indefinitely.
        connect_args["options"] = f"-c statement_timeout={int(s.db_statement_timeout_ms)}"
    return create_engine(
        url,
        echo=echo,
        pool_pre_ping=True,  # a connection killed by a database restart is replaced, not handed out
        pool_size=s.db_pool_size,
        max_overflow=s.db_max_overflow,
        pool_timeout=s.db_pool_timeout_seconds,
        pool_recycle=s.db_pool_recycle_seconds,
        connect_args=connect_args,
    )


@lru_cache
def get_engine() -> Engine:
    s = get_settings()
    return build_engine(s.database_url, s.database_echo)


@lru_cache
def get_sessionmaker() -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine(), autoflush=False, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    db = get_sessionmaker()()
    try:
        yield db
    finally:
        db.close()


def connected_role_is_superuser(engine: Engine) -> bool:
    """True when the application's database login is a PostgreSQL superuser (never in staging or production)."""
    if engine.dialect.name != "postgresql":
        return False
    with engine.connect() as conn:
        return bool(conn.scalar(text("SELECT rolsuper FROM pg_roles WHERE rolname = current_user")))


def pool_status(engine: Engine) -> dict[str, int]:
    """Connection pool counters for metrics (no query, no connection taken)."""
    pool = engine.pool
    out: dict[str, int] = {}
    for name in ("size", "checkedout", "overflow", "checkedin"):
        fn = getattr(pool, name, None)
        if callable(fn):
            # QueuePool.overflow() is negative until the pool has opened pool_size connections; report extra
            # connections beyond the pool size only.
            out[name] = max(0, int(fn())) if name == "overflow" else int(fn())
    return out
