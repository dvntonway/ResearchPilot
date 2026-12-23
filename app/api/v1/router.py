"""API v1 router aggregation."""

from fastapi import APIRouter
from slowapi import Limiter

from app.api.v1.auth import create_auth_router
from app.api.v1.documents import router as documents_router
from app.api.v1.rag import create_rag_router
from app.core.config import Settings


def create_v1_router(limiter: Limiter, settings: Settings) -> APIRouter:
    """Create the ``/api/v1`` router with all feature routers mounted."""
    router = APIRouter(prefix="/api/v1")
    router.include_router(create_auth_router(limiter, settings))
    router.include_router(documents_router)
    router.include_router(create_rag_router(limiter, settings))
    return router
