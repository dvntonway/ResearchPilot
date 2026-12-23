"""Abstract base class for private raw-document object storage."""

from abc import ABC, abstractmethod
from datetime import datetime


class StorageAdapter(ABC):
    """Minimal storage contract keeping business services independent of disk vs. cloud."""

    @property
    @abstractmethod
    def backend_name(self) -> str:
        """Identifier persisted in ``documents.storage_backend`` (e.g. ``'local'``)."""

    @abstractmethod
    def save(self, key: str, data: bytes) -> str:
        """Persist raw bytes under ``key`` and return the stored relative key."""

    @abstractmethod
    def delete(self, key: str) -> None:
        """Remove the object at ``key`` (must be idempotent if already absent)."""

    @abstractmethod
    def exists(self, key: str) -> bool:
        """Return whether an object exists at ``key``."""

    @abstractmethod
    def list_objects(self, *, older_than: datetime | None = None) -> list[str]:
        """List stored object keys, optionally filtered to those modified before ``older_than``."""
