# 00 — ResearchPilot Project Overview

> **Scope:** Big-picture mental model based on the approved architecture in [`../PLAN.md`](../PLAN.md) (Revision 4). Detailed implementation chapters follow each milestone.

---

## 1. What ResearchPilot Does

ResearchPilot is an **AI-powered research assistant backend**. It lets users:

1. Create an account and authenticate securely.
2. Upload their own research documents (`PDF`, `TXT`, `Markdown`).
3. Automatically extract, clean, chunk, and embed those documents into a searchable vector database.
4. Ask natural-language questions and receive answers **grounded strictly in their uploaded documents**, complete with verifiable citations pointing back to exact database chunk records.

---

## 2. Overall Architecture (Modular Monolith)

ResearchPilot is built as a **modular layered monolith** inside a single FastAPI application:

```text
Client (curl / Swagger / Frontend)
        │
        ▼  HTTP / JSON (Authorization: Bearer <jwt>)
┌───────────────────────────────────────────────┐
│  API Layer (app/api/v1/)                      │
│  Validates requests, checks auth, calls svc   │
└──────────────────────┬────────────────────────┘
                       │
                       ▼
┌───────────────────────────────────────────────┐
│  Service Layer (app/services/)                │
│  Business rules, ownership checks, pipelines  │
└──────┬───────────────────┬──────────────────┬─┘
       │                   │                  │
       ▼                   ▼                  ▼
  Storage Adapter     Data Access         AI Providers
  (Local / Supabase)  (SQLAlchemy 2.0)    (Mock / OpenAI)
       │                   │                  │
       ▼                   ▼                  ▼
  File Disk /         PostgreSQL +        OpenAI API
  Private Bucket      pgvector            (Embeddings & LLM)
```

**Why a modular monolith?**
Microservices add network hops, multiple deployments, and distributed debugging complexity. For a cohesive domain like ResearchPilot, organizing clear internal packages (`api/`, `services/`, `models/`, `ai/`, `storage/`) gives you clean architecture with a fraction of the operational overhead.

---

## 3. Purpose of Each Technology

| Technology | Role in ResearchPilot |
|------------|----------------------|
| **Python + FastAPI** | Async-capable, type-annotated REST API framework with automatic OpenAPI docs (`/docs`). |
| **Pydantic v2** | Validates incoming/outgoing data and loads `.env` settings safely with fail-fast startup errors. |
| **PostgreSQL + `pgvector`** | Stores relational data (users, documents, chunks) *and* vector embeddings in one ACID database. |
| **SQLAlchemy 2.0 (sync)** | Maps Python classes to database tables and manages connection pooling and transactions. |
| **Alembic** | Version-controlled database schema migrations (owns only our app tables, never Supabase schemas). |
| **OpenAI Python SDK** | Official SDK for generating text embeddings and LLM answers behind a swappable interface. |
| **Supabase** | Production managed PostgreSQL (`pgvector`) and private object storage (not used for auth in v1). |
| **Docker & Compose** | Packages the app identically across Windows, CI, and Render; runs local `pgvector` DB. |
| **GitHub Actions** | Runs automated linting, migrations, tests, and Docker build checks on every PR/push. |

---

## 4. End-to-End Data Flow

### Document Ingestion Flow (Bounded Synchronous)
```text
Upload file -> Validate (type, size, hash) -> Check per-user duplicate
            -> Create doc row (pending) -> Store raw file privately
            -> Mark processing -> Extract text -> Clean -> Chunk
            -> Batch embed -> Single DB transaction: insert chunks + mark ready
```

### Question-Answering Flow (RAG)
```text
User question -> Validate -> Embed question (same model as ingestion!)
              -> Search pgvector filtered by current_user.id & status='ready'
              -> Compute score = 1.0 - (embedding <=> query_vector)
              -> Keep chunks where score >= min_score (0.25 default)
              -> If none match: return safe fallback (skip LLM call, $0 spent)
              -> Else: build [Source N] context -> Grounded LLM call
              -> Map [Source N] strictly to server-side chunk records (citations[])
```

---

## 5. High-Level Intuition for RAG

LLMs are great at summarizing and reasoning over text, but they **do not know** what is inside your private PDFs, and they can **hallucinate** facts when forced to guess.

**Retrieval-Augmented Generation (RAG)** solves both problems in two steps:
1. **Retrieve:** Turn the user's question into a numeric vector (embedding) and find the most semantically similar text chunks from that user's documents.
2. **Generate:** Hand *only* those relevant chunks to the LLM and instruct it to answer strictly from that evidence, citing `[Source 1]`, `[Source 2]`, etc.

Because citations are built **by our server** from real database `document_chunks.id` rows (never invented by the LLM), every citation can be traced back to the exact file and page it came from.

---

## 6. Key Takeaways

- Keep responsibilities separated: routers handle HTTP, services handle logic, adapters handle storage/AI/DB.
- Relational metadata and vector embeddings live together in PostgreSQL + `pgvector` for atomic consistency and exact owner-scoped filtering.
- Always test with `MockProvider` by default so learning and CI cost \$0.
