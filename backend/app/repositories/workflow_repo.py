"""Strictly case-scoped repositories for workflow history, tasks, evidence reviews, supervisor reviews, and activity."""

from collections import defaultdict
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.domain.enums import (
    AuditDecision,
    EvidenceReviewStatus,
    TaskPriority,
    TaskStatus,
)
from app.models.audit import AuditLog
from app.models.evidence import EvidenceRecord
from app.models.provenance import ProvenanceBlock
from app.models.user import User
from app.models.workflow import (
    CaseAssignmentHistory,
    CaseSupervisorReview,
    EvidenceReview,
    InvestigationTask,
)


class AssignmentHistoryRepository:
    """Persisted audit trail of team membership changes for a case."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def create(self, entry: CaseAssignmentHistory) -> CaseAssignmentHistory:
        self.db.add(entry)
        self.db.flush()
        self.db.refresh(entry)
        return entry

    def list_for_case(self, case_id: UUID, *, limit: int = 100) -> list[CaseAssignmentHistory]:
        stmt = (
            select(CaseAssignmentHistory)
            .where(CaseAssignmentHistory.case_id == case_id)
            .order_by(CaseAssignmentHistory.created_at.desc())
            .limit(limit)
        )
        return list(self.db.scalars(stmt).all())


class TaskRepository:
    """Case-scoped repository for InvestigationTask items."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def create(self, task: InvestigationTask) -> InvestigationTask:
        self.db.add(task)
        self.db.flush()
        self.db.refresh(task)
        return task

    def get_by_id_in_case(self, case_id: UUID, task_id: UUID) -> InvestigationTask | None:
        stmt = select(InvestigationTask).where(
            InvestigationTask.case_id == case_id,
            InvestigationTask.id == task_id,
        )
        return self.db.scalar(stmt)

    def list_for_case(
        self,
        case_id: UUID,
        *,
        status: TaskStatus | None = None,
        priority: TaskPriority | None = None,
        assigned_to_user_id: UUID | None = None,
        overdue_only: bool = False,
        now: datetime | None = None,
        limit: int = 200,
    ) -> list[InvestigationTask]:
        stmt = select(InvestigationTask).where(InvestigationTask.case_id == case_id)
        if status is not None:
            stmt = stmt.where(InvestigationTask.status == status)
        if priority is not None:
            stmt = stmt.where(InvestigationTask.priority == priority)
        if assigned_to_user_id is not None:
            stmt = stmt.where(InvestigationTask.assigned_to_user_id == assigned_to_user_id)
        if overdue_only:
            ref_now = now or datetime.now(UTC)
            stmt = stmt.where(
                InvestigationTask.due_at.is_not(None),
                InvestigationTask.due_at < ref_now,
                InvestigationTask.status.not_in([TaskStatus.COMPLETED, TaskStatus.CANCELLED]),
            )
        stmt = stmt.order_by(InvestigationTask.created_at.desc()).limit(limit)
        return list(self.db.scalars(stmt).all())

    def summarize_counts(self, case_id: UUID, *, now: datetime | None = None) -> dict[str, int]:
        ref_now = now or datetime.now(UTC)
        rows = self.list_for_case(case_id, limit=500)
        summary = {
            "total": len(rows),
            "open": 0,
            "in_progress": 0,
            "blocked": 0,
            "completed": 0,
            "cancelled": 0,
            "overdue": 0,
        }
        for row in rows:
            if row.status == TaskStatus.OPEN:
                summary["open"] += 1
            elif row.status == TaskStatus.IN_PROGRESS:
                summary["in_progress"] += 1
            elif row.status == TaskStatus.BLOCKED:
                summary["blocked"] += 1
            elif row.status == TaskStatus.COMPLETED:
                summary["completed"] += 1
            elif row.status == TaskStatus.CANCELLED:
                summary["cancelled"] += 1
            if row.due_at is not None and row.status not in (TaskStatus.COMPLETED, TaskStatus.CANCELLED):
                due = row.due_at.replace(tzinfo=UTC) if row.due_at.tzinfo is None else row.due_at.astimezone(UTC)
                if due < ref_now:
                    summary["overdue"] += 1
        return summary


