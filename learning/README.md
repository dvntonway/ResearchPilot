# ResearchPilot — Learning Textbook

Welcome to your personal technical textbook for **ResearchPilot**. Every document here reflects the **actual implemented code** and teaches the underlying software engineering and AI engineering concepts milestone by milestone.

## Folder Structure

```text
learning/
├── README.md                  # Index, reading order, and concept map (this file)
├── 00-project-overview.md     # Big-picture architecture, tech stack, data flow, RAG overview
└── 01-skeleton-and-docker.md  # Added after Milestone 1 implementation
```

*(Additional numbered chapters will be added as each milestone is implemented—never ahead of actual code.)*

## Document List & Topics Covered

| Chapter | File | Topics Covered | Status |
|---------|------|----------------|--------|
| 0 | [00-project-overview.md](./00-project-overview.md) | Purpose, modular monolith architecture, technology stack, end-to-end data flow, RAG overview | Active |
| 1 | [01-skeleton-and-docker.md](./01-skeleton-and-docker.md) | FastAPI app factory, Pydantic `BaseSettings`, structured logging & request IDs, unified error handling, health vs. readiness, Docker basics | Complete (Milestone 1) |
| 2 | [02-database-and-migrations.md](./02-database-and-migrations.md) | SQLAlchemy 2.0 sync pooling, Alembic schema scoping, `pgvector` baseline, `SELECT 1` readiness, GitHub Actions CI | Complete (Milestone 2) |
| 3 | [03-auth-and-rate-limiting.md](./03-auth-and-rate-limiting.md) | Argon2id password hashing, HS256 JWT tokens, `get_current_user` ownership root, `slowapi` auth rate limiting | Complete (Milestone 3) |
| 4 | [04-document-storage-and-ownership.md](./04-document-storage-and-ownership.md) | `StorageAdapter`, traversal-proof local disk storage, streaming upload validation, per-user dedup index, ownership isolation, cleanup contract | Complete (Milestone 4) |
| 5 | [05-text-processing-pipeline.md](./05-text-processing-pipeline.md) | Pure extraction/cleaning/chunking pipeline, `pypdf`, scanned PDF detection, Unicode/NUL cleaning, boundary-aware overlap chunking | Complete (Milestone 5) |
| 6 | [06-embeddings-and-vector-search.md](./06-embeddings-and-vector-search.md) | `EmbeddingProvider` ABC, `MockProvider` vs. OpenAI SDK, `document_chunks` `VECTOR(1536)`, bounded sync ingestion, exact cosine search | Complete (Milestone 6) |
| 7 | [07-rag-pipeline-and-citations.md](./07-rag-pipeline-and-citations.md) | `LLMProvider` ABC, `MockLLMProvider` vs. OpenAI chat SDK, empty-retrieval guard, `<untrusted_sources>` prompt defense, server-side citation verification | Complete (Milestone 7) |
| 8 | [08-supabase-hardening-and-deployment.md](./08-supabase-hardening-and-deployment.md) | Private `SupabaseStorageAdapter`, signed URLs, `/rag/*` rate limiting, 3-step storage reconciliation, Render deployment & HNSW note | Complete (Milestone 8) |
| 9 | [09-frontend-workbench.md](./09-frontend-workbench.md) | React + TypeScript + Vite workbench, Archival Monograph design system, JWT session handling, user-scoped `localStorage` sessions, interactive `[Source N]` citation inspector | Complete (Milestones 9–11) |

## Recommended Reading Order

1. Start with **[00-project-overview.md](./00-project-overview.md)** to build a mental model of the entire system.
2. After each milestone, read the newly added chapter alongside the source files referenced in its **Code walkthrough** section.
3. Answer the **Practice questions** at the end of each chapter to verify your understanding before moving to the next milestone.

## Concept Links

- **Configuration & Fail-Fast Design** (Ch. 1) → feeds into **Database Pooling & Migrations** (Milestone 2)
- **Unified Error Envelopes & Request IDs** (Ch. 1) → used by **Auth & Rate Limiting** (Milestone 3) and **RAG API** (Milestone 7)
- **Modular Monolith Boundaries** (Ch. 0) → explains why `storage/` and `ai/` use abstract interfaces (Milestones 4, 6, 7)
