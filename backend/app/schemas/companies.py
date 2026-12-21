import re
import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

_CODE_PATTERN = re.compile(r"^[A-Z0-9][A-Z0-9_-]*$")
_URL_PATTERN = re.compile(r"^https?://[^\s/$.?#].[^\s]*$", re.IGNORECASE)


def _normalize_optional_text(value: object) -> object:
    if isinstance(value, str):
        stripped = value.strip()
        return stripped or None
    return value


class _CompanyBasePayload(BaseModel):
    code: str = Field(min_length=1, max_length=50)
    name: str = Field(min_length=1, max_length=200)
    is_active: bool = True
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=50)
    website: str | None = Field(default=None, max_length=255)
    tax_id: str | None = Field(default=None, max_length=100)
    address: str | None = Field(default=None, max_length=500)
    city: str | None = Field(default=None, max_length=100)
    state: str | None = Field(default=None, max_length=100)
    postal_code: str | None = Field(default=None, max_length=30)
    country: str | None = Field(default=None, max_length=100)
    description: str | None = Field(default=None, max_length=4000)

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
                "Company code may contain only letters, numbers, hyphens, and underscores."
            )
        return value

    @field_validator(
        "email",
        "phone",
        "website",
        "tax_id",
        "address",
        "city",
        "state",
        "postal_code",
        "country",
        "description",
        mode="before",
    )
    @classmethod
    def clean_optional_fields(cls, value: object) -> object:
        return _normalize_optional_text(value)

    @field_validator("website")
    @classmethod
    def validate_website(cls, value: str | None) -> str | None:
        if value is not None and not _URL_PATTERN.match(value):
            raise ValueError("Website must be a valid URL starting with http:// or https://.")
        return value


class CreateCompanyRequest(_CompanyBasePayload):
    pass


class UpdateCompanyRequest(_CompanyBasePayload):
    pass


class UpdateCompanyStatusRequest(BaseModel):
    is_active: bool


class DeleteCompanyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirmation_name: str = Field(min_length=1, max_length=200)


class CompanyDeletionResultOut(BaseModel):
    deleted_company_id: uuid.UUID
    deleted_company_code: str
    deleted_company_name: str
    audit_id: uuid.UUID
    result: str
    deleted_counts: dict[str, int]
    created_at: datetime


class CompanyDeletionAuditOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    deleted_company_id: uuid.UUID
    deleted_company_code: str
    deleted_company_name: str
    initiated_by_user_id: uuid.UUID
    initiated_by_email: str
    result: str
    deleted_counts: dict[str, int]
    error_summary: str | None = None
    created_at: datetime


class ManagedCompanyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    code: str
    name: str
    slug: str
    email: str | None = None
    phone: str | None = None
    website: str | None = None
    tax_id: str | None = None
    address: str | None = None
    city: str | None = None
    state: str | None = None
    postal_code: str | None = None
    country: str | None = None
    description: str | None = None
    is_active: bool
    created_at: datetime
    updated_at: datetime
