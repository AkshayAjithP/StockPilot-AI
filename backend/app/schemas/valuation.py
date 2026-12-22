from datetime import datetime
from decimal import Decimal
import uuid

from pydantic import BaseModel, ConfigDict, Field


class OpeningCostIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    company_id: uuid.UUID | None = None
    warehouse_id: uuid.UUID
    product_id: uuid.UUID
    unit_cost: Decimal = Field(ge=0)
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    notes: str | None = Field(default=None, max_length=1000)


class ValuationBalanceOut(BaseModel):
    warehouse_id: uuid.UUID
    warehouse_code: str
    warehouse_name: str
    product_id: uuid.UUID
    product_sku: str
    product_name: str
    on_hand_qty: str
    average_unit_cost: str | None = None
    total_value: str | None = None
    currency: str
    is_valued: bool


class WarehouseValuationOut(BaseModel):
    warehouse_id: uuid.UUID
    warehouse_code: str
    warehouse_name: str
    total_value: str
    valued_items: int
    unvalued_items: int
    currency: str


class ValuationSummaryOut(BaseModel):
    currency: str
    total_inventory_value: str
    total_cogs: str
    valued_sku_count: int
    unvalued_sku_count: int
    warehouses: list[WarehouseValuationOut]
    items: list[ValuationBalanceOut]


class ValuationMovementOut(BaseModel):
    id: uuid.UUID
    warehouse_code: str
    product_sku: str
    product_name: str
    movement_type: str
    quantity: str
    unit_cost: str
    total_value: str
    currency: str
    source_reference: str | None = None
    created_at: datetime


class PaginatedValuationMovementsOut(BaseModel):
    items: list[ValuationMovementOut]
    total: int
    page: int
    page_size: int
    total_pages: int
