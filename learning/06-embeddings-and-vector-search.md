# 06 — AI Providers, Vector Storage, Bounded Ingestion & Semantic Search

> **Milestone:** 6 — AI Providers, Vector Storage, Bounded Ingestion & Semantic Search  
> **Prerequisites:** [`02-database-and-migrations.md`](./02-database-and-migrations.md), [`04-document-storage-and-ownership.md`](./04-document-storage-and-ownership.md), [`05-text-processing-pipeline.md`](./05-text-processing-pipeline.md)

---

## 1. Concept

This milestone connects our text-processing pipeline to **vector embeddings** and **PostgreSQL + `pgvector`**:
- Provider-agnostic `EmbeddingProvider` interface (`app/ai/base.py`)
- Zero-cost deterministic `MockEmbeddingProvider` + official `OpenAIEmbeddingProvider`
- `document_chunks` table with `VECTOR(1536)` (exact cosine scan, no day-one HNSW)
- Bounded synchronous ingestion (`POST /api/v1/documents` → `status: "ready"`)
- Owner-scoped semantic search (`POST /api/v1/rag/search`)

## 2. Why It Exists

- **Keyword search misses meaning:** Searching for *"translation model"* won't match *"attention mechanism"* with SQL `LIKE`. Embeddings turn meaning into geometry so similar ideas sit close together.
- **Vendor lock-in & API costs:** Wrapping the official `openai` SDK behind an interface lets us run **every** automated test in dev and CI with `MockEmbeddingProvider` for **\$0**.
- **Partial indexing bugs:** If chunk #5 fails to save, marking a document `ready` would silently corrupt search results. Single-transaction atomic persistence prevents that.

## 3. Intuition

Imagine placing every chunk of your PDFs as a dot inside a 1,536-dimensional library room. Chunks about the same topic land near each other. When you ask a question, we drop your question into the same room (using the **exact same embedding model**) and measure the angle (`cosine distance`) to the nearest dots.

## 4. How It Works

### Exact Cosine Distance → Similarity Score
`pgvector`'s `<=>` operator returns cosine distance `d ∈ [0.0, 2.0]` (`0.0` = identical).
ResearchPilot converts this to similarity score:
```python
score = 1.0 - (embedding <=> query_vector)  # [-1.0, 1.0]
```
Chunks pass when **`score >= min_score`** (inclusive; default `0.25`).

### Bounded Synchronous Ingestion & Atomic Commit
`ingest_document()` in `app/services/ingestion_service.py`:
1. Validates, hashes, deduplicates per user, creates row (`pending`), saves blob.
2. Tracks `deadline = time.monotonic() + UPLOAD_REQUEST_TIMEOUT_SECONDS`.
3. Marks `processing`, extracts text, cleans & chunks, batch-embeds within remaining deadline.
4. Inside **one** SQLAlchemy transaction: inserts all `DocumentChunk` rows **and** sets `documents.status = 'ready'`, `chunk_count`, `embedding_model`. Commits once.
5. On **any** error (including `504 UPLOAD_TIMEOUT`), rolls back and runs `mark_document_failed()` (cleanup contract from Ch. 4).

## 5. ResearchPilot Implementation

- `app/models/chunk.py` & `alembic/versions/0004_create_document_chunks_table.py` — `VECTOR(1536)`, `UNIQUE (document_id, chunk_index)`, `ON DELETE CASCADE`, no day-one HNSW.
- `app/ai/{base,mock_provider,openai_provider,factory}.py` — swappable embedding layer with dimension match validation.
- `app/services/ingestion_service.py` — `ingest_document()`.
- `app/services/rag_service.py` — `search_chunks()` and `make_excerpt()`.
- `app/api/v1/rag.py` — `POST /api/v1/rag/search`.

## 6. Code Walkthrough

From `app/services/rag_service.py`:
```python
distance = DocumentChunk.embedding.cosine_distance(query_vector)
score_expr = (1.0 - distance).label("score")

conditions = [
    DocumentChunk.user_id == user_id,
    Document.user_id == user_id,
    Document.status == "ready",
    (1.0 - distance) >= min_score,
]
```
Ownership (`user_id`), readiness (`status == 'ready'`), and minimum similarity (`score >= min_score`) are all enforced in SQL before rows ever leave PostgreSQL.

## 7. Alternatives and Trade-offs

- **No day-one HNSW index:** Exact scan guarantees **100% recall** and keeps migrations simple for v1 dataset sizes. We will benchmark with `EXPLAIN ANALYZE` before adding HNSW.
- **Same embedding model for ingestion and search:** Mixing two models (or dimensions) breaks cosine geometry completely—`factory.py` enforces `VECTOR(1536)` match.

## 8. Common Mistakes

- Calling OpenAI one chunk at a time instead of batching (`batch_size=64`).
- Embedding queries with a different model than stored documents.
- Forgetting to sort OpenAI's response by `item.index`.
- Running `POST /rag/search` without filtering `Document.status == 'ready'` and `user_id == current_user.id`.

## 9. Key Takeaways

- Always hide AI SDKs behind clean ABCs so tests stay fast and \$0.
- Commit all chunks and the `ready` status atomically in one DB transaction.
- Enforce `score = 1.0 - (embedding <=> query_vector)` and `score >= min_score` consistently.

## 10. Practice Questions

1. Why must `OpenAIEmbeddingProvider` sort `response.data` by `item.index`?
2. What happens if `embedding_provider.embed_texts()` raises a `502` error halfway through `ingest_document()`?
3. Why did we intentionally omit an HNSW index from migration `0004`?
4. Why does `search_chunks()` filter by both `DocumentChunk.user_id` and `Document.status == 'ready'`?
