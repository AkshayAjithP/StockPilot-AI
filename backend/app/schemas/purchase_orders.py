import uuid
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field, field_validator

POStatus = Literal[
    "DRAFT",
    "SUBMITTED",
    "APPROVED",
    "PARTIALLY_RECEIVED",
    "FULLY_RECEIVED",
    "CANCELLED",
]
DiscountType = Literal["NONE", "PERCENT", "AMOUNT"]
GoodsReceiptStatus = Literal["POSTED", "REVERSED"]

T = TypeVar("T")


def _parse_decimal(
    value: Decimal | str | int | float,
    *,
    max_scale: int,
    allow_zero: bool = True,
    field_name: str = "value",
) -> Decimal:
    if isinstance(value, bool):
        raise ValueError(f"{field_name} must be a valid decimal number.")
    try:
        dec = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValueError(f"{field_name} must be a valid decimal number.") from exc
    if not dec.is_finite():
        raise ValueError(f"{field_name} must be finite (NaN/Infinity are not allowed).")
    if allow_zero:
        if dec < 0:
            raise ValueError(f"{field_name} cannot be negative.")
    else:
        if dec <= 0:
            raise ValueError(f"{field_name} must be greater than zero.")
    tup = dec.as_tuple()
    scale = -tup.exponent if isinstance(tup.exponent, int) and tup.exponent < 0 else 0
    if scale > max_scale:
        raise ValueError(f"{field_name} supports at most {max_scale} decimal places.")
    return dec


