# ResearchPilot — Architecture & Implementation Plan

> **Document Status:** Revision 4 — Final Pre-Implementation Review Addressed (Planning Phase Only)  
> **Source of Truth:** This document (`PLAN.md`) is the authoritative reference for architecture, finalized v1 decisions, ownership & security model, database schema, API contracts, limits, CI/CD, milestones, and handoff rules.  
> **Constraint:** Do **not** begin implementation until the user explicitly approves this revised plan. Do not create source code, install packages, initialize Git, or configure services during planning.

---

## Summary of Finalized v1 Architectural Decisions

All previously open questions are now **resolved** for v1 so Milestone 1 can begin without ambiguity:

| Decision Area | Finalized v1 Choice | Key Rationale |
|---------------|---------------------|---------------|
| **Authentication** | **FastAPI-managed Auth** (`users` table + Argon2 via `pwdlib` + HS256 JWT) | Zero vendor lock-in; identical behavior across local Docker, CI, and Supabase; best for learning auth end-to-end. Supabase Auth is **not used** in v1. |
| **Local & CI Database** | **Docker Compose `pgvector/pgvector:pg16`** | Offline, \$0 cost, reproducible in GitHub Actions CI, zero risk to prod data. Do **not** run local Postgres and Supabase simultaneously. |
| **Production Database** | **Supabase PostgreSQL** (`pgvector` enabled) | Managed Postgres with backups and dashboard. Accessed solely via SQLAlchemy + Alembic. |
| **DB Access Mode** | **Synchronous SQLAlchemy 2.0** (`psycopg[binary]`) | Simpler to learn, debug, and test with FastAPI's threadpool; fewer async session pitfalls for v1. |
| **Ingestion Mode** | **Bounded synchronous processing** inside `POST /api/v1/documents` | Avoids fragile in-process `BackgroundTasks` (lost on restart). Protected by explicit file/page/chunk/time limits. Durable job queue is a post-v1 upgrade. |
| **Q&A History** | **Stateless** (`POST /api/v1/rag/ask`) | Keeps v1 focused on high-quality retrieval and grounded citations. Multi-turn `qa_sessions` / `qa_messages` deferred post-v1. |
| **Supported Formats** | **PDF (`.pdf`), TXT (`.txt`), Markdown (`.md`)** | Covers core research workflows cleanly. `.docx` and OCR for scanned PDFs are out of scope for v1. |
| **File Storage** | **`LocalStorageAdapter`** (dev/CI) & **private `SupabaseStorageAdapter`** (prod) | Prevents losing uploads on ephemeral container disks without public bucket exposure. |
| **OpenAI Defaults** | Embeddings: `text-embedding-3-small` (`1536` dims); LLM: `gpt-4o-mini` | Strong cost/quality balance via official `openai` SDK. Default in dev/CI is **`mock`** (`MockProvider`, \$0 cost). |
| **Vector Indexing** | **Exact cosine scan** initially; **HNSW** as a measured follow-up | 100% recall and simpler migrations for v1 datasets; add HNSW only after benchmarking proves latency requires it. |
| **Deployment Target** | **Render** (reference Docker container host) | Native Dockerfile deploys, managed env vars, health check support, simple HTTPS. Portable to Railway/Fly.io/Cloud Run. |

---

## Governance: Development Philosophy & AI-Agent Handoff

### Development Philosophy (Mentorship Rules)
ResearchPilot is being built as both a production-oriented backend and a learning vehicle for software engineering and AI engineering. All future implementation work must follow these rules:

1. **Milestone-by-milestone execution:** Never implement the entire application in one go. Complete one milestone, verify it, and get user sign-off before moving to the next.
2. **Explain before coding:** Before implementing any major component, explain its purpose, design, and how it fits into the overall architecture.
3. **Explain key decisions:** Document and explain *why* important code decisions, patterns, and library choices are made.
4. **Simplicity and maintainability:** Prefer clean, modular, production-oriented code over unnecessary complexity. Do not introduce abstractions without a concrete, immediate need.
5. **Test alongside implementation:** Write unit, integration, and API tests as part of each milestone—never defer testing to the end.
6. **Verify before claiming completion:** Run tests and checks after every change. Never report a feature or fix as working without observed command/test output.
7. **Cost awareness:** Never make unnecessary paid OpenAI API calls during development or automated testing. Use `MockProvider` by default; reserve live calls for explicit manual checks or `@pytest.mark.live_ai`.

### Environment & Configuration Rules
- **No assumed defaults:** Do not assume any previous ports, database names, credentials, Supabase projects, or running services exist.
- **Inspect first:** During Milestone 1, inspect the local Windows environment (Python version, Docker Desktop, Git, occupied ports) before choosing ports or configuring services.
- **Secrets hygiene:** Never commit `.env` files, OpenAI API keys, Supabase service-role keys, JWT secrets, or database credentials. Maintain a sanitized `.env.example` and keep `.env` in `.gitignore`.

### Cross-Account & AI-Agent Handoff Protocol
1. **Zero-memory assumption:** Never assume the next AI agent has access to previous conversation history.
2. **Mandatory pre-work read:** Before writing code or running commands, read `PLAN.md` and `PROGRESS.md` (created in Milestone 1).
3. **Do not repeat verified work:** Check existing files, `git status` / `git log`, and test results in `PROGRESS.md` before re-implementing anything.
4. **Keep docs synchronized:** If any decision, schema, or contract changes during implementation, update `PLAN.md` and record the reason.
5. **`PROGRESS.md` maintenance rule:** Do **not** create `PROGRESS.md` during planning. Create it in Milestone 1 and update it after **every** milestone using this template:

```markdown
# ResearchPilot — Implementation Progress

## Current Status
- **Active Milestone:** Milestone X — <Name>
- **Overall State:** <Not Started | In Progress | Blocked | Completed>
- **Last Updated:** YYYY-MM-DD

## Completed Milestones
- [x] Milestone 0: Planning (`PLAN.md` approved)
- [ ] Milestone 1: ...

## Milestone X Log
- **Completed:** <Summary of what was built and verified>
- **Files Created / Modified:**
  - `path/to/file.py` — <brief purpose>
- **Commands Executed:**
  - `<command>` — <outcome>
- **Tests Performed & Results:**
  - `<pytest command>` — `<X passed, Y failed, Z skipped>`
- **Database & Migration Status:**
  - Target DB (local Docker Postgres vs. Supabase), port/mode (non-secret)
  - Latest Alembic revision ID and head status
- **Git / CI Status:**
  - Current branch, last commit hash, CI run status
- **Unresolved Bugs or Decisions:**
  - <List any blockers, tech debt, or pending decisions>
- **Exact Next Task:**
  - <Unambiguous first step for the next session/agent>
```

---

## 1. Project Overview

