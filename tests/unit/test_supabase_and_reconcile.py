"""Unit tests for SupabaseStorageAdapter, production config, and 3-step reconciliation."""

import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import httpx
import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.core.exceptions import AppError
from app.storage.local import LocalStorageAdapter
from app.storage.reconcile import reconcile_storage
from app.storage.supabase_storage import SupabaseStorageAdapter


def test_supabase_storage_save_exists_delete_and_signed_url() -> None:
    calls: list[tuple[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append((request.method, str(request.url)))
        assert request.headers["Authorization"] == "Bearer srv-key"
        assert request.headers["apikey"] == "srv-key"

        if request.method == "POST" and "/object/sign/" in request.url.path:
            payload = json.loads(request.content)
            assert payload == {"expiresIn": 120}
            return httpx.Response(200, json={"signedURL": "/object/sign/bucket/u/d.pdf?token=abc"})
        if request.method == "POST":
            assert request.headers["x-upsert"] == "true"
            return httpx.Response(200, json={"Key": "bucket/u/d.pdf"})
        if request.method == "HEAD":
            return httpx.Response(200)
        if request.method == "DELETE":
            return httpx.Response(404)
        return httpx.Response(500)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    storage = SupabaseStorageAdapter(
        supabase_url="https://proj.supabase.co",
        service_role_key="srv-key",
        bucket="researchpilot-documents",
        client=client,
    )

    assert storage.backend_name == "supabase"
    assert storage.save("u/d.pdf", b"%PDF-1.7") == "u/d.pdf"
    assert storage.exists("u/d.pdf") is True
    storage.delete("u/d.pdf")  # 404 treated as idempotent

    signed = storage.create_signed_url("u/d.pdf", expires_in_seconds=120)
    assert signed == "https://proj.supabase.co/storage/v1/object/sign/bucket/u/d.pdf?token=abc"

    with pytest.raises(ValueError):
        storage.create_signed_url("u/d.pdf", expires_in_seconds=30)
    with pytest.raises(ValueError):
        storage.create_signed_url("u/d.pdf", expires_in_seconds=600)


def test_supabase_storage_list_objects_walks_folders_and_filters_age() -> None:
    now = datetime.now(UTC)
    old_ts = (now - timedelta(hours=2)).isoformat()
    fresh_ts = (now - timedelta(minutes=5)).isoformat()

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        prefix = body["prefix"]
        if prefix == "":
            return httpx.Response(200, json=[{"name": "user1", "id": None}])
        if prefix == "user1":
            return httpx.Response(
                200,
                json=[
                    {"name": "old.pdf", "id": "1", "updated_at": old_ts},
                    {"name": "fresh.pdf", "id": "2", "updated_at": fresh_ts},
                ],
            )
        return httpx.Response(200, json=[])

    client = httpx.Client(transport=httpx.MockTransport(handler))
    storage = SupabaseStorageAdapter(
        supabase_url="https://proj.supabase.co",
        service_role_key="srv-key",
        bucket="researchpilot-documents",
        client=client,
    )
    old_keys = storage.list_objects(older_than=now - timedelta(hours=1))
    assert old_keys == ["user1/old.pdf"]


def test_supabase_storage_list_objects_paginates_and_reconciles_orphans() -> None:
    now = datetime.now(UTC)
    old_ts = (now - timedelta(hours=2)).isoformat()
    fresh_ts = (now - timedelta(minutes=10)).isoformat()
    deleted_keys: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "DELETE":
            deleted_keys.append(request.url.path.split("/researchpilot-documents/", 1)[1])
            return httpx.Response(204)

        body = json.loads(request.content)
        prefix = body["prefix"]
        offset = body["offset"]
        limit = body["limit"]
        assert limit == 2

        if prefix == "":
            return httpx.Response(200, json=[{"name": "u1", "id": None}])
        if prefix == "u1":
            if offset == 0:
                return httpx.Response(
                    200,
                    json=[
                        {"name": "active.pdf", "id": "1", "updated_at": old_ts},
                        {"name": "orphan1.pdf", "id": "2", "updated_at": old_ts},
                    ],
                )
            if offset == 2:
                return httpx.Response(
                    200,
                    json=[
                        {"name": "orphan2_page2.pdf", "id": "3", "updated_at": old_ts},
                        {"name": "fresh_page2.pdf", "id": "4", "updated_at": fresh_ts},
                    ],
                )
            return httpx.Response(200, json=[])
        return httpx.Response(200, json=[])

    client = httpx.Client(transport=httpx.MockTransport(handler))
    storage = SupabaseStorageAdapter(
        supabase_url="https://proj.supabase.co",
        service_role_key="srv-key",
        bucket="researchpilot-documents",
        client=client,
    )

    # Verify list_objects reads across both pages and applies age filter.
    aged = storage.list_objects(older_than=now - timedelta(hours=1), page_size=2)
    assert aged == ["u1/active.pdf", "u1/orphan1.pdf", "u1/orphan2_page2.pdf"]

    # Verify reconcile_storage deletes orphans from BOTH pages while keeping active.pdf.
    db = MagicMock()
    db.execute.side_effect = [
        SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: [])),
        SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: [])),
        SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: ["u1/active.pdf"])),
    ]
    # Patch page_size default via wrapper to exercise multi-page reconciliation.
    orig_list = storage.list_objects
    storage.list_objects = lambda *, older_than=None: orig_list(older_than=older_than, page_size=2)
    report = reconcile_storage(db, storage, orphan_grace_minutes=60)
    assert report.orphan_blobs_deleted == 2
    assert deleted_keys == ["u1/orphan1.pdf", "u1/orphan2_page2.pdf"]


