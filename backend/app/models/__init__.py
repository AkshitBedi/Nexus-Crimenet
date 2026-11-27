"""ORM model registry for SQLAlchemy metadata and Alembic autogenerate."""

from app.models.audit import AuditLog
from app.models.auth import RevokedToken
from app.models.base import Base
from app.models.case import Case, CaseAssignment
from app.models.entity import Entity
from app.models.entity_resolution import EntityResolutionCandidate
from app.models.evidence import EvidenceRecord
from app.models.ingestion import IngestionBatch, SourceRecord
from app.models.provenance import ProvenanceBlock
from app.models.relationship import Relationship
from app.models.report import InvestigationReport
from app.models.user import User
from app.models.workflow import (
    CaseAssignmentHistory,
    CaseSupervisorReview,
    EvidenceReview,
    InvestigationTask,
)

__all__ = [
    "AuditLog",
    "Base",
    "Case",
    "CaseAssignment",
    "CaseAssignmentHistory",
    "CaseSupervisorReview",
    "Entity",
    "EntityResolutionCandidate",
    "EvidenceRecord",
    "EvidenceReview",
    "IngestionBatch",
    "InvestigationReport",
    "InvestigationTask",
    "ProvenanceBlock",
    "Relationship",
    "RevokedToken",
    "SourceRecord",
    "User",
]
