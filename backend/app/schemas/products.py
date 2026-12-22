import re
import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

_SKU_PATTERN = re.compile(r"^[A-Z0-9][A-Z0-9_-]*$")


def _normalize_optional_text(value: object) -> object:
    if isinstance(value, str):
        stripped = value.strip()
        return stripped or None
    return value


class _ProductBasePayload(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    sku: str = Field(min_length=1, max_length=64)
    category_id: uuid.UUID
    description: str | None = Field(default=None, max_length=2000)
    unit_of_measure: str = Field(min_length=1, max_length=50)
    barcode: str | None = Field(default=None, max_length=100)

    @field_validator("name", "unit_of_measure", mode="before")
    @classmethod
    def strip_required_text(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip()
        return value

    @field_validator("sku", mode="before")
    @classmethod
    def normalize_sku(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip().upper()
        return value

    @field_validator("sku")
    @classmethod
    def validate_sku_format(cls, value: str) -> str:
        if not _SKU_PATTERN.match(value):
            raise ValueError(
                "SKU may contain only letters, numbers, hyphens, and underscores."
            )
        return value

    @field_validator("description", "barcode", mode="before")
    @classmethod
    def clean_optional_fields(cls, value: object) -> object:
        return _normalize_optional_text(value)


class CreateProductRequest(_ProductBasePayload):
    company_id: uuid.UUID | None = None


class UpdateProductRequest(_ProductBasePayload):
    pass


class UpdateProductStatusRequest(BaseModel):
    is_active: bool


class GenerateSkuRequest(BaseModel):
    category_id: uuid.UUID | None = None
    company_id: uuid.UUID | None = None


class GenerateSkuResponse(BaseModel):
    sku: str


class ProductCategorySummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    code: str
    is_active: bool


class ProductOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    company_id: uuid.UUID
    name: str
    sku: str
    category_id: uuid.UUID
    category: ProductCategorySummary
    description: str | None = None
    unit_of_measure: str
    barcode: str | None = None
    is_active: bool
    has_image: bool = False
    created_at: datetime
    updated_at: datetime
