from datetime import datetime
from typing import Any
import uuid

from pydantic import BaseModel, ConfigDict


class AuditEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    event_id: str
    occurred_at: datetime
    actor_user_id: uuid.UUID | None = None
    actor_email_snapshot: str | None = None
    actor_role_snapshot: str | None = None
    company_id: uuid.UUID | None = None
    company_name_snapshot: str | None = None
    warehouse_id: uuid.UUID | None = None
    action: str
    entity_type: str
    entity_id: str | None = None
    entity_label: str | None = None
    outcome: str
    request_id: str | None = None
    source: str
    metadata_json: dict[str, Any] = {}
    changes_json: dict[str, Any] = {}


class PaginatedAuditEventsOut(BaseModel):
    items: list[AuditEventOut]
    total: int
    page: int
    page_size: int
    total_pages: int
