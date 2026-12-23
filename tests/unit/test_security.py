"""Unit tests for Argon2 password hashing, JWT tokens, and production secret validation."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import jwt
import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.core.exceptions import AppError
from app.core.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)


def test_argon2_hash_and_verify() -> None:
    hashed = hash_password("StrongPass123!")
    assert hashed != "StrongPass123!"
    assert verify_password("StrongPass123!", hashed) is True
    assert verify_password("WrongPass!", hashed) is False


def test_jwt_round_trip() -> None:
    settings = Settings(jwt_secret_key="x" * 40, access_token_expire_minutes=30)
    user_id = uuid4()
    token = create_access_token(user_id, settings)
    assert decode_access_token(token, settings) == user_id


def test_jwt_expired_raises_token_expired() -> None:
    settings = Settings(jwt_secret_key="x" * 40)
    now = datetime.now(UTC)
    expired = jwt.encode(
        {
            "sub": str(uuid4()),
            "iat": int((now - timedelta(hours=2)).timestamp()),
            "exp": int((now - timedelta(hours=1)).timestamp()),
        },
        settings.jwt_secret_key,
        algorithm=settings.jwt_algorithm,
    )
    with pytest.raises(AppError) as exc_info:
        decode_access_token(expired, settings)
    assert exc_info.value.code == "TOKEN_EXPIRED"
    assert exc_info.value.status_code == 401


def test_jwt_tampered_raises_invalid_token() -> None:
    settings = Settings(jwt_secret_key="x" * 40)
    token = create_access_token(uuid4(), settings)
    with pytest.raises(AppError) as exc_info:
        decode_access_token(token + "tampered", settings)
    assert exc_info.value.code == "INVALID_TOKEN"
    assert exc_info.value.status_code == 401


def test_production_rejects_weak_jwt_secret() -> None:
    with pytest.raises(ValidationError):
        Settings(app_env="production", jwt_secret_key="too-short")
    with pytest.raises(ValidationError):
        Settings(
            app_env="production",
            jwt_secret_key="dev-insecure-change-me-in-production-32bytes",
        )
