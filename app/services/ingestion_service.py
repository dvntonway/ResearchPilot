"""Bounded synchronous document ingestion pipeline (PLAN.md Section 9)."""

import time
from datetime import UTC, datetime
from pathlib import PurePosixPath
from uuid import UUID

from fastapi import status
from sqlalchemy.orm import Session

from app.ai.base import EmbeddingProvider
from app.core.config import Settings
from app.core.exceptions import AppError
from app.models.chunk import SCHEMA_EMBEDDING_DIMENSIONS, DocumentChunk
from app.models.document import Document
from app.processing import chunk_pages, extract_text
from app.services.document_service import create_document, mark_document_failed
from app.storage.base import StorageAdapter


def _remaining_timeout(deadline: float) -> float:
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise AppError(
            code="UPLOAD_TIMEOUT",
            message="Upload processing exceeded the configured request deadline.",
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
        )
    return remaining


def ingest_document(
    db: Session,
    *,
    user_id: UUID,
    raw_filename: str | None,
    data: bytes,
    storage: StorageAdapter,
    embedding_provider: EmbeddingProvider,
    settings: Settings,
) -> Document:
    """Validate, store, extract, clean, chunk, embed, and atomically commit a document.

    Atomic chunk persistence guarantee (PLAN.md Section 9):
    All ``document_chunks`` rows and the ``documents`` transition to
    ``status = 'ready'`` commit inside a single SQLAlchemy transaction so a
    document can never become ``ready`` with missing or partial chunks.
    """
    # 1. Validate, deduplicate per user, create row ('pending'), save raw blob.
    doc = create_document(
        db,
        user_id=user_id,
        raw_filename=raw_filename,
        data=data,
        storage=storage,
    )
    document_id = doc.id
    storage_path = doc.storage_path
    ext = PurePosixPath(doc.filename).suffix.lower()
    deadline = time.monotonic() + settings.upload_request_timeout_seconds

    try:
        # 2. Mark 'processing' before extraction/embedding begins.
        doc.status = "processing"
        doc.updated_at = datetime.now(UTC)
        db.commit()

        # 3. Extract text (enforces max_pdf_pages, max_extracted_chars, scanned PDF guard).
        _remaining_timeout(deadline)
        pages = extract_text(
            data,
            ext,
            max_pdf_pages=settings.max_pdf_pages,
            max_extracted_chars=settings.max_extracted_chars,
        )

        # 4. Clean and chunk (enforces max_chunks_per_document, preserves page_number).
        _remaining_timeout(deadline)
        chunks = chunk_pages(
            pages,
            chunk_size=settings.chunk_size,
            chunk_overlap=settings.chunk_overlap,
            max_chunks=settings.max_chunks_per_document,
        )

        # 5. Batch-embed chunks within the remaining upload deadline.
        remaining = _remaining_timeout(deadline)
        vectors = embedding_provider.embed_texts(
            [c.content for c in chunks],
            timeout_seconds=remaining,
        )
        if len(vectors) != len(chunks):
            raise AppError(
                code="AI_PROVIDER_ERROR",
                message="Embedding provider returned an unexpected number of vectors.",
                status_code=status.HTTP_502_BAD_GATEWAY,
            )
        for vec in vectors:
            if len(vec) != SCHEMA_EMBEDDING_DIMENSIONS:
                raise AppError(
                    code="AI_PROVIDER_ERROR",
                    message="Embedding vector dimension does not match schema.",
                    status_code=status.HTTP_502_BAD_GATEWAY,
                )

        # 6. Atomic single-transaction commit: insert ALL chunks + mark document 'ready'.
        _remaining_timeout(deadline)
        chunk_rows = [
            DocumentChunk(
                document_id=document_id,
                user_id=user_id,
                chunk_index=chunk.chunk_index,
                content=chunk.content,
                token_count=chunk.token_count,
                page_number=chunk.page_number,
                metadata_json=chunk.metadata,
                embedding=vector,
            )
            for chunk, vector in zip(chunks, vectors, strict=True)
        ]
        db.add_all(chunk_rows)
        doc.status = "ready"
        doc.chunk_count = len(chunk_rows)
        doc.embedding_model = embedding_provider.model_name
        doc.error_message = None
        doc.updated_at = datetime.now(UTC)
        db.commit()
        db.refresh(doc)
        return doc

    except AppError as exc:
        db.rollback()
        mark_document_failed(
            db,
            document_id=document_id,
            user_id=user_id,
            storage=storage,
            storage_path=storage_path,
            error_message=exc.message,
            phase="ingestion",
        )
        raise
    except Exception as exc:
        db.rollback()
        mark_document_failed(
            db,
            document_id=document_id,
            user_id=user_id,
            storage=storage,
            storage_path=storage_path,
            error_message="Document processing failed.",
            phase="ingestion",
        )
        raise AppError(
            code="INTERNAL_SERVER_ERROR",
            message="Document processing failed.",
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        ) from exc
