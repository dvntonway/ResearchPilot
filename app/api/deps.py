"""Shared FastAPI dependencies for authentication and ownership isolation."""

from functools import lru_cache

from fastapi import Depends, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.ai.base import EmbeddingProvider, LLMProvider
from app.ai.factory import create_embedding_provider, create_llm_provider
from app.core.config import Settings, get_settings
from app.core.exceptions import AppError
from app.core.security import decode_access_token
from app.db.session import get_db
from app.models.user import User
from app.services.auth_service import get_active_user_by_id
from app.storage.base import StorageAdapter
from app.storage.local import LocalStorageAdapter
from app.storage.supabase_storage import SupabaseStorageAdapter

# auto_error=False lets us emit the unified ResearchPilot 401 error envelope.
bearer_scheme = HTTPBearer(auto_error=False)


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> User:
    """Verify the Bearer JWT and return the active authenticated ``User``.

    This is the ONLY trusted identity source in ResearchPilot (PLAN.md Section 4.1).
    Never trust a ``user_id`` passed in request bodies, query params, or headers.
    """
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise AppError(
            code="INVALID_TOKEN",
            message="Authentication credentials were not provided.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )
    user_id = decode_access_token(credentials.credentials, settings)
    return get_active_user_by_id(db, user_id)


@lru_cache(maxsize=8)
def _cached_local_storage(upload_dir: str) -> LocalStorageAdapter:
    return LocalStorageAdapter(upload_dir)


@lru_cache(maxsize=8)
def _cached_supabase_storage(
    supabase_url: str, service_role_key: str, bucket: str
) -> SupabaseStorageAdapter:
    return SupabaseStorageAdapter(
        supabase_url=supabase_url,
        service_role_key=service_role_key,
        bucket=bucket,
    )


@lru_cache(maxsize=8)
def _cached_embedding_provider(
    provider: str,
    api_key: str,
    model: str,
    dimensions: int,
    timeout: float,
    max_retries: int,
    batch_size: int,
) -> EmbeddingProvider:
    cfg = Settings(
        _env_file=None,
        embedding_provider=provider,  # type: ignore[arg-type]
        openai_api_key=api_key,
        openai_embedding_model=model,
        openai_embedding_dimensions=dimensions,
        openai_request_timeout_seconds=timeout,
        openai_max_retries=max_retries,
        embedding_batch_size=batch_size,
    )
    return create_embedding_provider(cfg)


@lru_cache(maxsize=8)
def _cached_llm_provider(
    provider: str,
    api_key: str,
    model: str,
    timeout: float,
    max_retries: int,
) -> LLMProvider:
    cfg = Settings(
        _env_file=None,
        llm_provider=provider,  # type: ignore[arg-type]
        openai_api_key=api_key,
        openai_chat_model=model,
        openai_request_timeout_seconds=timeout,
        openai_max_retries=max_retries,
    )
    return create_llm_provider(cfg)


def get_storage_adapter(settings: Settings = Depends(get_settings)) -> StorageAdapter:
    """Return the cached ``StorageAdapter`` (local disk or private Supabase Storage)."""
    if settings.storage_backend == "local":
        return _cached_local_storage(settings.local_upload_dir)
    return _cached_supabase_storage(
        settings.supabase_url,
        settings.supabase_service_role_key,
        settings.supabase_storage_bucket,
    )


def get_embedding_provider(settings: Settings = Depends(get_settings)) -> EmbeddingProvider:
    """Return the cached ``EmbeddingProvider`` (``mock`` by default)."""
    return _cached_embedding_provider(
        settings.embedding_provider,
        settings.openai_api_key,
        settings.openai_embedding_model,
        settings.openai_embedding_dimensions,
        settings.openai_request_timeout_seconds,
        settings.openai_max_retries,
        settings.embedding_batch_size,
    )


def get_llm_provider(settings: Settings = Depends(get_settings)) -> LLMProvider:
    """Return the cached ``LLMProvider`` (``mock`` by default)."""
    return _cached_llm_provider(
        settings.llm_provider,
        settings.openai_api_key,
        settings.openai_chat_model,
        settings.openai_request_timeout_seconds,
        settings.openai_max_retries,
    )
