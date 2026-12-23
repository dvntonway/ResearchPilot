"""Centralized application configuration loaded from environment variables."""

from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed, validated runtime settings for ResearchPilot.

    Using ``pydantic-settings`` ensures all configuration is defined in one place,
    validated at startup, and fails fast if an invalid value is supplied.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # --- Application ---
    app_name: str = "ResearchPilot"
    app_env: Literal["development", "staging", "production"] = "development"
    log_level: str = "INFO"
    debug: bool = False
    allowed_origins: str = "http://localhost:3000"
    api_port: int = Field(default=8000, ge=1, le=65535)

    # --- Database (PostgreSQL + pgvector) ---
    database_url: str = ""
    migration_database_url: str = ""
    db_pool_size: int = Field(default=5, ge=1, le=100)
    db_max_overflow: int = Field(default=10, ge=0, le=100)
    db_pool_recycle: int = Field(default=1800, ge=60, le=86400)

    # --- Authentication (FastAPI JWT — Milestone 3) ---
    jwt_secret_key: str = "dev-insecure-change-me-in-production-32bytes"
    jwt_algorithm: Literal["HS256"] = "HS256"
    access_token_expire_minutes: int = Field(default=60, ge=5, le=1440)
    rate_limit_enabled: bool = True
    auth_rate_limit_register: str = "5/minute"
    auth_rate_limit_login: str = "10/minute"
    rag_rate_limit_search: str = "30/minute"
    rag_rate_limit_ask: str = "20/minute"

    # --- AI Provider Selection (Milestones 6–7) ---
    embedding_provider: Literal["mock", "openai"] = "mock"
    llm_provider: Literal["mock", "openai"] = "mock"

    # --- OpenAI (Required ONLY when provider=openai) ---
    openai_api_key: str = ""
    openai_embedding_model: str = "text-embedding-3-small"
    openai_embedding_dimensions: int = Field(default=1536, ge=1, le=4096)
    openai_chat_model: str = "gpt-4o-mini"
    openai_request_timeout_seconds: float = Field(default=30.0, gt=0.0, le=300.0)
    openai_max_retries: int = Field(default=2, ge=0, le=5)
    embedding_batch_size: int = Field(default=64, ge=1, le=2048)

    # --- Storage & Processing Limits (PLAN.md Section 8.2) ---
    storage_backend: Literal["local", "supabase"] = "local"
    local_upload_dir: str = "./uploads"
    supabase_url: str = ""
    supabase_service_role_key: str = ""
    supabase_storage_bucket: str = "researchpilot-documents"
    max_upload_size_mb: int = Field(default=10, ge=1, le=100)
    max_pdf_pages: int = Field(default=50, ge=1, le=500)
    max_extracted_chars: int = Field(default=300_000, ge=1000)
    max_chunks_per_document: int = Field(default=200, ge=1, le=5000)
    upload_request_timeout_seconds: int = Field(default=60, ge=5, le=300)
    upload_stale_after_minutes: int = Field(default=10, ge=1, le=1440)
    chunk_size: int = Field(default=1500, ge=100, le=10000)
    chunk_overlap: int = Field(default=250, ge=0, le=2000)

    # --- RAG Retrieval ---
    rag_min_similarity_score: float = Field(default=0.25, ge=-1.0, le=1.0)
    rag_max_context_chars: int = Field(default=12000, ge=500, le=100000)
    rag_request_timeout_seconds: float = Field(default=45.0, gt=1.0, le=300.0)

    @field_validator("log_level")
    @classmethod
    def normalize_log_level(cls, value: str) -> str:
        upper = value.upper()
        valid = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
        if upper not in valid:
            raise ValueError(f"log_level must be one of {sorted(valid)}")
        return upper

    @field_validator("chunk_overlap")
    @classmethod
    def validate_overlap(cls, value: int, info) -> int:
        chunk_size = info.data.get("chunk_size")
        if chunk_size is not None and value >= chunk_size:
            raise ValueError("chunk_overlap must be smaller than chunk_size")
        return value

    @model_validator(mode="after")
    def validate_production_secrets(self) -> "Settings":
        if self.app_env == "production":
            if (
                not self.jwt_secret_key
                or self.jwt_secret_key.startswith("dev-insecure-")
                or len(self.jwt_secret_key) < 32
            ):
                raise ValueError(
                    "JWT_SECRET_KEY must be set to a strong random secret (>= 32 chars) in prod."
                )
            if not self.database_url or not self.database_url.strip():
                raise ValueError("DATABASE_URL must be set in production.")
            origins = self.cors_origins
            if not origins:
                raise ValueError(
                    "ALLOWED_ORIGINS must contain at least one explicit origin in production."
                )
            for origin in origins:
                lowered = origin.lower()
                if origin == "*" or "localhost" in lowered or "127.0.0.1" in lowered:
                    raise ValueError(
                        "ALLOWED_ORIGINS must not contain '*', 'localhost', or '127.0.0.1' "
                        "in production."
                    )
            if (self.embedding_provider == "openai" or self.llm_provider == "openai") and (
                not self.openai_api_key or self.openai_api_key.startswith("<")
            ):
                raise ValueError(
                    "OPENAI_API_KEY must be set when EMBEDDING_PROVIDER or LLM_PROVIDER is openai."
                )
            if self.storage_backend == "supabase" and (
                not self.supabase_url
                or self.supabase_url.startswith("<")
                or not self.supabase_service_role_key
                or self.supabase_service_role_key.startswith("<")
            ):
                raise ValueError(
                    "SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY must be set when "
                    "STORAGE_BACKEND=supabase."
                )
        return self

    @property
    def cors_origins(self) -> list[str]:
        return [origin.strip() for origin in self.allowed_origins.split(",") if origin.strip()]

    @property
    def docs_enabled(self) -> bool:
        """Expose OpenAPI docs only when DEBUG is true (disabled in production)."""
        return self.debug and self.app_env != "production"


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance (override in tests as needed)."""
    return Settings()
