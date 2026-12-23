"""Unit tests for centralized configuration and log secret redaction."""

import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.core.logging import redact_secrets


def test_settings_defaults_are_safe() -> None:
    settings = Settings()
    assert settings.embedding_provider == "mock"
    assert settings.llm_provider == "mock"
    assert settings.storage_backend == "local"
    assert settings.max_upload_size_mb == 10
    assert settings.max_pdf_pages == 50
    assert settings.max_chunks_per_document == 200
    assert settings.upload_request_timeout_seconds == 60
    assert settings.rag_min_similarity_score == 0.25


def test_docs_disabled_in_production_even_if_debug_true() -> None:
    settings = Settings(app_env="production", debug=True, jwt_secret_key="x" * 40)
    assert settings.docs_enabled is False


def test_invalid_chunk_overlap_rejected() -> None:
    with pytest.raises(ValidationError):
        Settings(chunk_size=500, chunk_overlap=500)


def test_invalid_log_level_rejected() -> None:
    with pytest.raises(ValidationError):
        Settings(log_level="VERBOSE")


def test_invalid_min_similarity_score_rejected() -> None:
    with pytest.raises(ValidationError):
        Settings(rag_min_similarity_score=1.5)


def test_redact_secrets_masks_tokens_and_keys() -> None:
    raw = "Authorization: Bearer abc.def.ghi key=sk-1234567890abcdef password=supersecret"
    redacted = redact_secrets(raw)
    assert "abc.def.ghi" not in redacted
    assert "sk-1234567890abcdef" not in redacted
    assert "supersecret" not in redacted
    assert "[REDACTED]" in redacted
    assert "[REDACTED_OPENAI_KEY]" in redacted