def test_supabase_storage_error_raises_502() -> None:
    client = httpx.Client(transport=httpx.MockTransport(lambda _r: httpx.Response(500)))
    storage = SupabaseStorageAdapter(
        supabase_url="https://proj.supabase.co",
        service_role_key="srv-key",
        bucket="researchpilot-documents",
        client=client,
    )
    with pytest.raises(AppError) as exc:
        storage.save("u/d.pdf", b"data")
    assert exc.value.status_code == 502


def test_production_requires_supabase_credentials_when_enabled() -> None:
    with pytest.raises(ValidationError, match="SUPABASE_URL"):
        Settings(
            _env_file=None,
            app_env="production",
            jwt_secret_key="x" * 40,
            database_url="postgresql+psycopg://u:p@db.example.com:5432/app",
            allowed_origins="https://app.example.com",
            storage_backend="supabase",
        )


def test_reconcile_storage_handles_stale_failed_and_orphan_blobs(tmp_path: Path) -> None:
    storage = LocalStorageAdapter(tmp_path)
    storage.save("u/stale.pdf", b"stale")
    storage.save("u/failed.pdf", b"failed")
    storage.save("u/active.pdf", b"active")
    storage.save("u/orphan.pdf", b"orphan")

    # Age orphan.pdf past the 60-minute grace period; keep active.pdf tracked in DB.
    two_hours_ago = (datetime.now(UTC) - timedelta(hours=2)).timestamp()
    os.utime(tmp_path / "u" / "orphan.pdf", (two_hours_ago, two_hours_ago))

    stale_doc = SimpleNamespace(status="processing", storage_path="u/stale.pdf", error_message=None)
    failed_doc = SimpleNamespace(status="failed", storage_path="u/failed.pdf", error_message="err")

    db = MagicMock()
    db.execute.side_effect = [
        SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: [stale_doc])),
        SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: [failed_doc])),
        SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: ["u/active.pdf"])),
    ]

    report = reconcile_storage(db, storage, stale_after_minutes=10, orphan_grace_minutes=60)
    assert report.stale_rows_failed == 1
    assert report.failed_blobs_cleaned == 1
    assert report.orphan_blobs_deleted == 1

    assert stale_doc.status == "failed"
    assert stale_doc.error_message == "Processing interrupted"
    assert stale_doc.storage_path is None
    assert failed_doc.storage_path is None

    assert storage.exists("u/stale.pdf") is False
    assert storage.exists("u/failed.pdf") is False
    assert storage.exists("u/orphan.pdf") is False
    assert storage.exists("u/active.pdf") is True
