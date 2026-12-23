"""Live PostgreSQL + pgvector tests for bounded ingestion, rollback cleanup, and search."""

import os
from pathlib import Path
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from sqlalchemy.orm import sessionmaker

from app.api.deps import get_storage_adapter
from app.core.config import Settings, get_settings
from app.core.exceptions import AppError
from app.core.security import create_access_token
from app.db.session import build_engine, get_db
from app.main import create_app
from app.models.chunk import DocumentChunk
from app.models.document import Document
from app.models.user import User
from app.services.ingestion_service import ingest_document
from app.storage.local import LocalStorageAdapter


def _setup_live_rag(tmp_path: Path):
    db_url = os.getenv("DATABASE_URL", "")
    if not db_url:
        pytest.skip("DATABASE_URL not set; skipping ingestion & vector search integration tests.")

    settings = Settings(
        app_env="development",
        debug=False,
        database_url=db_url,
        jwt_secret_key="rag-integration-secret-at-least-32-bytes",
        local_upload_dir=str(tmp_path),
        embedding_provider="mock",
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
    return TestClient(app), engine, session_local, storage, settings


def _make_user(session_local, settings: Settings) -> tuple[User, dict[str, str]]:
    email = f"rag_{uuid4().hex[:8]}@example.com"
    with session_local() as db:
        user = User(email=email, hashed_password="unused-in-jwt-test", is_active=True)
        db.add(user)
        db.commit()
        db.refresh(user)
    return user, {"Authorization": f"Bearer {create_access_token(user.id, settings)}"}


@pytest.mark.integration
def test_ingestion_search_ranking_min_score_and_owner_isolation(tmp_path: Path) -> None:
    client, engine, session_local, storage, settings = _setup_live_rag(tmp_path)
    user_a = user_b = None
    try:
        user_a, headers_a = _make_user(session_local, settings)
        user_b, headers_b = _make_user(session_local, settings)

        doc1_text = b"Transformer attention mechanisms revolutionize neural machine translation."
        doc2_text = b"Sourdough bread fermentation requires flour water salt and wild yeast."

        r1 = client.post(
            "/api/v1/documents",
            headers=headers_a,
            files={"file": ("transformers.txt", doc1_text, "text/plain")},
        )
        r2 = client.post(
            "/api/v1/documents",
            headers=headers_a,
            files={"file": ("baking.txt", doc2_text, "text/plain")},
        )
        assert r1.status_code == 201 and r1.json()["status"] == "ready"
        assert r2.status_code == 201 and r2.json()["status"] == "ready"
        doc1_id = r1.json()["id"]

        # Search ranks the transformer doc first with score >= min_score.
        res = client.post(
            "/api/v1/rag/search",
            headers=headers_a,
            json={"query": "transformer attention translation", "top_k": 5, "min_score": 0.25},
        )
        assert res.status_code == 200
        body = res.json()
        assert body["embedding_model"] == "mock-embedding-v1"
        assert len(body["results"]) >= 1
        assert body["results"][0]["document_id"] == doc1_id
        assert body["results"][0]["filename"] == "transformers.txt"
        assert body["results"][0]["score"] >= 0.25

        # Filtering by document_ids scopes results cleanly.
        filtered = client.post(
            "/api/v1/rag/search",
            headers=headers_a,
            json={
                "query": "transformer attention",
                "document_ids": [r2.json()["id"]],
                "min_score": 0.5,
            },
        )
        assert filtered.status_code == 200
        assert filtered.json()["results"] == []

        # Strict ownership isolation: User B gets zero results for User A's chunks.
        isolated = client.post(
            "/api/v1/rag/search",
            headers=headers_b,
            json={"query": "transformer attention translation", "top_k": 5, "min_score": -1.0},
        )
        assert isolated.status_code == 200
        assert isolated.json()["results"] == []

        # Deleting User A's document cascades and deletes document_chunks rows too.
        assert client.delete(f"/api/v1/documents/{doc1_id}", headers=headers_a).status_code == 204
        with session_local() as db:
            remaining = db.execute(
                select(DocumentChunk).where(DocumentChunk.document_id == doc1_id)
            ).all()
            assert remaining == []
    finally:
        with session_local() as db:
            ids = [u.id for u in (user_a, user_b) if u is not None]
            if ids:
                db.execute(delete(User).where(User.id.in_(ids)))
                db.commit()
        engine.dispose()


@pytest.mark.integration
def test_ingestion_failure_cleans_up_blob_and_writes_no_chunks(tmp_path: Path) -> None:
    _client, engine, session_local, storage, settings = _setup_live_rag(tmp_path)
    user = None
    try:
        user, _ = _make_user(session_local, settings)

        failing_embedder = MagicMock()
        failing_embedder.model_name = "broken-model"
        failing_embedder.dimensions = 1536
        failing_embedder.embed_texts.side_effect = AppError(
            code="AI_PROVIDER_ERROR",
            message="Upstream embedding provider returned an error.",
            status_code=502,
        )

        with session_local() as db:
            with pytest.raises(AppError) as exc_info:
                ingest_document(
                    db,
                    user_id=user.id,
                    raw_filename="paper.txt",
                    data=b"Valid text that fails during embedding.",
                    storage=storage,
                    embedding_provider=failing_embedder,
                    settings=settings,
                )
            assert exc_info.value.status_code == 502

            failed_doc = db.execute(
                select(Document).where(Document.user_id == user.id)
            ).scalar_one()
            assert failed_doc.status == "failed"
            assert failed_doc.storage_path is None
            assert failed_doc.chunk_count == 0
            chunks = db.execute(
                select(DocumentChunk).where(DocumentChunk.document_id == failed_doc.id)
            ).all()
            assert chunks == []
    finally:
        with session_local() as db:
            if user is not None:
                db.execute(delete(User).where(User.id == user.id))
                db.commit()
        engine.dispose()