**ResearchPilot** is an AI-powered research assistant backend built with Python and FastAPI. Users can upload research documents (PDF, TXT, Markdown), automatically extract, clean, chunk, and embed their contents into PostgreSQL + `pgvector`, and ask natural-language questions answered via Retrieval-Augmented Generation (RAG) with verifiable citations linked directly to retrieved database chunk records.

### Expected Outcome
- A clean, modular, well-tested REST API backend covering authentication, strictly isolated document lifecycle management, bounded synchronous ingestion, semantic vector search, and grounded Q&A with verified citations.
- A provider-agnostic AI layer powered initially by the **OpenAI API** (`openai` Python SDK), with deterministic `MockProvider` support for zero-cost offline dev and CI.
- **Supabase** used cleanly in production for PostgreSQL + `pgvector` and private object storage while retaining SQLAlchemy 2.0 + Alembic as the single database access and migration layer.
- Reproducible **Docker** containers and **GitHub Actions CI** established early in the database foundation milestone.

---

## 2. Requirements

### 2.1 Confirmed Stack & Infrastructure
- **Language:** Python (3.11+ recommended; exact version verified locally in Milestone 1)
- **Web Framework:** FastAPI
- **Data Validation & Config:** Pydantic v2 (`pydantic`, `pydantic-settings`)
- **Database & Vector Search:** PostgreSQL 16 + `pgvector` (Docker locally/CI; Supabase in prod)
- **ORM & Migrations:** Synchronous SQLAlchemy 2.0 (`psycopg[binary]`) + Alembic
- **AI Provider (Initial):** Official `openai` Python SDK behind provider-agnostic ABCs
- **Version Control & CI:** Git, GitHub, GitHub Actions
- **Containerization & Hosting:** Docker + Docker Compose (dev); Render (reference prod target)

### 2.2 Functional Requirements (v1 Scope)
| ID | Requirement | Status | Notes |
|----|-------------|--------|-------|
| FR-1 | User registration, login, and JWT authentication | Confirmed (v1) | FastAPI-managed Auth; Argon2 hashing |
| FR-2 | Upload PDF/TXT/MD documents with bounded sync ingestion | Confirmed (v1) | Strict size/page/chunk/time limits; SHA-256 per-user dedup |
| FR-3 | List (paginated), inspect, and delete user's own documents | Confirmed (v1) | Strict `user_id` ownership isolation |
| FR-4 | Extract, clean, and chunk text preserving page metadata | Confirmed (v1) | Scanned/empty PDFs fail gracefully |
| FR-5 | Generate embeddings and store chunks in `pgvector` | Confirmed (v1) | `text-embedding-3-small` (1536 dims) / `MockProvider` |
| FR-6 | Semantic search over user's indexed document chunks | Confirmed (v1) | Filterable by `document_ids[]`, scoped to `current_user.id` |
| FR-7 | Stateless RAG Q&A with verified chunk-linked citations | Confirmed (v1) | Every citation maps to a retrieved `document_chunks.id` |
| FR-8 | Multi-turn Q&A history (`qa_sessions`, `qa_messages`) | Deferred (post-v1) | Explicitly out of scope for v1 |
| FR-9 | Shared workspaces / collaboration / `.docx` / OCR | Deferred (post-v1) | Strictly private single-user libraries in v1 |

### 2.3 Non-Functional Requirements
- **Security:** Strong password hashing, strict ownership enforcement, private storage, rate limiting, zero secrets in code/logs.
- **Cost Control:** \$0 OpenAI API cost during normal dev and CI (`MockProvider` default), per-user duplicate upload rejection, empty-retrieval LLM short-circuit.
- **Reliability:** Bounded synchronous processing, atomic chunk persistence, cleanup of orphaned blobs on failure, pooled DB connections.
- **Observability:** Structured logging with request IDs, separate `/health/live` and `/health/ready` checks.
- **Maintainability:** Clear separation of routes, services, models, storage adapters, and AI provider adapters.

---

## 3. System Architecture

ResearchPilot uses a **modular layered monolith** architecture—keeping clean package boundaries without premature microservice complexity.

### Component Diagram

```text
+-------------------------------------------------------------------------+
|                        FastAPI Application (Docker)                     |
|                                                                         |
|  +------------------+  +-------------------+  +----------------------+  |
|  |   API Routers    |  |  Auth / Security  |  | Middleware: Logging, |  |
|  | (health, auth,   |  | (Argon2 + HS256   |  | Request ID, CORS,    |  |
|  |  docs, rag)      |  |  JWT Verification)|  | Rate Limit, Errors   |  |
|  +--------+---------+  +---------+---------+  +----------------------+  |
|           |                      |                                      |
|           v                      v                                      |
|  +-------------------------------------------------------------------+  |
|  |                          Service Layer                            |  |
|  |  - AuthService          - DocumentService       - RagService      |  |
|  |  - IngestionService (bounded sync: extract->clean->chunk->embed)  |  |
|  +----+-------------------------+--------------------------+---------+  |
|       |                         |                          |            |
|       v                         v                          v            |
|  +-----------+         +-----------------+      +--------------------+  |
|  |  Storage  |         |   Data Access   |      | AI Provider Layer  |  |
|  |  Adapter  |         | SQLAlchemy 2.0  |      | EmbeddingProvider  |  |
|  | (Local /  |         | (sync) + Alembic|      | LLMProvider (ABCs) |  |
|  |  Supabase)|         |   + pgvector    |      | OpenAI | Mock |... |  |
|  +-----+-----+         +--------+--------+      +---------+----------+  |
+--------|------------------------|-------------------------|-------------+
         |                        |                         |
         v                        v                         v
 [Local Disk OR          [PostgreSQL + pgvector]      [OpenAI API]
  Private Supabase        (Docker dev/CI OR          (Embeddings & LLM)
  Storage Bucket]          Supabase in prod)
```

### Technology Evaluation Matrix

| Technology | 1. Why We Need It | 2. Responsibility | 3. How It Communicates | 4. Day 1 or Later? |
|------------|-------------------|-------------------|------------------------|--------------------|
| **Python + FastAPI** | Fast, typed framework with automatic OpenAPI docs | HTTP routing, validation, DI | Serves REST/JSON; calls services | **Day 1** |
| **Pydantic v2 / `pydantic-settings`** | Runtime validation & fail-fast typed config | DTO schemas & env settings | Imported across API/services/core | **Day 1** |
| **SQLAlchemy 2.0 (sync)** | Mature, type-safe ORM with `pgvector` support | Models, queries, pooling, transactions | TCP/TLS to Postgres via `psycopg` | **Day 1** (Milestone 2) |
| **Alembic** | Versioned, repeatable schema migrations | Manages app tables/indexes only | CLI migrations against Postgres | **Day 1** (Milestone 2) |
| **PostgreSQL + `pgvector`** | Single ACID store for relational + vector data | Users, documents, chunks, embeddings | Queried via SQLAlchemy | **Day 1** (Milestone 2) |
| **Docker & Docker Compose** | Identical runtime across Windows, CI, and Render | Runs FastAPI + local `pgvector` DB | Compose network / external TLS URL | **Day 1** (Milestone 1) |
| **Git, GitHub & Actions** | Version control, PR review, automated verification | Runs `ruff`, `pytest`+`pgvector`, Docker build | GitHub events -> workflow YAML | **Day 1–2** (M1–M2) |
| **OpenAI Python SDK (`openai`)** | Official, typed SDK with timeouts & retries | Embeddings & grounded LLM answers | HTTPS REST from `OpenAIProvider` | **Later** (M5–M6; `mock` first) |
| **Supabase PostgreSQL** | Managed Postgres with `pgvector` & backups | Production database host | Standard `DATABASE_URL` (TLS) | **Later** (M7 / prod) |
| **Supabase Storage** | Durable private object storage for prod | Raw PDF/TXT/MD blobs | Server-side HTTPS with service-role key | **Later** (M7 / prod) |

