import uuid
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field, field_validator

T = TypeVar("T")

MovementTypeOut = Literal[
    "OPENING_STOCK",
    "ADJUSTMENT_IN",
    "ADJUSTMENT_OUT",
    "GOODS_RECEIPT",
    "TRANSFER_IN",
    "TRANSFER_OUT",
    "RESERVATION",
    "RESERVATION_RELEASE",
    "SALES_ISSUE",
    "RETURN_IN",
    "PURCHASE_RETURN",
    "REVERSAL",
]

AdjustmentReasonCode = Literal[
    "CYCLE_COUNT",
    "DAMAGED",
    "EXPIRED",
    "FOUND",
    "THEFT_LOSS",
    "DATA_CORRECTION",
    "REVERSAL",
]

AdjustmentDirection = Literal["INCREASE", "DECREASE"]

AdjustmentStatusOut = Literal["POSTED", "REVERSED"]

StockStatus = Literal["in_stock", "low_stock", "out_of_stock"]

MAX_QTY_SCALE = 4
MAX_QTY_VALUE = Decimal("99999999999999.9999")


def _parse_positive_decimal(value: object, *, field_name: str = "quantity") -> Decimal:
    if isinstance(value, bool) or value is None:
        raise ValueError(f"{field_name} must be a valid positive number.")
    try:
        dec = Decimal(str(value).strip())
    except (InvalidOperation, ValueError):
        raise ValueError(f"{field_name} must be a valid decimal number.")
    if not dec.is_finite():
        raise ValueError(f"{field_name} must be a finite number.")
    if dec <= 0:
        raise ValueError(f"{field_name} must be greater than zero.")
    if dec > MAX_QTY_VALUE:
        raise ValueError(f"{field_name} exceeds the maximum allowed value.")
    normalized_tuple = dec.as_tuple()
    exponent = normalized_tuple.exponent
    if isinstance(exponent, int) and -exponent > MAX_QTY_SCALE:
        raise ValueError(f"{field_name} may have at most {MAX_QTY_SCALE} decimal places.")
    return dec.quantize(Decimal("0.0001"))


def _parse_non_negative_decimal_or_none(value: object, *, field_name: str = "low_stock_threshold") -> Decimal | None:
    if value is None:
        return None
    if isinstance(value, str) and not value.strip():
        return None
    if isinstance(value, bool):
        raise ValueError(f"{field_name} must be a valid non-negative number.")
    try:
        dec = Decimal(str(value).strip())
    except (InvalidOperation, ValueError):
        raise ValueError(f"{field_name} must be a valid decimal number.")
    if not dec.is_finite():
        raise ValueError(f"{field_name} must be a finite number.")
    if dec < 0:
        raise ValueError(f"{field_name} cannot be negative.")
    if dec > MAX_QTY_VALUE:
        raise ValueError(f"{field_name} exceeds the maximum allowed value.")
    exponent = dec.as_tuple().exponent
    if isinstance(exponent, int) and -exponent > MAX_QTY_SCALE:
        raise ValueError(f"{field_name} may have at most {MAX_QTY_SCALE} decimal places.")
    return dec.quantize(Decimal("0.0001"))


def _normalize_optional_text(value: object) -> str | None:
    if value is None:
        return None
    if isinstance(value, str):
        cleaned = value.strip()
        return cleaned or None
    raise ValueError("Must be a string or null.")


