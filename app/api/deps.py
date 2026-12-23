"""Shared FastAPI dependencies for authentication and ownership isolation."""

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


def get_storage_adapter(settings: Settings = Depends(get_settings)) -> StorageAdapter:
    """Return the configured ``StorageAdapter`` (local disk or private Supabase Storage)."""
    if settings.storage_backend == "local":
        return LocalStorageAdapter(settings.local_upload_dir)
    return SupabaseStorageAdapter(
        supabase_url=settings.supabase_url,
        service_role_key=settings.supabase_service_role_key,
        bucket=settings.supabase_storage_bucket,
    )


def get_embedding_provider(settings: Settings = Depends(get_settings)) -> EmbeddingProvider:
    """Return the configured ``EmbeddingProvider`` (``mock`` by default)."""
    return create_embedding_provider(settings)


def get_llm_provider(settings: Settings = Depends(get_settings)) -> LLMProvider:
    """Return the configured ``LLMProvider`` (``mock`` by default)."""
    return create_llm_provider(settings)
