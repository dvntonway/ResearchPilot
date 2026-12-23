"""PDF, TXT, and Markdown text extraction with page and character limits."""

from io import BytesIO

from fastapi import status
from pypdf import PdfReader
from pypdf.errors import PdfReadError

from app.core.exceptions import AppError
from app.processing.models import ExtractedPage


def _extract_pdf(
    data: bytes,
    *,
    max_pdf_pages: int,
    max_extracted_chars: int,
) -> list[ExtractedPage]:
    """Extract text from a PDF page by page while enforcing v1 limits."""
    try:
        reader = PdfReader(BytesIO(data))
        if reader.is_encrypted:
            raise AppError(
                code="VALIDATION_ERROR",
                message="Encrypted PDFs are not supported.",
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            )
    except AppError:
        raise
    except (PdfReadError, ValueError, OSError) as exc:
        raise AppError(
            code="UNSUPPORTED_FILE_TYPE",
            message="Could not read PDF file; it may be corrupted or invalid.",
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
        ) from exc

    page_count = len(reader.pages)
    if page_count > max_pdf_pages:
        raise AppError(
            code="LIMIT_EXCEEDED",
            message=f"PDF has {page_count} pages, exceeding the limit of {max_pdf_pages}.",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            details={"page_count": page_count, "max_pdf_pages": max_pdf_pages},
        )

    pages: list[ExtractedPage] = []
    total_chars = 0
    has_text = False

    for index, page in enumerate(reader.pages, start=1):
        try:
            page_text = page.extract_text() or ""
        except Exception as exc:
            raise AppError(
                code="VALIDATION_ERROR",
                message=f"Failed to extract text from PDF page {index}.",
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            ) from exc

        total_chars += len(page_text)
        if total_chars > max_extracted_chars:
            raise AppError(
                code="LIMIT_EXCEEDED",
                message=(
                    f"Extracted text exceeds the limit of {max_extracted_chars:,} characters."
                ),
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                details={"max_extracted_chars": max_extracted_chars},
            )

        if page_text.strip():
            has_text = True
        pages.append(ExtractedPage(page_number=index, text=page_text))

    if not has_text:
        raise AppError(
            code="EMPTY_DOCUMENT",
            message=(
                "No extractable text found; scanned PDFs without OCR are not supported in v1."
            ),
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )

    return pages


def _extract_utf8_text(data: bytes, *, max_extracted_chars: int) -> list[ExtractedPage]:
    """Decode UTF-8 TXT/Markdown bytes and enforce character and non-empty checks."""
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise AppError(
            code="UNSUPPORTED_FILE_TYPE",
            message="Text and Markdown files must be valid UTF-8.",
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
        ) from exc

    if len(text) > max_extracted_chars:
        raise AppError(
            code="LIMIT_EXCEEDED",
            message=f"Extracted text exceeds the limit of {max_extracted_chars:,} characters.",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            details={"max_extracted_chars": max_extracted_chars},
        )

    if not text.strip():
        raise AppError(
            code="EMPTY_DOCUMENT",
            message="Document contains no extractable text.",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )

    return [ExtractedPage(page_number=None, text=text)]


def extract_text(
    data: bytes,
    extension: str,
    *,
    max_pdf_pages: int = 50,
    max_extracted_chars: int = 300_000,
) -> list[ExtractedPage]:
    """Dispatch text extraction by normalized lowercase extension (``.pdf``, ``.txt``, ``.md``)."""
    ext = extension.lower()
    if ext == ".pdf":
        return _extract_pdf(
            data,
            max_pdf_pages=max_pdf_pages,
            max_extracted_chars=max_extracted_chars,
        )
    if ext in {".txt", ".md"}:
        return _extract_utf8_text(data, max_extracted_chars=max_extracted_chars)
    raise AppError(
        code="UNSUPPORTED_FILE_TYPE",
        message=f"Unsupported file extension for extraction: {ext!r}",
        status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
    )
