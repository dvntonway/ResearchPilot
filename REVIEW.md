# Milestone 8 Review Package — `REVIEW.md` (Updated Post-Review)

> **For Independent Reviewer:** This file summarizes the Milestone 8 mandatory correction (**paginated Supabase object listing**) and documentation clarification. Source-of-truth architecture is in `PLAN.md` (Revision 4); permanent instructions are in `AGENTS.md`.

## 1. Corrections Addressed

1. **Paginated `SupabaseStorageAdapter.list_objects()` (`app/storage/supabase_storage.py`):**
   - `_walk(prefix)` now loops with `offset = 0`, incrementing `offset += page_size` (`1000` default) until `page_items` is empty or `len(page_items) < page_size`.
   - Added `test_supabase_storage_list_objects_paginates_and_reconciles_orphans` in `tests/unit/test_supabase_and_reconcile.py` verifying that `list_objects(older_than=..., page_size=2)` fetches both pages, applies age filtering across both pages, and `reconcile_storage()` deletes orphans from both page 1 (`u1/orphan1.pdf`) and page 2 (`u1/orphan2_page2.pdf`) while preserving `u1/active.pdf` and `u1/fresh_page2.pdf`.
2. **Clarified Uvicorn keep-alive vs. request timeout (`README.md`, `learning/08-supabase-hardening-and-deployment.md`):**
   - Explicitly states that `--timeout-keep-alive 65` controls **idle HTTP keep-alive connections only**—not upload request duration. Upload-processing duration is bounded inside the app by `UPLOAD_REQUEST_TIMEOUT_SECONDS=60` and OpenAI timeouts, alongside Render's own proxy request timeout.

## 2. Exact Test Results

```text
.\.venv\Scripts\ruff.exe check .            -> All checks passed! (exit 0)
.\.venv\Scripts\ruff.exe format --check .   -> 90 files already formatted (exit 0)

# Post-correction run WITHOUT DATABASE_URL:
.\.venv\Scripts\pytest.exe -m "not live_ai" -rs
-> 87 passed, 10 skipped, 1 warning in 4.50s (exit 0)
   Skipped (existing live-DB integration tests):
   - 3 in tests/api/test_auth_api.py
   - 2 in tests/integration/test_database_foundation.py
   - 2 in tests/integration/test_documents_integration.py
   - 2 in tests/integration/test_ingestion_and_search.py
   - 1 in tests/integration/test_rag_ask_integration.py

# Earlier pre-correction DB-enabled run & Compose check (DB/SQL/Docker unchanged):
-> 96 passed, 0 skipped, 1 warning (exit 0)
-> docker compose up --build -d --wait -> /health/ready {"status":"ready","database":"ok"} (exit 0)
```

## 3. Files Changed in This Pass

- `app/storage/supabase_storage.py` — paginated `_walk(prefix)` in `list_objects()`.
- `tests/unit/test_supabase_and_reconcile.py` — multi-page listing & orphan reconciliation test.
- `README.md` & `learning/08-supabase-hardening-and-deployment.md` — clarified `--timeout-keep-alive 65`.
- `PROGRESS.md` & `REVIEW.md` — updated with exact results.

## 4. Status

Ready for **Milestone 8 re-review**.
