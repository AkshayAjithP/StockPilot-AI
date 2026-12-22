from datetime import datetime
from decimal import Decimal
from typing import Literal
import uuid

from pydantic import BaseModel, ConfigDict, Field, field_validator


AdjustmentRequestType = Literal["INCREASE", "DECREASE"]
AdjustmentRequestReasonCode = Literal[
    "CYCLE_COUNT",
    "DAMAGED",
    "EXPIRED",
    "FOUND",
    "THEFT_LOSS",
    "DATA_CORRECTION",
]
AdjustmentRequestStatus = Literal["PENDING_APPROVAL", "APPROVED", "REJECTED", "CANCELLED"]


class AdjustmentRequestCreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    company_id: uuid.UUID | None = None
    warehouse_id: uuid.UUID
    product_id: uuid.UUID
    adjustment_type: AdjustmentRequestType
    quantity: Decimal = Field(gt=0)
    reason_code: AdjustmentRequestReasonCode
    notes: str | None = Field(default=None, max_length=2000)

    @field_validator("quantity", mode="before")
    @classmethod
    def coerce_qty(cls, value: object) -> Decimal:
        try:
            d = Decimal(str(value))
        except Exception as exc:
            raise ValueError("Quantity must be a valid decimal number.") from exc
        if not d.is_finite():
            raise ValueError("Quantity must be a finite number.")
        return d


class AdjustmentApproveIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision_notes: str | None = Field(default=None, max_length=2000)


class AdjustmentRejectIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=3, max_length=2000)

    @field_validator("reason")
    @classmethod
    def strip_reason(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 3:
            raise ValueError("Rejection reason must be at least 3 characters.")
        return cleaned


class AdjustmentCancelIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str | None = Field(default=None, max_length=2000)


class AdjustmentRequestRefUser(BaseModel):
    id: uuid.UUID
    email: str
    full_name: str
    role: str


class AdjustmentRequestRefWarehouse(BaseModel):
    id: uuid.UUID
    code: str
    name: str


class AdjustmentRequestRefProduct(BaseModel):
    id: uuid.UUID
    sku: str
    name: str
    unit_of_measure: str


class AdjustmentRequestOut(BaseModel):
    id: uuid.UUID
    company_id: uuid.UUID
    request_number: str
    warehouse: AdjustmentRequestRefWarehouse
    product: AdjustmentRequestRefProduct
    adjustment_type: str
    quantity: str
    quantity_delta: str
    system_on_hand_at_request: str
    system_reserved_at_request: str
    expected_on_hand_after: str
    reason_code: str
    notes: str | None = None
    status: str
    requested_by: AdjustmentRequestRefUser
    submitted_at: datetime
    reviewed_by: AdjustmentRequestRefUser | None = None
    reviewed_at: datetime | None = None
    decision_notes: str | None = None
    stock_adjustment_id: uuid.UUID | None = None
    ledger_entry_id: uuid.UUID | None = None
    created_at: datetime
    updated_at: datetime
    replayed: bool = False


class PaginatedAdjustmentRequestsOut(BaseModel):
    items: list[AdjustmentRequestOut]
    total: int
    page: int
    page_size: int
    total_pages: int
