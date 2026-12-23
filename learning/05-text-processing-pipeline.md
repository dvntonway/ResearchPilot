# 05 — Document Processing Pipeline (Extract, Clean, Chunk)

> **Milestone:** 5 — Document Processing Pipeline (Extract, Clean, Chunk)  
> **Prerequisites:** [`00-project-overview.md`](./00-project-overview.md), [`04-document-storage-and-ownership.md`](./04-document-storage-and-ownership.md)

---

## 1. Concept

Before an LLM or embedding model can search a PDF, we have to turn raw file bytes into clean, right-sized pieces of text:
```text
Raw bytes -> Extract (per page) -> Clean -> Chunk (with overlap & page metadata)
```
In ResearchPilot, this lives in `app/processing/` as **pure Python functions** with zero FastAPI or SQLAlchemy imports.

## 2. Why It Exists

- **PDFs are messy:** They contain ligatures (`ﬁ`), strange spacing, `\r\n` endings, and sometimes zero extractable text (scanned images).
- **PostgreSQL rejects `\x00`:** A single NUL byte inside a PDF crashes an `INSERT` into a `TEXT` column.
- **Embedding models have context limits & dilution:** Embedding an entire 50-page paper into one vector blurs every topic together. Splitting into focused chunks makes vector search sharp and keeps citations pinpoint accurate.

## 3. Intuition

Think of **chunking with overlap** like photographing a long textbook page with overlapping camera frames. If a sentence explaining a formula sits right on the cut line between frame 1 and frame 2, overlap ensures at least one frame captures the entire thought cleanly.

## 4. How It Works

1. **Extraction (`extractors.py`):**
   - Uses `pypdf.PdfReader` for PDFs, extracting one `ExtractedPage(page_number=1..N, text=...)` per page.
   - Enforces `MAX_PDF_PAGES` (`50`), `MAX_EXTRACTED_CHARS` (`300,000`), rejects encrypted PDFs, and fails scanned/blank PDFs with a clear `EMPTY_DOCUMENT` error.
   - TXT/MD files decode strictly as UTF-8 with `page_number=None`.
2. **Cleaning (`cleaner.py`):**
   - Applies Unicode `NFKC` normalization (converts ligatures like `ﬁ` → `fi`).
   - Strips `\x00` and non-printable control chars (keeping `\n` and `\t`).
   - Collapses horizontal whitespace and 3+ newlines while keeping `\n\n` paragraph breaks intact.
3. **Chunking (`chunker.py`):**
   - Splits each page independently so every `TextChunk` keeps its exact `page_number` and `char_start`/`char_end` offsets.
   - Searches backward in the second half of each window for clean boundaries: `\n\n` → `. ` → `? ` → `! ` → `\n` → ` `.
   - Advances by `max(end - chunk_overlap, start + 1)` so even unbroken strings make forward progress and never infinite-loop.
   - Enforces `MAX_CHUNKS_PER_DOCUMENT` (`200`).

## 5. ResearchPilot Implementation

- `app/processing/models.py` — frozen dataclasses `ExtractedPage` and `TextChunk`.
- `app/processing/cleaner.py` — `clean_text()`.
- `app/processing/extractors.py` — `extract_text()` for `.pdf`, `.txt`, `.md`.
- `app/processing/chunker.py` — `chunk_pages()` and `estimate_token_count()`.
- `tests/unit/test_processing.py` — 16 DB-free unit tests.

*(Next, Milestone 6 will connect `app/processing/` to `EmbeddingProvider` and `document_chunks` in PostgreSQL.)*

## 6. Code Walkthrough

From `app/processing/chunker.py`:
```python
def _find_split_end(text: str, start: int, target_end: int) -> int:
    if target_end >= len(text):
        return len(text)
    min_end = start + (target_end - start) // 2
    window = text[min_end:target_end]
    for sep in _SEPARATORS:
        idx = window.rfind(sep)
        if idx != -1:
            return min_end + idx + len(sep)
    return target_end
```
Searching only the **second half** (`min_end:target_end`) avoids creating tiny slivers when a paragraph break happens near `start`.

## 7. Alternatives and Trade-offs

- **Character-based chunking + `len/4` token estimate vs. `tiktoken`:** Keeps dependencies minimal and works across *any* embedding provider (OpenAI, Gemini, Ollama). Exact tokenizer counts can be added later if needed.
- **Chunk per page vs. across page boundaries:** Per-page chunking keeps `page_number` unambiguous for citations at the cost of a slightly shorter final chunk per page.
- **Scanned PDFs fail explicitly:** OCR (e.g., Tesseract) adds heavy native binaries and latency; v1 explicitly tells the user scanned PDFs are unsupported.

## 8. Common Mistakes

- Letting `next_start = end - chunk_overlap` without `max(..., start + 1)` (can cause infinite loops on tiny windows).
- Stripping all newlines before chunking (destroys paragraph boundaries).
- Forgetting to drop `\x00` bytes before inserting into PostgreSQL `TEXT`.
- Coupling extractors/chunkers directly to FastAPI `UploadFile` or SQLAlchemy sessions (makes unit testing painful).

## 9. Key Takeaways

- Keep text processing pure and framework-independent.
- Preserve `page_number` and sequential `chunk_index` from the start—your RAG citations depend on them.
- Enforce explicit page, character, and chunk limits early with clear `422 LIMIT_EXCEEDED` errors.

## 10. Practice Questions

1. Why does `clean_text()` keep `\n\n` while collapsing `\n\n\n+`?
2. Why does `_find_split_end()` search only `[min_end:target_end]` instead of `[start:target_end]`?
3. What happens if a user uploads a 2-page scanned PDF containing only images?
4. Why do we remove `\x00` bytes during cleaning even when the file starts with `%PDF-`?
