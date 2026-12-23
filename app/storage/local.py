"""Safe local-disk storage adapter for development and automated tests."""

from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from uuid import uuid4

from app.storage.base import StorageAdapter


class LocalStorageAdapter(StorageAdapter):
    """Stores raw uploaded bytes under ``root_dir`` with strict path-traversal guards."""

    def __init__(self, root_dir: str | Path) -> None:
        self._root_dir = Path(root_dir).resolve()

    @property
    def backend_name(self) -> str:
        return "local"

    @property
    def root_dir(self) -> Path:
        return self._root_dir

    def _resolve_safe_path(self, key: str) -> Path:
        """Validate ``key`` as a safe relative POSIX path strictly inside ``root_dir``."""
        if not key or "\x00" in key:
            raise ValueError("Storage key must be a non-empty string without null bytes.")

        normalized = key.replace("\\", "/")
        posix = PurePosixPath(normalized)
        if posix.is_absolute() or ".." in posix.parts:
            raise ValueError(f"Unsafe storage key rejected: {key!r}")

        target = (self._root_dir / Path(*posix.parts)).resolve()
        if not target.is_relative_to(self._root_dir) or target == self._root_dir:
            raise ValueError(f"Storage key escapes root directory: {key!r}")
        return target

    def save(self, key: str, data: bytes) -> str:
        target = self._resolve_safe_path(key)
        target.parent.mkdir(parents=True, exist_ok=True)
        # Write via temp file in same directory + atomic replace to avoid truncated files.
        tmp_path = target.with_name(f".{target.name}.{uuid4().hex}.tmp")
        try:
            tmp_path.write_bytes(data)
            tmp_path.replace(target)
        except Exception:
            tmp_path.unlink(missing_ok=True)
            raise
        return str(PurePosixPath(key.replace("\\", "/")))

    def delete(self, key: str) -> None:
        target = self._resolve_safe_path(key)
        target.unlink(missing_ok=True)

    def exists(self, key: str) -> bool:
        target = self._resolve_safe_path(key)
        return target.is_file()

    def list_objects(self, *, older_than: datetime | None = None) -> list[str]:
        if not self._root_dir.exists():
            return []
        keys: list[str] = []
        for path in self._root_dir.rglob("*"):
            if not path.is_file() or path.name.endswith(".tmp"):
                continue
            if older_than is not None:
                mtime = datetime.fromtimestamp(path.stat().st_mtime, tz=UTC)
                if mtime >= older_than:
                    continue
            keys.append(path.relative_to(self._root_dir).as_posix())
        return sorted(keys)
