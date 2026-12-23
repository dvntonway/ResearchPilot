"""Database-independent API tests for auth tokens, response hygiene, and rate limiting.

These tests run without ``DATABASE_URL`` or PostgreSQL so Milestone 3's security
contracts are reproducible in any environment.
"""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import jwt
import pytest
from fastapi.testclient import TestClient

from app.api.v1 import auth as auth_router_module
from app.core.config import Settings, get_settings
from app.core.exceptions import AppError
from app.db.session import get_db
from app.main import create_app

_TEST_SECRET = "db-free-test-secret-key-at-least-32-bytes"


def _make_db_free_client(
    *,
    register_limit: str = "50/minute",
    login_limit: str = "50/minute",
) -> tuple[TestClient, Settings]:
    settings = Settings(
        app_env="development",
        debug=False,
        jwt_secret_key=_TEST_SECRET,
        rate_limit_enabled=True,
        auth_rate_limit_register=register_limit,
        auth_rate_limit_login=login_limit,
    )
    app = create_app(settings=settings)
    app.dependency_overrides[get_db] = lambda: MagicMock()
    app.dependency_overrides[get_settings] = lambda: settings
    return TestClient(app), settings


@pytest.mark.parametrize(
    ("auth_header", "expected_code"),
    [
        (None, "INVALID_TOKEN"),
        ("Basic dXNlcjpwYXNz", "INVALID_TOKEN"),
        ("Bearer not-a-valid-jwt", "INVALID_TOKEN"),
        ("Bearer ", "INVALID_TOKEN"),
    ],
)
def test_me_rejects_missing_or_malformed_bearer_token(
    auth_header: str | None,
    expected_code: str,
) -> None:
    client, _ = _make_db_free_client()
    headers = {"Authorization": auth_header} if auth_header is not None else {}
    response = client.get("/api/v1/auth/me", headers=headers)
    assert response.status_code == 401
    assert response.json()["error"]["code"] == expected_code


def test_me_rejects_expired_token() -> None:
    client, settings = _make_db_free_client()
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
    response = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {expired}"})
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "TOKEN_EXPIRED"


def test_me_rejects_invalid_signature_token() -> None:
    client, settings = _make_db_free_client()
    now = datetime.now(UTC)
    forged = jwt.encode(
        {
            "sub": str(uuid4()),
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(minutes=30)).timestamp()),
        },
        "wrong-secret-key-at-least-32-bytes-long!!",
        algorithm=settings.jwt_algorithm,
    )
    response = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {forged}"})
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "INVALID_TOKEN"


def test_register_response_never_exposes_password_hashes(monkeypatch) -> None:
    fake_user = SimpleNamespace(
        id=uuid4(),
        email="alice@example.com",
        hashed_password="$argon2id$v=19$fake-hash-must-never-leak",
        full_name="Alice",
        is_active=True,
        created_at=datetime.now(UTC),
    )
    monkeypatch.setattr(auth_router_module, "register_user", lambda *_args, **_kwargs: fake_user)

    client, _ = _make_db_free_client()
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": "Alice@Example.com",
            "password": "StrongPassword123!",
            "full_name": "Alice",
        },
    )
    assert response.status_code == 201
    body = response.json()
    assert body["email"] == "alice@example.com"
    assert "hashed_password" not in body
    assert "password" not in body
    assert "fake-hash-must-never-leak" not in response.text


def test_register_rate_limit_returns_unified_429_without_db(monkeypatch) -> None:
    fake_user = SimpleNamespace(
        id=uuid4(),
        email="rl@example.com",
        hashed_password="hidden",
        full_name=None,
        is_active=True,
        created_at=datetime.now(UTC),
    )
    monkeypatch.setattr(auth_router_module, "register_user", lambda *_args, **_kwargs: fake_user)

    client, _ = _make_db_free_client(register_limit="2/minute")
    payload = {"email": "rl@example.com", "password": "StrongPassword123!"}
    r1 = client.post("/api/v1/auth/register", json=payload)
    r2 = client.post("/api/v1/auth/register", json=payload)
    r3 = client.post("/api/v1/auth/register", json=payload)
    assert r1.status_code == 201
    assert r2.status_code == 201
    assert r3.status_code == 429
    err = r3.json()["error"]
    assert err["code"] == "RATE_LIMIT_EXCEEDED"
    assert err["request_id"] == r3.headers["X-Request-ID"]


def test_login_rate_limit_returns_unified_429_without_db(monkeypatch) -> None:
    def fail_auth(*_args, **_kwargs):
        raise AppError(
            code="INVALID_CREDENTIALS",
            message="Invalid email or password.",
            status_code=401,
        )

    monkeypatch.setattr(auth_router_module, "authenticate_user", fail_auth)

    client, _ = _make_db_free_client(login_limit="2/minute")
    payload = {"email": "nobody@example.com", "password": "wrong"}
    r1 = client.post("/api/v1/auth/login", json=payload)
    r2 = client.post("/api/v1/auth/login", json=payload)
    r3 = client.post("/api/v1/auth/login", json=payload)
    assert r1.status_code == 401
    assert r2.status_code == 401
    assert r3.status_code == 429
    err = r3.json()["error"]
    assert err["code"] == "RATE_LIMIT_EXCEEDED"
    assert err["request_id"] == r3.headers["X-Request-ID"]