class PaginatedResponse(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int
    page_size: int


class UomTotalOut(BaseModel):
    unit_of_measure: str
    on_hand_qty: str
    reserved_qty: str
    available_qty: str
    incoming_qty: str


class WarehouseStockSummaryOut(BaseModel):
    warehouse_id: uuid.UUID
    warehouse_name: str
    warehouse_code: str
    is_active: bool
    sku_count: int
    low_stock_count: int
    out_of_stock_count: int
    totals_by_uom: list[UomTotalOut]


class InventorySummaryOut(BaseModel):
    total_products: int
    stocked_sku_warehouse_pairs: int
    low_stock_count: int
    out_of_stock_count: int
    active_warehouses: int
    totals_by_uom: list[UomTotalOut]
    warehouse_summaries: list[WarehouseStockSummaryOut]


class InventoryProductRefOut(BaseModel):
    id: uuid.UUID
    name: str
    sku: str
    unit_of_measure: str
    barcode: str | None = None
    category_id: uuid.UUID | None = None
    category_name: str | None = None
    is_active: bool


class InventoryWarehouseRefOut(BaseModel):
    id: uuid.UUID
    name: str
    code: str
    is_active: bool


class InventoryUserRefOut(BaseModel):
    id: uuid.UUID
    full_name: str
    email: str


class InventoryBalanceItemOut(BaseModel):
    id: uuid.UUID
    company_id: uuid.UUID
    warehouse_id: uuid.UUID
    product_id: uuid.UUID
    product: InventoryProductRefOut
    warehouse: InventoryWarehouseRefOut
    on_hand_qty: str
    reserved_qty: str
    available_qty: str
    incoming_qty: str
    low_stock_threshold: str | None = None
    stock_status: StockStatus
    opening_stock_recorded: bool
    updated_at: datetime


class StockLedgerItemOut(BaseModel):
    id: uuid.UUID
    company_id: uuid.UUID
    warehouse_id: uuid.UUID
    product_id: uuid.UUID
    product: InventoryProductRefOut
    warehouse: InventoryWarehouseRefOut
    movement_type: MovementTypeOut
    quantity_delta: str
    previous_balance: str
    new_balance: str
    reference_type: str | None = None
    reference_id: uuid.UUID | None = None
    reference_label: str | None = None
    reason_code: str | None = None
    remarks: str | None = None
    transaction_date: datetime
    created_at: datetime
    created_by: uuid.UUID
    created_by_user: InventoryUserRefOut | None = None
    reversal_of_ledger_id: uuid.UUID | None = None
    adjustment_status: AdjustmentStatusOut | None = None


class InventoryDetailOut(InventoryBalanceItemOut):
    recent_movements: list[StockLedgerItemOut] = Field(default_factory=list)


class ProductInventoryViewOut(BaseModel):
    product: InventoryProductRefOut
    totals: UomTotalOut
    items: list[InventoryBalanceItemOut]


class WarehouseInventoryViewOut(BaseModel):
    warehouse: InventoryWarehouseRefOut
    totals_by_uom: list[UomTotalOut]
    items: PaginatedResponse[InventoryBalanceItemOut]


class OpeningStockRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    company_id: uuid.UUID | None = None
    warehouse_id: uuid.UUID
    product_id: uuid.UUID
    quantity: Decimal
    transaction_date: datetime
    remarks: str | None = Field(default=None, max_length=2000)

    @field_validator("quantity", mode="before")
    @classmethod
    def validate_quantity(cls, value: object) -> Decimal:
        return _parse_positive_decimal(value, field_name="quantity")

    @field_validator("remarks", mode="before")
    @classmethod
    def clean_remarks(cls, value: object) -> str | None:
        return _normalize_optional_text(value)


class StockAdjustmentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    company_id: uuid.UUID | None = None
    warehouse_id: uuid.UUID
    product_id: uuid.UUID
    adjustment_type: AdjustmentDirection
    quantity: Decimal
    reason_code: AdjustmentReasonCode
    remarks: str | None = Field(default=None, max_length=2000)
    transaction_date: datetime
    reversal_of_ledger_id: uuid.UUID | None = None

    @field_validator("quantity", mode="before")
    @classmethod
    def validate_quantity(cls, value: object) -> Decimal:
        return _parse_positive_decimal(value, field_name="quantity")

    @field_validator("remarks", mode="before")
    @classmethod
    def clean_remarks(cls, value: object) -> str | None:
        return _normalize_optional_text(value)


class ReverseAdjustmentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason_code: AdjustmentReasonCode = "REVERSAL"
    remarks: str | None = Field(default=None, max_length=2000)
    transaction_date: datetime | None = None

    @field_validator("remarks", mode="before")
    @classmethod
    def clean_remarks(cls, value: object) -> str | None:
        return _normalize_optional_text(value)


class InventoryThresholdRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    low_stock_threshold: Decimal | None = None

    @field_validator("low_stock_threshold", mode="before")
    @classmethod
    def validate_threshold(cls, value: object) -> Decimal | None:
        return _parse_non_negative_decimal_or_none(value, field_name="low_stock_threshold")


class StockAdjustmentResultOut(BaseModel):
    balance: InventoryBalanceItemOut
    ledger_entry: StockLedgerItemOut
    replayed: bool = False


class InventoryReconciliationItemOut(BaseModel):
    warehouse_id: uuid.UUID
    product_id: uuid.UUID
    warehouse_code: str
    product_sku: str
    balance_on_hand: str
    ledger_sum: str
    difference: str
    is_reconciled: bool


class InventoryReconciliationResultOut(BaseModel):
    checked_pairs: int
    mismatched_count: int
    items: list[InventoryReconciliationItemOut]
