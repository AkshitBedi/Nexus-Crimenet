"""Health and readiness probe endpoints."""

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.session import check_database_health, get_db
from app.schemas.common import DatabaseHealth, HealthResponse

router = APIRouter(tags=["health"])


def _probe_health(
    response: Response,
    db: Session,
    settings: Settings,
) -> HealthResponse:
    db_ok, db_err = check_database_health(db)
    if not db_ok:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    return HealthResponse(
        status="ok" if db_ok else "degraded",
        app_name=settings.app_name,
        version=settings.app_version,
        environment=settings.environment,
        database=DatabaseHealth(connected=db_ok, detail=db_err),
    )


@router.get("/health", response_model=HealthResponse)
def health_check(
    response: Response,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> HealthResponse:
    """Return service health and live database connectivity status."""
    return _probe_health(response, db, settings)


@router.get("/ready", response_model=HealthResponse)
def readiness_check(
    response: Response,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> HealthResponse:
    """Return service readiness once backing database connectivity is verified."""
    return _probe_health(response, db, settings)
