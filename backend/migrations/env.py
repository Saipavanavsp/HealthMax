from __future__ import annotations

from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

import app.models  # noqa: F401  - registers all tables on Base.metadata
from app.core.config import get_settings
from app.db.base import Base

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

config.set_main_option("sqlalchemy.url", get_settings().database_url.replace("%", "%%"))
target_metadata = Base.metadata


def _render_item(type_, obj, autogen_context):  # type: ignore[no-untyped-def]
    """Render our custom column types as plain SQLAlchemy types in migrations."""
    from app.db.base import UTCDateTime
    from app.models.documents import EmbeddingType

    if type_ == "type" and isinstance(obj, UTCDateTime):
        return "sa.DateTime(timezone=True)"
    if type_ == "type" and isinstance(obj, EmbeddingType):
        autogen_context.imports.add("import pgvector.sqlalchemy")
        return "pgvector.sqlalchemy.Vector()"  # dimension per row (chunk_embeddings.dim)
    return False


def _compare_type(context, inspected_column, metadata_column, inspected_type, metadata_type):  # type: ignore[no-untyped-def]
    """The reflected pgvector column matches our EmbeddingType decorator; let Alembic compare everything else."""
    from app.models.documents import EmbeddingType

    if isinstance(metadata_type, EmbeddingType):
        return type(inspected_type).__name__.upper() not in ("VECTOR", "NULLTYPE")
    return None


def _include_object(obj, name, type_, reflected, compare_to):  # type: ignore[no-untyped-def]
    """Objects managed outside the models, which autogenerate must ignore: LangGraph's checkpoint tables (created by
    ``PostgresSaver.setup()``) and the per-embedding-model partial HNSW indexes (created by the app on first use)."""
    if reflected and compare_to is None:
        if type_ == "table" and str(name).startswith("checkpoint"):
            return False
        if type_ == "index" and str(name).startswith("ix_chunk_embeddings_hnsw_"):
            return False
    return True


def run_migrations_offline() -> None:
    context.configure(
        url=config.get_main_option("sqlalchemy.url"),
        target_metadata=target_metadata,
        literal_binds=True,
        compare_type=_compare_type,
        render_item=_render_item,
        include_object=_include_object,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}), prefix="sqlalchemy.", poolclass=pool.NullPool
    )
    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=_compare_type,
            render_item=_render_item,
            include_object=_include_object,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