---

## 4. Infrastructure, Ownership & Security Model

### 4.1 Explicit Ownership & Access Control Model
1. **Trusted Identity Source:**
   - Every protected request authenticates via `Authorization: Bearer <jwt>`.
   - FastAPI verifies the JWT signature (`JWT_SECRET_KEY`), algorithm (`HS256`), and expiration (`exp`), extracts the `sub` UUID, and loads the corresponding `users` row confirming `is_active == True`.
   - **Never** trust a `user_id` supplied in request JSON, query parameters, path params, custom headers, or filenames.
2. **Application-Level Query Scoping:**
   - Every service method reading, updating, searching, or deleting `documents` or `document_chunks` **requires** `user_id: UUID` (passed from `current_user.id`) and includes an explicit SQL filter: `Model.user_id == user_id`.
   - For vector search (`POST /rag/search` and `POST /rag/ask`), filtering applies both `DocumentChunk.user_id == user_id` and `Document.status == 'ready'` (plus `Document.id.in_(document_ids)` when supplied).
   - If a requested `document_id` does not exist **or** belongs to another user, return **`404 Not Found`** (`DOCUMENT_NOT_FOUND`)—never `403`—to prevent resource-existence enumeration.
3. **PostgreSQL Row-Level Security (RLS) Decision:**
   - **v1 Decision: RLS is NOT enabled on application tables.** Because FastAPI connects as a single backend database role via SQLAlchemy and enforces isolation in the service layer, enabling RLS without per-request DB session claims would add complexity without real protection.
   - **Required Supabase safeguard:** Keep Supabase's direct client **Data API (PostgREST)** disabled for the app tables (or grant **zero** privileges to `anon` and `authenticated` roles on app tables) so no client can bypass FastAPI to read/write data directly.
   - **Future trigger:** If direct browser-to-Supabase database queries are ever introduced post-v1, RLS **must** be enabled and tested on every exposed table before going live.

### 4.2 Private File Storage, Signed URL Policy & Cleanup Behavior
- **Private Bucket Only:** In production, Supabase Storage bucket `researchpilot-documents` must be created with **`public = false`**. No public object URLs are ever generated or stored.
- **Upload Path Convention:** Raw files are stored under `<user_id>/<document_id>.<ext>`. Never trust user-supplied filenames for storage paths (prevents path traversal).
- **Access & Signed URL Policy:**
  - All uploads in v1 flow through FastAPI (`POST /api/v1/documents`). Direct client-to-Supabase uploads are not used in v1.
  - If a download endpoint is added (`GET /api/v1/documents/{document_id}/download`, optional), FastAPI **must** first verify `document.user_id == current_user.id` and then either stream the file or generate a **short-lived, single-object signed URL (TTL: 60–300 seconds)** server-side using `SUPABASE_SERVICE_ROLE_KEY`. That key is strictly backend-only and never exposed to clients.
- **Cleanup & Reconciliation Contract (No Distributed Transaction Between DB & Storage):**
  Because PostgreSQL and object storage cannot share a single atomic transaction, handle every failure point explicitly:
  - **Pre-storage validation failure** (bad extension, invalid magic bytes, >10 MB, duplicate `file_hash`): Reject immediately before creating any DB row or writing any blob.
  - **Failure after DB row creation, before storage write:** Delete or mark the `documents` row `status = 'failed'`, `storage_path = NULL` with a safe `error_message`.
  - **Failure after storage write (extraction, limits, OpenAI, timeout, or DB error):**
    1. Roll back any partial `document_chunks` inserts.
    2. Delete the raw file from storage (`storage.delete(storage_path)`).
    3. Update the `documents` row to `status = 'failed'` with a safe user-facing `error_message` (no stack traces or secrets). Set `storage_path = NULL` **only if** blob deletion succeeded; if blob deletion failed, **retain `storage_path`** on the failed row and log a structured `ERROR` (`document_id`, `user_id`, `storage_path`, `phase`) so reconciliation can retry deletion.
  - **Double failure (updating `status = 'failed'` also fails due to DB outage/crash):** Log a structured `ERROR` containing `document_id`, `user_id`, `storage_path`, and failure phase. The row remains in `pending`/`processing` until caught by the reconciliation procedure below.
  - **Successful `DELETE /api/v1/documents/{document_id}`:**
    1. Verify ownership (`user_id == current_user.id`), else `404`.
    2. Save `storage_path` in memory and delete the `documents` row (DB `ON DELETE CASCADE` removes all `document_chunks`). Commit.
    3. Delete the raw file from storage. If storage deletion fails after DB commit, log an `ERROR` with `document_id` and `storage_path` for reconciliation (never fail silently).
- **Reconciliation Procedure (Manual CLI/Script in v1; Scheduled Job Post-v1):**
  1. **Stale in-flight rows:** Query `documents WHERE status IN ('pending', 'processing') AND updated_at < now() - interval '10 minutes'` (`UPLOAD_STALE_AFTER_MINUTES`). Mark them `status = 'failed'` with `error_message = 'Processing interrupted'`, and delete their `storage_path` blob if present.
  2. **Failed rows with remaining blobs:** Query `documents WHERE status = 'failed' AND storage_path IS NOT NULL`. Retry `storage.delete(storage_path)` and set `storage_path = NULL` once confirmed absent.
  3. **Orphan storage blobs:** List storage keys older than a `1 hour` grace period that do not match any active `documents.storage_path` in Postgres, and delete them.

### 4.3 Third-Party Services & Docker Strategy
- **OpenAI API:** Used only when `EMBEDDING_PROVIDER=openai` or `LLM_PROVIDER=openai`. Batched embeddings, explicit timeouts, bounded retries, and `OPENAI_API_KEY` loaded solely from env. Zero calls in CI or default local dev.
- **Supabase:** Production PostgreSQL (`pgvector`) + private Storage. Do **not** use `supabase.table()` for relational CRUD (SQLAlchemy owns DB access) and do **not** use Supabase Auth in v1.
- **Local Docker Compose:** `api` (FastAPI container, non-root) + `db` (`pgvector/pgvector:pg16`, named persistent volume `pgdata`, `pg_isready` health check). Never run both local Postgres and Supabase simultaneously in normal dev.

