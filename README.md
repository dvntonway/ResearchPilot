# ResearchPilot

AI-powered research assistant backend built with **Python 3.12**, **FastAPI**, **PostgreSQL + `pgvector`**, **SQLAlchemy 2.0**, **Alembic**, **Docker**, and provider-agnostic **RAG** (with **OpenAI** and zero-cost **`MockProvider`** support).

## Documentation

- **[PLAN.md](./PLAN.md)** — Approved architecture (Revision 4), database design, API contracts, limits, and milestones.
- **[AGENTS.md](./AGENTS.md)** — Permanent workflow & mentorship instructions.
- **[PROGRESS.md](./PROGRESS.md)** — Implementation status and handoff log.
- **[REVIEW.md](./REVIEW.md)** — Latest milestone review package.
- **[learning/](./learning/README.md)** — Technical textbook explaining concepts behind the implemented code.

## Architecture Summary

- **Modular Monolith:** `app/api/v1/` (HTTP/DTOs) → `app/services/` (business logic, ownership, ingestion, RAG) → `app/processing/` (pure PDF/TXT/MD extraction, cleaning, chunking), `app/ai/` (swappable `Mock` / `OpenAI` embeddings & LLM), `app/storage/` (`LocalStorageAdapter` / private `SupabaseStorageAdapter`), and `app/models/` (SQLAlchemy 2.0 + `pgvector`).
- **Ownership & Security:** FastAPI-managed Argon2id + HS256 JWT auth; every query filters by `current_user.id` and returns `404` for non-owned IDs; rate limiting (`slowapi`) on `/auth/*` and `/rag/*`; server-side citation construction from verified `document_chunks` rows.

## Quick Start (Local Python)

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
Copy-Item .env.example .env
uvicorn app.main:app --reload --port 8000
```

## Quick Start (Frontend — React + TypeScript + Vite)

With the FastAPI backend running on port `8000`:

```powershell
cd frontend
npm install
Copy-Item .env.example .env   # Optional: leave VITE_API_BASE_URL empty to use Vite's /api proxy
npm run dev
```

Visit `http://localhost:5173/`. Vite proxies `/api/*` and `/health/*` to `http://127.0.0.1:8000`.

Frontend checks:
```powershell
cd frontend
npm run lint    # TypeScript typecheck
npm test        # Vitest + Testing Library
npm run build   # Production bundle in frontend/dist/
```

## Quick Start (Docker Compose)

> Requires Docker Desktop running.

```powershell
docker compose up --build
```

- Liveness: `GET http://localhost:8000/health/live`
- Readiness: `GET http://localhost:8000/health/ready` *(executes `SELECT 1` against PostgreSQL)*
- OpenAPI docs (when `DEBUG=true` and `APP_ENV!=production`): `http://localhost:8000/docs`

## Running Tests & Linting

```powershell
ruff check .
ruff format --check .

# DB-free unit + API suite ($0 OpenAI cost)
pytest -m "not live_ai" -rs

# Full suite including live pgvector integration tests
$env:DATABASE_URL="postgresql+psycopg://researchpilot:researchpilot@127.0.0.1:5432/researchpilot"
alembic upgrade head
pytest -m "not live_ai" -rs
```

## Production Deployment (Supabase + Render)

1. **Supabase PostgreSQL:**
   - Enable `pgvector` once via Dashboard (`Database -> Extensions -> vector`) or owner SQL before migrating.
   - Keep Supabase Data API (PostgREST) disabled / grant zero privileges to `anon` and `authenticated` on app tables (`users`, `documents`, `document_chunks`).
   - Set `MIGRATION_DATABASE_URL` to Supabase's **Direct** or **Session-mode** pooler URL (never Transaction mode) and run `alembic upgrade head`.
2. **Supabase Storage:**
   - Create private bucket `researchpilot-documents` with **`public = false`**.
   - Set `STORAGE_BACKEND=supabase`, `SUPABASE_URL`, and `SUPABASE_SERVICE_ROLE_KEY` (backend-only).
3. **Render Web Service (Docker):**
   - Deploy `Dockerfile` (listens on `${PORT:-8000}` with `--proxy-headers` and `--timeout-keep-alive 65`; note `--timeout-keep-alive` only governs idle HTTP connections, while upload-processing duration is bounded in-app by `UPLOAD_REQUEST_TIMEOUT_SECONDS=60` and OpenAI timeouts plus Render's own proxy request timeout).
   - Set `APP_ENV=production`, `DEBUG=false`, strong `JWT_SECRET_KEY` (≥ 32 chars), `EMBEDDING_PROVIDER=openai`, `LLM_PROVIDER=openai`, and `OPENAI_API_KEY`.
   - Configure Render health check path to `/health/ready`.
4. **Storage & DB Reconciliation:**
   - Run `python -m app.storage.reconcile --dry-run` (or without `--dry-run`) to clean stale `pending`/`processing` rows (`> UPLOAD_STALE_AFTER_MINUTES`), retry failed-row blob deletions, and delete orphan blobs older than 1 hour.
5. **Measured HNSW Indexing Note:**
   - v1 uses exact cosine scan (`100%` recall, no day-one HNSW index). Once production data grows, benchmark `POST /api/v1/rag/search` with `EXPLAIN ANALYZE` and add an HNSW index (`vector_cosine_ops`) in a new Alembic migration only if p95 latency exceeds `100–200 ms`.
