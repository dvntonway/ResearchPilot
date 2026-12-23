"""Text normalization and cleaning utilities for extracted document content."""

import re
import unicodedata

# Strip ASCII control characters except tab (\x09) and newline (\x0a).
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]+")
_HORIZONTAL_WS_RE = re.compile(r"[^\S\n]+")
_MULTI_NEWLINE_RE = re.compile(r"\n{3,}")


def clean_text(text: str) -> str:
    """Normalize extracted text while preserving paragraph breaks.

    - Removes NUL bytes (``\\x00``) which PostgreSQL ``TEXT`` columns reject.
    - Applies Unicode NFKC normalization (fixes ligatures like ``fi``/``fl``).
    - Normalizes line endings to ``\\n`` and collapses excessive whitespace.
    """
    if not text:
        return ""

    normalized = unicodedata.normalize("NFKC", text)
    normalized = normalized.replace("\r\n", "\n").replace("\r", "\n")
    normalized = _CONTROL_CHARS_RE.sub("", normalized)

    lines = [_HORIZONTAL_WS_RE.sub(" ", line).strip() for line in normalized.split("\n")]
    collapsed = "\n".join(lines)
    collapsed = _MULTI_NEWLINE_RE.sub("\n\n", collapsed)
    return collapsed.strip()
