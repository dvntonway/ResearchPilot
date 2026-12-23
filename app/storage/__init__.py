"""File storage adapters (local disk and private Supabase Storage)."""

from app.storage.base import StorageAdapter
from app.storage.local import LocalStorageAdapter
from app.storage.supabase_storage import SupabaseStorageAdapter

__all__ = ["LocalStorageAdapter", "StorageAdapter", "SupabaseStorageAdapter"]
