"""EntityResolutionCandidate ORM model storing uncertain identity matches for human review."""

from typing import Any
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    Enum,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.domain.enums import EntityType, ResolutionCandidateStatus
from app.models.base import Base, JSONBVariant, TimestampMixin, UUIDPrimaryKeyMixin


class EntityResolutionCandidate(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Stores potential entity matches with similarity features without auto-merging."""

    __tablename__ = "entity_resolution_candidates"
    __table_args__ = (
        ForeignKeyConstraint(
            ["case_id", "source_entity_id"],
            ["entities.case_id", "entities.id"],
            ondelete="CASCADE",
            name="fk_erc_case_source_entity",
        ),
        ForeignKeyConstraint(
            ["case_id", "candidate_entity_id"],
            ["entities.case_id", "entities.id"],
            ondelete="CASCADE",
            name="fk_erc_case_candidate_entity",
        ),
        UniqueConstraint(
            "case_id",
            "source_entity_id",
            "candidate_entity_id",
            name="uq_erc_case_entity_pair",
        ),
        CheckConstraint("source_entity_id <> candidate_entity_id", name="no_self_candidate"),
        CheckConstraint("similarity_score >= 0.0 AND similarity_score <= 1.0", name="similarity_range"),
        Index("ix_erc_case_status", "case_id", "status"),
    )

    case_id: Mapped[UUID] = mapped_column(
        ForeignKey("cases.id", ondelete="CASCADE"),
        nullable=False,
    )
    source_entity_id: Mapped[UUID] = mapped_column(nullable=False)
    candidate_entity_id: Mapped[UUID] = mapped_column(nullable=False)
    entity_type: Mapped[EntityType] = mapped_column(
        Enum(EntityType, name="erc_entity_type_enum", native_enum=False),
        nullable=False,
    )
    similarity_score: Mapped[float] = mapped_column(Float, nullable=False)
    feature_breakdown: Mapped[dict[str, Any]] = mapped_column(JSONBVariant, nullable=False, default=dict)
    explanation: Mapped[str] = mapped_column(String(500), nullable=False)
    status: Mapped[ResolutionCandidateStatus] = mapped_column(
        Enum(ResolutionCandidateStatus, name="erc_status_enum", native_enum=False),
        nullable=False,
        default=ResolutionCandidateStatus.PENDING_REVIEW,
    )
    reviewed_by: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
