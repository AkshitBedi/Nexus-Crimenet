"""EvidenceRecord ORM model."""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import DateTime, Enum, ForeignKey, ForeignKeyConstraint, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.domain.enums import EvidenceSourceType
from app.models.base import Base, JSONBVariant, UUIDPrimaryKeyMixin, utc_now


class EvidenceRecord(UUIDPrimaryKeyMixin, Base):
    """Normalized evidence artifact supporting relationships within a case."""

    __tablename__ = "evidence_records"
    __table_args__ = (
        UniqueConstraint("case_id", "evidence_code", name="uq_evidence_records_case_code"),
        UniqueConstraint("case_id", "id", name="uq_evidence_records_case_id_id"),
        ForeignKeyConstraint(
            ["case_id", "source_record_id"],
            ["source_records.case_id", "source_records.id"],
            ondelete="SET NULL",
            name="fk_evidence_records_case_source_record",
        ),
        Index("ix_evidence_records_case_occurred", "case_id", "occurred_at"),
    )

    case_id: Mapped[UUID] = mapped_column(
        ForeignKey("cases.id", ondelete="CASCADE"),
        nullable=False,
    )
    source_record_id: Mapped[UUID | None] = mapped_column(nullable=True)
    evidence_code: Mapped[str] = mapped_column(String(64), nullable=False)
    source_type: Mapped[EvidenceSourceType] = mapped_column(
        Enum(EvidenceSourceType, name="evidence_source_type_enum", native_enum=False),
        nullable=False,
    )
    source_agency: Mapped[str] = mapped_column(String(255), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    raw_payload: Mapped[dict[str, Any]] = mapped_column(JSONBVariant, nullable=False)
    canonical_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    ingested_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
    )
