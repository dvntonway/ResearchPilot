"""Unit tests for document extraction, text cleaning, and overlapping chunking."""

from io import BytesIO
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from pypdf import PdfWriter

from app.core.exceptions import AppError
from app.processing import (
    ExtractedPage,
    chunk_pages,
    clean_text,
    estimate_token_count,
    extract_text,
)
from app.processing import extractors as extractors_module


def _make_blank_pdf_bytes(num_pages: int = 1) -> bytes:
    """Create a valid PDF with ``num_pages`` blank pages (simulates scanned/image-only PDF)."""
    writer = PdfWriter()
    for _ in range(num_pages):
        writer.add_blank_page(width=200, height=200)
    buf = BytesIO()
    writer.write(buf)
    return buf.getvalue()


# --- Cleaner tests ---


def test_clean_text_removes_null_bytes_normalizes_unicode_and_keeps_paragraphs() -> None:
    raw = "Intro\x00 line\r\n   with\t\tspaces.\x07\r\n\r\n\r\nSecond\u00a0paragraph   here.   "
    cleaned = clean_text(raw)
    assert "\x00" not in cleaned
    assert "\x07" not in cleaned
    assert "\r" not in cleaned
    assert cleaned == "Intro line\nwith spaces.\n\nSecond paragraph here."


def test_clean_text_normalizes_nfkc_ligatures() -> None:
    assert clean_text("ef\ufb01cient \ufb02ow") == "efficient flow"


def test_clean_text_empty_and_whitespace() -> None:
    assert clean_text("") == ""
    assert clean_text("   \n\t\x00  ") == ""


# --- Extractor tests ---


def test_extract_txt_and_md_preserve_none_page_number() -> None:
    pages = extract_text(b"Hello research notes.", ".txt")
    assert len(pages) == 1
    assert pages[0].page_number is None
    assert pages[0].text == "Hello research notes."

    md_pages = extract_text(b"# Title\nBody", ".md")
    assert md_pages[0].page_number is None
    assert "# Title" in md_pages[0].text


def test_extract_utf8_rejects_empty_invalid_and_oversized() -> None:
    with pytest.raises(AppError) as exc:
        extract_text(b"   \n  ", ".txt")
    assert exc.value.status_code == 422
    assert exc.value.code == "EMPTY_DOCUMENT"

    with pytest.raises(AppError) as exc:
        extract_text(b"\xff\xfe\x00", ".txt")
    assert exc.value.status_code == 415
    assert exc.value.code == "UNSUPPORTED_FILE_TYPE"

    with pytest.raises(AppError) as exc:
        extract_text(b"a" * 50, ".md", max_extracted_chars=20)
    assert exc.value.status_code == 422
    assert exc.value.code == "LIMIT_EXCEEDED"


def test_extract_unsupported_extension_raises_415() -> None:
    with pytest.raises(AppError) as exc:
        extract_text(b"data", ".docx")
    assert exc.value.status_code == 415
    assert exc.value.code == "UNSUPPORTED_FILE_TYPE"


def test_extract_pdf_scanned_blank_pdf_fails_with_empty_document() -> None:
    blank_pdf = _make_blank_pdf_bytes(num_pages=2)
    with pytest.raises(AppError) as exc:
        extract_text(blank_pdf, ".pdf")
    assert exc.value.status_code == 422
    assert exc.value.code == "EMPTY_DOCUMENT"
    assert "scanned PDFs" in exc.value.message


def test_extract_pdf_exceeds_page_limit() -> None:
    three_page_pdf = _make_blank_pdf_bytes(num_pages=3)
    with pytest.raises(AppError) as exc:
        extract_text(three_page_pdf, ".pdf", max_pdf_pages=2)
    assert exc.value.status_code == 422
    assert exc.value.code == "LIMIT_EXCEEDED"
    assert exc.value.details == {"page_count": 3, "max_pdf_pages": 2}


def test_extract_pdf_corrupted_bytes_raises_415() -> None:
    with pytest.raises(AppError) as exc:
        extract_text(b"%PDF-corrupt-garbage", ".pdf")
    assert exc.value.status_code == 415
    assert exc.value.code == "UNSUPPORTED_FILE_TYPE"


