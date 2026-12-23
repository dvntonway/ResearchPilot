"""Document API schemas (never expose internal storage_path)."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.models.document import DocumentStatus


class DocumentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    filename: str
    content_type: str
    file_size_bytes: int
    file_hash: str
    status: DocumentStatus
    error_message: str | None = None
    chunk_count: int
    embedding_model: str | None = None
    created_at: datetime
    updated_at: datetime
