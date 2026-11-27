"""User and Case schemas."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.domain.enums import (
    AccessLevel,
    CaseLifecycleStatus,
    CaseStatus,
    SupervisorReviewDecision,
    UserRole,
)


class UserRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    username: str
    full_name: str
    role: UserRole
    is_active: bool
    created_at: datetime


class CaseCreate(BaseModel):
    case_code: str = Field(min_length=3, max_length=64, pattern=r"^[A-Z0-9_-]+$")
    title: str = Field(min_length=3, max_length=255)
    description: str | None = None
    is_synthetic_demo: bool = True
    lifecycle_status: CaseLifecycleStatus = CaseLifecycleStatus.ACTIVE


class CaseReviewRequest(BaseModel):
    review_notes: str = Field(min_length=3, max_length=2000)
    status: CaseStatus | None = None


class CaseRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    case_code: str
    title: str
    description: str | None
    status: CaseStatus
    lifecycle_status: CaseLifecycleStatus = CaseLifecycleStatus.ACTIVE
    workflow_version: int = 1
    lifecycle_reason: str | None = None
    submitted_for_review_by: UUID | None = None
    submitted_for_review_at: datetime | None = None
    closure_decision: SupervisorReviewDecision | None = None
    closed_by: UUID | None = None
    closed_at: datetime | None = None
    is_synthetic_demo: bool
    review_notes: str | None = None
    reviewed_by: UUID | None = None
    reviewed_at: datetime | None = None
    created_at: datetime


class CaseAssignmentCreate(BaseModel):
    user_id: UUID
    access_level: AccessLevel = AccessLevel.ANALYZE
    expires_at: datetime | None = None
    reason: str | None = Field(default=None, max_length=500)


class CaseAssignmentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    user_id: UUID
    case_id: UUID
    access_level: AccessLevel
    granted_by: UUID | None
    granted_at: datetime
    expires_at: datetime | None
    target_username: str | None = None
    target_full_name: str | None = None
    target_role: UserRole | None = None
    target_is_active: bool | None = None
    granted_by_username: str | None = None
