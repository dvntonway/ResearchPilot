"""Document upload validation, ownership-scoped CRUD, and cleanup contract."""

import hashlib
import logging
import re
from pathlib import PurePosixPath, PureWindowsPath
from uuid import UUID, uuid4

from fastapi import status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.models.document import ACTIVE_DOCUMENT_STATUSES, Document
from app.storage.base import StorageAdapter

logger = logging.getLogger(__name__)

# Allowlisted extensions -> canonical MIME type (PLAN.md v1 formats).
ALLOWED_FILE_TYPES: dict[str, str] = {
    ".pdf": "application/pdf",
    ".txt": "text/plain",
    ".md": "text/markdown",
}

_CONTROL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f]+")


def sanitize_filename(raw_filename: str | None, *, fallback_ext: str = ".txt") -> str:
    """Strip directory components and control chars from a client-supplied filename."""
    if not raw_filename:
        return f"document{fallback_ext}"
    # Strip both Windows and POSIX path separators regardless of host OS.
    name = PureWindowsPath(raw_filename).name
    name = PurePosixPath(name).name
    name = _CONTROL_CHARS_RE.sub("", name).strip()
    if not name or name in {".", ".."}:
        return f"document{fallback_ext}"
    if len(name) > 255:
        stem = PurePosixPath(name).stem[:240]
        suffix = PurePosixPath(name).suffix[:15]
        name = f"{stem}{suffix}"
    return name


def validate_file_content(filename: str, data: bytes) -> tuple[str, str, str]:
    """Validate uploaded extension, non-empty payload, and content signature.

    Returns ``(sanitized_filename, extension, canonical_content_type)``.
    """
    sanitized = sanitize_filename(filename)
    ext = PurePosixPath(sanitized).suffix.lower()
    if ext not in ALLOWED_FILE_TYPES:
        raise AppError(
            code="UNSUPPORTED_FILE_TYPE",
            message=f"Unsupported file type. Allowed: {', '.join(sorted(ALLOWED_FILE_TYPES))}.",
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
        )

    if len(data) == 0:
        raise AppError(
            code="EMPTY_DOCUMENT",
            message="Uploaded file is empty.",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )

    if ext == ".pdf":
        if not data.startswith(b"%PDF-"):
            raise AppError(
                code="UNSUPPORTED_FILE_TYPE",
                message="File content does not match a valid PDF header.",
                status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            )
    else:
        # Text / Markdown must be valid UTF-8 and must not contain NUL bytes.
        if b"\x00" in data:
            raise AppError(
                code="UNSUPPORTED_FILE_TYPE",
                message="Text and Markdown files must not contain binary null bytes.",
                status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            )
        try:
            data.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise AppError(
                code="UNSUPPORTED_FILE_TYPE",
                message="Text and Markdown files must be valid UTF-8.",
                status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            ) from exc

    return sanitized, ext, ALLOWED_FILE_TYPES[ext]


def compute_file_hash(data: bytes) -> str:
    """Return the lowercase SHA-256 hex digest of raw uploaded bytes."""
    return hashlib.sha256(data).hexdigest()


def build_storage_key(user_id: UUID, document_id: UUID, ext: str) -> str:
    """Build a collision-free, traversal-proof object key ``<user_id>/<document_id><ext>``."""
    return f"{user_id}/{document_id}{ext}"


def mark_document_failed(
    db: Session,
    *,
    document_id: UUID,
    user_id: UUID,
    storage: StorageAdapter,
    storage_path: str | None,
    error_message: str,
    phase: str,
) -> None:
    """Apply the PLAN.md Section 4.2 failure & cleanup contract.

    - Best-effort delete of the stored blob.
    - Retain ``storage_path`` on the ``failed`` row if blob deletion failed so
      reconciliation can retry later; set ``storage_path = None`` only once deleted.
    - If updating the DB row to ``failed`` also fails (double failure), log a
      structured ERROR with identifiers for reconciliation.
    """
    blob_deleted = storage_path is None
    if storage_path is not None:
        try:
            storage.delete(storage_path)
            blob_deleted = True
        except Exception:
            logger.exception(
                "Failed to delete blob during failure cleanup: "
                "document_id=%s user_id=%s storage_path=%s phase=%s",
                document_id,
                user_id,
                storage_path,
                phase,
            )

    try:
        doc = db.execute(
            select(Document).where(Document.id == document_id, Document.user_id == user_id)
        ).scalar_one_or_none()
        if doc is not None:
            doc.status = "failed"
            doc.error_message = error_message
            if blob_deleted:
                doc.storage_path = None
            db.commit()
    except Exception:
        db.rollback()
        logger.exception(
            "Double failure marking document failed: "
            "document_id=%s user_id=%s storage_path=%s phase=%s",
            document_id,
            user_id,
            storage_path,
            phase,
        )


