"""Live PostgreSQL + pgvector integration tests for /api/v1/rag/ask & citation resolution."""

import os
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from sqlalchemy.orm import sessionmaker

from app.api.deps import get_storage_adapter
from app.core.config import Settings, get_settings
from app.core.security import create_access_token
from app.db.session import build_engine, get_db
from app.main import create_app
from app.models.chunk import DocumentChunk
from app.models.document import Document
from app.models.user import User
from app.services.rag_service import EMPTY_RETRIEVAL_ANSWER, make_excerpt
from app.storage.local import LocalStorageAdapter


def _setup_live_qa(tmp_path: Path):
    db_url = os.getenv("DATABASE_URL", "")
    if not db_url:
        pytest.skip("DATABASE_URL not set; skipping RAG Q&A integration tests.")

    settings = Settings(
        app_env="development",
        debug=False,
        database_url=db_url,
        jwt_secret_key="qa-integration-secret-at-least-32-bytes!",
        local_upload_dir=str(tmp_path),
        embedding_provider="mock",
        llm_provider="mock",
        rate_limit_enabled=False,
    )
    engine = build_engine(db_url)
    session_local = sessionmaker(bind=engine, autocommit=False, autoflush=False, future=True)
    storage = LocalStorageAdapter(tmp_path)

    def override_get_db():
        db = session_local()
        try:
            yield db
        finally:
            db.close()

    app = create_app(settings=settings)
    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_storage_adapter] = lambda: storage
    return TestClient(app), engine, session_local, settings


def _make_user(session_local, settings: Settings) -> tuple[User, dict[str, str]]:
    email = f"qa_{uuid4().hex[:8]}@example.com"
    with session_local() as db:
        user = User(email=email, hashed_password="unused-in-jwt-test", is_active=True)
        db.add(user)
        db.commit()
        db.refresh(user)
    return user, {"Authorization": f"Bearer {create_access_token(user.id, settings)}"}


@pytest.mark.integration
def test_rag_ask_citations_resolve_to_owned_retrieved_chunks(tmp_path: Path) -> None:
    client, engine, session_local, settings = _setup_live_qa(tmp_path)
    user_a = user_b = None
    try:
        user_a, headers_a = _make_user(session_local, settings)
        user_b, headers_b = _make_user(session_local, settings)

        # Upload User A's research note.
        up_a = client.post(
            "/api/v1/documents",
            headers=headers_a,
            files={
                "file": (
                    "attention_notes.md",
                    b"# Transformers\nSelf-attention connects all positions "
                    b"with constant path length.",
                    "text/markdown",
                )
            },
        )
        assert up_a.status_code == 201
        doc_a_id = up_a.json()["id"]

        # Upload User B's unrelated document.
        up_b = client.post(
            "/api/v1/documents",
            headers=headers_b,
            files={"file": ("cooking.txt", b"Pasta requires boiling salted water.", "text/plain")},
        )
        assert up_b.status_code == 201

        # User A asks a grounded question.
        ask_resp = client.post(
            "/api/v1/rag/ask",
            headers=headers_a,
            json={
                "question": "How does self-attention connect positions in transformers?",
                "top_k": 5,
                "min_score": 0.1,
            },
        )
        assert ask_resp.status_code == 200
        body = ask_resp.json()
        assert body["model_used"] == "mock-llm-v1"
        assert "[Source 1]" in body["answer"]
        assert len(body["citations"]) >= 1

        # Citation integrity: every citation MUST resolve to a real DB chunk owned by user_a.
        with session_local() as db:
            for idx, cit in enumerate(body["citations"], start=1):
                assert cit["source_number"] == idx
                row = db.execute(
                    select(DocumentChunk, Document)
                    .join(Document, Document.id == DocumentChunk.document_id)
                    .where(DocumentChunk.id == UUID(cit["chunk_id"]))
                ).one()
                chunk, doc = row
                assert chunk.user_id == user_a.id
                assert doc.user_id == user_a.id
                assert str(doc.id) == cit["document_id"] == doc_a_id
                assert doc.filename == cit["filename"] == "attention_notes.md"
                assert chunk.chunk_index == cit["chunk_index"]
                assert chunk.page_number == cit["page_number"]
                assert make_excerpt(chunk.content) == cit["excerpt"]

        # Empty-retrieval guard when nothing passes min_score.
        empty_resp = client.post(
            "/api/v1/rag/ask",
            headers=headers_a,
            json={"question": "quantum chromodynamics lattice", "min_score": 0.99},
        )
        assert empty_resp.status_code == 200
        assert empty_resp.json()["answer"] == EMPTY_RETRIEVAL_ANSWER
        assert empty_resp.json()["citations"] == []

        # User B asking about User A's topic never receives User A's chunks.
        isolated_resp = client.post(
            "/api/v1/rag/ask",
            headers=headers_b,
            json={"question": "self-attention transformers positions", "min_score": 0.25},
        )
        assert isolated_resp.status_code == 200
        for cit in isolated_resp.json()["citations"]:
            assert cit["document_id"] != doc_a_id
    finally:
        with session_local() as db:
            ids = [u.id for u in (user_a, user_b) if u is not None]
            if ids:
                db.execute(delete(User).where(User.id.in_(ids)))
                db.commit()
        engine.dispose()
