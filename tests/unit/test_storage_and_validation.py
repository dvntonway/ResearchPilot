"""Unit tests for LocalStorageAdapter, file validation, and failure cleanup contract."""

import logging
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest

from app.core.exceptions import AppError
from app.services.document_service import (
    build_storage_key,
    mark_document_failed,
    sanitize_filename,
    validate_file_content,
)
from app.storage.local import LocalStorageAdapter


def test_local_storage_save_exists_and_idempotent_delete(tmp_path: Path) -> None:
    storage = LocalStorageAdapter(tmp_path)
    key = build_storage_key(uuid4(), uuid4(), ".pdf")

    saved_key = storage.save(key, b"%PDF-1.4 sample")
    assert saved_key == key
    assert storage.exists(key) is True

    storage.delete(key)
    assert storage.exists(key) is False

    # Deleting an already-absent file must be idempotent.
    storage.delete(key)


@pytest.mark.parametrize(
    "bad_key",
    [
        "",
        "../escape.pdf",
        "subdir/../../escape.pdf",
        "/etc/passwd",
        "user\\..\\..\\secret.txt",
        "bad\x00name.txt",
    ],
)
def test_local_storage_rejects_traversal_and_unsafe_keys(tmp_path: Path, bad_key: str) -> None:
    storage = LocalStorageAdapter(tmp_path)
    with pytest.raises(ValueError):
        storage.save(bad_key, b"data")


def test_sanitize_filename_strips_paths_and_control_chars() -> None:
    assert sanitize_filename(r"C:\Users\alice\..\..\secret.pdf") == "secret.pdf"
    assert sanitize_filename("../../papers/rag\x00.md") == "rag.md"
    assert sanitize_filename("", fallback_ext=".txt") == "document.txt"


def test_validate_file_content_accepts_valid_pdf_txt_md() -> None:
    name, ext, ctype = validate_file_content("paper.PDF", b"%PDF-1.7\ncontent")
    assert (name, ext, ctype) == ("paper.PDF", ".pdf", "application/pdf")

    name, ext, ctype = validate_file_content("notes.txt", b"hello research")
    assert (name, ext, ctype) == ("notes.txt", ".txt", "text/plain")

    name, ext, ctype = validate_file_content("summary.md", b"# Heading\nbody")
    assert (name, ext, ctype) == ("summary.md", ".md", "text/markdown")


def test_validate_file_content_rejects_invalid_types_and_empty() -> None:
    with pytest.raises(AppError) as exc:
        validate_file_content("malware.exe", b"MZ...")
    assert exc.value.status_code == 415
    assert exc.value.code == "UNSUPPORTED_FILE_TYPE"

    with pytest.raises(AppError) as exc:
        validate_file_content("fake.pdf", b"not actually a pdf")
    assert exc.value.status_code == 415

    with pytest.raises(AppError) as exc:
        validate_file_content("binary.txt", b"hello\x00world")
    assert exc.value.status_code == 415

    with pytest.raises(AppError) as exc:
        validate_file_content("empty.txt", b"")
    assert exc.value.status_code == 422
    assert exc.value.code == "EMPTY_DOCUMENT"


def test_mark_document_failed_clears_storage_path_when_blob_deleted() -> None:
    doc = SimpleNamespace(status="pending", error_message=None, storage_path="u/d.pdf")
    db = MagicMock()
    db.execute.return_value.scalar_one_or_none.return_value = doc
    storage = MagicMock()

    mark_document_failed(
        db,
        document_id=uuid4(),
        user_id=uuid4(),
        storage=storage,
        storage_path="u/d.pdf",
        error_message="boom",
        phase="extraction",
    )

    storage.delete.assert_called_once_with("u/d.pdf")
    assert doc.status == "failed"
    assert doc.error_message == "boom"
    assert doc.storage_path is None
    db.commit.assert_called_once()


def test_mark_document_failed_retains_storage_path_when_blob_delete_fails(caplog) -> None:
    doc = SimpleNamespace(status="pending", error_message=None, storage_path="u/d.pdf")
    db = MagicMock()
    db.execute.return_value.scalar_one_or_none.return_value = doc
    storage = MagicMock()
    storage.delete.side_effect = OSError("disk locked")

    with caplog.at_level(logging.ERROR):
        mark_document_failed(
            db,
            document_id=uuid4(),
            user_id=uuid4(),
            storage=storage,
            storage_path="u/d.pdf",
            error_message="boom",
            phase="extraction",
        )

    assert doc.status == "failed"
    assert doc.storage_path == "u/d.pdf"  # Retained for reconciliation
    assert "Failed to delete blob during failure cleanup" in caplog.text
    db.commit.assert_called_once()


def test_mark_document_failed_logs_double_failure_and_rolls_back(caplog) -> None:
    db = MagicMock()
    db.execute.side_effect = RuntimeError("db offline")
    storage = MagicMock()

    with caplog.at_level(logging.ERROR):
        mark_document_failed(
            db,
            document_id=uuid4(),
            user_id=uuid4(),
            storage=storage,
            storage_path="u/d.pdf",
            error_message="boom",
            phase="storage_save",
        )

    db.rollback.assert_called_once()
    assert "Double failure marking document failed" in caplog.text
