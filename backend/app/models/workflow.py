"""ORM models for investigation workflow, task management, evidence review, and closure."""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    Boolean,
    DateTime,
    Enum,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.domain.enums import (
    AccessLevel,
    AssignmentHistoryAction,
    EvidenceReviewStatus,
    SupervisorReviewDecision,
    TaskPriority,
    TaskStatus,
)
from app.models.base import Base, JSONBVariant, TimestampMixin, UUIDPrimaryKeyMixin, utc_now


class CaseAssignmentHistory(UUIDPrimaryKeyMixin, Base):
    """Append-only history log of case assignment grants, updates, and revocations."""

    __tablename__ = "case_assignment_history"
    __table_args__ = (
        Index("ix_case_assignment_history_case_created", "case_id", "created_at"),
    )

    case_id: Mapped[UUID] = mapped_column(
        ForeignKey("cases.id", ondelete="CASCADE"),
        nullable=False,
    )
    target_user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    target_username: Mapped[str] = mapped_column(String(128), nullable=False)
    action: Mapped[AssignmentHistoryAction] = mapped_column(
        Enum(AssignmentHistoryAction, name="assignment_history_action_enum", native_enum=False),
        nullable=False,
    )
    access_level: Mapped[AccessLevel] = mapped_column(
        Enum(AccessLevel, name="history_access_level_enum", native_enum=False),
        nullable=False,
    )
    actor_user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    actor_username: Mapped[str] = mapped_column(String(128), nullable=False)
    reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
    )


class InvestigationTask(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Case-scoped investigation work item with priority, status, assignee, and due date."""

    __tablename__ = "investigation_tasks"
    __table_args__ = (
        Index("ix_investigation_tasks_case_status", "case_id", "status"),
        Index("ix_investigation_tasks_case_assignee", "case_id", "assigned_to_user_id"),
    )

    task_code: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    case_id: Mapped[UUID] = mapped_column(
        ForeignKey("cases.id", ondelete="CASCADE"),
        nullable=False,
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    assigned_to_user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_by_user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    priority: Mapped[TaskPriority] = mapped_column(
        Enum(TaskPriority, name="task_priority_enum", native_enum=False),
        nullable=False,
        default=TaskPriority.MEDIUM,
    )
    status: Mapped[TaskStatus] = mapped_column(
        Enum(TaskStatus, name="task_status_enum", native_enum=False),
        nullable=False,
        default=TaskStatus.OPEN,
    )
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completion_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class EvidenceReview(UUIDPrimaryKeyMixin, Base):
    """Analyst/supervisor review annotation & decision log bound strictly to immutable EvidenceRecord."""

    __tablename__ = "evidence_reviews"
    __table_args__ = (
        ForeignKeyConstraint(
            ["case_id", "evidence_id"],
            ["evidence_records.case_id", "evidence_records.id"],
            ondelete="CASCADE",
            name="fk_evidence_reviews_case_evidence",
        ),
        Index("ix_evidence_reviews_case_ev_created", "case_id", "evidence_id", "created_at"),
    )

    case_id: Mapped[UUID] = mapped_column(
        ForeignKey("cases.id", ondelete="CASCADE"),
        nullable=False,
    )
    evidence_id: Mapped[UUID] = mapped_column(nullable=False)
    reviewer_user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    reviewer_username: Mapped[str] = mapped_column(String(128), nullable=False)
    reviewer_role: Mapped[str] = mapped_column(String(32), nullable=False)
    review_status: Mapped[EvidenceReviewStatus] = mapped_column(
        Enum(EvidenceReviewStatus, name="evidence_review_status_enum", native_enum=False),
        nullable=False,
    )
    annotation: Mapped[str] = mapped_column(Text, nullable=False)
    decision_summary: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
    )


class CaseSupervisorReview(UUIDPrimaryKeyMixin, Base):
    """Persisted supervisor closure approval or return-for-further-work decision."""

    __tablename__ = "case_supervisor_reviews"
    __table_args__ = (
        Index("ix_case_supervisor_reviews_case_created", "case_id", "created_at"),
    )

    case_id: Mapped[UUID] = mapped_column(
        ForeignKey("cases.id", ondelete="CASCADE"),
        nullable=False,
    )
    reviewer_user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    reviewer_username: Mapped[str] = mapped_column(String(128), nullable=False)
    submitted_by_user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    decision: Mapped[SupervisorReviewDecision] = mapped_column(
        Enum(SupervisorReviewDecision, name="supervisor_decision_enum", native_enum=False),
        nullable=False,
    )
    notes: Mapped[str] = mapped_column(Text, nullable=False)
    exception_approved: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
    )
    exception_justification: Mapped[str | None] = mapped_column(Text, nullable=True)
    overridden_blockers: Mapped[list[str]] = mapped_column(
        JSONBVariant,
        nullable=False,
        default=list,
    )
    readiness_digest: Mapped[str | None] = mapped_column(String(64), nullable=True)
    readiness_snapshot: Mapped[dict[str, Any]] = mapped_column(
        JSONBVariant,
        nullable=False,
        default=dict,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
    )
