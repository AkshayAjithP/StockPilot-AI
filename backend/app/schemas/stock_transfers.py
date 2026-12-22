import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.purchase_orders import _parse_decimal

TransferStatus = Literal[
    "DRAFT",
    "SUBMITTED",
    "APPROVED",
    "PARTIALLY_RECEIVED",
    "FULLY_RECEIVED",
    "CANCELLED",
]

T = TypeVar("T")


class PaginatedTransferResponse(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int
    page_size: int


class TRRefUserOut(BaseModel):
    id: uuid.UUID
    full_name: str
    email: str


class TRRefWarehouseOut(BaseModel):
    id: uuid.UUID
    code: str
    name: str


class TRRefProductOut(BaseModel):
    id: uuid.UUID
    sku: str
    name: str
    unit_of_measure: str


class StockTransferLineIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product_id: uuid.UUID
    requested_qty: Decimal | str | int
    remarks: str | None = Field(default=None, max_length=1000)

    @field_validator("requested_qty")
    @classmethod
    def _val_req(cls, v: Decimal | str | int) -> Decimal:
        return _parse_decimal(v, max_scale=4, allow_zero=False, field_name="requested_qty")


class StockTransferCreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    company_id: uuid.UUID | None = None
    source_warehouse_id: uuid.UUID
    destination_warehouse_id: uuid.UUID
    transfer_date: date
    expected_arrival_date: date | None = None
    reason: str | None = Field(default=None, max_length=500)
    notes: str | None = Field(default=None, max_length=2000)
    lines: list[StockTransferLineIn] = Field(min_length=1, max_length=200)


class StockTransferUpdateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_warehouse_id: uuid.UUID | None = None
    destination_warehouse_id: uuid.UUID | None = None
    transfer_date: date | None = None
    expected_arrival_date: date | None = None
    reason: str | None = Field(default=None, max_length=500)
    notes: str | None = Field(default=None, max_length=2000)
    lines: list[StockTransferLineIn] | None = Field(default=None, min_length=1, max_length=200)


class TransferRemarksIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    remarks: str | None = Field(default=None, max_length=1000)


class TransferApproveLineIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    transfer_line_id: uuid.UUID
    approved_qty: Decimal | str | int

    @field_validator("approved_qty")
    @classmethod
    def _val_app(cls, v: Decimal | str | int) -> Decimal:
        return _parse_decimal(v, max_scale=4, allow_zero=False, field_name="approved_qty")


class TransferApproveIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    remarks: str | None = Field(default=None, max_length=1000)
    lines: list[TransferApproveLineIn] | None = None


class TransferCancelIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=1, max_length=1000)


class TransferDispatchLineIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    transfer_line_id: uuid.UUID
    dispatched_qty: Decimal | str | int
    batch_number: str | None = Field(default=None, max_length=80)
    serial_numbers: list[str] | None = None
    source_bin_id: uuid.UUID | None = None

    @field_validator("dispatched_qty")
    @classmethod
    def _val_disp(cls, v: Decimal | str | int) -> Decimal:
        return _parse_decimal(v, max_scale=4, allow_zero=False, field_name="dispatched_qty")


class TransferDispatchIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dispatch_date: datetime | None = None
    notes: str | None = Field(default=None, max_length=2000)
    lines: list[TransferDispatchLineIn] = Field(min_length=1, max_length=200)
    override_mismatch: bool = False
    override_reason: str | None = Field(default=None, max_length=1000)
    idempotency_key: str | None = Field(default=None, max_length=128)


class TransferReceiptLineIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    transfer_line_id: uuid.UUID
    accepted_qty: Decimal | str | int = Decimal("0")
    rejected_qty: Decimal | str | int = Decimal("0")
    rejection_reason: str | None = Field(default=None, max_length=1000)
    remarks: str | None = Field(default=None, max_length=1000)
    batch_number: str | None = Field(default=None, max_length=80)
    manufacturing_date: date | None = None
    expiry_date: date | None = None
    serial_numbers: list[str] | None = None
    destination_bin_id: uuid.UUID | None = None

    @field_validator("accepted_qty")
    @classmethod
    def _val_acc(cls, v: Decimal | str | int) -> Decimal:
        return _parse_decimal(v, max_scale=4, allow_zero=True, field_name="accepted_qty")

    @field_validator("rejected_qty")
    @classmethod
    def _val_rej(cls, v: Decimal | str | int) -> Decimal:
        return _parse_decimal(v, max_scale=4, allow_zero=True, field_name="rejected_qty")


class TransferReceiptIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    receipt_date: datetime | None = None
    notes: str | None = Field(default=None, max_length=2000)
    lines: list[TransferReceiptLineIn] = Field(min_length=1, max_length=200)
    idempotency_key: str | None = Field(default=None, max_length=128)


class StockTransferLineOut(BaseModel):
    id: uuid.UUID
    line_number: int
    product: TRRefProductOut
    uom: str
    requested_qty: str
    approved_qty: str
    dispatched_qty: str
    received_accepted_qty: str
    received_rejected_qty: str
    outstanding_dispatch_qty: str
    in_transit_qty: str
    remarks: str | None = None


class StockTransferHistoryOut(BaseModel):
    id: uuid.UUID
    action: str
    from_status: str | None = None
    to_status: str
    actor: TRRefUserOut
    remarks: str | None = None
    created_at: datetime


class StockTransferDispatchLineOut(BaseModel):
    id: uuid.UUID
    transfer_line_id: uuid.UUID
    product: TRRefProductOut
    dispatched_qty: str
    ledger_entry_id: uuid.UUID | None = None


class StockTransferDispatchOut(BaseModel):
    id: uuid.UUID
    transfer_id: uuid.UUID
    transfer_number: str
    dispatch_number: str
    dispatch_date: datetime
    dispatched_by: TRRefUserOut
    notes: str | None = None
    override_used: bool
    override_reason: str | None = None
    created_at: datetime
    lines: list[StockTransferDispatchLineOut] = Field(default_factory=list)
    replayed: bool = False


class StockTransferReceiptLineOut(BaseModel):
    id: uuid.UUID
    transfer_line_id: uuid.UUID
    product: TRRefProductOut
    accepted_qty: str
    rejected_qty: str
    rejection_reason: str | None = None
    remarks: str | None = None
    ledger_entry_id: uuid.UUID | None = None


class StockTransferReceiptOut(BaseModel):
    id: uuid.UUID
    company_id: uuid.UUID
    transfer_id: uuid.UUID
    transfer_number: str
    destination_warehouse: TRRefWarehouseOut
    receipt_number: str
    receipt_date: datetime
    received_by: TRRefUserOut
    notes: str | None = None
    posted_at: datetime
    created_at: datetime
    lines: list[StockTransferReceiptLineOut] = Field(default_factory=list)
    replayed: bool = False


class StockTransferListItemOut(BaseModel):
    id: uuid.UUID
    company_id: uuid.UUID
    transfer_number: str
    source_warehouse: TRRefWarehouseOut
    destination_warehouse: TRRefWarehouseOut
    transfer_date: date
    expected_arrival_date: date | None = None
    status: TransferStatus
    reason: str | None = None
    total_requested_qty: str
    total_approved_qty: str
    total_dispatched_qty: str
    total_received_qty: str
    total_in_transit_qty: str
    line_count: int
    created_by: TRRefUserOut
    approved_by: TRRefUserOut | None = None
    created_at: datetime
    updated_at: datetime


class StockTransferDetailOut(StockTransferListItemOut):
    notes: str | None = None
    cancel_reason: str | None = None
    submitted_by: TRRefUserOut | None = None
    submitted_at: datetime | None = None
    approved_at: datetime | None = None
    dispatched_by: TRRefUserOut | None = None
    dispatched_at: datetime | None = None
    received_by: TRRefUserOut | None = None
    received_at: datetime | None = None
    cancelled_by: TRRefUserOut | None = None
    cancelled_at: datetime | None = None
    lines: list[StockTransferLineOut] = Field(default_factory=list)
    history: list[StockTransferHistoryOut] = Field(default_factory=list)
    dispatches: list[StockTransferDispatchOut] = Field(default_factory=list)
    receipts: list[StockTransferReceiptOut] = Field(default_factory=list)


class InTransitItemOut(BaseModel):
    transfer_id: uuid.UUID
    transfer_number: str
    transfer_line_id: uuid.UUID
    source_warehouse: TRRefWarehouseOut
    destination_warehouse: TRRefWarehouseOut
    product: TRRefProductOut
    dispatched_qty: str
    received_accepted_qty: str
    received_rejected_qty: str
    in_transit_qty: str
    dispatched_at: datetime | None = None
    expected_arrival_date: date | None = None
