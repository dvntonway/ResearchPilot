"""Live PostgreSQL integration tests for documents CRUD, ownership, dedup, and cleanup."""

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
from app.models.document import Document
from app.models.user import User
from app.services.document_service import create_document
from app.storage.local import LocalStorageAdapter


def _setup_live_env(tmp_path: Path):
    db_url = os.getenv("DATABASE_URL", "")
    if not db_url:
        pytest.skip("DATABASE_URL not set; skipping documents PostgreSQL integration tests.")

    settings = Settings(
        app_env="development",
        debug=False,
        database_url=db_url,
        jwt_secret_key="integration-test-secret-at-least-32-bytes",
        local_upload_dir=str(tmp_path),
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


def _create_user_and_headers(session_local, settings: Settings) -> tuple[User, dict[str, str]]:
    email = f"doc_{uuid4().hex[:8]}@example.com"
    with session_local() as db:
        user = User(email=email, hashed_password="unused-in-jwt-test", is_active=True)
        db.add(user)
        db.commit()
        db.refresh(user)
    token = create_access_token(user.id, settings)
    return user, {"Authorization": f"Bearer {token}"}


@pytest.mark.integration
def test_documents_crud_ownership_isolation_and_per_user_dedup(tmp_path: Path) -> None:
    client, engine, session_local, storage, settings = _setup_live_env(tmp_path)
    user_a = user_b = None
    try:
        user_a, headers_a = _create_user_and_headers(session_local, settings)
        user_b, headers_b = _create_user_and_headers(session_local, settings)

        pdf_bytes = b"hello research pilot notes about retrieval augmented generation"

        # User A uploads TXT -> 201 ready (ingested synchronously via MockEmbeddingProvider)
        r_a = client.post(
            "/api/v1/documents",
            headers=headers_a,
            files={"file": ("paper.txt", pdf_bytes, "text/plain")},
        )
        assert r_a.status_code == 201
        doc_a_id = r_a.json()["id"]
        assert r_a.json()["status"] == "ready"
        assert r_a.json()["chunk_count"] >= 1
        assert r_a.json()["embedding_model"] == "mock-embedding-v1"
        assert "storage_path" not in r_a.json()

        # Verify file actually exists on disk under <user_a.id>/<doc_a_id>.txt
        assert storage.exists(f"{user_a.id}/{doc_a_id}.txt") is True

        # User A re-uploading identical bytes -> 409 with existing document_id
        r_dup = client.post(
            "/api/v1/documents",
            headers=headers_a,
            files={"file": ("paper_copy.txt", pdf_bytes, "text/plain")},
        )
        assert r_dup.status_code == 409
        assert r_dup.json()["error"]["code"] == "DUPLICATE_DOCUMENT"
        assert r_dup.json()["error"]["details"] == {"document_id": doc_a_id}

        # User B uploading identical bytes MUST succeed (per-user dedup, no privacy leak)
        r_b = client.post(
            "/api/v1/documents",
            headers=headers_b,
            files={"file": ("same.txt", pdf_bytes, "text/plain")},
        )
        assert r_b.status_code == 201
        doc_b_id = r_b.json()["id"]
        assert doc_b_id != doc_a_id

        # Strict ownership isolation: User B gets 404 on User A's document
        assert client.get(f"/api/v1/documents/{doc_a_id}", headers=headers_b).status_code == 404
        assert client.delete(f"/api/v1/documents/{doc_a_id}", headers=headers_b).status_code == 404

        # List returns only the authenticated user's own documents
        list_a = client.get("/api/v1/documents?skip=0&limit=10", headers=headers_a).json()
        assert list_a["total"] == 1
        assert list_a["items"][0]["id"] == doc_a_id

        list_b = client.get("/api/v1/documents?skip=0&limit=10", headers=headers_b).json()
        assert list_b["total"] == 1
        assert list_b["items"][0]["id"] == doc_b_id

        # User A deletes own document -> DB row and blob both removed
        assert client.delete(f"/api/v1/documents/{doc_a_id}", headers=headers_a).status_code == 204
        assert storage.exists(f"{user_a.id}/{doc_a_id}.txt") is False
        assert client.get(f"/api/v1/documents/{doc_a_id}", headers=headers_a).status_code == 404
    finally:
        with session_local() as db:
            ids = [u.id for u in (user_a, user_b) if u is not None]
            if ids:
                db.execute(delete(User).where(User.id.in_(ids)))
                db.commit()
        engine.dispose()


@pytest.mark.integration
def test_retry_after_failed_upload_is_allowed(tmp_path: Path) -> None:
    client, engine, session_local, storage, settings = _setup_live_env(tmp_path)
    user = None
    try:
        user, headers = _create_user_and_headers(session_local, settings)
        content = b"# Draft notes\nretry test"

        # Force storage.save failure -> row marked 'failed', blob cleaned up
        failing_storage = MagicMock()
        failing_storage.backend_name = "local"
        failing_storage.save.side_effect = OSError("disk full")

        with session_local() as db:
            with pytest.raises(AppError) as exc_info:
                create_document(
                    db,
                    user_id=user.id,
                    raw_filename="notes.md",
                    data=content,
                    storage=failing_storage,
                )
            assert exc_info.value.status_code == 500
            failed_doc = db.execute(
                select(Document).where(Document.user_id == user.id)
            ).scalar_one()
            assert failed_doc.status == "failed"
            assert failed_doc.storage_path is None

        # Retry uploading the exact same bytes -> MUST succeed (201)
        retry = client.post(
            "/api/v1/documents",
            headers=headers,
            files={"file": ("notes.md", content, "text/markdown")},
        )
        assert retry.status_code == 201
        assert retry.json()["status"] == "ready"
    finally:
        with session_local() as db:
            if user is not None:
                db.execute(delete(User).where(User.id == user.id))
                db.commit()
        engine.dispose()
