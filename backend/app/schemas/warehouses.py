import re
import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

_CODE_PATTERN = re.compile(r"^[A-Z0-9][A-Z0-9_-]*$")


def _normalize_optional_text(value: object) -> object:
    if isinstance(value, str):
        stripped = value.strip()
        return stripped or None
    return value


class _WarehouseBasePayload(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    code: str = Field(min_length=1, max_length=50)
    address: str | None = Field(default=None, max_length=500)
    description: str | None = Field(default=None, max_length=2000)

    @field_validator("name", mode="before")
    @classmethod
    def strip_name(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip()
        return value

    @field_validator("code", mode="before")
    @classmethod
    def normalize_code(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip().upper()
        return value

    @field_validator("code")
    @classmethod
    def validate_code_format(cls, value: str) -> str:
        if not _CODE_PATTERN.match(value):
            raise ValueError(
                "Warehouse code may contain only letters, numbers, hyphens, and underscores."
            )
        return value

    @field_validator("address", "description", mode="before")
    @classmethod
    def clean_optional_fields(cls, value: object) -> object:
        return _normalize_optional_text(value)


class CreateWarehouseRequest(_WarehouseBasePayload):
    company_id: uuid.UUID | None = None


class UpdateWarehouseRequest(_WarehouseBasePayload):
    pass


class UpdateWarehouseStatusRequest(BaseModel):
    is_active: bool


class WarehouseOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    company_id: uuid.UUID
    name: str
    code: str
    address: str | None = None
    description: str | None = None
    is_active: bool
    created_at: datetime
    updated_at: datetime