def test_extract_pdf_encrypted_raises_422(monkeypatch) -> None:
    fake_reader = SimpleNamespace(is_encrypted=True, pages=[])
    monkeypatch.setattr(extractors_module, "PdfReader", lambda *_a, **_kw: fake_reader)
    with pytest.raises(AppError) as exc:
        extract_text(b"%PDF-1.7", ".pdf")
    assert exc.value.status_code == 422
    assert "Encrypted" in exc.value.message


def test_extract_pdf_preserves_page_numbers_and_enforces_char_limit(monkeypatch) -> None:
    p1 = MagicMock()
    p1.extract_text.return_value = "First page text."
    p2 = MagicMock()
    p2.extract_text.return_value = "Second page text."
    fake_reader = SimpleNamespace(is_encrypted=False, pages=[p1, p2])
    monkeypatch.setattr(extractors_module, "PdfReader", lambda *_a, **_kw: fake_reader)

    pages = extract_text(b"%PDF-1.7", ".pdf", max_pdf_pages=10, max_extracted_chars=100)
    assert [p.page_number for p in pages] == [1, 2]
    assert pages[0].text == "First page text."
    assert pages[1].text == "Second page text."

    with pytest.raises(AppError) as exc:
        extract_text(b"%PDF-1.7", ".pdf", max_pdf_pages=10, max_extracted_chars=20)
    assert exc.value.status_code == 422
    assert exc.value.code == "LIMIT_EXCEEDED"


# --- Chunker tests ---


def test_estimate_token_count() -> None:
    assert estimate_token_count("") == 0
    assert estimate_token_count("hi") == 1
    assert estimate_token_count("a" * 400) == 100


def test_chunk_pages_preserves_page_numbers_sequential_index_and_offsets() -> None:
    pages = [
        ExtractedPage(page_number=1, text="Page one alpha. " * 20),
        ExtractedPage(page_number=2, text="   \n\x00  "),  # Blank after clean -> skipped
        ExtractedPage(page_number=3, text="Page three beta. " * 20),
    ]
    chunks = chunk_pages(pages, chunk_size=120, chunk_overlap=25, max_chunks=50)

    assert len(chunks) > 2
    assert [c.chunk_index for c in chunks] == list(range(len(chunks)))
    page_numbers = {c.page_number for c in chunks}
    assert page_numbers == {1, 3}
    for c in chunks:
        assert "\x00" not in c.content
        assert c.token_count >= 1
        assert 0 <= c.metadata["char_start"] < c.metadata["char_end"]


def test_chunk_pages_overlap_and_unbroken_string_forward_progress() -> None:
    # Unbroken string with no spaces must never infinite-loop.
    long_token = "X" * 250
    chunks = chunk_pages(
        [ExtractedPage(page_number=1, text=long_token)],
        chunk_size=100,
        chunk_overlap=20,
        max_chunks=20,
    )
    assert len(chunks) >= 3
    # End of chunk 0 overlaps start of chunk 1.
    assert chunks[0].content[-20:] == chunks[1].content[:20]


def test_chunk_pages_enforces_max_chunks_and_empty_guard() -> None:
    with pytest.raises(AppError) as exc:
        chunk_pages(
            [ExtractedPage(page_number=1, text="word " * 200)],
            chunk_size=100,
            chunk_overlap=10,
            max_chunks=3,
        )
    assert exc.value.status_code == 422
    assert exc.value.code == "LIMIT_EXCEEDED"

    with pytest.raises(AppError) as exc:
        chunk_pages([ExtractedPage(page_number=1, text="\x00  \n ")])
    assert exc.value.status_code == 422
    assert exc.value.code == "EMPTY_DOCUMENT"


def test_chunk_pages_rejects_invalid_parameters() -> None:
    with pytest.raises(ValueError):
        chunk_pages([], chunk_size=0, chunk_overlap=0)
    with pytest.raises(ValueError):
        chunk_pages([], chunk_size=100, chunk_overlap=100)
    with pytest.raises(ValueError):
        chunk_pages([], chunk_size=100, chunk_overlap=10, max_chunks=0)
