"""Synchronous SQLAlchemy 2.0 engine, connection pooling, and FastAPI session dependency."""

from collections.abc import Generator
from functools import lru_cache

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings


def build_engine(
    database_url: str,
    *,
    pool_size: int = 5,
    max_overflow: int = 10,
    pool_recycle: int = 1800,
) -> Engine:
    """Create a pooled synchronous SQLAlchemy engine.

    ``pool_pre_ping=True`` sends a lightweight check before handing out a
    pooled connection, preventing errors from idle/dropped Postgres connections
    (especially important with managed hosts like Supabase).
    """
    return create_engine(
        database_url,
        pool_pre_ping=True,
        pool_size=pool_size,
        max_overflow=max_overflow,
        pool_recycle=pool_recycle,
        future=True,
    )


@lru_cache
def get_engine() -> Engine:
    """Return the cached application Engine built from ``Settings.database_url``."""
    settings = get_settings()
    if not settings.database_url:
        raise RuntimeError("DATABASE_URL is not configured.")
    return build_engine(
        settings.database_url,
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
        pool_recycle=settings.db_pool_recycle,
    )


@lru_cache
def get_session_factory() -> sessionmaker[Session]:
    """Return a cached sessionmaker bound to the active application engine."""
    return sessionmaker(bind=get_engine(), autocommit=False, autoflush=False, future=True)


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a scoped SQLAlchemy Session per request."""
    session_local = get_session_factory()
    db = session_local()
    try:
        yield db
    finally:
        db.close()


def ping_database(engine: Engine | None = None) -> tuple[bool, str]:
    """Run ``SELECT 1`` against PostgreSQL and return ``(is_ready, status_label)``."""
    try:
        target = engine or get_engine()
        with target.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True, "ok"
    except RuntimeError:
        return False, "not_configured"
    except Exception:
        return False, "unreachable"
