# ResearchPilot — Implementation Progress

## Current Status
- **Active Milestone:** Completed (Milestones 0–8 all implemented and approved)
- **Overall State:** v1 Implementation Complete
- **Last Updated:** 2026-12-23

## Completed Milestones
- [x] Milestone 0: Planning (`PLAN.md` Revision 4 approved)
- [x] Milestone 1: Environment Inspection, Repo Init, Skeleton & Docker *(approved)*
- [x] Milestone 2: Database Foundation, Migrations & Initial CI *(approved)*
- [x] Milestone 3: User Authentication, Auth Rate Limiting & Ownership Foundation *(approved)*
- [x] Milestone 4: Document Upload, Storage Abstraction & Ownership Isolation *(approved)*
- [x] Milestone 5: Document Processing Pipeline (Extract, Clean, Chunk) *(approved)*
- [x] Milestone 6: AI Providers, Vector Storage, Bounded Ingestion & Semantic Search *(approved)*
- [x] Milestone 7: RAG Q&A Pipeline & Citation Verification *(approved)*
- [x] Milestone 8: Supabase Storage, Hardening & Render Deployment Prep *(approved)*
- [x] Milestones 9–11: Frontend Workbench, Auth, Document Library, RAG Q&A & E2E Browser Verification *(awaiting review)*

## Milestone 8 Log
- **Completed:**
  - Extended `StorageAdapter` (`app/storage/base.py`) and `LocalStorageAdapter` (`app/storage/local.py`) with `list_objects(older_than=...)`.
  - Implemented `SupabaseStorageAdapter` (`app/storage/supabase_storage.py`, exported via `app/storage/__init__.py`) using `httpx` against Supabase Storage REST endpoints with server-side `SUPABASE_SERVICE_ROLE_KEY`, private bucket support, idempotent `delete()`, recursive `list_objects()`, and `create_signed_url()` enforcing `60–300 s` TTL.
  - Wired `SupabaseStorageAdapter` into `app/api/deps.py` (`get_storage_adapter()`) and added `SUPABASE_URL`/`SUPABASE_SERVICE_ROLE_KEY` production validation + `/rag/*` rate-limit settings in `app/core/config.py`.
  - Converted `app/api/v1/rag.py` to `create_rag_router(limiter, settings)` and wired into `app/api/v1/router.py` with `slowapi` rate limits (`30/minute` on `/rag/search`, `20/minute` on `/rag/ask`).
  - Implemented 3-step storage & DB reconciliation CLI (`app/storage/reconcile.py`: stale `pending`/`processing` rows, `failed` rows with remaining blobs, orphan storage blobs older than grace period, `--dry-run` support).
  - Updated `app/api/v1/documents.py` to `status.HTTP_413_CONTENT_TOO_LARGE` (eliminating the HTTP 413 deprecation warning).
  - Updated `Dockerfile` CMD (`--port ${PORT:-8000} --proxy-headers --timeout-keep-alive 65`) and finalized `README.md` with Supabase, Render, reconciliation, and HNSW benchmarking documentation.
  - Created `learning/08-supabase-hardening-and-deployment.md` and updated `learning/README.md`.
- **Files Created / Modified:**
  - `app/storage/__init__.py`, `app/storage/base.py`, `app/storage/local.py`, `app/storage/supabase_storage.py`, `app/storage/reconcile.py`
  - `app/core/config.py`, `app/api/deps.py`, `app/api/v1/rag.py`, `app/api/v1/router.py`, `app/api/v1/documents.py`
  - `Dockerfile`, `README.md`, `PROGRESS.md`, `REVIEW.md`
  - `tests/unit/test_supabase_and_reconcile.py`, `tests/api/test_documents_unit_api.py`
  - `learning/README.md`, `learning/08-supabase-hardening-and-deployment.md`
- **Commands Executed:**
  - `ruff check .` — `All checks passed!` (exit `0`)
  - `ruff format --check .` — `90 files already formatted` (exit `0`)
  - `pytest -m "not live_ai" -rs` (without `DATABASE_URL`) — `86 passed, 10 skipped, 1 warning in 3.97s` (exit `0`)
  - `alembic upgrade head` — exit `0`
  - `pytest -m "not live_ai" -rs` (with `DATABASE_URL` against `pgvector/pgvector:pg16`) — `96 passed, 1 warning` (`0 skipped`, exit `0`)
  - `docker compose up --build -d --wait` → `GET http://127.0.0.1:8000/health/ready` → `{"status":"ready","database":"ok"}` → `docker compose down` (exit `0`)
  - **Review corrections applied:**
    - Added prefix pagination (`offset += page_size` until empty or `< page_size`) to `SupabaseStorageAdapter.list_objects()` (`app/storage/supabase_storage.py`) and added `test_supabase_storage_list_objects_paginates_and_reconciles_orphans` (`tests/unit/test_supabase_and_reconcile.py`) verifying multi-page age filtering and orphan cleanup across both pages.
    - Clarified in `README.md` and `learning/08-supabase-hardening-and-deployment.md` that Uvicorn `--timeout-keep-alive 65` governs idle HTTP connections only, whereas upload-processing duration is bounded in-app by `UPLOAD_REQUEST_TIMEOUT_SECONDS=60` and OpenAI timeouts alongside Render's proxy request timeout.
- **Tests Performed & Results:**
  - Without `DATABASE_URL` (post-correction): `87 passed, 10 skipped, 1 warning in 4.50s` (skipped: 3 `test_auth_api.py`, 2 `test_database_foundation.py`, 2 `test_documents_integration.py`, 2 `test_ingestion_and_search.py`, 1 `test_rag_ask_integration.py`).
  - Prior DB-enabled run (before pagination fix, DB/SQL unchanged): `96 passed, 0 skipped, 1 warning`.
  - `ruff check .` → `All checks passed!`; `ruff format --check .` → `90 files already formatted`.
- **Database & Migration Status:**
  - Latest Alembic revision: `0004_create_document_chunks` (head). Tables: `users`, `documents`, `document_chunks`.
- **Git / CI Status:**
  - Local Git on `main`; remote GitHub push & live Supabase/Render deployment remain user-controlled manual steps when ready.
- **Unresolved Bugs or Decisions:**
  - Non-blocking `StarletteDeprecationWarning` (`httpx` vs. `httpx2` in `starlette.testclient`) tracked since Milestone 1.
  - Live Supabase Storage / Supabase DB / Render / live OpenAI smoke tests were not executed (no remote credentials requested or modified).
- **Exact Next Task:**
  - Review frontend implementation (`frontend/`) and authenticate GitHub (`gh` plugin) / Supabase MCP if you want remote push, CI verification, and live Supabase provisioning executed from this session.
