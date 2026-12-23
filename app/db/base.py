"""SQLAlchemy 2.0 declarative base and Alembic application-schema scope."""

from sqlalchemy.orm import DeclarativeBase

# Explicit allowlist of schemas and tables owned by Alembic.
# Supabase-managed schemas (auth, storage, extensions, realtime, vault, etc.)
# must NEVER be created, altered, diffed, or dropped by Alembic.
APP_SCHEMA_NAME = "public"
APP_TABLES: frozenset[str] = frozenset(
    {
        "users",
        "documents",
        "document_chunks",
    }
)


class Base(DeclarativeBase):
    """Base class for all ResearchPilot ORM models."""


def include_name(name: str | None, type_: str, parent_names: dict) -> bool:
    """Alembic ``include_name`` hook restricting inspection to app schema & tables."""
    if type_ == "schema":
        # None represents the database's default schema (typically 'public').
        return name in (None, APP_SCHEMA_NAME)
    if type_ == "table":
        return name in APP_TABLES
    return True


def include_object(
    object_,
    name: str | None,
    type_: str,
    reflected: bool,
    compare_to,
) -> bool:
    """Alembic ``include_object`` hook ignoring non-application database objects."""
    if type_ == "table":
        schema = getattr(object_, "schema", None)
        if schema not in (None, APP_SCHEMA_NAME):
            return False
        return name in APP_TABLES
    return True
