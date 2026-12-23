"""Rate limiting setup using slowapi with unified 429 error envelope."""

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse
from slowapi import Limiter
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address

from app.core.config import get_settings
from app.core.exceptions import AppError, build_error_response
from app.core.security import decode_access_token


def get_rate_limit_key(request: Request) -> str:
    """Rate-limit authenticated requests per user ID and unauthenticated requests by client IP.

    Behind a reverse proxy, Uvicorn (``--proxy-headers --forwarded-allow-ips=*``) populates
    ``request.client.host`` with the verified client IP from ``X-Forwarded-For``.
    """
    auth_header = request.headers.get("authorization", "")
    if auth_header.lower().startswith("bearer "):
        token = auth_header[7:].strip()
        if token:
            settings = getattr(request.app.state, "settings", None) or get_settings()
            try:
                user_id = decode_access_token(token, settings)
                return f"user:{user_id}"
            except AppError:
                pass
    return f"ip:{get_remote_address(request)}"


def create_limiter(*, enabled: bool = True) -> Limiter:
    """Create a rate limiter keyed by authenticated user ID or client IP."""
    return Limiter(key_func=get_rate_limit_key, enabled=enabled)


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
