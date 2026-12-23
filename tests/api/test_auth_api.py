"""API & DB integration tests for auth flows and slowapi rate limiting."""

import os
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings, get_settings
from app.db.session import build_engine, get_db, get_engine
from app.main import create_app
from app.models.user import User


def _make_auth_client(
    *,
    register_limit: str = "50/minute",
    login_limit: str = "50/minute",
):
    db_url = os.getenv("DATABASE_URL", "")
    if not db_url:
        pytest.skip("DATABASE_URL not set; skipping auth DB integration tests.")

    settings = Settings(
        app_env="development",
        debug=False,
        database_url=db_url,
        jwt_secret_key="test-secret-key-at-least-32-bytes-long",
        rate_limit_enabled=True,
        auth_rate_limit_register=register_limit,
        auth_rate_limit_login=login_limit,
    )
    engine = build_engine(db_url)
    session_local = sessionmaker(bind=engine, autocommit=False, autoflush=False, future=True)

    def override_get_db():
        db = session_local()
        try:
            yield db
        finally:
            db.close()

    app = create_app(settings=settings)
    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_settings] = lambda: settings
    return TestClient(app), engine, session_local


@pytest.mark.integration
def test_register_login_me_and_duplicate_conflict() -> None:
    client, engine, session_local = _make_auth_client()
    unique_email = f"Student_{uuid4().hex[:8]}@Example.com"
    try:
        # Register (email normalized to lowercase; hashed_password never returned)
        reg = client.post(
            "/api/v1/auth/register",
            json={
                "email": unique_email,
                "password": "StrongPassword123!",
                "full_name": "Test Student",
            },
        )
        assert reg.status_code == 201
        user_data = reg.json()
        assert user_data["email"] == unique_email.lower()
        assert "hashed_password" not in user_data
        assert "password" not in user_data

        # Duplicate registration (case-insensitive) -> 409
        dup = client.post(
            "/api/v1/auth/register",
            json={"email": unique_email.lower(), "password": "StrongPassword123!"},
        )
        assert dup.status_code == 409
        assert dup.json()["error"]["code"] == "EMAIL_ALREADY_REGISTERED"

        # Wrong password -> 401
        bad_login = client.post(
            "/api/v1/auth/login",
            json={"email": unique_email, "password": "WrongPassword!"},
        )
        assert bad_login.status_code == 401
        assert bad_login.json()["error"]["code"] == "INVALID_CREDENTIALS"

        # Valid login -> JWT
        login = client.post(
            "/api/v1/auth/login",
            json={"email": unique_email, "password": "StrongPassword123!"},
        )
        assert login.status_code == 200
        token = login.json()["access_token"]
        assert login.json()["token_type"] == "bearer"

        # /me without token -> unified 401
        unauth = client.get("/api/v1/auth/me")
        assert unauth.status_code == 401
        assert unauth.json()["error"]["code"] == "INVALID_TOKEN"

        # /me with valid token -> 200
        me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert me.status_code == 200
        assert me.json()["id"] == user_data["id"]
        assert me.json()["email"] == unique_email.lower()
    finally:
        with session_local() as db:
            db.execute(delete(User).where(User.email == unique_email.lower()))
            db.commit()
        engine.dispose()
        get_engine.cache_clear()


@pytest.mark.integration
def test_auth_register_rate_limit_returns_unified_429() -> None:
    client, engine, session_local = _make_auth_client(register_limit="2/minute")
    emails = [f"rl_{uuid4().hex[:8]}@example.com" for _ in range(3)]
    try:
        r1 = client.post(
            "/api/v1/auth/register",
            json={"email": emails[0], "password": "StrongPassword123!"},
        )
        r2 = client.post(
            "/api/v1/auth/register",
            json={"email": emails[1], "password": "StrongPassword123!"},
        )
        r3 = client.post(
            "/api/v1/auth/register",
            json={"email": emails[2], "password": "StrongPassword123!"},
        )
        assert r1.status_code == 201
        assert r2.status_code == 201
        assert r3.status_code == 429
        assert r3.json()["error"]["code"] == "RATE_LIMIT_EXCEEDED"
    finally:
        with session_local() as db:
            db.execute(delete(User).where(User.email.in_(emails)))
            db.commit()
        engine.dispose()


@pytest.mark.integration
def test_auth_login_rate_limit_returns_unified_429() -> None:
    client, engine, _ = _make_auth_client(login_limit="2/minute")
    try:
        r1 = client.post(
            "/api/v1/auth/login",
            json={"email": "nobody@example.com", "password": "wrong"},
        )
        r2 = client.post(
            "/api/v1/auth/login",
            json={"email": "nobody@example.com", "password": "wrong"},
        )
        r3 = client.post(
            "/api/v1/auth/login",
            json={"email": "nobody@example.com", "password": "wrong"},
        )
        assert r1.status_code == 401
        assert r2.status_code == 401
        assert r3.status_code == 429
        assert r3.json()["error"]["code"] == "RATE_LIMIT_EXCEEDED"
    finally:
        engine.dispose()
