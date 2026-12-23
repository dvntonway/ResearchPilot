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


def test_rate_limit_key_uses_user_id_for_valid_jwt_and_ip_fallback() -> None:
    from types import SimpleNamespace
    from uuid import uuid4

    from starlette.requests import Request

    from app.core.rate_limit import get_rate_limit_key
    from app.core.security import create_access_token

    cfg = Settings(jwt_secret_key="unit-test-secret-key-at-least-32-bytes")
    user_id = uuid4()
    token = create_access_token(user_id, cfg)

    scope_auth = {
        "type": "http",
        "method": "POST",
        "path": "/api/v1/rag/ask",
        "headers": [(b"authorization", f"Bearer {token}".encode())],
        "client": ("10.0.0.1", 12345),
        "app": SimpleNamespace(state=SimpleNamespace(settings=cfg)),
    }
    assert get_rate_limit_key(Request(scope_auth)) == f"user:{user_id}"

    scope_anon = {
        "type": "http",
        "method": "POST",
        "path": "/api/v1/auth/login",
        "headers": [],
        "client": ("203.0.113.5", 12345),
        "app": SimpleNamespace(state=SimpleNamespace(settings=cfg)),
    }
    assert get_rate_limit_key(Request(scope_anon)) == "ip:203.0.113.5"

    scope_bad_token = {
        "type": "http",
        "method": "POST",
        "path": "/api/v1/rag/ask",
        "headers": [(b"authorization", b"Bearer invalid.token.here")],
        "client": ("203.0.113.6", 12345),
        "app": SimpleNamespace(state=SimpleNamespace(settings=cfg)),
    }
    assert get_rate_limit_key(Request(scope_bad_token)) == "ip:203.0.113.6"
