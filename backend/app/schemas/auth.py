import re
import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)
    remember_me: bool = False


class UpdateUsernameRequest(BaseModel):
    email: EmailStr

    @field_validator("email", mode="before")
    @classmethod
    def strip_email(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip().lower()
        return value


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=8, max_length=256)
    confirm_password: str = Field(min_length=1, max_length=256)

    @field_validator("new_password")
    @classmethod
    def validate_password_strength(cls, value: str) -> str:
        if not re.search(r"[A-Za-z]", value) or not re.search(r"\d", value):
            raise ValueError("New password must include at least one letter and one number.")
        return value

    @model_validator(mode="after")
    def validate_passwords(self) -> "ChangePasswordRequest":
        if self.new_password != self.confirm_password:
            raise ValueError("New password and confirmation password do not match.")
        if self.new_password == self.current_password:
            raise ValueError("New password must be different from your current password.")
        return self


class CompanyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    slug: str


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    full_name: str
    role: str
    is_active: bool
    last_login_at: datetime | None = None
    company: CompanyOut | None = None
    assigned_warehouse_ids: list[uuid.UUID] = []


class AuthResponse(BaseModel):
    user: UserOut
    csrf_token: str


class MessageResponse(BaseModel):
    message: str


class ActiveSessionOut(BaseModel):
    id: uuid.UUID
    is_current: bool
    created_at: datetime
    last_activity_at: datetime | None = None
    expires_at: datetime
    remember_me: bool
    browser: str
    platform: str
    device_description: str
    ip_address: str | None = None


class ActiveSessionsListResponse(BaseModel):
    sessions: list[ActiveSessionOut]
    total: int


class RevokeSessionResponse(BaseModel):
    message: str
    revoked_current: bool


class RevokeOtherSessionsResponse(BaseModel):
    message: str
    revoked_count: int
