"""Relationship observation ORM model with strict case-consistency constraints."""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, Enum, Float, ForeignKey, ForeignKeyConstraint, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from app.domain.enums import RelationshipType
from app.models.base import Base, JSONBVariant, TimestampMixin, UUIDPrimaryKeyMixin


class Relationship(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Individual dated directed observation linking two entities via evidence."""

    __tablename__ = "relationships"
    __table_args__ = (
        ForeignKeyConstraint(
            ["case_id", "source_entity_id"],
            ["entities.case_id", "entities.id"],
            ondelete="CASCADE",
            name="fk_relationships_case_source_entity",
        ),
        ForeignKeyConstraint(
            ["case_id", "target_entity_id"],
            ["entities.case_id", "entities.id"],
            ondelete="CASCADE",
            name="fk_relationships_case_target_entity",
        ),
        ForeignKeyConstraint(
            ["case_id", "evidence_id"],
            ["evidence_records.case_id", "evidence_records.id"],
            ondelete="CASCADE",
            name="fk_relationships_case_evidence",
        ),
        CheckConstraint("source_entity_id <> target_entity_id", name="no_self_loop"),
        CheckConstraint("weight >= 0.0 AND weight <= 1.0", name="weight_range"),
        Index("ix_relationships_case_occurred", "case_id", "occurred_at"),
        Index(
            "ix_relationships_case_src_tgt",
            "case_id",
            "source_entity_id",
            "target_entity_id",
        ),
        Index("ix_relationships_evidence_id", "evidence_id"),
    )

    case_id: Mapped[UUID] = mapped_column(
        ForeignKey("cases.id", ondelete="CASCADE"),
        nullable=False,
    )
    source_entity_id: Mapped[UUID] = mapped_column(nullable=False)
    target_entity_id: Mapped[UUID] = mapped_column(nullable=False)
    evidence_id: Mapped[UUID] = mapped_column(nullable=False)
    relation_type: Mapped[RelationshipType] = mapped_column(
        Enum(RelationshipType, name="relationship_type_enum", native_enum=False),
        nullable=False,
    )
    label: Mapped[str] = mapped_column(String(255), nullable=False)
    weight: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    attributes: Mapped[dict[str, Any]] = mapped_column(JSONBVariant, nullable=False, default=dict)
