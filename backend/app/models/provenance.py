"""ProvenanceBlock ORM model for PostgreSQL-backed SHA-256 hash chain."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, ForeignKeyConstraint, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, UUIDPrimaryKeyMixin, utc_now


class ProvenanceBlock(UUIDPrimaryKeyMixin, Base):
    """Tamper-evident SHA-256 hash-chain link anchoring an EvidenceRecord."""

    __tablename__ = "provenance_blocks"
    __table_args__ = (
        ForeignKeyConstraint(
            ["case_id", "evidence_id"],
            ["evidence_records.case_id", "evidence_records.id"],
            ondelete="RESTRICT",
            name="fk_provenance_blocks_case_evidence",
        ),
        CheckConstraint("block_index >= 0", name="non_negative_block_index"),
        Index("ix_provenance_blocks_case_index", "case_id", "block_index"),
    )

    case_id: Mapped[UUID] = mapped_column(
        ForeignKey("cases.id", ondelete="RESTRICT"),
        nullable=False,
    )
    block_index: Mapped[int] = mapped_column(Integer, nullable=False, unique=True)
    evidence_id: Mapped[UUID] = mapped_column(nullable=False, unique=True)
    record_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    prev_block_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    block_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    anchored_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
    )
