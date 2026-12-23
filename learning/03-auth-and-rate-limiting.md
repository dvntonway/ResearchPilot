# 03 — Authentication, Argon2 Hashing, JWT & Rate Limiting

> **Milestone:** 3 — User Authentication, Auth Rate Limiting & Ownership Foundation  
> **Prerequisites:** [`01-skeleton-and-docker.md`](./01-skeleton-and-docker.md), [`02-database-and-migrations.md`](./02-database-and-migrations.md)

---

## 1. Concept

Every private research library needs a **single trusted source of identity**. In ResearchPilot v1:
- Passwords are stored as **Argon2id** hashes (`pwdlib[argon2]`).
- Sessions use signed **HS256 JWT** access tokens (`pyjwt`).
- Auth endpoints are protected from brute force with **`slowapi`** rate limiting.
- `get_current_user` is the sole trusted identity dependency for all future routes.

## 2. Why It Exists

- Storing plaintext or fast-hashed (MD5/SHA-256) passwords lets attackers crack accounts quickly if a database leaks.
- Without rate limiting, bots can hammer `/auth/login` (credential stuffing) or `/auth/register` (spam accounts).
- Without a single trusted `get_current_user` dependency, routes risk trusting client-supplied `user_id` values—leading to severe cross-user data leaks.

## 3. Intuition

Think of **login** like showing your passport once at an airport counter to receive a **tamper-proof boarding pass (JWT)**. At every gate after that (`GET /auth/me`, future `/documents`, `/rag/ask`), security simply verifies the pass signature and expiration—no password is sent again.

## 4. How It Works

### Argon2id Password Hashing
`pwdlib.PasswordHash.recommended()` uses Argon2id (memory-hard, salted automatically). Even two users with the same password get completely different hashes.

### HS256 JWT Tokens
Each token carries three required claims:
- `sub`: user's UUID (`str(user.id)`)
- `iat`: issued-at timestamp
- `exp`: expiration timestamp (`now + ACCESS_TOKEN_EXPIRE_MINUTES`)

If anyone alters even one character of the token, signature verification fails and raises `INVALID_TOKEN` (`401`). If `exp` has passed, it raises `TOKEN_EXPIRED` (`401`).

### Per-App Rate Limiter (`slowapi`)
`create_auth_router(limiter, settings)` binds `/auth/register` (`5/minute` default) and `/auth/login` (`10/minute` default) to an app-scoped `Limiter`. Exceeding the limit returns our unified `429 RATE_LIMIT_EXCEEDED` JSON envelope.

## 5. ResearchPilot Implementation

- `app/core/security.py` — `hash_password`, `verify_password`, `create_access_token`, `decode_access_token`.
- `app/core/rate_limit.py` — `create_limiter` and unified `RateLimitExceeded` handler.
- `app/models/user.py` & `alembic/versions/0002_create_users_table.py` — `users` table with unique lowercase `email`.
- `app/schemas/auth.py` & `app/schemas/user.py` — strict DTOs (`UserResponse` never includes `hashed_password`).
- `app/services/auth_service.py` — `register_user`, `authenticate_user`, `get_active_user_by_id`.
- `app/api/deps.py` — `get_current_user` using `HTTPBearer(auto_error=False)`.
- `app/api/v1/auth.py` — `/api/v1/auth/register`, `/login`, `/me`.

## 6. Code Walkthrough

From `app/core/config.py`:
```python
@model_validator(mode="after")
def validate_production_secrets(self) -> "Settings":
    if self.app_env == "production":
        if (
            not self.jwt_secret_key
            or self.jwt_secret_key.startswith("dev-insecure-")
            or len(self.jwt_secret_key) < 32
        ):
            raise ValueError(
                "JWT_SECRET_KEY must be set to a strong random secret (>= 32 chars) in prod."
            )
    return self
```
This guarantees the production server **refuses to boot** with the default dev secret or a short weak key.

## 7. Alternatives and Trade-offs

- **FastAPI JWT vs. Supabase Auth:** Chosen for zero vendor lock-in, identical behavior in local Docker/CI/prod, and hands-on understanding of auth engineering.
- **In-memory `slowapi` storage:** Great for single-instance v1 deployments. If ResearchPilot ever scales to multiple horizontal API replicas, switch `slowapi` to a shared Redis backend.

## 8. Common Mistakes

- Returning `hashed_password` by returning the raw SQLAlchemy `User` model instead of a `UserResponse` schema.
- Forgetting to normalize emails to lowercase before uniqueness checks (`Alice@Example.com` vs `alice@example.com`).
- Exposing `/auth/login` publicly without rate limiting.
- Using `HTTPBearer(auto_error=True)` which bypasses your unified JSON error envelope.

## 9. Key Takeaways

- Never trust client-supplied `user_id`; always read `current_user.id` from a verified JWT.
- Use Argon2id for passwords and require strong JWT secrets in production.
- Rate-limit auth endpoints from the moment they are introduced.

## 10. Practice Questions

1. Why does `get_current_user` use `HTTPBearer(auto_error=False)`?
2. Why does `register_user` catch `IntegrityError` even after querying for an existing email first?
3. What happens if two users try to register with `User@Test.com` and `user@test.com`?
4. When would you need to replace in-memory `slowapi` rate-limit storage with Redis?
