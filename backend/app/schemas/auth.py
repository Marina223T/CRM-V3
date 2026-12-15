import uuid
from datetime import datetime
from pydantic import BaseModel, EmailStr, Field


class UserPermissionsSchema(BaseModel):
    pages: list[str] = Field(default_factory=list)
    can_edit_prices: bool = False
    can_approve_invoices: bool = False
    can_export: bool = False
    can_delete_data: bool = False


class UserResponse(BaseModel):
    id: str
    email: str
    full_name: str
    phone: str | None = None
    role: str
    is_active: bool
    is_email_verified: bool
    approval_status: str
    registration_source: str
    region: str | None = None
    business_unit: str | None = None
    manager_id: str | None = None
    created_at: datetime
    updated_by_id: str | None = None
    permissions: UserPermissionsSchema | None = None


class RegisterRequest(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=150)
    password: str = Field(min_length=8)
    phone: str | None = Field(default=None, max_length=50)


class RegisterResponse(BaseModel):
    message: str
    email: str


class VerifyEmailRequest(BaseModel):
    email: EmailStr
    code: str = Field(min_length=6, max_length=6)


class ResendVerificationRequest(BaseModel):
    email: EmailStr


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class LoginResponse(BaseModel):
    message: str
    user: UserResponse


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    token: str = Field(min_length=16)
    new_password: str = Field(min_length=8)


class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str


class AcceptInvitationRequest(BaseModel):
    token: str = Field(min_length=16)
    password: str = Field(min_length=8)
    full_name: str | None = None


class StandardResponse(BaseModel):
    message: str
    status: str = "success"
