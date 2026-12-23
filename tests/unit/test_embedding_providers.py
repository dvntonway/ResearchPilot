"""Unit tests for MockEmbeddingProvider, OpenAIEmbeddingProvider (mocked SDK), and factory."""

import math
from types import SimpleNamespace
from unittest.mock import MagicMock

import httpx
import pytest
from openai import APIConnectionError, APITimeoutError

from app.ai import openai_provider as openai_provider_module
from app.ai.factory import create_embedding_provider
from app.ai.mock_provider import MockEmbeddingProvider
from app.ai.openai_provider import OpenAIEmbeddingProvider
from app.core.config import Settings
from app.core.exceptions import AppError
from app.models.chunk import SCHEMA_EMBEDDING_DIMENSIONS


def _cosine(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b, strict=True))


def test_mock_embedding_provider_is_deterministic_normalized_and_semantic() -> None:
    provider = MockEmbeddingProvider()
    assert provider.dimensions == SCHEMA_EMBEDDING_DIMENSIONS

    v1 = provider.embed_query("neural networks gradient descent")
    v2 = provider.embed_query("neural networks gradient descent")
    v_related = provider.embed_query("neural networks backpropagation")
    v_unrelated = provider.embed_query("banana smoothie recipe")

    assert v1 == v2
    assert math.sqrt(sum(x * x for x in v1)) == pytest.approx(1.0, abs=1e-6)
    assert _cosine(v1, v2) == pytest.approx(1.0, abs=1e-6)
    assert _cosine(v1, v_related) > _cosine(v1, v_unrelated)


def test_openai_embedding_provider_batches_and_preserves_order() -> None:
    fake_client = MagicMock()

    def fake_create(*, model, input, dimensions, timeout):
        assert model == "text-embedding-3-small"
        assert dimensions == 1536
        # Return reversed index order to confirm adapter sorts by item.index.
        items = [
            SimpleNamespace(index=idx, embedding=[float(len(text))] * 1536)
            for idx, text in enumerate(input)
        ]
        return SimpleNamespace(data=list(reversed(items)))

    fake_client.embeddings.create.side_effect = fake_create

    provider = OpenAIEmbeddingProvider(
        api_key="sk-test-fake-key",
        batch_size=2,
        client=fake_client,
    )
    vectors = provider.embed_texts(["a", "bb", "ccc"])
    assert fake_client.embeddings.create.call_count == 2
    assert [v[0] for v in vectors] == [1.0, 2.0, 3.0]


def test_openai_embedding_provider_maps_timeout_and_connection_errors(monkeypatch) -> None:
    monkeypatch.setattr(openai_provider_module.time, "sleep", lambda _s: None)
    request = httpx.Request("POST", "https://api.openai.com/v1/embeddings")

    timeout_client = MagicMock()
    timeout_client.embeddings.create.side_effect = APITimeoutError(request=request)
    p_timeout = OpenAIEmbeddingProvider(api_key="sk-test-key", max_retries=1, client=timeout_client)
    with pytest.raises(AppError) as exc:
        p_timeout.embed_query("hello")
    assert exc.value.status_code == 504
    assert exc.value.code == "AI_PROVIDER_TIMEOUT"
    assert timeout_client.embeddings.create.call_count == 2

    conn_client = MagicMock()
    conn_client.embeddings.create.side_effect = APIConnectionError(request=request)
    p_conn = OpenAIEmbeddingProvider(api_key="sk-test-key", max_retries=0, client=conn_client)
    with pytest.raises(AppError) as exc:
        p_conn.embed_query("hello")
    assert exc.value.status_code == 502
    assert exc.value.code == "AI_PROVIDER_ERROR"
    assert conn_client.embeddings.create.call_count == 1


def test_openai_embedding_provider_enforces_expired_deadline() -> None:
    provider = OpenAIEmbeddingProvider(api_key="sk-test-key", client=MagicMock())
    with pytest.raises(AppError) as exc:
        provider.embed_texts(["hello"], timeout_seconds=0.0)
    assert exc.value.status_code == 504
    assert exc.value.code == "UPLOAD_TIMEOUT"


def test_openai_embedding_provider_reduces_timeout_across_batches_and_stops(monkeypatch) -> None:
    clock = {"now": 100.0}
    observed_timeouts: list[float] = []
    monkeypatch.setattr(openai_provider_module.time, "monotonic", lambda: clock["now"])
    monkeypatch.setattr(openai_provider_module.time, "sleep", lambda _s: None)

    fake_client = MagicMock()

    def fake_create(*, model, input, dimensions, timeout):
        observed_timeouts.append(timeout)
        # First batch consumes 6s, second consumes 5s (exceeds 10s overall deadline).
        clock["now"] += 6.0 if len(observed_timeouts) == 1 else 5.0
        items = [SimpleNamespace(index=i, embedding=[0.0] * dimensions) for i in range(len(input))]
        return SimpleNamespace(data=items)

    fake_client.embeddings.create.side_effect = fake_create

    provider = OpenAIEmbeddingProvider(
        api_key="sk-test-key",
        timeout_seconds=30.0,
        max_retries=2,
        batch_size=1,
        client=fake_client,
    )

    with pytest.raises(AppError) as exc:
        provider.embed_texts(["b1", "b2", "b3"], timeout_seconds=10.0)

    assert exc.value.status_code == 504
    assert exc.value.code == "UPLOAD_TIMEOUT"
    # Batch 3 must never be called because overall deadline expired after batch 2.
    assert observed_timeouts == pytest.approx([10.0, 4.0], abs=1e-6)
    assert fake_client.embeddings.create.call_count == 2


def test_openai_embedding_provider_stops_retrying_when_deadline_expires(monkeypatch) -> None:
    clock = {"now": 50.0}
    observed_timeouts: list[float] = []
    monkeypatch.setattr(openai_provider_module.time, "monotonic", lambda: clock["now"])
    monkeypatch.setattr(openai_provider_module.time, "sleep", lambda _s: None)

    request = httpx.Request("POST", "https://api.openai.com/v1/embeddings")
    fake_client = MagicMock()

    def fail_then_expire(*, model, input, dimensions, timeout):
        observed_timeouts.append(timeout)
        clock["now"] += 4.0 if len(observed_timeouts) == 1 else 3.0
        raise APIConnectionError(request=request)

    fake_client.embeddings.create.side_effect = fail_then_expire

    provider = OpenAIEmbeddingProvider(
        api_key="sk-test-key",
        timeout_seconds=30.0,
        max_retries=3,
        batch_size=1,
        client=fake_client,
    )

    with pytest.raises(AppError) as exc:
        provider.embed_texts(["chunk1"], timeout_seconds=5.0)

    assert exc.value.status_code == 504
    assert exc.value.code == "UPLOAD_TIMEOUT"
    # Attempt 1 gets 5s, consumes 4s; attempt 2 gets 1s, consumes 3s (deadline expired -> stop).
    assert observed_timeouts == pytest.approx([5.0, 1.0], abs=1e-6)
    assert fake_client.embeddings.create.call_count == 2


def test_factory_validates_dimension_match() -> None:
    mock_settings = Settings(embedding_provider="mock")
    assert isinstance(create_embedding_provider(mock_settings), MockEmbeddingProvider)

    bad_dims = Settings(
        embedding_provider="openai",
        openai_api_key="sk-test-key",
        openai_embedding_dimensions=768,
    )
    with pytest.raises(ValueError, match="VECTOR\\(1536\\)"):
        create_embedding_provider(bad_dims)
