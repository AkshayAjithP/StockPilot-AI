from datetime import datetime
from typing import Any
import uuid

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ReverseDocumentIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=3, max_length=2000)
    notes: str | None = Field(default=None, max_length=2000)

    @field_validator("reason")
    @classmethod
    def strip_reason(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 3:
            raise ValueError("Reversal reason must be at least 3 characters.")
        return cleaned


class DocumentReversalRefUser(BaseModel):
    id: uuid.UUID
    email: str
    full_name: str
    role: str


class DocumentReversalRefWarehouse(BaseModel):
    id: uuid.UUID
    code: str
    name: str


class DocumentReversalOut(BaseModel):
    id: uuid.UUID
    company_id: uuid.UUID
    warehouse: DocumentReversalRefWarehouse
    document_type: str
    original_document_id: uuid.UUID
    original_document_number: str
    reversal_number: str
    parent_order_id: uuid.UUID
    parent_order_number: str
    reason: str
    notes: str | None = None
    status: str
    reversed_by: DocumentReversalRefUser
    reversed_at: datetime
    line_summary_json: list[dict[str, Any]] = []
    created_at: datetime


class PaginatedDocumentReversalsOut(BaseModel):
    items: list[DocumentReversalOut]
    total: int
    page: int
    page_size: int
    total_pages: int
