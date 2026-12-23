"""Immutable data containers passed between extraction, cleaning, and chunking."""

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True, slots=True)
class ExtractedPage:
    """Raw extracted text for a single document page (or whole TXT/MD file)."""

    page_number: int | None
    text: str


@dataclass(frozen=True, slots=True)
class TextChunk:
    """Cleaned, overlapping text chunk ready for embedding in Milestone 6."""

    chunk_index: int
    content: str
    token_count: int
    page_number: int | None
    metadata: dict[str, Any] = field(default_factory=dict)
