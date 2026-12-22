from datetime import datetime
from decimal import Decimal
import uuid

from pydantic import BaseModel, ConfigDict, Field, field_validator


class PurchaseReturnLineIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    goods_receipt_line_id: uuid.UUID
    quantity: Decimal = Field(gt=0)
    batch_number: str | None = Field(default=None, max_length=80)
    serial_numbers: list[str] | None = None
    bin_id: uuid.UUID | None = None


class PurchaseReturnCreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    goods_receipt_id: uuid.UUID
    reason: str = Field(min_length=3, max_length=2000)
    notes: str | None = Field(default=None, max_length=2000)
    lines: list[PurchaseReturnLineIn] = Field(min_length=1)

    @field_validator("reason")
    @classmethod
    def strip_reason(cls, v: str) -> str:
        c = v.strip()
        if len(c) < 3:
            raise ValueError("Return reason must be at least 3 characters.")
        return c


class SalesReturnLineIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    goods_issue_line_id: uuid.UUID
    accepted_qty: Decimal = Field(default=Decimal("0"), ge=0)
    rejected_qty: Decimal = Field(default=Decimal("0"), ge=0)
    batch_number: str | None = Field(default=None, max_length=80)
    serial_numbers: list[str] | None = None
    damaged_serial_numbers: list[str] | None = None
    bin_id: uuid.UUID | None = None


class SalesReturnCreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    goods_issue_id: uuid.UUID
    reason: str = Field(min_length=3, max_length=2000)
    notes: str | None = Field(default=None, max_length=2000)
    lines: list[SalesReturnLineIn] = Field(min_length=1)

    @field_validator("reason")
    @classmethod
    def strip_reason(cls, v: str) -> str:
        c = v.strip()
        if len(c) < 3:
            raise ValueError("Return reason must be at least 3 characters.")
        return c


class ReturnCancelIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=3, max_length=2000)


class ReturnLineOut(BaseModel):
    id: uuid.UUID
    source_line_id: uuid.UUID
    product_id: uuid.UUID
    product_sku: str
    product_name: str
    quantity: str | None = None
    accepted_qty: str | None = None
    rejected_qty: str | None = None
    unit_price_snapshot: str | None = None
    ledger_entry_id: uuid.UUID | None = None


class ReturnOut(BaseModel):
    id: uuid.UUID
    company_id: uuid.UUID
    return_type: str
    return_number: str
    status: str
    warehouse_id: uuid.UUID
    warehouse_code: str
    warehouse_name: str
    party_name: str
    order_number: str
    source_document_id: uuid.UUID
    source_document_number: str
    reason: str
    notes: str | None = None
    created_by_name: str
    posted_at: datetime | None = None
    cancelled_at: datetime | None = None
    cancel_reason: str | None = None
    created_at: datetime
    lines: list[ReturnLineOut] = []


class PaginatedReturnsOut(BaseModel):
    items: list[ReturnOut]
    total: int
    page: int
    page_size: int
    total_pages: int
