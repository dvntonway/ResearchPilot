"""3-step DB & object storage reconciliation procedure (PLAN.md Section 4.2)."""

import argparse
import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import get_session_factory
from app.models.document import Document
from app.storage.base import StorageAdapter
from app.storage.local import LocalStorageAdapter
from app.storage.supabase_storage import SupabaseStorageAdapter

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class ReconciliationReport:
    """Summary of inconsistent rows and orphaned blobs handled."""

    stale_rows_failed: int
    failed_blobs_cleaned: int
    orphan_blobs_deleted: int


def reconcile_storage(
    db: Session,
    storage: StorageAdapter,
    *,
    stale_after_minutes: int = 10,
    orphan_grace_minutes: int = 60,
    dry_run: bool = False,
) -> ReconciliationReport:
    """Run the 3-step reconciliation procedure from PLAN.md Section 4.2."""
    now = datetime.now(UTC)
    stale_cutoff = now - timedelta(minutes=stale_after_minutes)
    orphan_cutoff = now - timedelta(minutes=orphan_grace_minutes)

    stale_rows_failed = 0
    failed_blobs_cleaned = 0
    orphan_blobs_deleted = 0

    # Step 1: Stale in-flight rows ('pending' / 'processing' older than threshold).
    stale_docs = (
        db.execute(
            select(Document).where(
                Document.status.in_(("pending", "processing")),
                Document.updated_at < stale_cutoff,
            )
        )
        .scalars()
        .all()
    )
    for doc in stale_docs:
        stale_rows_failed += 1
        if dry_run:
            continue
        blob_deleted = doc.storage_path is None
        if doc.storage_path is not None:
            try:
                storage.delete(doc.storage_path)
                blob_deleted = True
            except Exception:
                logger.exception("Reconcile: failed deleting stale blob %s", doc.storage_path)
        doc.status = "failed"
        doc.error_message = "Processing interrupted"
        if blob_deleted:
            doc.storage_path = None
    if not dry_run and stale_docs:
        db.commit()

    # Step 2: Failed rows that still have a remaining blob reference.
    failed_with_blobs = (
        db.execute(
            select(Document).where(
                Document.status == "failed",
                Document.storage_path.is_not(None),
            )
        )
        .scalars()
        .all()
    )
    for doc in failed_with_blobs:
        if doc.storage_path is None:
            continue
        if dry_run:
            failed_blobs_cleaned += 1
            continue
        try:
            storage.delete(doc.storage_path)
            doc.storage_path = None
            failed_blobs_cleaned += 1
        except Exception:
            logger.exception("Reconcile: failed deleting failed-row blob %s", doc.storage_path)
    if not dry_run and failed_with_blobs:
        db.commit()

    # Step 3: Orphan storage blobs older than grace period with no DB reference.
    active_paths = set(
        db.execute(select(Document.storage_path).where(Document.storage_path.is_not(None)))
        .scalars()
        .all()
    )
    for key in storage.list_objects(older_than=orphan_cutoff):
        if key in active_paths:
            continue
        orphan_blobs_deleted += 1
        if dry_run:
            continue
        try:
            storage.delete(key)
        except Exception:
            logger.exception("Reconcile: failed deleting orphan blob %s", key)

    return ReconciliationReport(
        stale_rows_failed=stale_rows_failed,
        failed_blobs_cleaned=failed_blobs_cleaned,
        orphan_blobs_deleted=orphan_blobs_deleted,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Reconcile ResearchPilot DB rows and storage.")
    parser.add_argument("--dry-run", action="store_true", help="Report counts without mutating.")
    args = parser.parse_args()

    settings = get_settings()
    storage: StorageAdapter
    if settings.storage_backend == "supabase":
        storage = SupabaseStorageAdapter(
            supabase_url=settings.supabase_url,
            service_role_key=settings.supabase_service_role_key,
            bucket=settings.supabase_storage_bucket,
        )
    else:
        storage = LocalStorageAdapter(settings.local_upload_dir)

    session_factory = get_session_factory()
    with session_factory() as db:
        report = reconcile_storage(
            db,
            storage,
            stale_after_minutes=settings.upload_stale_after_minutes,
            dry_run=args.dry_run,
        )
    print(
        f"Reconciliation complete (dry_run={args.dry_run}): "
        f"stale_rows_failed={report.stale_rows_failed}, "
        f"failed_blobs_cleaned={report.failed_blobs_cleaned}, "
        f"orphan_blobs_deleted={report.orphan_blobs_deleted}"
    )


if __name__ == "__main__":
    main()
