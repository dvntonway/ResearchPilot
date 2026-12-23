# 04 — Document Upload, Storage Abstraction & Ownership Isolation

> **Milestone:** 4 — Document Upload, Storage Abstraction & Ownership Isolation  
> **Prerequisites:** [`01-skeleton-and-docker.md`](./01-skeleton-and-docker.md), [`02-database-and-migrations.md`](./02-database-and-migrations.md), [`03-auth-and-rate-limiting.md`](./03-auth-and-rate-limiting.md)

---

## 1. Concept

Before extracting text or generating embeddings, ResearchPilot needs a safe way to accept, validate, deduplicate, store, list, inspect, and delete user documents:
- A **`documents` table** with a per-user partial unique index on `(user_id, file_hash)`.
- A **`StorageAdapter` interface** with a traversal-proof `LocalStorageAdapter`.
- **Streaming upload validation** (size cap, extension, magic bytes, UTF-8 / NUL-byte check).
- **Strict ownership isolation** on every query (`404` on non-owned IDs, never `403`).
- A **failure & cleanup contract** handling the gap between PostgreSQL and object storage.

## 2. Why It Exists

- **Path traversal:** Trusting a user's filename like `../../etc/passwd` lets attackers overwrite server files.
- **Memory DoS:** Reading an unbounded upload straight into RAM lets a single large request crash the server.
- **Cross-user leaks:** Forgetting `Document.user_id == current_user.id` or returning `403 Forbidden` lets users probe or access someone else's research library.
- **Non-atomic storage:** PostgreSQL and file storage cannot share one transaction—if a save or delete fails partway through, silent errors leave orphaned blobs or stuck rows forever.

## 3. Intuition

Think of **document upload** like checking luggage at a hotel:
1. Weigh the bag at the door (`413` if too heavy) and check it contains allowed items (`415` if not).
2. Check whether *you* already checked in this exact suitcase (`409` duplicate). Never tell you what *other guests* checked in.
3. Put your own numbered claim tag on it (`<user_id>/<document_id>.<ext>`) and lock it in a private storage room.

## 4. How It Works

### Partial Unique Index for Per-User Deduplication
```sql
CREATE UNIQUE INDEX uq_documents_user_file_hash_active
ON documents (user_id, file_hash)
WHERE status IN ('pending', 'processing', 'ready');
```
Why **partial**?
- Same user uploading the same active file → blocked with `409 DUPLICATE_DOCUMENT`.
- Different user uploading identical bytes → **allowed** (no privacy leak!).
- Same user retrying after a `failed` upload → **allowed** because `failed` rows are excluded from the index.

### Traversal-Proof Local Storage
`LocalStorageAdapter._resolve_safe_path()` normalizes POSIX separators, rejects absolute paths and `..` segments, resolves symlinks, and asserts `target.is_relative_to(self._root_dir)`. Writes go to a temporary file first and use `replace()` so partial files never appear at the final key.

### Explicit Failure & Cleanup Contract
In `mark_document_failed()`:
1. Attempt `storage.delete(storage_path)`.
2. Mark the DB row `status = 'failed'`, `error_message = ...`.
3. Set `storage_path = None` **only** if blob deletion succeeded. If deletion failed, **retain `storage_path`** and log a structured `ERROR` so the reconciliation procedure can retry deletion later.
4. If updating the DB row itself fails (double failure), roll back and log `ERROR` with `document_id`, `user_id`, `storage_path`, and `phase`.

## 5. ResearchPilot Implementation

- `app/models/document.py` & `alembic/versions/0003_create_documents_table.py` — `documents` table, `ck_documents_status`, and `uq_documents_user_file_hash_active`.
- `app/storage/base.py` & `app/storage/local.py` — `StorageAdapter` ABC and `LocalStorageAdapter`.
- `app/schemas/document.py` — `DocumentResponse` (excludes internal `storage_path`).
- `app/services/document_service.py` — validation, SHA-256 hashing, `create_document`, `list_documents`, `get_document`, `delete_document`, and `mark_document_failed`.
- `app/api/deps.py` — `get_storage_adapter()` dependency.
- `app/api/v1/documents.py` — `POST /documents` (streaming 64 KiB read cap), `GET /documents` (paginated), `GET/DELETE /documents/{document_id}`.

*(In Milestone 4, uploaded documents finish in `status = 'pending'`. Text extraction/chunking arrive in Milestone 5, and embeddings/vector indexing advance documents to `ready` in Milestone 6.)*

## 6. Code Walkthrough

From `app/services/document_service.py`:
```python
def get_document(db: Session, *, user_id: UUID, document_id: UUID) -> Document:
    doc = db.execute(
        select(Document).where(Document.id == document_id, Document.user_id == user_id)
    ).scalar_one_or_none()
    if doc is None:
        raise AppError(
            code="DOCUMENT_NOT_FOUND",
            message="The requested document could not be found.",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    return doc
```
Notice how ownership is baked **directly into the SQL `WHERE` clause** and missing vs. non-owned records produce the **exact same `404` response**—so an attacker cannot even tell whether a guessed UUID exists in another user's library.

## 7. Alternatives and Trade-offs

- **Local disk vs. Supabase Storage now:** Starting with `LocalStorageAdapter` behind `StorageAdapter` keeps dev/CI offline and fast. In Milestone 8, we plug in `SupabaseStorageAdapter` with zero changes to `document_service.py`.
- **`404` vs. `403` for non-owned resources:** `404` prevents resource-existence enumeration.
- **Per-user dedup vs. global content-addressable storage:** Global dedup saves disk space but leaks whether another user uploaded a file and complicates deletion. Per-user dedup is simpler and strictly private.

## 8. Common Mistakes

- Using `file.filename` directly in `Path(upload_dir) / file.filename` (path traversal vulnerability).
- Calling `await file.read()` with no byte limit (memory DoS).
- Exposing `storage_path` in API JSON responses.
- Clearing `storage_path = None` on a failed row even when `storage.delete()` raised an exception (creates invisible orphan blobs).

## 9. Key Takeaways

- Always isolate storage behind an interface and build keys from server-generated UUIDs.
- Enforce ownership in the SQL query itself and return `404` for unauthorized IDs.
- Use a partial unique index to get per-user deduplication while still allowing retries after `failed`.
- Never pretend DB + object storage share a single transaction—design explicitly for cleanup and reconciliation.

## 10. Practice Questions

1. Why does `uq_documents_user_file_hash_active` include `WHERE status IN ('pending', 'processing', 'ready')`?
2. Why does `get_document()` return `404` instead of `403` when User B requests User A's document ID?
3. Why should `mark_document_failed()` keep `storage_path` non-NULL if `storage.delete()` fails?
4. What two threats does `_read_upload_bounded()` combined with `_resolve_safe_path()` prevent?