def create_document(
    db: Session,
    *,
    user_id: UUID,
    raw_filename: str | None,
    data: bytes,
    storage: StorageAdapter,
) -> Document:
    """Validate, deduplicate per user, create DB row, and store the raw blob privately.

    In Milestone 4, uploaded documents finish in ``status = 'pending'``.
    Bounded synchronous extraction/chunking (Milestone 5) and embedding/vector
    indexing (Milestone 6) will advance documents to ``processing`` -> ``ready``.
    """
    # 1. Pre-storage validation (reject before touching DB or storage).
    sanitized_name, ext, content_type = validate_file_content(raw_filename or "", data)
    file_hash = compute_file_hash(data)

    # 2. Per-user active duplicate check (never global — preserves cross-user privacy).
    existing = db.execute(
        select(Document).where(
            Document.user_id == user_id,
            Document.file_hash == file_hash,
            Document.status.in_(ACTIVE_DOCUMENT_STATUSES),
        )
    ).scalar_one_or_none()
    if existing is not None:
        raise AppError(
            code="DUPLICATE_DOCUMENT",
            message="This document has already been uploaded.",
            status_code=status.HTTP_409_CONFLICT,
            details={"document_id": str(existing.id)},
        )

    # 3. Create document row in 'pending' before writing the blob.
    document_id = uuid4()
    storage_key = build_storage_key(user_id, document_id, ext)
    doc = Document(
        id=document_id,
        user_id=user_id,
        filename=sanitized_name,
        content_type=content_type,
        file_size_bytes=len(data),
        storage_backend=storage.backend_name,
        storage_path=storage_key,
        file_hash=file_hash,
        status="pending",
    )
    db.add(doc)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise AppError(
            code="DUPLICATE_DOCUMENT",
            message="This document has already been uploaded.",
            status_code=status.HTTP_409_CONFLICT,
        ) from exc

    # 4. Write raw bytes to private storage; apply failure contract on any error.
    try:
        storage.save(storage_key, data)
    except Exception as exc:
        mark_document_failed(
            db,
            document_id=document_id,
            user_id=user_id,
            storage=storage,
            storage_path=storage_key,
            error_message="Failed to store uploaded file.",
            phase="storage_save",
        )
        raise AppError(
            code="INTERNAL_SERVER_ERROR",
            message="Could not save uploaded document.",
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        ) from exc

    db.refresh(doc)
    return doc


def list_documents(
    db: Session,
    *,
    user_id: UUID,
    skip: int = 0,
    limit: int = 20,
    status_filter: str | None = None,
) -> tuple[list[Document], int]:
    """Return a paginated list of documents strictly owned by ``user_id``."""
    conditions = [Document.user_id == user_id]
    if status_filter is not None:
        conditions.append(Document.status == status_filter)

    total = db.execute(select(func.count()).select_from(Document).where(*conditions)).scalar_one()
    items = (
        db.execute(
            select(Document)
            .where(*conditions)
            .order_by(Document.created_at.desc(), Document.id.desc())
            .offset(skip)
            .limit(limit)
        )
        .scalars()
        .all()
    )
    return list(items), int(total)


def get_document(db: Session, *, user_id: UUID, document_id: UUID) -> Document:
    """Fetch a single document owned by ``user_id`` or raise ``404`` (never ``403``)."""
    doc = db.execute(
        select(Document).where(Document.id == document_id, Document.user_id == user_id)
    ).scalar_one_or_none()
    if doc is None:
        raise AppError(
            code="DOCUMENT_NOT_FOUND",
            message="The requested document could not be found.",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    return doc


def delete_document(
    db: Session,
    *,
    user_id: UUID,
    document_id: UUID,
    storage: StorageAdapter,
) -> None:
    """Delete a user's document row first, then remove its raw blob from storage."""
    doc = get_document(db, user_id=user_id, document_id=document_id)
    storage_path = doc.storage_path

    db.delete(doc)
    db.commit()

    if storage_path is not None:
        try:
            storage.delete(storage_path)
        except Exception:
            logger.exception(
                "Failed to delete blob after document DB deletion: "
                "document_id=%s user_id=%s storage_path=%s",
                document_id,
                user_id,
                storage_path,
            )
