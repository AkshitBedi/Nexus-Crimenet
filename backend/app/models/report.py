"""Persisted InvestigationReport ORM model storing immutable case report snapshots."""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, JSONBVariant, TimestampMixin, UUIDPrimaryKeyMixin, utc_now


class InvestigationReport(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Stores a frozen, reproducible investigation report snapshot for an authorized case."""

    __tablename__ = "investigation_reports"
    __table_args__ = (
        UniqueConstraint("case_id", "report_version", name="uq_investigation_reports_case_version"),
        Index("ix_investigation_reports_case_generated", "case_id", "generated_at"),
    )

    report_code: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    case_id: Mapped[UUID] = mapped_column(
        ForeignKey("cases.id", ondelete="CASCADE"),
        nullable=False,
    )
    case_code: Mapped[str] = mapped_column(String(64), nullable=False)
    report_schema_version: Mapped[str] = mapped_column(String(16), nullable=False, default="1.0")
    report_version: Mapped[int] = mapped_column(Integer, nullable=False)
    generated_by_user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    generated_by_username: Mapped[str] = mapped_column(String(128), nullable=False)
    generated_by_role: Mapped[str] = mapped_column(String(32), nullable=False)
    provenance_status: Mapped[str] = mapped_column(String(32), nullable=False)
    snapshot_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    snapshot_payload: Mapped[dict[str, Any]] = mapped_column(JSONBVariant, nullable=False)
    generated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
    )
