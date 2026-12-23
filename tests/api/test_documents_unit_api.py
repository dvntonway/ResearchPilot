"""Database-independent API tests for /api/v1/documents contracts."""

from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

from fastapi.testclient import TestClient

from app.api.deps import get_current_user, get_storage_adapter
from app.api.v1 import documents as documents_router_module
from app.api.v1 import rag as rag_router_module
from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.main import create_app


def _make_db_free_doc_client(
    *,
    max_upload_size_mb: int = 1,
    authenticated: bool = True,
    rag_search_limit: str = "30/minute",
    rag_ask_limit: str = "20/minute",
):
    user = SimpleNamespace(id=uuid4(), email="alice@example.com", is_active=True)
    settings = Settings(
        app_env="development",
        debug=False,
        jwt_secret_key="doc-unit-test-secret-at-least-32-bytes!",
        max_upload_size_mb=max_upload_size_mb,
        rate_limit_enabled=True,
        rag_rate_limit_search=rag_search_limit,
        rag_rate_limit_ask=rag_ask_limit,
    )
    app = create_app(settings=settings)
    app.dependency_overrides[get_db] = lambda: MagicMock()
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_storage_adapter] = lambda: MagicMock()
    if authenticated:
        app.dependency_overrides[get_current_user] = lambda: user
    return TestClient(app), user


def test_documents_endpoints_require_authentication() -> None:
    client, _ = _make_db_free_doc_client(authenticated=False)
    assert client.get("/api/v1/documents").status_code == 401
    assert client.get(f"/api/v1/documents/{uuid4()}").status_code == 401
    assert client.delete(f"/api/v1/documents/{uuid4()}").status_code == 401
    resp = client.post(
        "/api/v1/documents",
        files={"file": ("notes.txt", b"hello", "text/plain")},
    )
    assert resp.status_code == 401


def test_upload_rejects_oversized_file_with_413() -> None:
    client, _ = _make_db_free_doc_client(max_upload_size_mb=1)
    oversized = b"a" * (1024 * 1024 + 1)
    resp = client.post(
        "/api/v1/documents",
        files={"file": ("huge.txt", oversized, "text/plain")},
    )
    assert resp.status_code == 413
    assert resp.json()["error"]["code"] == "FILE_TOO_LARGE"


def test_upload_response_never_exposes_storage_path(monkeypatch) -> None:
    now = datetime.now(UTC)
    fake_doc = SimpleNamespace(
        id=uuid4(),
        filename="notes.txt",
        content_type="text/plain",
        file_size_bytes=5,
        file_hash="a" * 64,
        status="pending",
        error_message=None,
        chunk_count=0,
        embedding_model=None,
        storage_path="internal/secret/path.txt",
        created_at=now,
        updated_at=now,
    )
    monkeypatch.setattr(documents_router_module, "ingest_document", lambda *_a, **_kw: fake_doc)

    client, _ = _make_db_free_doc_client()
    resp = client.post(
        "/api/v1/documents",
        files={"file": ("notes.txt", b"hello", "text/plain")},
    )
    assert resp.status_code == 201
    body = resp.json()
    assert "storage_path" not in body
    assert "internal/secret/path.txt" not in resp.text


def test_list_documents_enforces_pagination_bounds() -> None:
    client, _ = _make_db_free_doc_client()
    assert client.get("/api/v1/documents?limit=101").status_code == 422
    assert client.get("/api/v1/documents?limit=0").status_code == 422
    assert client.get("/api/v1/documents?skip=-1").status_code == 422


def test_rag_search_requires_auth_and_validates_bounds() -> None:
    unauth_client, _ = _make_db_free_doc_client(authenticated=False)
    assert (
        unauth_client.post("/api/v1/rag/search", json={"query": "transformers"}).status_code == 401
    )

    client, _ = _make_db_free_doc_client(authenticated=True)
    assert client.post("/api/v1/rag/search", json={"query": ""}).status_code == 422
    assert client.post("/api/v1/rag/search", json={"query": "x" * 2001}).status_code == 422
    assert client.post("/api/v1/rag/search", json={"query": "ok", "top_k": 21}).status_code == 422
    assert (
        client.post("/api/v1/rag/search", json={"query": "ok", "min_score": 1.5}).status_code == 422
    )


def test_rag_ask_requires_auth_and_validates_bounds() -> None:
    unauth_client, _ = _make_db_free_doc_client(authenticated=False)
    assert (
        unauth_client.post("/api/v1/rag/ask", json={"question": "What is RAG?"}).status_code == 401
    )

    client, _ = _make_db_free_doc_client(authenticated=True)
    assert client.post("/api/v1/rag/ask", json={"question": ""}).status_code == 422
    assert client.post("/api/v1/rag/ask", json={"question": "x" * 2001}).status_code == 422
    assert client.post("/api/v1/rag/ask", json={"question": "ok?", "top_k": 21}).status_code == 422
    assert (
        client.post("/api/v1/rag/ask", json={"question": "ok?", "min_score": -1.5}).status_code
        == 422
    )


def test_rag_search_and_ask_rate_limits_return_unified_429(monkeypatch) -> None:
    monkeypatch.setattr(rag_router_module, "search_chunks", lambda *_a, **_kw: [])
    monkeypatch.setattr(
        rag_router_module,
        "answer_question",
        lambda *_a, **_kw: SimpleNamespace(answer="none", citations=[], model_used="mock-llm-v1"),
    )

    client, _ = _make_db_free_doc_client(rag_search_limit="2/minute", rag_ask_limit="2/minute")

    s1 = client.post("/api/v1/rag/search", json={"query": "q1"})
    s2 = client.post("/api/v1/rag/search", json={"query": "q2"})
    s3 = client.post("/api/v1/rag/search", json={"query": "q3"})
    assert s1.status_code == 200
    assert s2.status_code == 200
    assert s3.status_code == 429
    assert s3.json()["error"]["code"] == "RATE_LIMIT_EXCEEDED"

    a1 = client.post("/api/v1/rag/ask", json={"question": "q1?"})
    a2 = client.post("/api/v1/rag/ask", json={"question": "q2?"})
    a3 = client.post("/api/v1/rag/ask", json={"question": "q3?"})
    assert a1.status_code == 200
    assert a2.status_code == 200
    assert a3.status_code == 429
    assert a3.json()["error"]["code"] == "RATE_LIMIT_EXCEEDED"
