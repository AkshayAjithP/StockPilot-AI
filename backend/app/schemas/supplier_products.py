from datetime import datetime
from decimal import Decimal
import uuid

from pydantic import BaseModel, ConfigDict, Field, field_validator


class SupplierProductCreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    company_id: uuid.UUID | None = None
    supplier_id: uuid.UUID
    product_id: uuid.UUID
    supplier_sku: str | None = Field(default=None, max_length=100)
    supplier_description: str | None = Field(default=None, max_length=2000)
    unit_price: Decimal = Field(ge=0)
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    min_order_qty: Decimal | None = Field(default=None, gt=0)
    lead_time_days: int | None = Field(default=None, ge=0, le=3650)
    is_preferred: bool = False
    is_active: bool = True
    notes: str | None = Field(default=None, max_length=2000)

    @field_validator("supplier_sku", mode="before")
    @classmethod
    def norm_sku(cls, value: object) -> str | None:
        if isinstance(value, str) and value.strip():
            return value.strip().upper()
        return None

    @field_validator("currency", mode="before")
    @classmethod
    def norm_currency(cls, value: object) -> str | None:
        if isinstance(value, str) and value.strip():
            return value.strip().upper()
        return None


class SupplierProductUpdateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    supplier_sku: str | None = Field(default=None, max_length=100)
    supplier_description: str | None = Field(default=None, max_length=2000)
    unit_price: Decimal | None = Field(default=None, ge=0)
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    min_order_qty: Decimal | None = Field(default=None, gt=0)
    lead_time_days: int | None = Field(default=None, ge=0, le=3650)
    notes: str | None = Field(default=None, max_length=2000)

    @field_validator("supplier_sku", mode="before")
    @classmethod
    def norm_sku(cls, value: object) -> str | None:
        if isinstance(value, str) and value.strip():
            return value.strip().upper()
        return None

    @field_validator("currency", mode="before")
    @classmethod
    def norm_currency(cls, value: object) -> str | None:
        if isinstance(value, str) and value.strip():
            return value.strip().upper()
        return None


class SupplierProductStatusIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    is_active: bool


class SupplierProductRefSupplier(BaseModel):
    id: uuid.UUID
    code: str
    name: str
    is_active: bool


class SupplierProductRefProduct(BaseModel):
    id: uuid.UUID
    sku: str
    name: str
    unit_of_measure: str
    is_active: bool


class SupplierProductOut(BaseModel):
    id: uuid.UUID
    company_id: uuid.UUID
    supplier: SupplierProductRefSupplier
    product: SupplierProductRefProduct
    supplier_sku: str | None = None
    supplier_description: str | None = None
    unit_price: str
    currency: str
    min_order_qty: str | None = None
    lead_time_days: int | None = None
    is_preferred: bool
    is_active: bool
    notes: str | None = None
    created_at: datetime
    updated_at: datetime


class PaginatedSupplierProductsOut(BaseModel):
    items: list[SupplierProductOut]
    total: int
    page: int
    page_size: int
    total_pages: int
