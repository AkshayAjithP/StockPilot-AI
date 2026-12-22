import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.purchase_orders import _parse_decimal

SOStatus = Literal[
    "DRAFT",
    "SUBMITTED",
    "APPROVED",
    "PARTIALLY_FULFILLED",
    "FULLY_FULFILLED",
    "CANCELLED",
]
DiscountType = Literal["NONE", "PERCENT", "AMOUNT"]
GoodsIssueStatus = Literal["POSTED", "REVERSED"]

T = TypeVar("T")


class PaginatedSOResponse(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int
    page_size: int


class SORefUserOut(BaseModel):
    id: uuid.UUID
    full_name: str
    email: str


class SORefCustomerOut(BaseModel):
    id: uuid.UUID
    code: str
    name: str
    email: str | None = None
    phone: str | None = None


class SORefWarehouseOut(BaseModel):
    id: uuid.UUID
    code: str
    name: str


class SORefProductOut(BaseModel):
    id: uuid.UUID
    sku: str
    name: str
    unit_of_measure: str


class SalesOrderLineIn(BaseModel):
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
    def _val_qty(cls, v: Decimal | str | int) -> Decimal:
        return _parse_decimal(v, max_scale=4, allow_zero=False, field_name="ordered_qty")

    @field_validator("unit_price")
    @classmethod
    def _val_price(cls, v: Decimal | str | int) -> Decimal:
        return _parse_decimal(v, max_scale=6, allow_zero=True, field_name="unit_price")

    @field_validator("discount_value")
    @classmethod
    def _val_disc(cls, v: Decimal | str | int) -> Decimal:
        return _parse_decimal(v, max_scale=4, allow_zero=True, field_name="discount_value")

    @field_validator("tax_percent")
    @classmethod
    def _val_tax(cls, v: Decimal | str | int) -> Decimal:
        d = _parse_decimal(v, max_scale=4, allow_zero=True, field_name="tax_percent")
        if d > Decimal("100"):
            raise ValueError("tax_percent cannot exceed 100.")
        return d


class SalesOrderCreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    company_id: uuid.UUID | None = None
    customer_id: uuid.UUID
    warehouse_id: uuid.UUID
    order_date: date
    requested_delivery_date: date | None = None
    currency_code: str | None = Field(default=None, min_length=3, max_length=3)
    customer_reference: str | None = Field(default=None, max_length=120)
    notes: str | None = Field(default=None, max_length=2000)
    delivery_instructions: str | None = Field(default=None, max_length=2000)
    lines: list[SalesOrderLineIn] = Field(min_length=1, max_length=200)

    @field_validator("currency_code")
    @classmethod
    def _val_currency(cls, v: str | None) -> str | None:
        if v is None:
            return None
        c = v.strip().upper()
        if len(c) != 3 or not c.isalpha():
            raise ValueError("currency_code must be a 3-letter ISO currency code.")
        return c


class SalesOrderUpdateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    customer_id: uuid.UUID | None = None
    warehouse_id: uuid.UUID | None = None
    order_date: date | None = None
    requested_delivery_date: date | None = None
    currency_code: str | None = Field(default=None, min_length=3, max_length=3)
    customer_reference: str | None = Field(default=None, max_length=120)
    notes: str | None = Field(default=None, max_length=2000)
    delivery_instructions: str | None = Field(default=None, max_length=2000)
    lines: list[SalesOrderLineIn] | None = Field(default=None, min_length=1, max_length=200)

    @field_validator("currency_code")
    @classmethod
    def _val_currency(cls, v: str | None) -> str | None:
        if v is None:
            return None
        c = v.strip().upper()
        if len(c) != 3 or not c.isalpha():
            raise ValueError("currency_code must be a 3-letter ISO currency code.")
        return c


class SOTransitionRemarksIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    remarks: str | None = Field(default=None, max_length=1000)


class SOApproveIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    remarks: str | None = Field(default=None, max_length=1000)
    insufficient_stock_override: bool = False
    override_reason: str | None = Field(default=None, max_length=1000)
    idempotency_key: str | None = Field(default=None, max_length=128)


class SOCancelIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=1, max_length=1000)


class GoodsIssueLineIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sales_order_line_id: uuid.UUID
    issued_qty: Decimal | str | int
    remarks: str | None = Field(default=None, max_length=1000)
    batch_number: str | None = Field(default=None, max_length=80)
    serial_numbers: list[str] | None = None
    bin_id: uuid.UUID | None = None

    @field_validator("issued_qty")
    @classmethod
    def _val_issued_qty(cls, v: Decimal | str | int) -> Decimal:
        return _parse_decimal(v, max_scale=4, allow_zero=False, field_name="issued_qty")


class GoodsIssueCreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sales_order_id: uuid.UUID | None = None
    issue_date: datetime | None = None
    notes: str | None = Field(default=None, max_length=2000)
    lines: list[GoodsIssueLineIn] = Field(min_length=1, max_length=200)
    idempotency_key: str | None = Field(default=None, max_length=128)


class SalesOrderLineOut(BaseModel):
    id: uuid.UUID
    line_number: int
    product: SORefProductOut
    uom: str
    ordered_qty: str
    reserved_qty: str
    fulfilled_qty: str
    remaining_qty: str
    unit_price: str
    discount_type: DiscountType
    discount_value: str
    discount_amount: str
    tax_percent: str
    line_subtotal: str
    tax_amount: str
    line_total: str
    notes: str | None = None


class SalesOrderHistoryOut(BaseModel):
    id: uuid.UUID
    action: str
    from_status: str | None = None
    to_status: str
    actor: SORefUserOut
    remarks: str | None = None
    created_at: datetime


class GoodsIssueLineOut(BaseModel):
    id: uuid.UUID
    sales_order_line_id: uuid.UUID
    product: SORefProductOut
    issued_qty: str
    remarks: str | None = None
    ledger_entry_id: uuid.UUID | None = None


class GoodsIssueOut(BaseModel):
    id: uuid.UUID
    company_id: uuid.UUID
    sales_order_id: uuid.UUID
    so_number: str
    warehouse: SORefWarehouseOut
    issue_number: str
    issue_date: datetime
    status: GoodsIssueStatus
    notes: str | None = None
    issued_by: SORefUserOut
    posted_at: datetime
    created_at: datetime
    lines: list[GoodsIssueLineOut] = Field(default_factory=list)
    replayed: bool = False


class SalesOrderListItemOut(BaseModel):
    id: uuid.UUID
    company_id: uuid.UUID
    so_number: str
    customer: SORefCustomerOut
    warehouse: SORefWarehouseOut
    order_date: date
    requested_delivery_date: date | None = None
    currency_code: str
    customer_reference: str | None = None
    status: SOStatus
    subtotal_amount: str
    discount_amount: str
    tax_amount: str
    grand_total: str
    total_ordered_qty: str
    total_reserved_qty: str
    total_fulfilled_qty: str
    total_outstanding_qty: str
    line_count: int
    created_by: SORefUserOut
    approved_by: SORefUserOut | None = None
    approved_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class SalesOrderDetailOut(SalesOrderListItemOut):
    notes: str | None = None
    delivery_instructions: str | None = None
    cancel_reason: str | None = None
    submitted_by: SORefUserOut | None = None
    submitted_at: datetime | None = None
    cancelled_by: SORefUserOut | None = None
    cancelled_at: datetime | None = None
    insufficient_stock_override: bool
    override_reason: str | None = None
    override_by: SORefUserOut | None = None
    override_at: datetime | None = None
    lines: list[SalesOrderLineOut] = Field(default_factory=list)
    history: list[SalesOrderHistoryOut] = Field(default_factory=list)
    goods_issues: list[GoodsIssueOut] = Field(default_factory=list)
    replayed: bool = False


class ProductSalesHistoryItemOut(BaseModel):
    sales_order_id: uuid.UUID
    so_number: str
    order_date: date
    status: SOStatus
    customer: SORefCustomerOut
    warehouse: SORefWarehouseOut
    currency_code: str
    ordered_qty: str
    fulfilled_qty: str
    unit_price: str
    line_total: str


class SalesHistorySummaryOut(BaseModel):
    so_count: int
    total_amount: str
    currency_code: str
    items: list[SalesOrderListItemOut]
    total: int
    page: int
    page_size: int


class ReservationReconciliationItemOut(BaseModel):
    company_id: uuid.UUID
    warehouse_id: uuid.UUID
    product_id: uuid.UUID
    warehouse_code: str
    product_sku: str
    balance_reserved_qty: str
    so_reserved_qty: str
    difference: str
    is_reconciled: bool


class ReservationReconciliationResultOut(BaseModel):
    checked_pairs: int
    mismatched_count: int
    items: list[ReservationReconciliationItemOut]
