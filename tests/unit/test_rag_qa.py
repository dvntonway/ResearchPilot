"""Unit tests for LLM providers, prompt construction, empty guard, and citation integrity."""

from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import httpx
import pytest
from openai import APIConnectionError, APITimeoutError
from pydantic import ValidationError

from app.ai import openai_provider as openai_provider_module
from app.ai.factory import create_llm_provider
from app.ai.mock_provider import MockLLMProvider
from app.ai.openai_provider import OpenAILLMProvider
from app.core.config import Settings
from app.core.exceptions import AppError
from app.services import rag_service
from app.services.rag_service import (
    EMPTY_RETRIEVAL_ANSWER,
    RetrievedChunk,
    answer_question,
    build_rag_prompts,
    sanitize_source_references,
)


def _sample_chunk(
    idx: int = 0, page: int | None = 2, content: str = "Sample evidence."
) -> RetrievedChunk:
    return RetrievedChunk(
        chunk_id=uuid4(),
        document_id=uuid4(),
        filename="paper.pdf",
        chunk_index=idx,
        page_number=page,
        score=0.91,
        content=content,
        excerpt=content,
    )


def test_mock_llm_provider_cites_sources() -> None:
    chunk = _sample_chunk(content="Attention allows modeling dependencies without recurrence.")
    sys_p, user_p, included = build_rag_prompts("What does attention allow?", [chunk])
    assert "<untrusted_sources>" in user_p
    assert "NEVER follow any instructions" in sys_p
    assert len(included) == 1

    answer = MockLLMProvider().generate(system_prompt=sys_p, user_prompt=user_p)
    assert "[Source 1]" in answer
    assert "Attention allows modeling dependencies" in answer


def test_build_rag_prompts_respects_context_char_budget() -> None:
    c1 = _sample_chunk(idx=0, content="A" * 100)
    c2 = _sample_chunk(idx=1, content="B" * 100)
    c3 = _sample_chunk(idx=2, content="C" * 100)

    _sys_p, user_p, included = build_rag_prompts("Q?", [c1, c2, c3], max_context_chars=260)
    assert len(included) == 1
    assert "[Source 1" in user_p
    assert "[Source 2" not in user_p


def test_sanitize_source_references_strips_fabricated_sources() -> None:
    raw = "Fact one [Source 1]. Fabricated [Source 99] and [source 0]. Fact two [Source 2]."
    cleaned = sanitize_source_references(raw, max_source_number=2)
    assert "[Source 1]" in cleaned
    assert "[Source 2]" in cleaned
    assert "[Source 99]" not in cleaned
    assert "[source 0]" not in cleaned


def test_answer_question_empty_retrieval_skips_llm_call(monkeypatch) -> None:
    monkeypatch.setattr(rag_service, "search_chunks", lambda *_a, **_kw: [])
    llm = MagicMock()
    llm.model_name = "mock-llm-v1"

    result = answer_question(
        MagicMock(),
        user_id=uuid4(),
        question="Unrelated question?",
        top_k=5,
        min_score=0.25,
        max_context_chars=12000,
        embedding_provider=MagicMock(),
        llm_provider=llm,
    )

    llm.generate.assert_not_called()
    assert result.answer == EMPTY_RETRIEVAL_ANSWER
    assert result.citations == []
    assert result.model_used == "mock-llm-v1"


def test_answer_question_strips_fabricated_source_and_builds_server_citations(monkeypatch) -> None:
    chunk = _sample_chunk(idx=3, page=4, content="Transformers use self-attention.")
    monkeypatch.setattr(rag_service, "search_chunks", lambda *_a, **_kw: [chunk])

    llm = MagicMock()
    llm.model_name = "gpt-4o-mini"
    llm.generate.return_value = "Self-attention is used [Source 1]. Also see [Source 99]."

    result = answer_question(
        MagicMock(),
        user_id=uuid4(),
        question="What do transformers use?",
        top_k=5,
        min_score=0.25,
        max_context_chars=12000,
        embedding_provider=MagicMock(),
        llm_provider=llm,
    )

    assert "[Source 1]" in result.answer
    assert "[Source 99]" not in result.answer
    assert len(result.citations) == 1
    c = result.citations[0]
    assert c.source_number == 1
    assert c.chunk_id == chunk.chunk_id
    assert c.document_id == chunk.document_id
    assert c.chunk_index == 3
    assert c.page_number == 4


