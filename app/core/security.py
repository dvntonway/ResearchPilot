"""Password hashing (Argon2id) and HS256 JWT utilities."""

from datetime import UTC, datetime, timedelta
from uuid import UUID

import jwt
from fastapi import status
from pwdlib import PasswordHash

from app.core.config import Settings
from app.core.exceptions import AppError

_password_hash = PasswordHash.recommended()


def hash_password(plain_password: str) -> str:
    """Hash a plaintext password using Argon2id."""
    return _password_hash.hash(plain_password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a plaintext password against a stored Argon2id hash."""
    return _password_hash.verify(plain_password, hashed_password)


def create_access_token(subject: UUID, settings: Settings) -> str:
    """Issue a signed HS256 JWT access token whose ``sub`` claim is the user's UUID."""
    now = datetime.now(UTC)
    expire = now + timedelta(minutes=settings.access_token_expire_minutes)
    payload = {
        "sub": str(subject),
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
    }
    return jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str, settings: Settings) -> UUID:
    """Verify a JWT and return the trusted user UUID from its ``sub`` claim."""
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret_key,
            algorithms=[settings.jwt_algorithm],
            options={"require": ["sub", "exp", "iat"]},
        )
        return UUID(str(payload["sub"]))
    except jwt.ExpiredSignatureError as exc:
        raise AppError(
            code="TOKEN_EXPIRED",
            message="Authentication token has expired.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        ) from exc
    except (jwt.PyJWTError, ValueError, KeyError) as exc:
        raise AppError(
            code="INVALID_TOKEN",
            message="Could not validate authentication token.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        ) from exc
