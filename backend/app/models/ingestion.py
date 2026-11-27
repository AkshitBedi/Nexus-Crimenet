"""IngestionBatch and SourceRecord ORM models."""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    DateTime,
    Enum,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.domain.enums import BatchStatus, EvidenceSourceType
from app.models.base import Base, JSONBVariant, TimestampMixin, UUIDPrimaryKeyMixin, utc_now


class IngestionBatch(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Tracks a batch of synthetic multi-source records ingested into a case."""

    __tablename__ = "ingestion_batches"
    __table_args__ = (
        UniqueConstraint("case_id", "id", name="uq_ingestion_batches_case_id_id"),
        Index("ix_ingestion_batches_case_created", "case_id", "created_at"),
    )

    case_id: Mapped[UUID] = mapped_column(
        ForeignKey("cases.id", ondelete="CASCADE"),
        nullable=False,
    )
    source_name: Mapped[str] = mapped_column(String(128), nullable=False)
    batch_label: Mapped[str] = mapped_column(String(128), nullable=False)
    status: Mapped[BatchStatus] = mapped_column(
        Enum(BatchStatus, name="batch_status_enum", native_enum=False),
        nullable=False,
        default=BatchStatus.PENDING,
    )
    record_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_by: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    source_records = relationship("SourceRecord", back_populates="batch", cascade="all, delete-orphan")


class SourceRecord(UUIDPrimaryKeyMixin, Base):
    """Immutable raw source record captured during an ingestion batch."""

    __tablename__ = "source_records"
    __table_args__ = (
        UniqueConstraint("case_id", "external_record_id", name="uq_source_records_case_ext_id"),
        UniqueConstraint("case_id", "id", name="uq_source_records_case_id_id"),
        ForeignKeyConstraint(
            ["case_id", "batch_id"],
            ["ingestion_batches.case_id", "ingestion_batches.id"],
            ondelete="CASCADE",
            name="fk_source_records_case_batch",
        ),
        Index("ix_source_records_batch_id", "batch_id"),
    )

    case_id: Mapped[UUID] = mapped_column(
        ForeignKey("cases.id", ondelete="CASCADE"),
        nullable=False,
    )
    batch_id: Mapped[UUID] = mapped_column(nullable=False)
    external_record_id: Mapped[str] = mapped_column(String(128), nullable=False)
    source_type: Mapped[EvidenceSourceType] = mapped_column(
        Enum(EvidenceSourceType, name="source_record_type_enum", native_enum=False),
        nullable=False,
    )
    raw_content: Mapped[dict[str, Any]] = mapped_column(JSONBVariant, nullable=False)
    content_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
    )

    batch = relationship("IngestionBatch", back_populates="source_records")