---

## 5. Development & Production Environment Strategy

| Aspect | Local Development | CI (GitHub Actions) | Production (Render) |
|--------|-------------------|---------------------|---------------------|
| **Runtime** | Local venv or Docker Compose | `ubuntu-latest` runner | Render Docker Web Service |
| **Database** | Local Docker `pgvector:pg16` | Ephemeral `pgvector:pg16` service | **Supabase PostgreSQL** (`pgvector`) |
| **File Storage** | `LocalStorageAdapter` (`./uploads`) | `tmp_path` pytest fixture | **Supabase Storage** (`public=false`) |
| **AI Providers** | `mock` default; `openai` opt-in | `mock` **only** (\$0) | `openai` |
| **API Docs (`/docs`)** | Enabled | Enabled | Disabled (`DEBUG=false`) |
| **Logs** | Readable console (`INFO`/`DEBUG`) | `WARNING` | Structured JSON (`INFO`) |
| **Secrets** | `.env` (git-ignored) | GitHub Actions secrets / test env | Render Environment Variables |

### Required Environment Variables (`.env.example` Template)
```env
# --- Application ---
APP_NAME=ResearchPilot
APP_ENV=development            # development | staging | production
LOG_LEVEL=INFO
DEBUG=false                    # Must be false in production
ALLOWED_ORIGINS=http://localhost:3000
API_PORT=8000                  # Verify free port locally in Milestone 1

# --- Database (PostgreSQL + pgvector) ---
# Local Docker: postgresql+psycopg://<USER>:<PASSWORD>@db:5432/researchpilot
# Supabase runtime: Session Pooler or Direct URL with ?sslmode=require
DATABASE_URL=postgresql+psycopg://<USER>:<PASSWORD>@<HOST>:<PORT>/<DB_NAME>
# Direct / Session-mode URL for Alembic DDL migrations (never Transaction Pooler)
MIGRATION_DATABASE_URL=

# --- Authentication (FastAPI JWT) ---
JWT_SECRET_KEY=<CHANGE_ME_OPENSSL_RAND_HEX_32>
JWT_ALGORITHM=HS256
ACCESS_TOKEN_EXPIRE_MINUTES=60

# --- AI Provider Selection ---
EMBEDDING_PROVIDER=mock        # mock | openai
LLM_PROVIDER=mock              # mock | openai

# --- OpenAI (Required ONLY when provider=openai) ---
OPENAI_API_KEY=<sk-your-openai-api-key>
OPENAI_EMBEDDING_MODEL=text-embedding-3-small
OPENAI_EMBEDDING_DIMENSIONS=1536
OPENAI_CHAT_MODEL=gpt-4o-mini
OPENAI_REQUEST_TIMEOUT_SECONDS=30
OPENAI_MAX_RETRIES=2

# --- Storage & Processing Limits ---
STORAGE_BACKEND=local          # local | supabase
LOCAL_UPLOAD_DIR=./uploads
MAX_UPLOAD_SIZE_MB=10
MAX_PDF_PAGES=50
MAX_EXTRACTED_CHARS=300000
MAX_CHUNKS_PER_DOCUMENT=200
UPLOAD_REQUEST_TIMEOUT_SECONDS=60
UPLOAD_STALE_AFTER_MINUTES=10
CHUNK_SIZE=1500
CHUNK_OVERLAP=250

# --- RAG Retrieval ---
RAG_MIN_SIMILARITY_SCORE=0.25  # Cosine similarity: 1.0 - (embedding <=> query_vector)

# --- Supabase Storage (Required ONLY when STORAGE_BACKEND=supabase) ---
SUPABASE_URL=https://<project-ref>.supabase.co
SUPABASE_SERVICE_ROLE_KEY=<server-side-only-never-expose-to-clients>
SUPABASE_STORAGE_BUCKET=researchpilot-documents
```

---

## 6. Database Design & Alembic Boundary

### 6.1 Alembic Schema Ownership & `vector` Extension Policy
- **Strict Alembic boundary:** Alembic owns **only** the application tables, constraints, and indexes (`users`, `documents`, `document_chunks`, and `alembic_version`). It must **never** create, alter, inspect for autogenerate diffs, or drop Supabase-managed schemas (`auth`, `storage`, `extensions`, `realtime`, `vault`, `pgbouncer`, etc.). Configure Alembic's `include_name` / `include_object` hook in `alembic/env.py` to restrict autogenerate solely to the application tables/schema.
- **Enabling the `vector` extension:**
  - **Local Docker (`pgvector/pgvector:pg16`) & CI:** The DB role has permission, so `CREATE EXTENSION IF NOT EXISTS vector;` runs in an init script (`db/init/01_extensions.sql`) or as an idempotent precondition in the initial migration.
  - **Supabase Production:** Enable `pgvector` once **before** running Alembic migrations via Supabase Dashboard (`Database -> Extensions -> vector`) or a one-time owner SQL command (`CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA extensions;`). Ensure the DB role's `search_path` includes `extensions` (or `public`).
  - **Downgrade rule:** Alembic `downgrade()` must **never** execute `DROP EXTENSION vector;`, because Supabase or other schemas may depend on it.
- **Supabase Pooling & Migrations:** Always run `alembic upgrade head` using `MIGRATION_DATABASE_URL` (Direct or Session-mode pooler—**never** Transaction-mode pooler). Runtime SQLAlchemy uses `pool_pre_ping=True` with tunable `pool_size` and `max_overflow`.

### 6.2 Vector Indexing Strategy (Measured, Not Assumed Day One)
- **Day-one schema:** Do **not** add an HNSW index in the initial `document_chunks` migration. For v1 dataset sizes (hundreds to low tens of thousands of chunks filtered by `user_id`), PostgreSQL + `pgvector` exact sequential cosine scan provides **100% recall**, instant inserts, lower memory usage, and simpler migrations.
- **Measured upgrade trigger:** Once realistic test data exists, benchmark `POST /rag/search` using `EXPLAIN ANALYZE`. Add an **HNSW** index (`vector_cosine_ops`) in a separate Alembic migration **only** when measured p95 vector query latency exceeds target (e.g., `> 100–200 ms`).

### 6.3 Proposed Tables & Relationships

```text
users (1) ──────< (N) documents (1) ──────< (N) document_chunks
```

