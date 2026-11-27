"""Repository for Case and CaseAssignment persistence operations."""

import threading
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import or_, select, text, update
from sqlalchemy.orm import Session

from app.domain.enums import AccessLevel, CaseLifecycleStatus, CaseStatus, SupervisorReviewDecision
from app.models.case import Case, CaseAssignment

_SQLITE_CASE_LOCKS_GUARD = threading.Lock()
_SQLITE_CASE_LOCKS: dict[UUID, threading.RLock] = {}


class CaseRepository:
    """Data access methods for investigation cases."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def list_all(self, *, limit: int = 50, offset: int = 0) -> list[Case]:
        stmt = select(Case).order_by(Case.created_at.desc()).offset(offset).limit(limit)
        return list(self.db.scalars(stmt).all())

    def list_assigned_to_user(
        self,
        user_id: UUID,
        *,
        limit: int = 50,
        offset: int = 0,
    ) -> list[Case]:
        now = datetime.now(UTC)
        stmt = (
            select(Case)
            .join(CaseAssignment, CaseAssignment.case_id == Case.id)
            .where(
                CaseAssignment.user_id == user_id,
                or_(
                    CaseAssignment.expires_at.is_(None),
                    CaseAssignment.expires_at > now,
                ),
            )
            .order_by(Case.created_at.desc())
            .offset(offset)
            .limit(limit)
        )
        return list(self.db.scalars(stmt).all())

    def get_by_code(self, case_code: str) -> Case | None:
        stmt = select(Case).where(Case.case_code == case_code)
        return self.db.scalar(stmt)

    def create(self, case: Case) -> Case:
        self.db.add(case)
        self.db.flush()
        self.db.refresh(case)
        return case

    def lock_case_for_workflow(self, case_id: UUID) -> Case | None:
        """Acquire a transaction-scoped case lock so readiness and closure serialize safely.

        - On PostgreSQL: acquires `pg_advisory_xact_lock(9043001, hashtext(case_id))` AND
          locks the `cases` row `FOR UPDATE`, ensuring concurrent task/evidence/entity-resolution
          mutations and supervisor closure decisions never evaluate stale readiness snapshots.
        - On SQLite / general dialects: acquires a per-case in-process RLock and re-fetches
          the current `Case` row.
        """
        dialect_name = self.db.get_bind().dialect.name
        if dialect_name == "postgresql":
            self.db.execute(
                text("SELECT pg_advisory_xact_lock(9043001, hashtext(CAST(:cid AS text)))"),
                {"cid": str(case_id)},
            )
            stmt = select(Case).where(Case.id == case_id).with_for_update(key_share=True)
            return self.db.scalar(stmt)

        with _SQLITE_CASE_LOCKS_GUARD:
            lock = _SQLITE_CASE_LOCKS.setdefault(case_id, threading.RLock())
        with lock:
            return self.db.scalar(select(Case).where(Case.id == case_id))

    def atomic_transition_lifecycle(
        self,
        *,
        case_id: UUID,
        expected_from_status: CaseLifecycleStatus,
        expected_version: int,
        new_status: CaseLifecycleStatus,
        actor_id: UUID,
        reason: str,
        now: datetime,
        submitted_for_review_by: UUID | None = None,
        submitted_for_review_at: datetime | None = None,
        clear_submission: bool = False,
        closure_decision: SupervisorReviewDecision | None = None,
        closed_by: UUID | None = None,
        closed_at: datetime | None = None,
    ) -> Case | None:
        """Execute compare-and-set lifecycle update to prevent concurrent state overwrites."""
        values: dict[str, object] = {
            "lifecycle_status": new_status,
            "workflow_version": expected_version + 1,
            "lifecycle_reason": reason,
            "lifecycle_updated_by": actor_id,
            "lifecycle_updated_at": now,
        }
        if submitted_for_review_by is not None:
            values["submitted_for_review_by"] = submitted_for_review_by
            values["submitted_for_review_at"] = submitted_for_review_at
        if clear_submission:
            values["submitted_for_review_by"] = None
            values["submitted_for_review_at"] = None
        if closure_decision is not None:
            values["closure_decision"] = closure_decision
        if closed_by is not None:
            values["closed_by"] = closed_by
            values["closed_at"] = closed_at

        stmt = (
            update(Case)
            .where(
                Case.id == case_id,
                Case.lifecycle_status == expected_from_status,
                Case.workflow_version == expected_version,
            )
            .values(**values)
        )
        res = self.db.execute(stmt)
        if res.rowcount != 1:
            return None
        self.db.flush()
        refreshed = self.db.get(Case, case_id)
        if refreshed is not None:
            self.db.refresh(refreshed)
        return refreshed

    def update_review(
        self,
        case: Case,
        *,
        review_notes: str,
        reviewed_by: UUID,
        status: CaseStatus | None = None,
    ) -> Case:
        case.review_notes = review_notes
        case.reviewed_by = reviewed_by
        case.reviewed_at = datetime.now(UTC)
        if status is not None:
            case.status = status
        self.db.flush()
        self.db.refresh(case)
        return case


class CaseAssignmentRepository:
    """Data access methods for case-scoped investigator authorizations."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def get_by_user_and_case(self, user_id: UUID, case_id: UUID) -> CaseAssignment | None:
        stmt = select(CaseAssignment).where(
            CaseAssignment.user_id == user_id,
            CaseAssignment.case_id == case_id,
        )
        return self.db.scalar(stmt)

    def get_active_assignment(self, user_id: UUID, case_id: UUID) -> CaseAssignment | None:
        now = datetime.now(UTC)
        stmt = select(CaseAssignment).where(
            CaseAssignment.user_id == user_id,
            CaseAssignment.case_id == case_id,
            or_(
                CaseAssignment.expires_at.is_(None),
                CaseAssignment.expires_at > now,
            ),
        )
        return self.db.scalar(stmt)

    def list_for_case(self, case_id: UUID) -> list[CaseAssignment]:
        stmt = (
            select(CaseAssignment)
            .where(CaseAssignment.case_id == case_id)
            .order_by(CaseAssignment.granted_at.asc())
        )
        return list(self.db.scalars(stmt).all())

    def upsert(
        self,
        *,
        user_id: UUID,
        case_id: UUID,
        access_level: AccessLevel,
        granted_by: UUID,
        expires_at: datetime | None = None,
    ) -> CaseAssignment:
        existing = self.get_by_user_and_case(user_id, case_id)
        if existing is not None:
            existing.access_level = access_level
            existing.granted_by = granted_by
            existing.expires_at = expires_at
            self.db.flush()
            self.db.refresh(existing)
            return existing

        assignment = CaseAssignment(
            user_id=user_id,
            case_id=case_id,
            access_level=access_level,
            granted_by=granted_by,
            expires_at=expires_at,
        )
        self.db.add(assignment)
        self.db.flush()
        self.db.refresh(assignment)
        return assignment

    def delete(self, assignment: CaseAssignment) -> None:
        self.db.delete(assignment)
        self.db.flush()
