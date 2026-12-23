"""Initial baseline migration: ensure pgvector extension is available.

Revision ID: 0001_baseline_pgvector
Revises:
Create Date: 2026-12-23
"""

from collections.abc import Sequence

from sqlalchemy import text

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0001_baseline_pgvector"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Verify pgvector is installed (create idempotently if permitted).

    - On local Docker / CI (``pgvector/pgvector:pg16``), the DB superuser can
      run ``CREATE EXTENSION IF NOT EXISTS vector``.
    - On Supabase, enable ``vector`` once beforehand via Dashboard or owner SQL;
      this check then confirms it exists without failing on extension privileges.
    """
    conn = op.get_bind()
    exists = conn.execute(
        text("SELECT 1 FROM pg_extension WHERE extname = 'vector'")
    ).scalar_one_or_none()
    if exists is None:
        op.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))


def downgrade() -> None:
    """Intentionally preserve the ``vector`` extension on downgrade.

    Per PLAN.md Section 6.1, Alembic must never execute ``DROP EXTENSION vector``
    because Supabase or other schemas may depend on it.
    """