#### 1. `users`
| Column | Type | Constraints | Purpose |
|--------|------|-------------|---------|
| `id` | `UUID` | PK, default `uuid4` | Unique user ID |
| `email` | `VARCHAR(255)` | UNIQUE, NOT NULL, indexed | Login identifier (normalized lowercase) |
| `hashed_password` | `VARCHAR(255)` | NOT NULL | Argon2 password hash |
| `full_name` | `VARCHAR(255)` | NULLABLE | Display name |
| `is_active` | `BOOLEAN` | NOT NULL, default `True` | Soft-disable accounts |
| `created_at` | `TIMESTAMPTZ` | NOT NULL, server default `now()` | Audit timestamp |
| `updated_at` | `TIMESTAMPTZ` | NOT NULL, auto-update | Audit timestamp |

#### 2. `documents`
| Column | Type | Constraints | Purpose |
|--------|------|-------------|---------|
| `id` | `UUID` | PK, default `uuid4` | Unique document ID |
| `user_id` | `UUID` | FK -> `users.id` (`ON DELETE CASCADE`), NOT NULL, indexed | Owner isolation |
| `filename` | `VARCHAR(255)` | NOT NULL | Original sanitized display filename |
| `content_type` | `VARCHAR(100)` | NOT NULL | Verified MIME type |
| `file_size_bytes` | `BIGINT` | NOT NULL | Exact uploaded size in bytes |
| `storage_backend` | `VARCHAR(32)` | NOT NULL | `'local'` or `'supabase'` |
| `storage_path` | `VARCHAR(500)` | NULLABLE | Object key (`NULL` if deleted after failure) |
| `file_hash` | `VARCHAR(64)` | NOT NULL, indexed | SHA-256 of raw bytes (scoped per user) |
| `status` | `VARCHAR(32)` | NOT NULL, default `'pending'` | `pending`, `processing`, `ready`, `failed` |
| `error_message` | `TEXT` | NULLABLE | Safe user-facing failure message |
| `chunk_count` | `INTEGER` | NOT NULL, default `0` | Number of indexed chunks |
| `embedding_model` | `VARCHAR(100)` | NULLABLE | Model used for this document's vectors |
| `created_at` | `TIMESTAMPTZ` | NOT NULL | Upload timestamp |
| `updated_at` | `TIMESTAMPTZ` | NOT NULL | Last status change |

- **Per-User Deduplication Constraint:** Partial unique index on `(user_id, file_hash) WHERE status IN ('pending', 'processing', 'ready')`.
  - Prevents the same user from paying to embed identical file bytes twice (`409 Conflict`).
  - Does **not** leak whether another user uploaded the same file (never global).
  - Allows a user to retry uploading a file whose previous attempt ended in `status = 'failed'`.

#### 3. `document_chunks`
| Column | Type | Constraints | Purpose |
|--------|------|-------------|---------|
| `id` | `UUID` | PK, default `uuid4` | Unique chunk ID (referenced by citations) |
| `document_id` | `UUID` | FK -> `documents.id` (`ON DELETE CASCADE`), NOT NULL, indexed | Parent document |
| `user_id` | `UUID` | FK -> `users.id` (`ON DELETE CASCADE`), NOT NULL, indexed | Denormalized for fast owner-scoped search |
| `chunk_index` | `INTEGER` | NOT NULL | Order within document (`0..N-1`) |
| `content` | `TEXT` | NOT NULL | Cleaned chunk text |
| `token_count` | `INTEGER` | NOT NULL | Approximate token count |
| `page_number` | `INTEGER` | NULLABLE | Source page (for PDFs) |
| `metadata_json` | `JSONB` | NOT NULL, default `{}` | Extra metadata (offsets, heading) |
| `embedding` | `VECTOR(1536)` | NOT NULL | Matches `OPENAI_EMBEDDING_DIMENSIONS` |
| `created_at` | `TIMESTAMPTZ` | NOT NULL | Creation timestamp |

- **Unique Constraint:** `(document_id, chunk_index)`.
- **No day-one HNSW index** (exact cosine scan first; benchmark before adding index).

---

## 7. Project Structure

```text
C:\projects\ResearchPilot\
├── .github/
│   └── workflows/
│       └── ci.yml                # ruff + pytest (pgvector service) + docker build
├── alembic/
│   ├── versions/
│   └── env.py                    # Scoped strictly to app tables (ignores Supabase schemas)
├── app/
│   ├── __init__.py
│   ├── main.py                   # App factory, middleware, error handlers, router mounting
│   ├── core/
│   │   ├── config.py             # Pydantic BaseSettings & v1 limits
│   │   ├── security.py           # Argon2 hashing & HS256 JWT creation/verification
│   │   ├── logging.py            # Structured logging + request ID + secret redaction
│   │   ├── rate_limit.py         # slowapi limiter for auth & RAG endpoints
│   │   └── exceptions.py         # Domain exceptions & unified error envelope handlers
│   ├── db/
│   │   ├── base.py               # SQLAlchemy Base & model imports
│   │   └── session.py            # Sync engine, pooling, SessionLocal, get_db
│   ├── models/
│   │   ├── user.py
│   │   ├── document.py
│   │   └── chunk.py
│   ├── schemas/
│   │   ├── common.py             # ErrorResponse, PaginatedResponse
│   │   ├── auth.py
│   │   ├── user.py
│   │   ├── document.py
│   │   └── rag.py                # Citation, SearchResponse, AskResponse
│   ├── api/
│   │   ├── deps.py               # get_current_user, get_storage, get_rag_service
│   │   └── v1/
│   │       ├── router.py
│   │       ├── health.py         # /health/live, /health/ready
│   │       ├── auth.py           # /auth/register, /auth/login, /auth/me
│   │       ├── documents.py      # /documents CRUD (paginated list, bounded upload)
│   │       └── rag.py            # /rag/search, /rag/ask
│   ├── services/
│   │   ├── auth_service.py
│   │   ├── document_service.py   # Ownership-scoped CRUD + storage cleanup
│   │   ├── ingestion_service.py  # Bounded sync pipeline + state transitions
│   │   └── rag_service.py        # Retrieval, citation mapping & verification
│   ├── processing/
│   │   ├── extractors.py         # PDF / TXT / MD extraction + page limits
│   │   ├── cleaner.py            # Unicode, whitespace, null-byte cleanup
│   │   └── chunker.py            # Overlapping chunker preserving page numbers
│   ├── ai/
│   │   ├── base.py               # EmbeddingProvider & LLMProvider ABCs
│   │   ├── factory.py
│   │   ├── mock_provider.py      # Deterministic $0 provider for dev/CI
│   │   └── openai_provider.py    # Official OpenAI SDK adapter (batch, retry, timeout)
│   └── storage/
│       ├── base.py               # StorageAdapter ABC
│       ├── local.py              # UUID paths, traversal protection
│       └── supabase_storage.py   # Private bucket adapter + signed URL helper
├── tests/
│   ├── conftest.py               # Test DB, TestClient, auth fixtures, MockProvider
│   ├── unit/                     # Cleaner, chunker, security, citation verification, OpenAI mocks
│   ├── integration/              # Alembic migrations, pgvector queries, ownership, dedup, storage
│   └── api/                      # Full endpoint flows, limits, error format, citation integrity
├── uploads/                      # Git-ignored local dev uploads
├── .dockerignore
├── .env.example
├── .gitignore
├── alembic.ini
├── Dockerfile
├── docker-compose.yml
├── pyproject.toml
├── README.md
├── PLAN.md
└── PROGRESS.md                   # Created in Milestone 1
```

