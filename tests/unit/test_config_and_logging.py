"""Unit tests for centralized configuration and log secret redaction."""

import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.core.logging import redact_secrets


def test_settings_defaults_are_safe() -> None:
    settings = Settings(_env_file=None)
    assert settings.embedding_provider == "mock"
    assert settings.llm_provider == "mock"
    assert settings.storage_backend == "local"
    assert settings.max_upload_size_mb == 10
    assert settings.max_pdf_pages == 50
    assert settings.max_chunks_per_document == 200
    assert settings.upload_request_timeout_seconds == 60
    assert settings.rag_min_similarity_score == 0.25


def test_docs_disabled_in_production_even_if_debug_true() -> None:
    settings = Settings(
        app_env="production",
        debug=True,
        jwt_secret_key="x" * 40,
        database_url="postgresql+psycopg://u:p@db.example.com:5432/app",
        allowed_origins="https://app.example.com",
    )
    assert settings.docs_enabled is False


def test_production_requires_database_url_and_valid_origins() -> None:
    base = {"_env_file": None, "app_env": "production", "jwt_secret_key": "x" * 40}
    with pytest.raises(ValidationError, match="DATABASE_URL"):
        Settings(**base, database_url="", allowed_origins="https://app.example.com")

    for bad_origin in ("", "*", "http://localhost:5173", "http://127.0.0.1:5173"):
        with pytest.raises(ValidationError, match="ALLOWED_ORIGINS"):
            Settings(
                **base,
                database_url="postgresql+psycopg://u:p@db.example.com:5432/app",
                allowed_origins=bad_origin,
            )


def test_invalid_chunk_overlap_rejected() -> None:
    with pytest.raises(ValidationError):
        Settings(chunk_size=500, chunk_overlap=500)


def test_invalid_log_level_rejected() -> None:
    with pytest.raises(ValidationError):
        Settings(log_level="VERBOSE")


def test_invalid_min_similarity_score_rejected() -> None:
    with pytest.raises(ValidationError):
        Settings(rag_min_similarity_score=1.5)


def test_dependency_providers_and_session_factory_are_cached(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from unittest.mock import MagicMock

    import app.db.session as session_mod
    from app.api.deps import get_embedding_provider, get_llm_provider, get_storage_adapter

    cfg = Settings(_env_file=None, storage_backend="local", local_upload_dir="./uploads")
    assert get_storage_adapter(cfg) is get_storage_adapter(cfg)
    assert get_embedding_provider(cfg) is get_embedding_provider(cfg)
    assert get_llm_provider(cfg) is get_llm_provider(cfg)

    session_mod.get_session_factory.cache_clear()
    monkeypatch.setattr(session_mod, "get_engine", lambda: MagicMock())
    assert session_mod.get_session_factory() is session_mod.get_session_factory()
    session_mod.get_session_factory.cache_clear()


def test_redact_secrets_masks_tokens_and_keys() -> None:
    raw = "Authorization: Bearer abc.def.ghi key=sk-1234567890abcdef password=supersecret"
    redacted = redact_secrets(raw)
    assert "abc.def.ghi" not in redacted
    assert "sk-1234567890abcdef" not in redacted
    assert "supersecret" not in redacted
    assert "[REDACTED]" in redacted
    assert "[REDACTED_OPENAI_KEY]" in redacted
