"""Boundary-aware overlapping text chunker preserving page metadata."""

from fastapi import status

from app.core.exceptions import AppError
from app.processing.cleaner import clean_text
from app.processing.models import ExtractedPage, TextChunk

# Preferred split separators in descending order of semantic cleanliness.
_SEPARATORS: tuple[str, ...] = ("\n\n", ". ", "? ", "! ", "\n", " ")


def estimate_token_count(text: str) -> int:
    """Fast deterministic token approximation (~4 characters per token)."""
    if not text:
        return 0
    return max(1, (len(text) + 3) // 4)


def _find_split_end(text: str, start: int, target_end: int) -> int:
    """Find a clean break point at or before ``target_end`` without starving the window."""
    if target_end >= len(text):
        return len(text)

    min_end = start + (target_end - start) // 2
    window = text[min_end:target_end]

    for sep in _SEPARATORS:
        idx = window.rfind(sep)
        if idx != -1:
            return min_end + idx + len(sep)
    return target_end


def _split_single_text(
    text: str,
    *,
    chunk_size: int,
    chunk_overlap: int,
) -> list[tuple[str, int, int]]:
    """Split cleaned text into ``(chunk_text, char_start, char_end)`` tuples."""
    results: list[tuple[str, int, int]] = []
    text_len = len(text)
    start = 0

    while start < text_len:
        target_end = min(start + chunk_size, text_len)
        end = _find_split_end(text, start, target_end)

        raw_slice = text[start:end]
        piece = raw_slice.strip()
        if piece:
            leading_ws = len(raw_slice) - len(raw_slice.lstrip())
            char_start = start + leading_ws
            char_end = char_start + len(piece)
            results.append((piece, char_start, char_end))

        if end >= text_len:
            break

        # Advance with overlap while guaranteeing strict forward progress.
        next_start = max(end - chunk_overlap, start + 1)
        start = next_start

    return results


def chunk_pages(
    pages: list[ExtractedPage],
    *,
    chunk_size: int = 1500,
    chunk_overlap: int = 250,
    max_chunks: int = 200,
) -> list[TextChunk]:
    """Clean and split extracted pages into overlapping ``TextChunk`` records.

    Pages are chunked independently so every chunk retains its exact source
    ``page_number`` for verifiable RAG citations in Milestones 6–7.
    """
    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive.")
    if chunk_overlap < 0 or chunk_overlap >= chunk_size:
        raise ValueError("chunk_overlap must satisfy 0 <= chunk_overlap < chunk_size.")
    if max_chunks <= 0:
        raise ValueError("max_chunks must be positive.")

    chunks: list[TextChunk] = []
    for page in pages:
        cleaned = clean_text(page.text)
        if not cleaned:
            continue

        for content, char_start, char_end in _split_single_text(
            cleaned,
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
        ):
            chunks.append(
                TextChunk(
                    chunk_index=len(chunks),
                    content=content,
                    token_count=estimate_token_count(content),
                    page_number=page.page_number,
                    metadata={"char_start": char_start, "char_end": char_end},
                )
            )
            if len(chunks) > max_chunks:
                raise AppError(
                    code="LIMIT_EXCEEDED",
                    message=(f"Document exceeds the maximum limit of {max_chunks} chunks."),
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    details={"max_chunks": max_chunks},
                )

    if not chunks:
        raise AppError(
            code="EMPTY_DOCUMENT",
            message="No usable text remained after cleaning the document.",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )

    return chunks
