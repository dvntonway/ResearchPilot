"""Health and readiness endpoints."""

from fastapi import APIRouter, Depends, status
from fastapi.responses import JSONResponse

from app.db.session import ping_database

router = APIRouter(tags=["health"])


def check_database_readiness() -> tuple[bool, str]:
    """Run a live ``SELECT 1`` check against PostgreSQL via SQLAlchemy."""
    return ping_database()


@router.get("/health/live", status_code=status.HTTP_200_OK)
def liveness() -> dict[str, str]:
    """Process liveness probe (no external dependency checks)."""
    return {"status": "alive"}


@router.get("/health/ready")
def readiness(
    db_status: tuple[bool, str] = Depends(check_database_readiness),
) -> JSONResponse:
    """Service readiness probe (returns 503 if PostgreSQL is unreachable/unconfigured)."""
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
