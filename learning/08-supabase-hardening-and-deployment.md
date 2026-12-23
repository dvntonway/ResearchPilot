# 08 — Supabase Storage, Production Hardening & Render Deployment

> **Milestone:** 8 — Supabase Storage, Hardening & Render Deployment Prep  
> **Prerequisites:** [`04-document-storage-and-ownership.md`](./04-document-storage-and-ownership.md), [`07-rag-pipeline-and-citations.md`](./07-rag-pipeline-and-citations.md)

---

## 1. Concept

Moving from local development to production requires solving three operational problems:
- **Durable private file storage** (`SupabaseStorageAdapter`) because container disks are ephemeral.
- **Abuse & budget protection** (`slowapi` rate limiting on `/rag/search` and `/rag/ask`, `--proxy-headers`, `--timeout-keep-alive 65`).
- **Consistency recovery** (`app/storage/reconcile.py`) for rare crash/network failures between PostgreSQL and object storage.

## 2. Why It Exists

- **Ephemeral container disks:** Render and similar container hosts wipe local `./uploads/` on every redeploy or restart.
- **OpenAI API budget protection:** Without rate limiting on `/rag/ask` and `/rag/search`, a single client loop could burn through API credits.
- **Reverse proxies:** Behind Render's load balancer, `uvicorn` sees the proxy's IP unless `--proxy-headers` is enabled.

## 3. Intuition

Think of **storage reconciliation** like a nightly store inventory audit: most sales record cleanly in both the cash register (PostgreSQL) and the warehouse (Supabase Storage), but if the power flickers mid-sale, the audit finds any half-finished receipts or unreferenced boxes and cleans them up.

## 4. How It Works

### Private Supabase Storage & Signed URLs
`SupabaseStorageAdapter` talks to Supabase Storage REST endpoints using `SUPABASE_SERVICE_ROLE_KEY` **strictly on the server**. Buckets must be `public = false`. If a download link is ever needed, `create_signed_url()` enforces `60 <= expires_in_seconds <= 300`.

### 3-Step Reconciliation (`app/storage/reconcile.py`)
1. **Stale in-flight rows:** `status IN ('pending', 'processing')` older than `10` minutes → mark `failed` (`"Processing interrupted"`), delete blob, clear `storage_path`.
2. **Failed rows with remaining blobs:** `status == 'failed' AND storage_path IS NOT NULL` → retry `storage.delete()` and clear `storage_path`.
3. **Orphan blobs:** Objects older than `60` minutes not referenced by any `documents.storage_path` → delete.

## 5. ResearchPilot Implementation

- `app/storage/supabase_storage.py` — `SupabaseStorageAdapter` (`save`, `delete`, `exists`, `list_objects`, `create_signed_url`).
- `app/storage/reconcile.py` — `reconcile_storage()` + CLI `python -m app.storage.reconcile [--dry-run]`.
- `app/api/v1/rag.py` & `app/api/v1/router.py` — `create_rag_router(limiter, settings)` rate-limiting `/rag/search` (`30/minute`) and `/rag/ask` (`20/minute`).
- `Dockerfile` — `--port ${PORT:-8000} --proxy-headers --timeout-keep-alive 65` (keep-alive controls idle connections only; upload request duration is bounded inside the app by `UPLOAD_REQUEST_TIMEOUT_SECONDS=60` and OpenAI timeouts, alongside Render's proxy request timeout).
- `README.md` — Supabase, Render, reconciliation, and HNSW benchmarking instructions.

## 6. Key Takeaways

- Never expose `SUPABASE_SERVICE_ROLE_KEY` to clients or use public buckets for private documents.
- Keep `LocalStorageAdapter` for offline dev/CI and swap to `SupabaseStorageAdapter` via `STORAGE_BACKEND=supabase` in production.
- Measure `EXPLAIN ANALYZE` on real data before adding an HNSW index.
