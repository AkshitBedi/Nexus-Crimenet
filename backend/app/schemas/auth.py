"""Authentication and administrative user management schemas."""

from datetime import datetime

from pydantic import BaseModel, Field

from app.domain.enums import UserRole
from app.schemas.case import UserRead


class LoginRequest(BaseModel):
    username: str = Field(min_length=2, max_length=64)
    password: str = Field(min_length=1, max_length=256)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_at: datetime
    user: UserRead


class LogoutResponse(BaseModel):
    message: str


class UserCreateRequest(BaseModel):
    username: str = Field(min_length=3, max_length=64, pattern=r"^[A-Za-z0-9_.-]+$")
    full_name: str = Field(min_length=2, max_length=150)
    password: str = Field(min_length=8, max_length=256)
    role: UserRole = UserRole.ANALYST


class UserRoleUpdateRequest(BaseModel):
    role: UserRole
