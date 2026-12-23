"""Alembic environment configuration scoped strictly to application tables."""

from logging.config import fileConfig

from sqlalchemy import engine_from_config, pool

from alembic import context
from app.core.config import get_settings
from app.db.base import Base, include_name, include_object
from app.models import Document, DocumentChunk, User  # noqa: F401 — register ORM models

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def get_migration_url() -> str:
    """Resolve database URL for Alembic DDL migrations.

    Always prefer ``MIGRATION_DATABASE_URL`` (direct or Session-mode pooler on
    Supabase) over ``DATABASE_URL`` because DDL can fail under Transaction pooling.
    """
    settings = get_settings()
    url = settings.migration_database_url or settings.database_url
    if not url:
        raise RuntimeError(
            "Neither MIGRATION_DATABASE_URL nor DATABASE_URL is configured for Alembic."
        )
    return url


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode (SQL emission without DB connection)."""
    context.configure(
        url=get_migration_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        include_name=include_name,
        include_object=include_object,
        compare_type=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode against PostgreSQL."""
    section = config.get_section(config.config_ini_section, {})
    section["sqlalchemy.url"] = get_migration_url()

    connectable = engine_from_config(
        section,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            include_name=include_name,
            include_object=include_object,
            compare_type=True,
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
