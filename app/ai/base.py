"""Abstract base classes for swappable embedding (and in M7, LLM) providers."""

from abc import ABC, abstractmethod


class EmbeddingProvider(ABC):
    """Contract for generating numeric vector embeddings for text chunks and queries."""

    @property
    @abstractmethod
    def model_name(self) -> str:
        """Model identifier stored in ``documents.embedding_model``."""

    @property
    @abstractmethod
    def dimensions(self) -> int:
        """Output vector dimensionality (must match ``VECTOR(N)`` schema column)."""

    @abstractmethod
    def embed_texts(
        self,
        texts: list[str],
        *,
        timeout_seconds: float | None = None,
    ) -> list[list[float]]:
        """Generate one embedding vector per input string, preserving input order."""

    def embed_query(
        self,
        text: str,
        *,
        timeout_seconds: float | None = None,
    ) -> list[float]:
        """Generate a single embedding vector for a search query or RAG question."""
        return self.embed_texts([text], timeout_seconds=timeout_seconds)[0]


class LLMProvider(ABC):
    """Contract for generating grounded answers from a system prompt and user context."""

    @property
    @abstractmethod
    def model_name(self) -> str:
        """Model identifier returned in ``AskResponse.model_used``."""

    @abstractmethod
    def generate(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        timeout_seconds: float | None = None,
    ) -> str:
        """Generate a completion string given grounded system and user prompts."""
