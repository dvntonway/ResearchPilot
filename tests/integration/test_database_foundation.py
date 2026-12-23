"""Database foundation integration tests against PostgreSQL + pgvector."""

import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.core.config import Settings, get_settings
from app.db.session import build_engine, get_engine, ping_database
from app.main import create_app


def _get_test_db_url() -> str:
    url = os.getenv("DATABASE_URL", "")
    if not url:
        pytest.skip("DATABASE_URL not set; skipping PostgreSQL integration tests.")
    return url


@pytest.mark.integration
def test_pgvector_extension_installed_and_queryable() -> None:
    engine = build_engine(_get_test_db_url())
    try:
        with engine.connect() as conn:
            ext = conn.execute(
                text("SELECT extname FROM pg_extension WHERE extname = 'vector'")
            ).scalar_one_or_none()
            assert ext == "vector"

            # Cosine similarity score formula from PLAN.md Section 10:
            # score = 1.0 - (embedding <=> query_vector)
            identical_score = conn.execute(
                text("SELECT 1.0 - ('[1,0,0]'::vector <=> '[1,0,0]'::vector)")
            ).scalar_one()
            orthogonal_score = conn.execute(
                text("SELECT 1.0 - ('[1,0,0]'::vector <=> '[0,1,0]'::vector)")
            ).scalar_one()
            assert identical_score == pytest.approx(1.0, abs=1e-6)
            assert orthogonal_score == pytest.approx(0.0, abs=1e-6)
    finally:
        engine.dispose()


@pytest.mark.integration
def test_ping_database_and_health_ready_against_live_postgres(monkeypatch) -> None:
    db_url = _get_test_db_url()
    monkeypatch.setenv("DATABASE_URL", db_url)
    get_settings.cache_clear()
    get_engine.cache_clear()
    try:
        ok, state = ping_database()
        assert (ok, state) == (True, "ok")

        app = create_app(settings=Settings(app_env="development", debug=False, database_url=db_url))
        client = TestClient(app)
        response = client.get("/health/ready")
        assert response.status_code == 200
        assert response.json() == {"status": "ready", "database": "ok"}
    finally:
        get_engine.cache_clear()
        get_settings.cache_clear()