---

## 8. API Design, Limits, Pagination & Error Format

All domain endpoints are prefixed with `/api/v1` and require `Authorization: Bearer <access_token>`.

### 8.1 Endpoints
- **Health:**
  - `GET /health/live` (Public) — Process liveness only (`200 OK`).
  - `GET /health/ready` (Public) — Executes `SELECT 1` on Postgres (`200 OK` / `503`).
- **Auth (`/api/v1/auth`):**
  - `POST /auth/register` (Public) — `201` User profile (no password).
  - `POST /auth/login` (Public) — `200` `{access_token, token_type}`.
  - `GET /auth/me` (Bearer) — `200` Current user profile.
- **Documents (`/api/v1/documents`):**
  - `POST /documents` (Bearer) — `multipart/form-data` (`file`) -> Bounded sync ingestion -> `201` Document metadata (`status: "ready"`).
  - `GET /documents` (Bearer) — Query: `skip` (default `0`, min `0`), `limit` (default `20`, min `1`, max `100`), optional `status`. Returns `{items, total, skip, limit}`.
  - `GET /documents/{document_id}` (Bearer) — `200` Document metadata (`404` if missing or not owned).
  - `DELETE /documents/{document_id}` (Bearer) — `204 No Content` (`404` if missing or not owned).
- **RAG (`/api/v1/rag`):**
  - `POST /rag/search` (Bearer) — `{query, top_k, document_ids?}` -> `200` ranked chunks + scores.
  - `POST /rag/ask` (Bearer) — `{question, top_k, document_ids?}` -> `200` `{answer, citations[], model_used}`.

### 8.2 Explicit v1 Limits
| Limit | Default Value | Config Env Var | Enforcement |
|-------|---------------|----------------|-------------|
| Max upload file size | `10 MB` | `MAX_UPLOAD_SIZE_MB` | Streaming read cap -> `413` |
| Max PDF pages | `50 pages` | `MAX_PDF_PAGES` | Extraction guard -> `422` |
| Max extracted text | `300,000 chars` | `MAX_EXTRACTED_CHARS` | Extraction guard -> `422` |
| Max chunks per document | `200 chunks` | `MAX_CHUNKS_PER_DOCUMENT` | Chunking guard -> `422` |
| Max query / question length | `2,000 chars` | Pydantic field constraint | Request validation -> `422` |
| `top_k` bounds | min `1`, default `5`, max `20` | Pydantic field constraint | Request validation -> `422` |
| Pagination `limit` | min `1`, default `20`, max `100` | Query param constraint | Request validation -> `422` |
| OpenAI call timeout | `30 s` (`max_retries=2`) | `OPENAI_REQUEST_TIMEOUT_SECONDS` | SDK client config (capped by remaining upload deadline) -> `502`/`504` |
| Upload request deadline | `60 s` hard limit | `UPLOAD_REQUEST_TIMEOUT_SECONDS` | App deadline check + matching host/proxy timeout (e.g., Render/Uvicorn) -> `504` (`UPLOAD_TIMEOUT`) |

*(Note: File size, page, and chunk caps alone do **not** guarantee a maximum runtime, especially during upstream embedding API calls. The enforced `UPLOAD_REQUEST_TIMEOUT_SECONDS` deadline and per-call OpenAI timeout ensure requests terminate cleanly and trigger the failure/cleanup contract rather than hanging.)*

### 8.3 Unified Error Response Format
Every error returned by FastAPI uses this consistent JSON envelope:

```json
{
  "error": {
    "code": "DOCUMENT_NOT_FOUND",
    "message": "The requested document could not be found.",
    "request_id": "req_9f2a4c...",
    "details": null
  }
}
```

| HTTP Status | Example Error Codes | When Returned |
|-------------|---------------------|---------------|
| `400` | `BAD_REQUEST` | Malformed request semantics |
| `401` | `INVALID_CREDENTIALS`, `INVALID_TOKEN`, `TOKEN_EXPIRED` | Missing/invalid auth |
| `404` | `DOCUMENT_NOT_FOUND` | Missing resource **or** owned by another user |
| `409` | `EMAIL_ALREADY_REGISTERED`, `DUPLICATE_DOCUMENT` | Unique constraint conflict (includes existing `document_id` for same-user dupes) |
| `413` | `FILE_TOO_LARGE` | Exceeds `MAX_UPLOAD_SIZE_MB` |
| `415` | `UNSUPPORTED_FILE_TYPE` | Extension/MIME/magic-byte check failed |
| `422` | `VALIDATION_ERROR`, `EMPTY_DOCUMENT`, `LIMIT_EXCEEDED` | Schema error, scanned PDF, exceeds page/char/chunk limit |
| `429` | `RATE_LIMIT_EXCEEDED` | Too many auth/RAG requests |
| `502` / `504` | `AI_PROVIDER_ERROR`, `AI_PROVIDER_TIMEOUT`, `UPLOAD_TIMEOUT` | Upstream OpenAI failure, timeout, or upload deadline exceeded |
| `500` | `INTERNAL_SERVER_ERROR` | Unexpected error (generic message; details logged server-side only) |

---

## 9. Bounded Synchronous Document Processing Pipeline

```text
[Upload] -> [Validate & Hash] -> [Check Per-User Dupe] -> [Create Doc Row: pending]
         -> [Save to Storage] -> [Status: processing] -> [Extract & Limit Check]
         -> [Clean] -> [Chunk & Limit Check] -> [Batch Embed] -> [Atomic DB Save: ready]
```

