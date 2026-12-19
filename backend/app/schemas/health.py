from pydantic import BaseModel


class HealthResponse(BaseModel):
    status: str
    service: str
    database: str
    detail: str | None = None
