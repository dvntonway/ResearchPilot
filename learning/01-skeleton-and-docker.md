# 01 — FastAPI Skeleton, Configuration, Logging, Errors & Docker

> **Milestone:** 1 — Environment Inspection, Repo Init, Skeleton & Docker  
> **Prerequisites:** [`00-project-overview.md`](./00-project-overview.md)

---

## 1. Concept

Before writing database tables, auth, or AI pipelines, production backends establish a **foundation layer**:
- Centralized, validated configuration (`app/core/config.py`)
- Structured logging with request tracing and secret redaction (`app/core/logging.py`)
- A unified error envelope (`app/core/exceptions.py`)
- An application factory (`app/main.py`)
- Separate liveness and readiness health probes (`app/api/v1/health.py`)
- Containerization (`Dockerfile` and `docker-compose.yml`)

## 2. Why It Exists

Without this foundation:
- Missing or typoed environment variables crash deep inside a request handler instead of failing fast at startup.
- Scattered `print()` statements make debugging concurrent requests impossible.
- Inconsistent error shapes force clients to handle 5 different JSON formats.
- Apps behave differently on Windows laptops vs. Linux cloud servers.

## 3. Intuition

Think of this milestone like wiring **electricity, breakers, labels, and inspection hatches** before furnishing a house. None of the rooms do "AI research" yet, but every future feature plugs cleanly into this predictable grid.

## 4. How It Works

### Application Factory (`create_app()`)
Instead of only creating a global `app = FastAPI()` with hardcoded settings, `create_app(settings=...)` builds a fresh app from an explicit `Settings` object. Tests can spin up isolated apps (e.g., `debug=False`) without mutating global state.

### Request ID Middleware & `ContextVar`
Every incoming HTTP request receives a correlation ID (`X-Request-ID` header or generated `req_<hex>`). Python's `contextvars.ContextVar` stores that ID safely **per concurrent request**, so every log line and error response emitted during that request automatically includes the exact same `request_id`.

### Liveness vs. Readiness
- `GET /health/live` answers: *"Is the Python process alive and not deadlocked?"* (No external calls.)
- `GET /health/ready` answers: *"Are required dependencies (PostgreSQL in Milestone 2+) ready to serve traffic?"* Returns `503` when unready.

## 5. ResearchPilot Implementation

- `app/core/config.py` — `Settings(BaseSettings)` validates ports, log levels, chunk overlap (`chunk_overlap < chunk_size`), and RAG similarity bounds (`[-1.0, 1.0]`). Disables `/docs` in production automatically.
- `app/core/logging.py` — Console formatter in dev, single-line JSON formatter in production, `RequestIdFilter`, and `redact_secrets()` masking Bearer tokens, `sk-...` OpenAI keys, and password fields.
- `app/core/exceptions.py` — Converts `AppError`, `HTTPException`, `RequestValidationError`, and unexpected `Exception` into `{ "error": { "code", "message", "request_id", "details" } }`.
- `app/api/v1/health.py` — Exposes `/health/live` and `/health/ready` with a pluggable `check_database_readiness` dependency (honestly returning `database: "pending_milestone_2"` until Milestone 2 wires SQLAlchemy).
- `Dockerfile` — Uses `python:3.12-slim`, creates a non-root `appuser`, and includes a `HEALTHCHECK` calling `/health/live`.
- `docker-compose.yml` — Defines `db` (`pgvector/pgvector:pg16` with named volume `pgdata` and `pg_isready` health check) and `api` waiting for `service_healthy`.

## 6. Code Walkthrough

From `app/core/config.py`:
```python
@field_validator("chunk_overlap")
@classmethod
def validate_overlap(cls, value: int, info) -> int:
    chunk_size = info.data.get("chunk_size")
    if chunk_size is not None and value >= chunk_size:
        raise ValueError("chunk_overlap must be smaller than chunk_size")
    return value
```
Why this matters: if someone misconfigures `.env` with `CHUNK_SIZE=500` and `CHUNK_OVERLAP=500`, the app **refuses to start** immediately instead of looping infinitely inside the chunker later.

From `app/api/v1/health.py`:
```python
@router.get("/health/ready")
def readiness(
    db_status: tuple[bool, str] = Depends(check_database_readiness),
) -> JSONResponse:
    is_ready, db_state = db_status
    if not is_ready:
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"status": "not_ready", "database": db_state},
        )
    return JSONResponse(
        status_code=status.HTTP_200_OK,
        content={"status": "ready", "database": db_state},
    )
```
Using FastAPI's `Depends()` lets tests swap `check_database_readiness` with `app.dependency_overrides` to verify the `503` path cleanly—and makes Milestone 2 a tiny, clean swap to real PostgreSQL `SELECT 1`.

## 7. Alternatives and Trade-offs

- **Python 3.12 vs. 3.14:** Although Python 3.14 is installed on this machine, Python 3.12 was chosen for `.venv` and `Dockerfile` because database/AI libraries (`psycopg`, `pydantic-core`, `argon2-cffi`, etc.) have mature prebuilt wheels on 3.12.
- **Honest Milestone 1 readiness:** Returning `database: "pending_milestone_2"` avoids faking a DB check before Milestone 2 exists while keeping the route and `503` behavior tested.

## 8. Common Mistakes

- **Running Docker containers as `root`:** Always create a non-root user (`appuser`) in your `Dockerfile`.
- **Using a global variable instead of `ContextVar` for `request_id`:** Under concurrent requests, globals overwrite each other and corrupt log traces.
- **Forgetting `reset(token)` in middleware `finally:`:** Without resetting, a context value could leak across requests.
- **Exposing `/docs` publicly in production:** Use `docs_enabled` gated by `DEBUG` and `APP_ENV != "production"`.

## 9. Key Takeaways

- Fail fast on bad configuration using Pydantic `BaseSettings`.
- Always separate `/health/live` from `/health/ready`.
- Give every request a correlation ID and one predictable error JSON envelope.
- Redact secrets in log formatters before they reach log storage.

## 10. Practice Questions

1. Why do we use `contextvars.ContextVar` instead of a normal module-level string variable for `request_id`?
2. What is the difference between `/health/live` and `/health/ready` in Docker or Render?
3. Why did we choose Python 3.12 for `.venv` and `Dockerfile` even though Python 3.14 is available locally?
4. What happens if `APP_ENV=production` and someone accidentally sets `DEBUG=true`?
