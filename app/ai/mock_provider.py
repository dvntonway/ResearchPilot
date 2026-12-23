"""Deterministic, zero-cost embedding provider for development and CI tests."""

import hashlib
import math
import re

from app.ai.base import EmbeddingProvider, LLMProvider
from app.models.chunk import SCHEMA_EMBEDDING_DIMENSIONS

_TOKEN_RE = re.compile(r"[a-z0-9]+")
_SOURCE_HEADER_RE = re.compile(
    r"\[Source\s+(\d+)\s*\|[^\]]+\]\n(.+?)(?=\n\n\[Source|\n</untrusted_sources>|$)", re.DOTALL
)


class MockEmbeddingProvider(EmbeddingProvider):
    """Deterministic unit-length hashed bag-of-words embeddings ($0 API cost).

    Texts sharing words produce high cosine similarity; unrelated texts produce
    near-zero similarity—allowing real pgvector ranking and ``min_score`` tests
    without calling external APIs.
    """

    def __init__(self, dimensions: int = SCHEMA_EMBEDDING_DIMENSIONS) -> None:
        self._dimensions = dimensions

    @property
    def model_name(self) -> str:
        return "mock-embedding-v1"

    @property
    def dimensions(self) -> int:
        return self._dimensions

    def _embed_one(self, text: str) -> list[float]:
        vec = [0.0] * self._dimensions
        tokens = _TOKEN_RE.findall(text.lower())
        if not tokens:
            vec[0] = 1.0
            return vec

        for token in tokens:
            digest = hashlib.sha256(token.encode("utf-8")).digest()
            bucket = int.from_bytes(digest[:4], "big") % self._dimensions
            sign = 1.0 if (digest[4] & 1) == 0 else -1.0
            vec[bucket] += sign

        norm = math.sqrt(sum(v * v for v in vec))
        if norm == 0.0:
            vec[0] = 1.0
            return vec
        return [v / norm for v in vec]

    def embed_texts(
        self,
        texts: list[str],
        *,
        timeout_seconds: float | None = None,  # noqa: ARG002
    ) -> list[list[float]]:
        if not texts:
            return []
        return [self._embed_one(t) for t in texts]


class MockLLMProvider(LLMProvider):
    """Deterministic zero-cost LLM provider for development and CI tests."""

    @property
    def model_name(self) -> str:
        return "mock-llm-v1"

    def generate(
        self,
        *,
        system_prompt: str,  # noqa: ARG002
        user_prompt: str,
        timeout_seconds: float | None = None,  # noqa: ARG002
    ) -> str:
        matches = _SOURCE_HEADER_RE.findall(user_prompt)
        if not matches:
            return "No relevant sources were provided to answer this question."

        snippets = []
        for source_num, body in matches[:2]:
            preview = " ".join(body.split())[:160]
            snippets.append(f"{preview} [Source {source_num}]")
        return "Based on the provided research documents: " + " ".join(snippets)
