"""Pydantic v2 schemas for Milestone 10 case workflow, tasks, evidence review, closure, timeline, and handover."""

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.domain.enums import (
    AccessLevel,
    AssignmentHistoryAction,
    AuditDecision,
    CaseLifecycleStatus,
    EvidenceReviewStatus,
    SupervisorReviewDecision,
    TaskPriority,
    TaskStatus,
    UserRole,
)
from app.schemas.investigation import EvidenceRecordRead


class CaseLifecycleTransitionRequest(BaseModel):
    target_status: CaseLifecycleStatus
    reason: str = Field(min_length=3, max_length=1000)
    expected_version: int | None = Field(default=None, ge=1)


class CaseLifecycleTransitionResponse(BaseModel):
    case_code: str
    previous_status: CaseLifecycleStatus
    lifecycle_status: CaseLifecycleStatus
    workflow_version: int
    reason: str
    updated_by_username: str
    updated_at: datetime


class CaseAssignmentHistoryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    case_id: UUID
    target_user_id: UUID | None
    target_username: str
    action: AssignmentHistoryAction
    access_level: AccessLevel
    actor_user_id: UUID | None
    actor_username: str
    reason: str | None
    created_at: datetime


class AssignmentRevokeRequest(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


class AssignableUserRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    username: str
    full_name: str
    role: UserRole
    is_active: bool


class TaskCreateRequest(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    description: str | None = Field(default=None, max_length=3000)
    assigned_to_user_id: UUID | None = None
    priority: TaskPriority = TaskPriority.MEDIUM
    due_at: datetime | None = None


class TaskUpdateRequest(BaseModel):
    title: str | None = Field(default=None, min_length=3, max_length=200)
    description: str | None = Field(default=None, max_length=3000)
    assigned_to_user_id: UUID | None = None
    clear_assignee: bool = False
    priority: TaskPriority | None = None
    status: TaskStatus | None = None
    due_at: datetime | None = None
    clear_due_at: bool = False
    completion_notes: str | None = Field(default=None, max_length=3000)


class InvestigationTaskRead(BaseModel):
    id: UUID
    task_code: str
    case_id: UUID
    case_code: str
    title: str
    description: str | None
    assigned_to_user_id: UUID | None
    assigned_to_username: str | None
    created_by_user_id: UUID | None
    created_by_username: str | None
    priority: TaskPriority
    status: TaskStatus
    due_at: datetime | None
    is_overdue: bool
    completion_notes: str | None
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None


class EvidenceReviewCreateRequest(BaseModel):
    review_status: EvidenceReviewStatus
    annotation: str = Field(min_length=3, max_length=3000)
    decision_summary: str | None = Field(default=None, max_length=500)


class EvidenceReviewItemRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    case_id: UUID
    evidence_id: UUID
    reviewer_user_id: UUID | None
    reviewer_username: str
    reviewer_role: str
    review_status: EvidenceReviewStatus
    annotation: str
    decision_summary: str | None
    created_at: datetime


class EvidenceReviewQueueEntry(BaseModel):
    evidence: EvidenceRecordRead
    provenance_block_index: int | None
    provenance_block_hash: str | None
    current_review_status: EvidenceReviewStatus
    review_count: int
    reviews: list[EvidenceReviewItemRead]
    epistemic_notice: str


class ClosureBlockerSchema(BaseModel):
    code: str
    severity: Literal["MANDATORY_BLOCKER", "OVERRIDABLE_BLOCKER"]
    title: str
    detail: str


class ClosureReadinessSchema(BaseModel):
    case_code: str
    lifecycle_status: CaseLifecycleStatus
    workflow_version: int
    submitted_for_review_by_username: str | None
    submitted_for_review_at: datetime | None
    open_tasks_count: int
    blocked_tasks_count: int
    overdue_tasks_count: int
    completed_tasks_count: int
    pending_evidence_reviews_count: int
    requires_further_investigation_count: int
    total_evidence_count: int
    unresolved_entity_candidates_count: int
    reports_count: int
    latest_report_code: str | None
    latest_report_provenance_status: str | None
    live_provenance_status: Literal["VERIFIED", "FAILED", "UNAVAILABLE"]
    mandatory_blockers: list[ClosureBlockerSchema]
    overridable_blockers: list[ClosureBlockerSchema]
    is_ready_without_exception: bool
    can_close_with_exception: bool
    readiness_digest: str
    warnings: list[str]
    can_supervisor_review: bool


class SupervisorReviewCreateRequest(BaseModel):
    decision: SupervisorReviewDecision
    notes: str = Field(min_length=5, max_length=3000)
    expected_version: int | None = Field(default=None, ge=1)
    expected_readiness_digest: str | None = Field(default=None, min_length=64, max_length=64)
    allow_readiness_exception: bool = False
    exception_justification: str | None = Field(default=None, max_length=2000)


class CaseSupervisorReviewRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    case_id: UUID
    reviewer_user_id: UUID | None
    reviewer_username: str
    submitted_by_user_id: UUID | None
    decision: SupervisorReviewDecision
    notes: str
    exception_approved: bool
    exception_justification: str | None
    overridden_blockers: list[str]
    readiness_digest: str | None
    readiness_snapshot: dict[str, Any]
    created_at: datetime


class ActivityTimelineItemSchema(BaseModel):
    id: UUID
    audit_code: str
    user_id: UUID | None
    actor_username: str | None
    case_code_requested: str
    action: str
    resource: str
    query_summary: str
    decision: AuditDecision
    decision_reason: str
    created_at: datetime


class CaseActivityTimelineResponse(BaseModel):
    case_code: str
    total: int
    limit: int
    offset: int
    items: list[ActivityTimelineItemSchema]


class CaseHandoverSummary(BaseModel):
    handover_schema_version: Literal["1.0"] = "1.0"
    case_code: str
    case_title: str
    case_description: str | None
    lifecycle_status: CaseLifecycleStatus
    workflow_version: int
    generated_at: datetime
    author_username: str
    author_role: str
    is_synthetic_demo: bool
    team_members: list[dict[str, Any]]
    task_summary: dict[str, int]
    open_tasks: list[InvestigationTaskRead]
    completed_tasks: list[InvestigationTaskRead]
    evidence_review_summary: dict[str, int]
    unresolved_entity_candidates_count: int
    graph_findings_summary: dict[str, Any]
    latest_report_reference: dict[str, Any] | None
    provenance_status: str
    recent_activity: list[ActivityTimelineItemSchema]
    outstanding_questions: list[str]
    missing_information_notices: list[str]
    analyst_handover_notes: str | None
    restraint_and_completeness_notice: str
