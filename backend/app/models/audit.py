"""AuditLog ORM model."""

from uuid import UUID

from sqlalchemy import Enum, ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from app.domain.enums import AuditDecision
from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class AuditLog(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Persistent security & authorization audit record (including denied attempts)."""

    __tablename__ = "audit_logs"
    __table_args__ = (
        Index("ix_audit_logs_case_created", "case_id", "created_at"),
        Index("ix_audit_logs_user_created", "user_id", "created_at"),
        Index("ix_audit_logs_decision_created", "decision", "created_at"),
    )

    audit_code: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    case_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("cases.id", ondelete="SET NULL"),
        nullable=True,
    )
    case_code_requested: Mapped[str] = mapped_column(String(64), nullable=False)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    resource: Mapped[str] = mapped_column(String(255), nullable=False)
    query_summary: Mapped[str] = mapped_column(String(500), nullable=False)
    decision: Mapped[AuditDecision] = mapped_column(
        Enum(AuditDecision, name="audit_decision_enum", native_enum=False),
        nullable=False,
    )
    decision_reason: Mapped[str] = mapped_column(String(500), nullable=False)
    entry_hash: Mapped[str] = mapped_column(String(64), nullable=False)