class PaginatedPOResponse(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int
    page_size: int


class PORefUserOut(BaseModel):
    id: uuid.UUID
    full_name: str
    email: str


class PORefSupplierOut(BaseModel):
    id: uuid.UUID
    code: str
    name: str
    email: str | None = None
    phone: str | None = None


class PORefWarehouseOut(BaseModel):
    id: uuid.UUID
    code: str
    name: str


class PORefProductOut(BaseModel):
    id: uuid.UUID
    sku: str
    name: str
    unit_of_measure: str


class PurchaseOrderLineIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product_id: uuid.UUID
    ordered_qty: Decimal | str | int
    unit_price: Decimal | str | int
    discount_type: DiscountType = "NONE"
    discount_value: Decimal | str | int = Decimal("0")
    tax_percent: Decimal | str | int = Decimal("0")
    notes: str | None = Field(default=None, max_length=1000)

    @field_validator("ordered_qty")
    @classmethod
    def _val_ordered_qty(cls, v: Decimal | str | int) -> Decimal:
        return _parse_decimal(v, max_scale=4, allow_zero=False, field_name="ordered_qty")

    @field_validator("unit_price")
    @classmethod
    def _val_unit_price(cls, v: Decimal | str | int) -> Decimal:
        return _parse_decimal(v, max_scale=6, allow_zero=True, field_name="unit_price")

    @field_validator("discount_value")
    @classmethod
    def _val_discount_value(cls, v: Decimal | str | int) -> Decimal:
        return _parse_decimal(v, max_scale=4, allow_zero=True, field_name="discount_value")

    @field_validator("tax_percent")
    @classmethod
    def _val_tax_percent(cls, v: Decimal | str | int) -> Decimal:
        dec = _parse_decimal(v, max_scale=4, allow_zero=True, field_name="tax_percent")
        if dec > Decimal("100"):
            raise ValueError("tax_percent cannot exceed 100.")
        return dec


class PurchaseOrderCreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    company_id: uuid.UUID | None = None
    supplier_id: uuid.UUID
    warehouse_id: uuid.UUID
    po_date: date
    expected_delivery_date: date | None = None
    currency_code: str | None = Field(default=None, min_length=3, max_length=3)
    notes: str | None = Field(default=None, max_length=2000)
    terms: str | None = Field(default=None, max_length=2000)
    lines: list[PurchaseOrderLineIn] = Field(min_length=1, max_length=200)

    @field_validator("currency_code")
    @classmethod
    def _val_currency(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip().upper()
        if len(cleaned) != 3 or not cleaned.isalpha():
            raise ValueError("currency_code must be a 3-letter ISO currency code.")
        return cleaned


class PurchaseOrderUpdateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    supplier_id: uuid.UUID | None = None
    warehouse_id: uuid.UUID | None = None
    po_date: date | None = None
    expected_delivery_date: date | None = None
    currency_code: str | None = Field(default=None, min_length=3, max_length=3)
    notes: str | None = Field(default=None, max_length=2000)
    terms: str | None = Field(default=None, max_length=2000)
    lines: list[PurchaseOrderLineIn] | None = Field(default=None, min_length=1, max_length=200)

    @field_validator("currency_code")
    @classmethod
    def _val_currency(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip().upper()
        if len(cleaned) != 3 or not cleaned.isalpha():
            raise ValueError("currency_code must be a 3-letter ISO currency code.")
        return cleaned


class POTransitionRemarksIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    remarks: str | None = Field(default=None, max_length=1000)


class POCancelIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=1, max_length=1000)


class GoodsReceiptLineIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    purchase_order_line_id: uuid.UUID
    accepted_qty: Decimal | str | int = Decimal("0")
    rejected_qty: Decimal | str | int = Decimal("0")
    rejection_reason: str | None = Field(default=None, max_length=1000)
    remarks: str | None = Field(default=None, max_length=1000)
    batch_number: str | None = Field(default=None, max_length=80)
    manufacturing_date: date | None = None
    expiry_date: date | None = None
    serial_numbers: list[str] | None = None
    bin_id: uuid.UUID | None = None

    @field_validator("accepted_qty")
    @classmethod
    def _val_accepted(cls, v: Decimal | str | int) -> Decimal:
        return _parse_decimal(v, max_scale=4, allow_zero=True, field_name="accepted_qty")

    @field_validator("rejected_qty")
    @classmethod
    def _val_rejected(cls, v: Decimal | str | int) -> Decimal:
        return _parse_decimal(v, max_scale=4, allow_zero=True, field_name="rejected_qty")


class GoodsReceiptCreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    receipt_date: datetime | None = None
    notes: str | None = Field(default=None, max_length=2000)
    lines: list[GoodsReceiptLineIn] = Field(min_length=1, max_length=200)
    over_receive_override: bool = False
    over_receive_reason: str | None = Field(default=None, max_length=1000)
    idempotency_key: str | None = Field(default=None, max_length=128)


class PurchaseOrderLineOut(BaseModel):
    id: uuid.UUID
    line_number: int
    product: PORefProductOut
    uom: str
    ordered_qty: str
    unit_price: str
    discount_type: DiscountType
    discount_value: str
    discount_amount: str
    tax_percent: str
    line_subtotal: str
    tax_amount: str
    line_total: str
    received_accepted_qty: str
    received_rejected_qty: str
    remaining_qty: str
    notes: str | None = None


class PurchaseOrderHistoryOut(BaseModel):
    id: uuid.UUID
    action: str
    from_status: str | None = None
    to_status: str
    actor: PORefUserOut
    remarks: str | None = None
    created_at: datetime


class GoodsReceiptLineOut(BaseModel):
    id: uuid.UUID
    purchase_order_line_id: uuid.UUID
    product: PORefProductOut
    accepted_qty: str
    rejected_qty: str
    rejection_reason: str | None = None
    remarks: str | None = None
    ledger_entry_id: uuid.UUID | None = None


class GoodsReceiptOut(BaseModel):
    id: uuid.UUID
    company_id: uuid.UUID
    purchase_order_id: uuid.UUID
    po_number: str
    warehouse: PORefWarehouseOut
    receipt_number: str
    receipt_date: datetime
    status: GoodsReceiptStatus
    notes: str | None = None
    received_by: PORefUserOut
    over_receive_override: bool
    over_receive_reason: str | None = None
    override_by: PORefUserOut | None = None
    override_at: datetime | None = None
    created_at: datetime
    lines: list[GoodsReceiptLineOut] = Field(default_factory=list)
    replayed: bool = False


class PurchaseOrderListItemOut(BaseModel):
    id: uuid.UUID
    company_id: uuid.UUID
    po_number: str
    supplier: PORefSupplierOut
    warehouse: PORefWarehouseOut
    po_date: date
    expected_delivery_date: date | None = None
    currency_code: str
    status: POStatus
    subtotal_amount: str
    discount_amount: str
    tax_amount: str
    grand_total: str
    total_ordered_qty: str
    total_received_qty: str
    total_outstanding_qty: str
    line_count: int
    created_by: PORefUserOut
    approved_by: PORefUserOut | None = None
    approved_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class PurchaseOrderDetailOut(PurchaseOrderListItemOut):
    notes: str | None = None
    terms: str | None = None
    cancel_reason: str | None = None
    submitted_by: PORefUserOut | None = None
    submitted_at: datetime | None = None
    cancelled_by: PORefUserOut | None = None
    cancelled_at: datetime | None = None
    lines: list[PurchaseOrderLineOut] = Field(default_factory=list)
    history: list[PurchaseOrderHistoryOut] = Field(default_factory=list)
    goods_receipts: list[GoodsReceiptOut] = Field(default_factory=list)


class ProductPriceHistoryItemOut(BaseModel):
    purchase_order_id: uuid.UUID
    po_number: str
    po_date: date
    status: POStatus
    supplier: PORefSupplierOut
    warehouse: PORefWarehouseOut
    currency_code: str
    ordered_qty: str
    unit_price: str
    line_total: str
    received_accepted_qty: str
    received_rejected_qty: str


class PurchaseHistorySummaryOut(BaseModel):
    po_count: int
    total_amount: str
    currency_code: str
    items: list[PurchaseOrderListItemOut]
    total: int
    page: int
    page_size: int


class IncomingReconciliationItemOut(BaseModel):
    company_id: uuid.UUID
    warehouse_id: uuid.UUID
    product_id: uuid.UUID
    warehouse_code: str
    product_sku: str
    balance_incoming_qty: str
    po_outstanding_qty: str
    difference: str
    is_reconciled: bool


class IncomingReconciliationResultOut(BaseModel):
    checked_pairs: int
    mismatched_count: int
    items: list[IncomingReconciliationItemOut]