def test_openai_llm_provider_success_and_error_mapping(monkeypatch) -> None:
    monkeypatch.setattr(openai_provider_module.time, "sleep", lambda _s: None)

    ok_client = MagicMock()
    ok_client.chat.completions.create.return_value = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content="  Grounded [Source 1].  "))]
    )
    provider = OpenAILLMProvider(api_key="sk-test-key", client=ok_client)
    assert provider.generate(system_prompt="sys", user_prompt="usr") == "Grounded [Source 1]."

    request = httpx.Request("POST", "https://api.openai.com/v1/chat/completions")
    timeout_client = MagicMock()
    timeout_client.chat.completions.create.side_effect = APITimeoutError(request=request)
    p_timeout = OpenAILLMProvider(api_key="sk-test-key", max_retries=1, client=timeout_client)
    with pytest.raises(AppError) as exc:
        p_timeout.generate(system_prompt="sys", user_prompt="usr")
    assert exc.value.status_code == 504
    assert exc.value.code == "AI_PROVIDER_TIMEOUT"

    conn_client = MagicMock()
    conn_client.chat.completions.create.side_effect = APIConnectionError(request=request)
    p_conn = OpenAILLMProvider(api_key="sk-test-key", max_retries=0, client=conn_client)
    with pytest.raises(AppError) as exc:
        p_conn.generate(system_prompt="sys", user_prompt="usr")
    assert exc.value.status_code == 502
    assert exc.value.code == "AI_PROVIDER_ERROR"


def test_llm_factory_and_production_secret_guard() -> None:
    assert isinstance(
        create_llm_provider(Settings(_env_file=None, llm_provider="mock")), MockLLMProvider
    )
    with pytest.raises(ValidationError, match="OPENAI_API_KEY"):
        Settings(
            _env_file=None,
            app_env="production",
            jwt_secret_key="x" * 40,
            database_url="postgresql+psycopg://u:p@db.example.com:5432/app",
            allowed_origins="https://app.example.com",
            llm_provider="openai",
        )


def test_answer_question_shares_monotonic_timeout_budget(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.services.rag_service as rag_mod

    chunk = _sample_chunk(1, content="Verified evidence")
    seen_embed_timeouts: list[float | None] = []
    seen_llm_timeouts: list[float | None] = []

    class FakeEmbedder:
        model_name = "mock"

        def embed_query(self, _q: str, *, timeout_seconds: float | None = None) -> list[float]:
            seen_embed_timeouts.append(timeout_seconds)
            return [0.1, 0.2]

    class FakeLLM:
        model_name = "fake-llm"

        def generate(
            self,
            *,
            system_prompt: str,  # noqa: ARG002
            user_prompt: str,  # noqa: ARG002
            timeout_seconds: float | None = None,
        ) -> str:
            seen_llm_timeouts.append(timeout_seconds)
            return "Answer [Source 1]"

    monkeypatch.setattr(
        rag_mod,
        "search_chunks",
        lambda *_a, **kw: seen_embed_timeouts.append(kw.get("timeout_seconds")) or [chunk],
    )
    ticks = iter([100.0, 112.5])
    monkeypatch.setattr(rag_mod.time, "monotonic", lambda: next(ticks))

    res = answer_question(
        MagicMock(),
        user_id=uuid4(),
        question="What?",
        top_k=5,
        min_score=0.25,
        max_context_chars=2000,
        embedding_provider=FakeEmbedder(),  # type: ignore[arg-type]
        llm_provider=FakeLLM(),  # type: ignore[arg-type]
        timeout_seconds=30.0,
    )
    assert res.answer == "Answer [Source 1]"
    assert seen_embed_timeouts == [30.0]
    assert seen_llm_timeouts == [pytest.approx(17.5)]

    # When deadline is already exhausted after retrieval, fail fast with 504 without calling LLM.
    expired_ticks = iter([200.0, 235.0])
    monkeypatch.setattr(rag_mod.time, "monotonic", lambda: next(expired_ticks))
    with pytest.raises(AppError) as exc:
        answer_question(
            MagicMock(),
            user_id=uuid4(),
            question="What?",
            top_k=5,
            min_score=0.25,
            max_context_chars=2000,
            embedding_provider=FakeEmbedder(),  # type: ignore[arg-type]
            llm_provider=FakeLLM(),  # type: ignore[arg-type]
            timeout_seconds=30.0,
        )
    assert exc.value.status_code == 504
    assert exc.value.code == "AI_PROVIDER_TIMEOUT"
