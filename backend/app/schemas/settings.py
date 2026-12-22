from datetime import datetime
import re
import uuid
from zoneinfo import available_timezones

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

ISO_4217_CURRENCIES: frozenset[str] = frozenset(
    {
        "AED", "AUD", "BHD", "BRL", "CAD", "CHF", "CNY", "DKK", "EGP",
        "EUR", "GBP", "HKD", "IDR", "ILS", "INR", "JPY", "KES", "KRW",
        "KWD", "MXN", "MYR", "NGN", "NOK", "NZD", "OMR", "PHP", "PLN",
        "QAR", "SAR", "SEK", "SGD", "THB", "TRY", "TWD", "USD", "VND",
        "ZAR",
    }
)

VALID_TIMEZONES: frozenset[str] = frozenset(available_timezones()) | {"UTC"}
PREFIX_PATTERN = re.compile(r"^[A-Z0-9]{2,10}$")


class DefaultWarehouseSummaryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    code: str
    name: str
    is_active: bool


class ActiveSecurityPolicyOut(BaseModel):
    """Read-only summary of deployment-level security protections enforced by the backend."""

    password_hashing: str = "Argon2id"
    csrf_protection_enabled: bool = True
    session_ttl_hours: int
    remember_me_ttl_days: int
    login_max_failed_attempts: int
    login_account_lockout_minutes: int
    login_ip_max_failed_attempts: int
    login_ip_window_minutes: int


class CompanySettingsOut(BaseModel):
    company_id: uuid.UUID
    company_code: str
    company_name: str
    base_currency: str
    timezone: str
    fiscal_year_start_month: int
    default_warehouse_id: uuid.UUID | None = None
    default_warehouse: DefaultWarehouseSummaryOut | None = None
    negative_stock_policy: str
    purchase_order_prefix: str
    sales_order_prefix: str
    stock_transfer_prefix: str
    costing_available: bool = False
    costing_note: str = (
        "Perpetual inventory costing (FIFO / Weighted Average) is not yet available. "
        "Stock valuation remains disabled until costing layers are implemented."
    )
    security_policy: ActiveSecurityPolicyOut
    created_at: datetime | None = None
    updated_at: datetime | None = None


class CompanySettingsUpdateIn(BaseModel):
    company_id: uuid.UUID | None = None
    base_currency: str = Field(min_length=3, max_length=3)
    timezone: str = Field(min_length=1, max_length=64)
    fiscal_year_start_month: int = Field(ge=1, le=12)
    default_warehouse_id: uuid.UUID | None = None
    negative_stock_policy: str = Field(default="BLOCK")
    purchase_order_prefix: str = Field(min_length=2, max_length=10)
    sales_order_prefix: str = Field(min_length=2, max_length=10)
    stock_transfer_prefix: str = Field(min_length=2, max_length=10)

    @field_validator("base_currency")
    @classmethod
    def _validate_currency(cls, value: str) -> str:
        code = value.strip().upper()
        if code not in ISO_4217_CURRENCIES:
            raise ValueError(f"Unsupported ISO 4217 currency code: {code}.")
        return code

    @field_validator("timezone")
    @classmethod
    def _validate_timezone(cls, value: str) -> str:
        tz = value.strip()
        if tz not in VALID_TIMEZONES:
            raise ValueError(f"Invalid IANA timezone identifier: {tz}.")
        return tz

    @field_validator("negative_stock_policy")
    @classmethod
    def _validate_negative_policy(cls, value: str) -> str:
        policy = value.strip().upper()
        if policy != "BLOCK":
            raise ValueError(
                "Only 'BLOCK' negative stock policy is supported by current database constraints."
            )
        return policy

    @field_validator("purchase_order_prefix", "sales_order_prefix", "stock_transfer_prefix")
    @classmethod
    def _validate_prefix(cls, value: str) -> str:
        cleaned = value.strip().upper()
        if not PREFIX_PATTERN.match(cleaned):
            raise ValueError(
                "Document prefixes must be 2 to 10 uppercase letters or digits with no spaces or symbols."
            )
        return cleaned

    @model_validator(mode="after")
    def _validate_distinct_prefixes(self) -> "CompanySettingsUpdateIn":
        prefixes = [
            self.purchase_order_prefix,
            self.sales_order_prefix,
            self.stock_transfer_prefix,
        ]
        if len(set(prefixes)) != len(prefixes):
            raise ValueError(
                "Purchase Order, Sales Order, and Stock Transfer prefixes must be distinct."
            )
        return self
