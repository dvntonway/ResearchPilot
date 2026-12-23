"""Factory instantiating configured AI providers from Settings."""

from app.ai.base import EmbeddingProvider, LLMProvider
from app.ai.mock_provider import MockEmbeddingProvider, MockLLMProvider
from app.ai.openai_provider import OpenAIEmbeddingProvider, OpenAILLMProvider
from app.core.config import Settings
from app.models.chunk import SCHEMA_EMBEDDING_DIMENSIONS


def create_embedding_provider(settings: Settings) -> EmbeddingProvider:
    """Build the active ``EmbeddingProvider`` and validate schema dimension match."""
    if settings.embedding_provider == "mock":
        return MockEmbeddingProvider(dimensions=SCHEMA_EMBEDDING_DIMENSIONS)

    if settings.openai_embedding_dimensions != SCHEMA_EMBEDDING_DIMENSIONS:
        raise ValueError(
            f"OPENAI_EMBEDDING_DIMENSIONS ({settings.openai_embedding_dimensions}) must match "
            f"schema VECTOR({SCHEMA_EMBEDDING_DIMENSIONS})."
        )

    return OpenAIEmbeddingProvider(
        api_key=settings.openai_api_key,
        model=settings.openai_embedding_model,
        dimensions=settings.openai_embedding_dimensions,
        timeout_seconds=settings.openai_request_timeout_seconds,
        max_retries=settings.openai_max_retries,
        batch_size=settings.embedding_batch_size,
    )


def create_llm_provider(settings: Settings) -> LLMProvider:
    """Build the active ``LLMProvider`` (``mock`` by default)."""
    if settings.llm_provider == "mock":
        return MockLLMProvider()

    return OpenAILLMProvider(
        api_key=settings.openai_api_key,
        model=settings.openai_chat_model,
        timeout_seconds=settings.openai_request_timeout_seconds,
        max_retries=settings.openai_max_retries,
    )