class EvidenceReviewRepository:
    """Case-scoped repository for append-only EvidenceReview commentary without mutating EvidenceRecord."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def create(self, review: EvidenceReview) -> EvidenceReview:
        self.db.add(review)
        self.db.flush()
        self.db.refresh(review)
        return review

    def list_queue_for_case(
        self,
        case_id: UUID,
        *,
        limit: int = 200,
    ) -> list[tuple[EvidenceRecord, ProvenanceBlock | None, list[EvidenceReview]]]:
        ev_stmt = (
            select(EvidenceRecord, ProvenanceBlock)
            .outerjoin(
                ProvenanceBlock,
                (EvidenceRecord.id == ProvenanceBlock.evidence_id)
                & (EvidenceRecord.case_id == ProvenanceBlock.case_id),
            )
            .where(EvidenceRecord.case_id == case_id)
            .order_by(EvidenceRecord.occurred_at.asc(), EvidenceRecord.evidence_code.asc())
            .limit(limit)
        )
        ev_rows = self.db.execute(ev_stmt).all()

        rev_stmt = (
            select(EvidenceReview)
            .where(EvidenceReview.case_id == case_id)
            .order_by(EvidenceReview.created_at.desc())
        )
        reviews_by_ev: dict[UUID, list[EvidenceReview]] = defaultdict(list)
        for rev in self.db.scalars(rev_stmt).all():
            reviews_by_ev[rev.evidence_id].append(rev)

        return [(row[0], row[1], reviews_by_ev.get(row[0].id, [])) for row in ev_rows]

    def summarize_statuses(self, case_id: UUID) -> dict[str, int]:
        queue = self.list_queue_for_case(case_id, limit=500)
        counts = {
            "total": len(queue),
            "pending_review": 0,
            "under_review": 0,
            "reviewed": 0,
            "requires_further_investigation": 0,
        }
        for _ev, _blk, reviews in queue:
            status = reviews[0].review_status if reviews else EvidenceReviewStatus.PENDING_REVIEW
            if status == EvidenceReviewStatus.PENDING_REVIEW:
                counts["pending_review"] += 1
            elif status == EvidenceReviewStatus.UNDER_REVIEW:
                counts["under_review"] += 1
            elif status == EvidenceReviewStatus.REVIEWED:
                counts["reviewed"] += 1
            elif status == EvidenceReviewStatus.REQUIRES_FURTHER_INVESTIGATION:
                counts["requires_further_investigation"] += 1
        return counts


class SupervisorReviewRepository:
    """Persisted closure approval & return decisions for a case."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def create(self, item: CaseSupervisorReview) -> CaseSupervisorReview:
        self.db.add(item)
        self.db.flush()
        self.db.refresh(item)
        return item

    def list_for_case(self, case_id: UUID, *, limit: int = 50) -> list[CaseSupervisorReview]:
        stmt = (
            select(CaseSupervisorReview)
            .where(CaseSupervisorReview.case_id == case_id)
            .order_by(CaseSupervisorReview.created_at.desc())
            .limit(limit)
        )
        return list(self.db.scalars(stmt).all())


class ActivityTimelineRepository:
    """Strictly case-scoped paginated & filtered AuditLog queries with safe actor usernames."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def query_case_activity(
        self,
        case_id: UUID,
        *,
        action: str | None = None,
        decision: AuditDecision | None = None,
        start_at: datetime | None = None,
        end_at: datetime | None = None,
        limit: int = 25,
        offset: int = 0,
    ) -> tuple[int, list[tuple[AuditLog, str | None]]]:
        filters = [AuditLog.case_id == case_id]
        if action:
            filters.append(AuditLog.action.ilike(f"%{action.strip()}%"))
        if decision is not None:
            filters.append(AuditLog.decision == decision)
        if start_at is not None:
            filters.append(AuditLog.created_at >= start_at)
        if end_at is not None:
            filters.append(AuditLog.created_at <= end_at)

        total = int(self.db.scalar(select(func.count(AuditLog.id)).where(*filters)) or 0)
        stmt = (
            select(AuditLog, User.username)
            .outerjoin(User, AuditLog.user_id == User.id)
            .where(*filters)
            .order_by(AuditLog.created_at.desc())
            .offset(offset)
            .limit(limit)
        )
        rows = [(row[0], row[1]) for row in self.db.execute(stmt).all()]
        return total, rows
