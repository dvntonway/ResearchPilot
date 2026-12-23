"""Private Supabase Storage adapter using server-side service-role credentials."""

from datetime import UTC, datetime
from urllib.parse import quote

import httpx
from fastapi import status

from app.core.exceptions import AppError
from app.storage.base import StorageAdapter

MIN_SIGNED_URL_TTL_SECONDS = 60
MAX_SIGNED_URL_TTL_SECONDS = 300


class SupabaseStorageAdapter(StorageAdapter):
    """Stores raw uploaded files in a **private** Supabase Storage bucket.

    Uses ``httpx`` against Supabase Storage REST endpoints with the backend-only
    ``SUPABASE_SERVICE_ROLE_KEY``—never exposed to clients.
    """

    def __init__(
        self,
        *,
        supabase_url: str,
        service_role_key: str,
        bucket: str,
        timeout_seconds: float = 30.0,
        client: httpx.Client | None = None,
    ) -> None:
        if not supabase_url or supabase_url.startswith("<"):
            raise ValueError("SUPABASE_URL must be configured for Supabase storage.")
        if not service_role_key or service_role_key.startswith("<"):
            raise ValueError("SUPABASE_SERVICE_ROLE_KEY must be configured for Supabase storage.")
        if not bucket:
            raise ValueError("SUPABASE_STORAGE_BUCKET must be configured.")

        self._base_url = supabase_url.rstrip("/")
        self._bucket = bucket
        self._headers = {
            "Authorization": f"Bearer {service_role_key}",
            "apikey": service_role_key,
        }
        self._client = client or httpx.Client(timeout=timeout_seconds)

    @property
    def backend_name(self) -> str:
        return "supabase"

    def _object_url(self, key: str) -> str:
        encoded_key = quote(key.lstrip("/"), safe="/")
        return f"{self._base_url}/storage/v1/object/{self._bucket}/{encoded_key}"

    def save(self, key: str, data: bytes) -> str:
        clean_key = key.lstrip("/")
        resp = self._client.post(
            self._object_url(clean_key),
            headers={
                **self._headers,
                "x-upsert": "true",
                "Content-Type": "application/octet-stream",
            },
            content=data,
        )
        if resp.status_code >= 400:
            raise AppError(
                code="INTERNAL_SERVER_ERROR",
                message="Failed to upload document to object storage.",
                status_code=status.HTTP_502_BAD_GATEWAY,
            )
        return clean_key

    def delete(self, key: str) -> None:
        resp = self._client.delete(self._object_url(key), headers=self._headers)
        if resp.status_code in (200, 204, 404):
            return
        raise AppError(
            code="INTERNAL_SERVER_ERROR",
            message="Failed to delete document from object storage.",
            status_code=status.HTTP_502_BAD_GATEWAY,
        )

    def exists(self, key: str) -> bool:
        resp = self._client.head(self._object_url(key), headers=self._headers)
        return resp.status_code == 200

    def create_signed_url(self, key: str, *, expires_in_seconds: int = 120) -> str:
        """Generate a short-lived (60–300 s) single-object signed download URL."""
        if not (MIN_SIGNED_URL_TTL_SECONDS <= expires_in_seconds <= MAX_SIGNED_URL_TTL_SECONDS):
            raise ValueError(
                f"Signed URL TTL must be between {MIN_SIGNED_URL_TTL_SECONDS} "
                f"and {MAX_SIGNED_URL_TTL_SECONDS} seconds."
            )
        encoded_key = quote(key.lstrip("/"), safe="/")
        sign_url = f"{self._base_url}/storage/v1/object/sign/{self._bucket}/{encoded_key}"
        resp = self._client.post(
            sign_url,
            headers=self._headers,
            json={"expiresIn": expires_in_seconds},
        )
        if resp.status_code >= 400:
            raise AppError(
                code="INTERNAL_SERVER_ERROR",
                message="Failed to generate signed download URL.",
                status_code=status.HTTP_502_BAD_GATEWAY,
            )
        signed_path = resp.json().get("signedURL") or resp.json().get("signedUrl") or ""
        if signed_path.startswith("http"):
            return signed_path
        return f"{self._base_url}/storage/v1{signed_path}"

    def list_objects(
        self,
        *,
        older_than: datetime | None = None,
        page_size: int = 1000,
    ) -> list[str]:
        """List all object keys in the bucket, paginating each folder prefix."""
        list_url = f"{self._base_url}/storage/v1/object/list/{self._bucket}"
        keys: list[str] = []

        def _walk(prefix: str) -> None:
            offset = 0
            while True:
                resp = self._client.post(
                    list_url,
                    headers=self._headers,
                    json={"prefix": prefix, "limit": page_size, "offset": offset},
                )
                if resp.status_code >= 400:
                    raise AppError(
                        code="INTERNAL_SERVER_ERROR",
                        message="Failed to list objects in storage bucket.",
                        status_code=status.HTTP_502_BAD_GATEWAY,
                    )
                page_items = resp.json()
                if not page_items:
                    break

                for item in page_items:
                    name = item.get("name", "")
                    if not name:
                        continue
                    full_key = f"{prefix}/{name}".lstrip("/") if prefix else name
                    # Folders in Supabase list API have id == None.
                    if item.get("id") is None:
                        _walk(full_key)
                        continue
                    if older_than is not None:
                        raw_ts = item.get("updated_at") or item.get("created_at")
                        if raw_ts:
                            ts = datetime.fromisoformat(raw_ts.replace("Z", "+00:00"))
                            if ts.astimezone(UTC) >= older_than:
                                continue
                    keys.append(full_key)

                if len(page_items) < page_size:
                    break
                offset += page_size

        _walk("")
        return sorted(keys)