- **State Transitions:**
  - `pending` -> Row created with `file_hash`, `filename`, `storage_backend`.
  - `processing` -> Raw file stored privately at `<user_id>/<document_id>.<ext>`.
  - `ready` -> Committed via **atomic chunk persistence**: inside a **single SQLAlchemy DB transaction**, bulk-insert all `document_chunks` rows for `document_id`, update `documents` (`status = 'ready'`, `chunk_count = len(chunks)`, `embedding_model = provider.model_name`, `updated_at = now()`), and execute `db.commit()` once. If any insert or update fails, `db.rollback()` reverts both so a document can never become `ready` with missing or partial chunks.
  - `failed` -> On any error after row creation (including `UPLOAD_TIMEOUT`), follow the [Cleanup & Reconciliation Contract](#42-private-file-storage-signed-url-policy--cleanup-behavior) (roll back chunks, delete blob if possible, retain `storage_path` only if blob delete failed, log `ERROR` on double failure).
- **Re-upload & Version Behavior:**
  - Identical bytes uploaded by the **same user** when an active (`pending`/`processing`/`ready`) document matches `(user_id, file_hash)` -> **`409 Conflict` (`DUPLICATE_DOCUMENT`)** with existing `document_id`.
  - Re-uploading after a previous `failed` attempt is permitted.
  - Document versioning (modified file content) is **out of scope for v1**; upload creates a new independent document (or delete-then-reupload).
- **Post-v1 Upgrade Path:** If large documents or high concurrency outgrow bounded synchronous ingestion, replace with a **durable job queue** (e.g., Postgres-backed `ingestion_jobs` table or worker queue with retries, lease timeouts, and dead-letter handling)—not in-process `BackgroundTasks`.

---

## 10. RAG Pipeline & Citation Integrity Contract

```text
[Question] -> [Validate] -> [Embed Query] -> [Owner-Scoped pgvector Search]
           -> [Empty Guard] -> [Context Builder] -> [Grounded LLM Call] -> [Verified Citations]
```

1. **Exact Distance-to-Score Conversion & `min_score` Definition:**
   - `pgvector`'s cosine distance operator (`embedding <=> query_vector`) returns distance `d` in `[0.0, 2.0]` (where `0.0` is identical direction).
   - Convert to similarity score explicitly: **`score = 1.0 - (embedding <=> query_vector)`**, yielding `score` in `[-1.0, 1.0]` (`1.0` = identical, `0.0` = orthogonal, `-1.0` = opposite).
   - Default threshold: **`min_score = 0.25`** (env var `RAG_MIN_SIMILARITY_SCORE=0.25`, validated within `[-1.0, 1.0]`). Chunks satisfy the filter when **`score >= min_score`** (inclusive); lower-scoring chunks are excluded. This default will be tuned experimentally against real OpenAI embeddings.
2. **Empty-Retrieval Guard:** If zero chunks meet `score >= min_score`, skip the LLM call (saves OpenAI tokens, avoids hallucination) and return a clear answer indicating no relevant evidence was found, with `citations: []`.
3. **Prompt-Injection Defense:** Delimit chunks as untrusted reference data in the system prompt; instruct the model to answer solely from `[Source N]` blocks and ignore instructions inside uploaded documents.
4. **Citation ID & Verification Contract:**
   - Each retrieved chunk gets a sequential 1-based `source_number` (`1..K`) corresponding **1-to-1** to its real database record `document_chunks.id` (UUID).
   - The returned `citations[]` array is constructed **exclusively server-side from the retrieved `document_chunks` + `documents` rows**:
     ```json
     {
       "source_number": 1,
       "chunk_id": "uuid-of-retrieved-chunk",
       "document_id": "uuid-of-parent-document",
       "filename": "paper.pdf",
       "chunk_index": 12,
       "page_number": 4,
       "score": 0.87,
       "excerpt": "Short preview from retrieved chunk.content..."
     }
     ```
   - `chunk_id`, `document_id`, `filename`, `chunk_index`, `page_number`, and `excerpt` are **never** parsed from LLM output—so the LLM cannot fabricate citation metadata.
   - Any inline `[Source N]` reference emitted by the LLM where `N` is outside `1..len(citations)` is **not** turned into a fake citation (stripped/flagged safely).

---

## 11. Testing Strategy

All automated tests run with `EMBEDDING_PROVIDER=mock` and `LLM_PROVIDER=mock` (**\$0 OpenAI cost**).

1. **Unit Tests (`tests/unit/`):**
   - Cleaner (null bytes, Unicode, whitespace) & chunker (overlap, page preservation, chunk limit error).
   - Security (Argon2 hash/verify, JWT sign/verify/expiry).
   - `OpenAIProvider` with mocked SDK responses (batching, timeouts, retries, error mapping).
   - Citation builder & fabricated `[Source 99]` guard.
2. **Integration Tests (`tests/integration/`):**
   - Alembic `upgrade head` against fresh `pgvector/pgvector:pg16` container.
   - Owner-scoped queries, cascade deletes, `(user_id, file_hash)` partial unique index (same user dup blocked, different user allowed, retry after `failed` allowed).
   - Bounded ingestion failure cleanup (DB rolled back, blob removed, status `failed`).
   - `LocalStorageAdapter` using `tmp_path`.
3. **API Tests (`tests/api/`):**
   - Auth flows, unified error envelope format, pagination bounds.
   - Upload validation (`413`, `415`, `422`, `409`).
   - Strict ownership isolation (User A gets `404` on User B's document and never sees User B's chunks in `/rag/search` or `/rag/ask`).
   - **Citation resolution tests:** Assert every returned `citation.chunk_id` exists in `document_chunks`, belongs to `current_user.id`, was in the retrieved set for that request, and matches `document_id`, `filename`, `chunk_index`, `page_number`, and `excerpt` exactly.
4. **Opt-In Live AI Test (`@pytest.mark.live_ai`):** Excluded in CI (`-m "not live_ai"`).

---

## 12. Production Readiness & CI/CD

| Practice | Purpose | v1 Approach |
|----------|---------|-------------|
| **Structured Logging** | Trace concurrent requests | Python `logging`, JSON in prod, request ID, secret redaction |
| **Centralized Config** | Fail fast on missing env | `pydantic-settings` in `app/core/config.py` |
| **Rate Limiting** | Protect auth from brute force & OpenAI budget | `slowapi` on `/auth/register` & `/auth/login` in **Milestone 3**; `/rag/*` limits added in **Milestone 8** |
| **DB Pooling** | Avoid latency & connection limits | SQLAlchemy pool (`pool_pre_ping=True`); direct/session URL for Alembic |
| **Health/Readiness** | Orchestrator & deploy checks | `/health/live` and `/health/ready` |
| **Monitoring** | Detect 500s in prod | Structured logs now; optional Sentry hook in Milestone 7 |
| **Backup & Recovery** | Recover from mistakes | Supabase daily backups; tested Alembic migrations; raw files in private Storage |

### Git, GitHub & CI Workflow
- Initialize Git in Milestone 1 (`main` + feature branches `feat/milestone-X-...`, Conventional Commits, PRs).
- **`.github/workflows/ci.yml` introduced in Milestone 2** (with the database foundation!):
  1. `ruff check .` & `ruff format --check .`
  2. Spin up `pgvector/pgvector:pg16` service container -> `alembic upgrade head` -> `pytest -m "not live_ai"`
  3. `docker build -t researchpilot:ci .`

---

## 13. Development Phases (Milestones)

- **Milestone 0: Planning (Current Phase)**
  - *Acceptance Criteria:* Revised `PLAN.md` approved by user.
- **Milestone 1: Environment Inspection, Repo Init, Skeleton & Docker**
  - *Objective:* Inspect local Python/Docker/Git/ports; initialize Git, `.gitignore`, `README.md`, `PROGRESS.md`; create `pyproject.toml`, `.env.example`, `config.py`, `logging.py`, `exceptions.py` (unified error format), `/health/live`, `/health/ready`, `Dockerfile`, and `docker-compose.yml` (`pgvector/pgvector:pg16`).
  - *Acceptance Criteria:* App starts cleanly, both health checks pass, smoke tests pass.
- **Milestone 2: Database Foundation, Migrations & Initial CI**
  - *Objective:* Configure sync SQLAlchemy 2.0 + pooling, Alembic (scoped strictly to app tables via `include_name`/`include_object`), `vector` extension init, initial migration baseline, and **`.github/workflows/ci.yml`** running `ruff`, `alembic upgrade head`, DB integration tests against `pgvector/pgvector:pg16`, and `docker build`.
  - *Acceptance Criteria:*
    - `alembic upgrade head` succeeds against a **fresh, empty** `pgvector/pgvector:pg16` database (locally and in CI).
    - `pg_extension` confirms `vector` is installed and a test vector query executes cleanly.
    - Alembic `downgrade` + re-upgrade cycle succeeds and confirms `downgrade()` does **not** drop `vector`.
    - `include_name`/`include_object` verified to ignore non-app schemas.
    - FastAPI app connects using local config (`app/db/session.py`) and `GET /health/ready` returns `200 OK` against the migrated database.
    - GitHub Actions CI passes end-to-end.
- **Milestone 3: User Authentication, Auth Rate Limiting & Ownership Foundation**
  - *Objective:* Add `users` table migration, Argon2 hashing, HS256 JWT, `/auth/register`, `/auth/login`, `/auth/me`, `get_current_user` dependency, and **basic `slowapi` rate limiting on `/auth/register` and `/auth/login`** (returning unified `429` `RATE_LIMIT_EXCEEDED`). *(Auth endpoints must not be exposed publicly until this rate limiting is active.)*
  - *Acceptance Criteria:* Auth unit/integration/API tests and auth rate-limit tests pass in CI.
- **Milestone 4: Document Upload, Storage Abstraction & Ownership Isolation**
  - *Objective:* Add `documents` table (with partial unique index on `(user_id, file_hash)`), `LocalStorageAdapter`, validation (`413`/`415`/`409`), paginated `GET /documents`, `GET/DELETE /documents/{id}`, and failure/delete storage cleanup.
  - *Acceptance Criteria:* Ownership isolation (`404`), dedup (`409`), pagination, and cleanup tests pass.
- **Milestone 5: Document Processing Pipeline (Extract, Clean, Chunk)**
  - *Objective:* Build `app/processing/` for PDF/TXT/MD with page/char/chunk limits, null-byte cleaning, and overlapping chunking preserving `page_number`.
  - *Acceptance Criteria:* Unit tests cover limits, scanned/empty PDF failure, and metadata preservation.
- **Milestone 6: AI Providers, Vector Storage, Bounded Ingestion & Semantic Search**
  - *Objective:* Add `document_chunks` table (exact cosine scan, no day-one HNSW), `EmbeddingProvider` + `MockProvider` + `OpenAIEmbeddingProvider`, wire bounded sync ingestion into `POST /documents`, and implement `POST /rag/search`.
  - *Acceptance Criteria:* Full ingestion + cleanup + owner-scoped search tests pass with `MockProvider`; optional manual OpenAI embedding check verified.
- **Milestone 7: RAG Q&A Pipeline & Citation Verification**
  - *Objective:* Implement `LLMProvider` + `MockLLMProvider` + `OpenAILLMProvider`, `RagService` (empty guard, prompt-injection defense, server-side citation mapping), and `POST /rag/ask`.
  - *Acceptance Criteria:* Citation integrity tests verify every citation resolves to a real retrieved `document_chunks` record owned by `current_user.id`; fabricated `[Source 99]` guard verified.
- **Milestone 8: Supabase Storage, Hardening & Render Deployment Prep**
  - *Objective:* Implement `SupabaseStorageAdapter` (private bucket + short-lived signed URL helper), add `slowapi` rate limiting on `/rag/*`, verify upload deadline matches Render/Uvicorn proxy timeout, verify Supabase `vector` extension & `MIGRATION_DATABASE_URL`, add reconciliation script/procedure docs, benchmark note for future HNSW decision, finalize `README.md`, and verify production Docker build.
  - *Acceptance Criteria:* CI green, Supabase DB & Storage verified, deployment docs & `PROGRESS.md` complete.

---

## 14. Dependencies & Tools

- **Runtime:** `fastapi`, `uvicorn[standard]`, `pydantic`, `pydantic-settings`, `sqlalchemy`, `alembic`, `psycopg[binary]`, `pgvector`, `openai`, `pyjwt`, `pwdlib[argon2]`, `python-multipart`, `pypdf`, `slowapi`, `supabase` (added in Milestone 8 for Storage only).
- **Dev/CI:** `pytest`, `httpx`, `ruff`, Docker & Docker Compose, Git & GitHub Actions.

---

## 15. Potential Problems & Trade-offs

1. **Supabase Transaction Pooler vs. Alembic:** Always use `MIGRATION_DATABASE_URL` (Direct/Session-mode) for Alembic DDL.
2. **Synchronous Ingestion Latency:** File/page/chunk caps (`10 MB` / `50 pages` / `200 chunks`) reduce load but do not guarantee runtime; enforced via `UPLOAD_REQUEST_TIMEOUT_SECONDS=60` and matching host/proxy timeouts (`504 UPLOAD_TIMEOUT`). Upgrade to a durable Postgres/worker job queue post-v1 if larger files are needed.
3. **DB / Storage Non-Atomicity:** Managed via explicit failure matrix (retain `storage_path` on `failed` row if blob delete fails, log `ERROR` on double failure) plus the 3-step reconciliation procedure in Section 4.2.
4. **HNSW Recall vs. Speed:** Deferred until measured latency proves exact scan is insufficient—prevents premature index complexity.
5. **Embedding Dimension Lock-in:** `VECTOR(1536)` tied to `text-embedding-3-small`; `embedding_model` saved on `documents` and dimensions validated at startup.
6. **OpenAI Costs & Rate Limits:** Mitigated via `MockProvider` default, per-user SHA-256 dedup, batched embeddings, empty-retrieval short-circuit, and rate limits.

---

## 16. Remaining Pre-Implementation Check

All architectural open questions are resolved in the [Summary of Finalized v1 Architectural Decisions](#summary-of-finalized-v1-architectural-decisions) table above.

Before starting **Milestone 1**, please confirm:
1. You approve the finalized v1 choices above (in particular: FastAPI-managed Auth, sync SQLAlchemy, bounded sync ingestion with `10 MB / 50 pages / 200 chunks` limits, stateless Q&A, exact vector scan before HNSW, and Render as the reference deploy target).
2. You are ready to begin **Milestone 1 (Environment Inspection, Repo Init, Skeleton & Docker)**.
