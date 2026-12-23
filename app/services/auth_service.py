"""Authentication business logic."""

from uuid import UUID

from fastapi import status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.core.security import hash_password, verify_password
from app.models.user import User

# Precomputed once at import time so unknown-email logins still run Argon2
# verification, reducing timing differences between existing and missing accounts.
_DUMMY_PASSWORD_HASH = hash_password("researchpilot-dummy-timing-guard")


def register_user(
    db: Session,
    *,
    email: str,
    password: str,
    full_name: str | None = None,
) -> User:
    """Create a new active user with an Argon2-hashed password."""
    normalized_email = email.strip().lower()
    existing = db.execute(select(User).where(User.email == normalized_email)).scalar_one_or_none()
    if existing is not None:
        raise AppError(
            code="EMAIL_ALREADY_REGISTERED",
            message="An account with this email already exists.",
            status_code=status.HTTP_409_CONFLICT,
        )

    user = User(
        email=normalized_email,
        hashed_password=hash_password(password),
        full_name=full_name.strip() if full_name else None,
        is_active=True,
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise AppError(
            code="EMAIL_ALREADY_REGISTERED",
            message="An account with this email already exists.",
            status_code=status.HTTP_409_CONFLICT,
        ) from exc
    db.refresh(user)
    return user


def authenticate_user(db: Session, *, email: str, password: str) -> User:
    """Verify email/password credentials and confirm the account is active."""
    normalized_email = email.strip().lower()
    user = db.execute(select(User).where(User.email == normalized_email)).scalar_one_or_none()
    if user is None:
        verify_password(password, _DUMMY_PASSWORD_HASH)
        raise AppError(
            code="INVALID_CREDENTIALS",
            message="Invalid email or password.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )
    if not verify_password(password, user.hashed_password) or not user.is_active:
        raise AppError(
            code="INVALID_CREDENTIALS",
            message="Invalid email or password.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )
    return user


def get_active_user_by_id(db: Session, user_id: UUID) -> User:
    """Fetch an active user by UUID; raise 401 if missing or disabled."""
    user = db.execute(select(User).where(User.id == user_id)).scalar_one_or_none()
    if user is None or not user.is_active:
        raise AppError(
            code="INVALID_TOKEN",
            message="Could not validate authentication token.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )
    return user
