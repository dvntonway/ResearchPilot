"""Rate limiting setup using slowapi with unified 429 error envelope."""

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse
from slowapi import Limiter
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address

from app.core.exceptions import build_error_response


def create_limiter(*, enabled: bool = True) -> Limiter:
    """Create a per-client-IP rate limiter for auth (and later RAG) endpoints."""
    return Limiter(key_func=get_remote_address, enabled=enabled)


def register_rate_limit_handler(app: FastAPI, limiter: Limiter) -> None:
    """Attach the limiter to ``app.state`` and format 429 responses uniformly."""
    app.state.limiter = limiter

    @app.exception_handler(RateLimitExceeded)
    async def handle_rate_limit_exceeded(_request: Request, exc: RateLimitExceeded) -> JSONResponse:
        return build_error_response(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            code="RATE_LIMIT_EXCEEDED",
            message="Too many requests. Please try again later.",
            details={"limit": str(exc.detail)},
        )
