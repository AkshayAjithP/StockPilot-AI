from datetime import datetime
import re
import uuid

from pydantic import BaseModel, EmailStr, Field, field_validator, model_validator


def _validate_strong_password(value: str) -> str:
    if len(value) < 8:
        raise ValueError("Password must be at least 8 characters long.")
    if not re.search(r"[A-Za-z]", value) or not re.search(r"\d", value):
        raise ValueError("Password must include at least one letter and one number.")
    return value


class InvitationCreateIn(BaseModel):
    email: EmailStr
    role: str = Field(min_length=1, max_length=50)
    company_id: uuid.UUID | None = None
    assigned_warehouse_ids: list[uuid.UUID] = Field(default_factory=list)

    @field_validator("email", mode="before")
    @classmethod
    def _norm_email(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip().lower()
        return value


class InvitationOut(BaseModel):
    id: uuid.UUID
    email: str
    role: str
    company_id: uuid.UUID
    company_name: str | None = None
    invited_by_id: uuid.UUID
    invited_by_name: str | None = None
    assigned_warehouse_ids: list[uuid.UUID] = []
    status: str
    delivery_status: str
    delivery_error: str | None = None
    expires_at: datetime
    accepted_at: datetime | None = None
    revoked_at: datetime | None = None
    last_sent_at: datetime | None = None
    created_at: datetime


class InvitationValidateOut(BaseModel):
    valid: bool
    email: str
    role: str
    company_name: str
    expires_at: datetime


class AcceptInvitationIn(BaseModel):
    token: str = Field(min_length=16, max_length=512)
    full_name: str = Field(min_length=1, max_length=200)
    new_password: str = Field(min_length=8, max_length=256)
    confirm_password: str = Field(min_length=1, max_length=256)

    @field_validator("full_name")
    @classmethod
    def _strip_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Full name is required.")
        return cleaned

    @field_validator("new_password")
    @classmethod
    def _check_pw(cls, value: str) -> str:
        return _validate_strong_password(value)

    @model_validator(mode="after")
    def _check_match(self) -> "AcceptInvitationIn":
        if self.new_password != self.confirm_password:
            raise ValueError("New password and confirmation password do not match.")
        return self


class ForgotPasswordIn(BaseModel):
    email: EmailStr

    @field_validator("email", mode="before")
    @classmethod
    def _norm_email(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip().lower()
        return value


class ResetPasswordIn(BaseModel):
    token: str = Field(min_length=16, max_length=512)
    new_password: str = Field(min_length=8, max_length=256)
    confirm_password: str = Field(min_length=1, max_length=256)

    @field_validator("new_password")
    @classmethod
    def _check_pw(cls, value: str) -> str:
        return _validate_strong_password(value)

    @model_validator(mode="after")
    def _check_match(self) -> "ResetPasswordIn":
        if self.new_password != self.confirm_password:
            raise ValueError("New password and confirmation password do not match.")
        return self
