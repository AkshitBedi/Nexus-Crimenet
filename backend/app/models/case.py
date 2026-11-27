"""Case and CaseAssignment ORM models."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import Boolean, DateTime, Enum, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.domain.enums import AccessLevel, CaseLifecycleStatus, CaseStatus, SupervisorReviewDecision
from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin, utc_now


class Case(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Investigation case boundary."""

    __tablename__ = "cases"

    case_code: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[CaseStatus] = mapped_column(
        Enum(CaseStatus, name="case_status_enum", native_enum=False),
        nullable=False,
        default=CaseStatus.ACTIVE,
    )
    lifecycle_status: Mapped[CaseLifecycleStatus] = mapped_column(
        Enum(CaseLifecycleStatus, name="case_lifecycle_status_enum", native_enum=False),
        nullable=False,
        default=CaseLifecycleStatus.ACTIVE,
        server_default=CaseLifecycleStatus.ACTIVE.value,
    )
    workflow_version: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        server_default="1",
    )
    lifecycle_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    lifecycle_updated_by: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    lifecycle_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    submitted_for_review_by: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    submitted_for_review_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    closure_decision: Mapped[SupervisorReviewDecision | None] = mapped_column(
        Enum(SupervisorReviewDecision, name="supervisor_review_decision_enum", native_enum=False),
        nullable=True,
    )
    closed_by: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_synthetic_demo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    review_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_by: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    assignments = relationship(
        "CaseAssignment",
        back_populates="case",
        cascade="all, delete-orphan",
    )


class CaseAssignment(UUIDPrimaryKeyMixin, Base):
    """Explicit investigator authorization binding a User to a Case."""

    __tablename__ = "case_assignments"
    __table_args__ = (
        UniqueConstraint("user_id", "case_id", name="uq_case_assignments_user_case"),
        Index("ix_case_assignments_case_id", "case_id"),
    )

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    case_id: Mapped[UUID] = mapped_column(
        ForeignKey("cases.id", ondelete="CASCADE"),
        nullable=False,
    )
    access_level: Mapped[AccessLevel] = mapped_column(
        Enum(AccessLevel, name="access_level_enum", native_enum=False),
        nullable=False,
        default=AccessLevel.ANALYZE,
    )
    granted_by: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    granted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
    )
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    user = relationship("User", foreign_keys=[user_id], back_populates="case_assignments")
    case = relationship("Case", back_populates="assignments")
