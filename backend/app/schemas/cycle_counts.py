from datetime import datetime
from decimal import Decimal
from typing import Literal
import uuid

from pydantic import BaseModel, ConfigDict, Field, field_validator


CycleCountScopeType = Literal["FULL_WAREHOUSE", "SELECTED_PRODUCTS"]
CycleCountStatus = Literal["DRAFT", "IN_PROGRESS", "PENDING_REVIEW", "COMPLETED", "CANCELLED"]


class CycleCountCreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    company_id: uuid.UUID | None = None
    warehouse_id: uuid.UUID
    name: str = Field(min_length=2, max_length=160)
    description: str | None = Field(default=None, max_length=2000)
    scope_type: CycleCountScopeType = "SELECTED_PRODUCTS"
    product_ids: list[uuid.UUID] = Field(default_factory=list)
    assigned_counter_id: uuid.UUID | None = None
    blind_count: bool = False


class CycleCountEntryIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    counted_qty: Decimal = Field(ge=0)
    notes: str | None = Field(default=None, max_length=2000)

    @field_validator("counted_qty", mode="before")
    @classmethod
    def coerce_qty(cls, value: object) -> Decimal:
        try:
            d = Decimal(str(value))
        except Exception as exc:
            raise ValueError("Counted quantity must be a valid decimal number.") from exc
        if not d.is_finite():
            raise ValueError("Counted quantity must be a finite number.")
        return d


class CycleCountCancelIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=3, max_length=2000)


class CycleCountRefUser(BaseModel):
    id: uuid.UUID
    email: str
    full_name: str
    role: str


class CycleCountRefWarehouse(BaseModel):
    id: uuid.UUID
    code: str
    name: str


class CycleCountRefProduct(BaseModel):
    id: uuid.UUID
    sku: str
    name: str
    unit_of_measure: str


class CycleCountLineOut(BaseModel):
    id: uuid.UUID
    product: CycleCountRefProduct
    uom: str
    system_on_hand_snapshot: str | None = None
    snapshot_at: datetime | None = None
    counted_qty: str | None = None
    variance_qty: str | None = None
    counted_by: CycleCountRefUser | None = None
    counted_at: datetime | None = None
    notes: str | None = None
    adjustment_request_id: uuid.UUID | None = None
    adjustment_request_status: str | None = None
    adjustment_request_number: str | None = None


class CycleCountSummaryOut(BaseModel):
    id: uuid.UUID
    company_id: uuid.UUID
    session_number: str
    name: str
    description: str | None = None
    warehouse: CycleCountRefWarehouse
    scope_type: str
    blind_count: bool
    status: str
    assigned_counter: CycleCountRefUser | None = None
    created_by: CycleCountRefUser
    total_lines: int
    counted_lines: int
    discrepancy_lines: int
    unresolved_lines: int
    started_at: datetime | None = None
    submitted_at: datetime | None = None
    completed_at: datetime | None = None
    cancelled_at: datetime | None = None
    cancel_reason: str | None = None
    created_at: datetime
    updated_at: datetime


class CycleCountDetailOut(CycleCountSummaryOut):
    lines: list[CycleCountLineOut] = []


class PaginatedCycleCountsOut(BaseModel):
    items: list[CycleCountSummaryOut]
    total: int
    page: int
    page_size: int
    total_pages: int


class ReconcileResultOut(BaseModel):
    session_id: uuid.UUID
    created_requests_count: int
    skipped_zero_variance_count: int
    already_linked_count: int
    session: CycleCountDetailOut
