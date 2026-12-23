"""Authentication endpoints with slowapi rate limiting on register and login."""

from fastapi import APIRouter, Depends, Request, Response, status
from slowapi import Limiter
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import Settings, get_settings
from app.core.security import create_access_token
from app.db.session import get_db
from app.models.user import User
from app.schemas.auth import LoginRequest, RegisterRequest, TokenResponse
from app.schemas.user import UserResponse
from app.services.auth_service import authenticate_user, register_user


def create_auth_router(limiter: Limiter, settings: Settings) -> APIRouter:
    """Build the ``/auth`` router bound to an app-scoped rate limiter."""
    router = APIRouter(prefix="/auth", tags=["auth"])

    @router.post("/register", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
    @limiter.limit(settings.auth_rate_limit_register)
    def register(
        request: Request,  # noqa: ARG001 — required by slowapi
        response: Response,  # noqa: ARG001 — allows slowapi to attach rate-limit headers
        payload: RegisterRequest,
        db: Session = Depends(get_db),
    ) -> UserResponse:
        user = register_user(
            db,
            email=payload.email,
            password=payload.password,
            full_name=payload.full_name,
        )
        return UserResponse.model_validate(user)

    @router.post("/login", response_model=TokenResponse, status_code=status.HTTP_200_OK)
    @limiter.limit(settings.auth_rate_limit_login)
    def login(
        request: Request,  # noqa: ARG001 — required by slowapi
        response: Response,  # noqa: ARG001 — allows slowapi to attach rate-limit headers
        payload: LoginRequest,
        db: Session = Depends(get_db),
        cfg: Settings = Depends(get_settings),
    ) -> TokenResponse:
        user = authenticate_user(db, email=payload.email, password=payload.password)
        token = create_access_token(user.id, cfg)
        return TokenResponse(access_token=token)

    @router.get("/me", response_model=UserResponse, status_code=status.HTTP_200_OK)
    def me(current_user: User = Depends(get_current_user)) -> UserResponse:
        return UserResponse.model_validate(current_user)

    return router
