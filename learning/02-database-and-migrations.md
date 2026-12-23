# 02 — Database Foundation, Connection Pooling, Alembic & CI

> **Milestone:** 2 — Database Foundation, Migrations & Initial CI  
> **Prerequisites:** [`00-project-overview.md`](./00-project-overview.md), [`01-skeleton-and-docker.md`](./01-skeleton-and-docker.md)

---

## 1. Concept

Before creating `users`, `documents`, or `document_chunks` tables, we build a reliable **database foundation**:
- Synchronous **SQLAlchemy 2.0** engine with connection pooling (`app/db/session.py`)
- Declarative `Base` with strict **Alembic schema scoping** (`app/db/base.py`)
- Versioned **Alembic** migrations with a safe `pgvector` baseline (`alembic/`)
- Live `SELECT 1` readiness probe wired into `GET /health/ready`
- Automated **GitHub Actions CI** (`.github/workflows/ci.yml`)

## 2. Why It Exists

- Creating a new database connection on every HTTP request wastes tens of milliseconds and exhausts PostgreSQL connection limits.
- Editing database tables manually in a dashboard causes "works on my laptop, crashes in production" drift.
- On managed hosts like **Supabase**, internal schemas (`auth`, `storage`, `extensions`, `realtime`) live in the same database—an unscoped Alembic autogenerate could try to drop them.

## 3. Intuition

Think of **connection pooling** like a taxi stand: instead of building a brand-new car for every passenger and scrapping it afterward, you keep a small fleet ready to reuse. `pool_pre_ping=True` checks the engine starts before handing the keys to a request.

Think of **Alembic** like Git for your database schema: every change is a numbered commit (`0001_baseline_pgvector`, `0002_create_users`, ...) that can be applied cleanly on any fresh database.

## 4. How It Works

### Synchronous SQLAlchemy 2.0 + `get_db()`
FastAPI runs synchronous route handlers in a threadpool. `get_db()` yields a fresh `Session` per request and guarantees `db.close()` in `finally:`, returning the connection back to the pool even if an exception occurs.

### `MIGRATION_DATABASE_URL` vs. `DATABASE_URL`
Supabase offers a **Transaction-mode pooler** (great for serverless traffic) and a **Session/Direct connection** (required for DDL migrations). `alembic/env.py` checks `MIGRATION_DATABASE_URL` first, falling back to `DATABASE_URL`, and uses `pool.NullPool` so migration scripts never hold idle pooled connections.

### `pgvector` Baseline & Safe Downgrade
`0001_baseline_pgvector` checks `pg_extension` for `vector` and runs `CREATE EXTENSION IF NOT EXISTS vector` only if missing. Its `downgrade()` intentionally **does not** run `DROP EXTENSION vector`, because Supabase or other schemas may depend on it.

## 5. ResearchPilot Implementation

- `app/db/base.py` — `Base(DeclarativeBase)`, `APP_SCHEMA_NAME = "public"`, `APP_TABLES = {"users", "documents", "document_chunks"}`, and Alembic hooks `include_name()` / `include_object()`.
- `app/db/session.py` — `build_engine()` (`pool_pre_ping=True`), `get_engine()`, `get_db()`, and `ping_database()` (`SELECT 1`).
- `alembic/env.py` — Wires `include_name`, `include_object`, `compare_type=True`, and `MIGRATION_DATABASE_URL`.
- `db/init/01_extensions.sql` — Runs once when local Docker starts an empty `pgdata` volume.
- `app/api/v1/health.py` — `GET /health/ready` now executes real `SELECT 1` via `ping_database()`.
- `.github/workflows/ci.yml` — Runs `ruff`, `alembic upgrade head` → `downgrade base` → `upgrade head`, `pytest -m "not live_ai"`, and `docker build` against a real `pgvector/pgvector:pg16` service container.

## 6. Code Walkthrough

From `app/db/base.py`:
```python
APP_SCHEMA_NAME = "public"
APP_TABLES: frozenset[str] = frozenset({"users", "documents", "document_chunks"})


def include_object(object_, name: str | None, type_: str, reflected: bool, compare_to) -> bool:
    if type_ == "table":
        schema = getattr(object_, "schema", None)
        if schema not in (None, APP_SCHEMA_NAME):
            return False
        return name in APP_TABLES
    return True
```
Even if Supabase has its own `auth.users` table with the exact same name as our `public.users`, `schema not in (None, APP_SCHEMA_NAME)` ensures Alembic ignores it completely.

From `tests/integration/test_database_foundation.py`:
```python
identical_score = conn.execute(
    text("SELECT 1.0 - ('[1,0,0]'::vector <=> '[1,0,0]'::vector)")
).scalar_one()
orthogonal_score = conn.execute(
    text("SELECT 1.0 - ('[1,0,0]'::vector <=> '[0,1,0]'::vector)")
).scalar_one()
```
`pgvector`'s `<=>` operator returns **cosine distance** (`0.0` = identical, `1.0` = orthogonal, `2.0` = opposite). ResearchPilot converts it to **similarity score** with `1.0 - distance` so higher always means more relevant.

## 7. Alternatives and Trade-offs

- **Sync vs. Async SQLAlchemy:** Sync SQLAlchemy (`psycopg[binary]`) is simpler to debug, trace, and test in v1. Async (`asyncpg`) only pays off under very high I/O concurrency.
- **No day-one HNSW index:** Exact cosine scan gives 100% recall on v1 datasets; HNSW will be added later only after benchmarking proves latency requires it.

## 8. Common Mistakes

- Running `alembic upgrade head` through Supabase's **Transaction** pooler instead of Direct/Session mode.
- Putting `DROP EXTENSION vector` in `downgrade()`.
- Leaving Alembic unscoped when sharing a database with managed platform schemas.
- Forgetting `db.close()` in a `finally:` block, which leaks pooled connections.

## 9. Key Takeaways

- Always pool DB connections with `pool_pre_ping=True`.
- Scope Alembic strictly to your own application tables.
- Test migrations on a **fresh, empty** database—including `downgrade` and re-`upgrade`.
- Wire `/health/ready` to a real `SELECT 1` check.

## 10. Practice Questions

1. Why does `alembic/env.py` prefer `MIGRATION_DATABASE_URL` over `DATABASE_URL`?
2. What does `pool_pre_ping=True` protect against?
3. Why must `0001_baseline_pgvector.downgrade()` never run `DROP EXTENSION vector`?
4. If `vector <=> query_vector` returns `0.75`, what is ResearchPilot's similarity score and does it pass the default `min_score = 0.25`?
