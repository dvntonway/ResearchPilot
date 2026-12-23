"""Document upload and ownership-scoped management endpoints."""

from uuid import UUID

from fastapi import APIRouter, Depends, File, Query, UploadFile, status
from sqlalchemy.orm import Session

from app.ai.base import EmbeddingProvider
from app.api.deps import get_current_user, get_embedding_provider, get_storage_adapter
from app.core.config import Settings, get_settings
from app.core.exceptions import AppError
from app.db.session import get_db
from app.models.document import DocumentStatus
from app.models.user import User
from app.schemas.common import PaginatedResponse
from app.schemas.document import DocumentResponse
from app.services.document_service import (
    delete_document,
    get_document,
    list_documents,
)
from app.services.ingestion_service import ingest_document
from app.storage.base import StorageAdapter

router = APIRouter(prefix="/documents", tags=["documents"])

_READ_CHUNK_SIZE = 64 * 1024  # 64 KiB streaming read chunks


async def _read_upload_bounded(file: UploadFile, max_bytes: int) -> bytes:
    """Stream an upload in fixed chunks and abort immediately if ``max_bytes`` is exceeded."""
    buffer = bytearray()
    while True:
        chunk = await file.read(_READ_CHUNK_SIZE)
        if not chunk:
            break
        buffer.extend(chunk)
        if len(buffer) > max_bytes:
            raise AppError(
                code="FILE_TOO_LARGE",
                message=f"File exceeds maximum allowed size of {max_bytes // (1024 * 1024)} MB.",
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            )
    return bytes(buffer)


@router.post("", response_model=DocumentResponse, status_code=status.HTTP_201_CREATED)
async def upload_document(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    storage: StorageAdapter = Depends(get_storage_adapter),
    embedding_provider: EmbeddingProvider = Depends(get_embedding_provider),
    settings: Settings = Depends(get_settings),
) -> DocumentResponse:
    """Upload and synchronously ingest a research document (PDF, TXT, or Markdown)."""
    max_bytes = settings.max_upload_size_mb * 1024 * 1024
    try:
        data = await _read_upload_bounded(file, max_bytes)
    finally:
        await file.close()

    doc = ingest_document(
        db,
        user_id=current_user.id,
        raw_filename=file.filename,
        data=data,
        storage=storage,
        embedding_provider=embedding_provider,
        settings=settings,
    )
    return DocumentResponse.model_validate(doc)


@router.get("", response_model=PaginatedResponse[DocumentResponse], status_code=status.HTTP_200_OK)
def get_documents(
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
    status_filter: DocumentStatus | None = Query(default=None, alias="status"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PaginatedResponse[DocumentResponse]:
    """List documents owned by the authenticated user with offset pagination."""
    items, total = list_documents(
        db,
        user_id=current_user.id,
        skip=skip,
        limit=limit,
        status_filter=status_filter,
    )
    return PaginatedResponse(
        items=[DocumentResponse.model_validate(doc) for doc in items],
        total=total,
        skip=skip,
        limit=limit,
    )


@router.get("/{document_id}", response_model=DocumentResponse, status_code=status.HTTP_200_OK)
def get_document_by_id(
    document_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DocumentResponse:
    """Return metadata for a single document owned by the authenticated user."""
    doc = get_document(db, user_id=current_user.id, document_id=document_id)
    return DocumentResponse.model_validate(doc)


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document_by_id(
    document_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    storage: StorageAdapter = Depends(get_storage_adapter),
) -> None:
    """Delete a document owned by the authenticated user and its stored blob."""
    delete_document(
        db,
        user_id=current_user.id,
        document_id=document_id,
        storage=storage,
    )
