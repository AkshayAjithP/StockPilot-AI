from fastapi import APIRouter, Response, status

from app.core.config import get_settings
from app.db.session import check_database_connectivity
from app.schemas.health import HealthResponse

router = APIRouter(tags=["Health"])


@router.get("/health", response_model=HealthResponse)
def health_check(response: Response) -> HealthResponse:
    settings = get_settings()
    connected, detail = check_database_connectivity()
    if not connected:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return HealthResponse(
            status="degraded",
            service=settings.app_name,
            database="unavailable",
            detail=detail,
        )
    return HealthResponse(
        status="ok",
        service=settings.app_name,
        database="connected",
    )
