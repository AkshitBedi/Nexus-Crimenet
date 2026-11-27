"""Service layer orchestrating Milestone 10 investigation workflow, tasks, reviews, closure, timeline, and handover."""

from __future__ import annotations

import hmac
import re
from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy.orm import Session

from app.core.exceptions import (
    AuthorizationDeniedError,
    ClosureReadinessBlockedError,
    ConflictError,
    NexusError,
    NotFoundError,
)
from app.domain.enums import (
    AuditDecision,
    CaseLifecycleStatus,
    EvidenceReviewStatus,
    SupervisorReviewDecision,
    TaskPriority,
    TaskStatus,
    UserRole,
)
from app.domain.pdf_renderer import render_case_handover_pdf
from app.domain.provenance import hash_canonical_payload
from app.models.base import utc_now
from app.models.case import Case
from app.models.user import User
from app.models.workflow import CaseSupervisorReview, EvidenceReview, InvestigationTask
from app.repositories.case_repo import CaseAssignmentRepository, CaseRepository
from app.repositories.investigation_repo import EvidenceRepository
from app.repositories.report_repo import ReportRepository
from app.repositories.user_repo import UserRepository
from app.repositories.workflow_repo import (
    ActivityTimelineRepository,
    EvidenceReviewRepository,
    SupervisorReviewRepository,
    TaskRepository,
)
from app.schemas.investigation import EvidenceRecordRead
from app.schemas.workflow import (
    ActivityTimelineItemSchema,
    CaseActivityTimelineResponse,
    CaseHandoverSummary,
    CaseLifecycleTransitionRequest,
    CaseLifecycleTransitionResponse,
    CaseSupervisorReviewRead,
    ClosureBlockerSchema,
    ClosureReadinessSchema,
    EvidenceReviewCreateRequest,
    EvidenceReviewItemRead,
    EvidenceReviewQueueEntry,
    InvestigationTaskRead,
    SupervisorReviewCreateRequest,
    TaskCreateRequest,
    TaskUpdateRequest,
)
from app.services.audit_service import AuditService
from app.services.case_service import CaseService
from app.services.evidence_service import EvidenceIntelligenceService
from app.services.graph_service import GraphIntelligenceService
from app.services.report_service import ReportService

_ALLOWED_DIRECT_TRANSITIONS: dict[CaseLifecycleStatus, set[CaseLifecycleStatus]] = {
    CaseLifecycleStatus.DRAFT: {CaseLifecycleStatus.ACTIVE},
    CaseLifecycleStatus.ACTIVE: {CaseLifecycleStatus.UNDER_REVIEW},
    CaseLifecycleStatus.UNDER_REVIEW: {CaseLifecycleStatus.ACTIVE},
    CaseLifecycleStatus.CLOSED: set(),
}

_SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9_.-]+")


class InvalidWorkflowError(NexusError):
    """Raised when a workflow input violates domain validation rules."""

    status_code = 422
    error_code = "INVALID_WORKFLOW_INPUT"


def _norm_dt(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


class WorkflowService:
    """Enforces case lifecycle rules, task management, evidence review, supervisor closure, timeline, and handover."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.case_repo = CaseRepository(db)
        self.assignment_repo = CaseAssignmentRepository(db)
        self.user_repo = UserRepository(db)
        self.task_repo = TaskRepository(db)
        self.ev_repo = EvidenceRepository(db)
        self.ev_review_repo = EvidenceReviewRepository(db)
        self.sup_review_repo = SupervisorReviewRepository(db)
        self.report_repo = ReportRepository(db)
        self.timeline_repo = ActivityTimelineRepository(db)
        self.case_service = CaseService(db)
        self.report_service = ReportService(db)
        self.graph_service = GraphIntelligenceService(db)
        self.evidence_service = EvidenceIntelligenceService(db)
        self.audit = AuditService(db)

    def _require_open_case_for_work(self, case: Case, *, action: str, actor: User) -> None:
        if case.lifecycle_status == CaseLifecycleStatus.CLOSED:
            self.db.rollback()
            self.audit.record_event(
                user_id=actor.id,
                case_id=case.id,
                case_code_requested=case.case_code,
                action=action,
                resource=f"/api/v1/cases/{case.case_code}/workflow",
                query_summary=f"Rejected modification on CLOSED case '{case.case_code}'",
                decision=AuditDecision.DENIED,
                decision_reason="Case lifecycle is CLOSED; reopen requires explicit administrative/workflow rules and CLOSED cases reject mutations",
            )
            raise ConflictError(
                f"Case '{case.case_code}' is CLOSED and cannot be modified.",
                details={"case_code": case.case_code, "lifecycle_status": case.lifecycle_status.value},
            )

    def transition_lifecycle(
        self,
        *,
        case: Case,
        actor: User,
        payload: CaseLifecycleTransitionRequest,
    ) -> CaseLifecycleTransitionResponse:
        """Execute an authorized, concurrency-safe, audited lifecycle transition."""
        current = case.lifecycle_status
        target = payload.target_status
        reason = payload.reason.strip()
        now = utc_now()

        if current == CaseLifecycleStatus.CLOSED:
            self.audit.record_event(
                user_id=actor.id,
                case_id=case.id,
                case_code_requested=case.case_code,
                action="CASE_LIFECYCLE_TRANSITION",
                resource=f"/api/v1/cases/{case.case_code}/workflow/lifecycle",
                query_summary=f"Rejected attempt to reopen/transition CLOSED case '{case.case_code}' -> {target.value}",
                decision=AuditDecision.DENIED,
                decision_reason="Closed cases cannot transition or reopen via standard lifecycle workflow",
            )
            raise ConflictError(
                f"Case '{case.case_code}' is CLOSED and cannot transition to {target.value}.",
                details={"from_status": current.value, "target_status": target.value},
            )

        if target == CaseLifecycleStatus.CLOSED:
            self.audit.record_event(
                user_id=actor.id,
                case_id=case.id,
                case_code_requested=case.case_code,
                action="CASE_LIFECYCLE_TRANSITION",
                resource=f"/api/v1/cases/{case.case_code}/workflow/lifecycle",
                query_summary=f"Rejected direct closure attempt without supervisor approval on '{case.case_code}'",
                decision=AuditDecision.DENIED,
                decision_reason="Cases may only move to CLOSED after Supervisor Approval",
            )
            raise ConflictError(
                "Cases can only transition to CLOSED through Supervisor Approval.",
                details={"from_status": current.value, "target_status": target.value},
            )

        allowed = _ALLOWED_DIRECT_TRANSITIONS.get(current, set())
        if target not in allowed:
            self.audit.record_event(
                user_id=actor.id,
                case_id=case.id,
                case_code_requested=case.case_code,
                action="CASE_LIFECYCLE_TRANSITION",
                resource=f"/api/v1/cases/{case.case_code}/workflow/lifecycle",
                query_summary=f"Rejected invalid lifecycle transition {current.value} -> {target.value}",
                decision=AuditDecision.DENIED,
                decision_reason=f"Transition {current.value} -> {target.value} is not permitted",
            )
            raise ConflictError(
                f"Transition from {current.value} to {target.value} is not permitted.",
                details={"from_status": current.value, "target_status": target.value},
            )

        if current == CaseLifecycleStatus.UNDER_REVIEW and target == CaseLifecycleStatus.ACTIVE:
            if actor.role != UserRole.SUPERVISOR:
                self.audit.record_event(
                    user_id=actor.id,
                    case_id=case.id,
                    case_code_requested=case.case_code,
                    action="CASE_LIFECYCLE_TRANSITION",
                    resource=f"/api/v1/cases/{case.case_code}/workflow/lifecycle",
                    query_summary=f"Denied return UNDER_REVIEW -> ACTIVE by non-supervisor '{actor.username}'",
                    decision=AuditDecision.DENIED,
                    decision_reason="Only supervisors can return a case from UNDER_REVIEW to ACTIVE",
                )
                raise AuthorizationDeniedError(
                    "Only a supervisor can return a case from UNDER_REVIEW to ACTIVE.",
                    details={"case_code": case.case_code, "role": actor.role.value},
                )

        expected_version = payload.expected_version if payload.expected_version is not None else case.workflow_version
        if expected_version != case.workflow_version:
            self.audit.record_event(
                user_id=actor.id,
                case_id=case.id,
                case_code_requested=case.case_code,
                action="CASE_LIFECYCLE_TRANSITION",
                resource=f"/api/v1/cases/{case.case_code}/workflow/lifecycle",
                query_summary=(
                    f"Version conflict on lifecycle transition {current.value} -> {target.value}: "
                    f"expected v{expected_version}, current v{case.workflow_version}"
                ),
                decision=AuditDecision.DENIED,
                decision_reason="Stale workflow_version detected; transition aborted cleanly",
            )
            raise ConflictError(
                f"Workflow version conflict: expected {expected_version}, current {case.workflow_version}.",
                details={"expected_version": expected_version, "current_version": case.workflow_version},
            )

        updated = self.case_repo.atomic_transition_lifecycle(
            case_id=case.id,
            expected_from_status=current,
            expected_version=expected_version,
            new_status=target,
            actor_id=actor.id,
            reason=reason,
            now=now,
            submitted_for_review_by=actor.id if target == CaseLifecycleStatus.UNDER_REVIEW else None,
            submitted_for_review_at=now if target == CaseLifecycleStatus.UNDER_REVIEW else None,
            clear_submission=(target == CaseLifecycleStatus.ACTIVE),
        )
        if updated is None:
            self.db.rollback()
            self.audit.record_event(
                user_id=actor.id,
                case_id=case.id,
                case_code_requested=case.case_code,
                action="CASE_LIFECYCLE_TRANSITION",
                resource=f"/api/v1/cases/{case.case_code}/workflow/lifecycle",
                query_summary=f"Concurrent transition collision from {current.value} -> {target.value}",
                decision=AuditDecision.DENIED,
                decision_reason="Concurrent request modified case lifecycle state before commit",
            )
            raise ConflictError(
                "Concurrent case lifecycle modification detected; refresh state and retry.",
                details={"case_code": case.case_code},
            )

        self.db.commit()
        self.audit.record_event(
            user_id=actor.id,
            case_id=case.id,
            case_code_requested=case.case_code,
            action="CASE_LIFECYCLE_TRANSITION",
            resource=f"/api/v1/cases/{case.case_code}/workflow/lifecycle",
            query_summary=(
                f"Transitioned '{case.case_code}' lifecycle {current.value} -> {target.value} "
                f"(v{updated.workflow_version})"
            ),
            decision=AuditDecision.AUTHORIZED,
            decision_reason=f"Reason: {reason}"[:500],
        )
        return CaseLifecycleTransitionResponse(
            case_code=updated.case_code,
            previous_status=current,
            lifecycle_status=updated.lifecycle_status,
            workflow_version=updated.workflow_version,
            reason=reason,
            updated_by_username=actor.username,
            updated_at=_norm_dt(updated.lifecycle_updated_at) or now,
        )

    # ------------------------------------------------------------------
    # Investigation Tasks
    # ------------------------------------------------------------------
    def _validate_case_assignee(self, *, case: Case, user_id: UUID, actor: User) -> User:
        target = self.user_repo.get_by_id(user_id)
        if target is None or not target.is_active:
            self.db.rollback()
            self.audit.record_event(
                user_id=actor.id,
                case_id=case.id,
                case_code_requested=case.case_code,
                action="TASK_ASSIGN",
                resource=f"/api/v1/cases/{case.case_code}/workflow/tasks",
                query_summary=f"Rejected task assignment to missing/disabled user {user_id}",
                decision=AuditDecision.DENIED,
                decision_reason="Task assignee does not exist or is inactive",
            )
            raise InvalidWorkflowError(
                "Task assignee not found or inactive.",
                details={"user_id": str(user_id)},
            )
        active_assign = self.assignment_repo.get_active_assignment(target.id, case.id)
        if active_assign is None:
            self.db.rollback()
            self.audit.record_event(
                user_id=actor.id,
                case_id=case.id,
                case_code_requested=case.case_code,
                action="TASK_ASSIGN",
                resource=f"/api/v1/cases/{case.case_code}/workflow/tasks",
                query_summary=f"Rejected task assignment to unassigned user '{target.username}' on '{case.case_code}'",
                decision=AuditDecision.DENIED,
                decision_reason="Task assignee must hold an active case assignment on the same case",
            )
            raise InvalidWorkflowError(
                f"User '{target.username}' is not actively assigned to case '{case.case_code}'.",
                details={"case_code": case.case_code, "user_id": str(target.id)},
            )
        return target

    def _to_task_reads(
        self,
        case: Case,
        rows: list[InvestigationTask],
        *,
        now: datetime | None = None,
    ) -> list[InvestigationTaskRead]:
        ref_now = now or utc_now()
        user_ids: set[UUID] = set()
        for t in rows:
            if t.assigned_to_user_id:
                user_ids.add(t.assigned_to_user_id)
            if t.created_by_user_id:
                user_ids.add(t.created_by_user_id)
        username_map: dict[UUID, str] = {}
        for uid in user_ids:
            u = self.user_repo.get_by_id(uid)
            if u is not None:
                username_map[uid] = u.username

        out: list[InvestigationTaskRead] = []
        for t in rows:
            due = _norm_dt(t.due_at)
            overdue = bool(
                due is not None
                and due < ref_now
                and t.status not in (TaskStatus.COMPLETED, TaskStatus.CANCELLED)
            )
            out.append(
                InvestigationTaskRead(
                    id=t.id,
                    task_code=t.task_code,
                    case_id=t.case_id,
                    case_code=case.case_code,
                    title=t.title,
                    description=t.description,
                    assigned_to_user_id=t.assigned_to_user_id,
                    assigned_to_username=username_map.get(t.assigned_to_user_id) if t.assigned_to_user_id else None,
                    created_by_user_id=t.created_by_user_id,
                    created_by_username=username_map.get(t.created_by_user_id) if t.created_by_user_id else None,
                    priority=t.priority,
                    status=t.status,
                    due_at=due,
                    is_overdue=overdue,
                    completion_notes=t.completion_notes,
                    created_at=_norm_dt(t.created_at) or ref_now,
                    updated_at=_norm_dt(t.updated_at) or ref_now,
                    completed_at=_norm_dt(t.completed_at),
                )
            )
        return out

    def list_tasks(
        self,
        *,
        case: Case,
        status: TaskStatus | None = None,
        priority: TaskPriority | None = None,
        assigned_to_user_id: UUID | None = None,
        overdue_only: bool = False,
    ) -> list[InvestigationTaskRead]:
        rows = self.task_repo.list_for_case(
            case.id,
            status=status,
            priority=priority,
            assigned_to_user_id=assigned_to_user_id,
            overdue_only=overdue_only,
        )
        return self._to_task_reads(case, rows)

    def create_task(
        self,
        *,
        case: Case,
        actor: User,
        payload: TaskCreateRequest,
    ) -> InvestigationTaskRead:
        locked = self.case_repo.lock_case_for_workflow(case.id)
        if locked is not None:
            case = locked
        self._require_open_case_for_work(case, action="TASK_CREATE", actor=actor)

        assignee: User | None = None
        if payload.assigned_to_user_id is not None:
            assignee = self._validate_case_assignee(
                case=case,
                user_id=payload.assigned_to_user_id,
                actor=actor,
            )

        now = utc_now()
        task = InvestigationTask(
            task_code=f"TSK-{uuid4().hex[:8].upper()}",
            case_id=case.id,
            title=payload.title.strip(),
            description=payload.description.strip() if payload.description else None,
            assigned_to_user_id=assignee.id if assignee else None,
            created_by_user_id=actor.id,
            priority=payload.priority,
            status=TaskStatus.OPEN,
            due_at=_norm_dt(payload.due_at),
            updated_at=now,
        )
        created = self.task_repo.create(task)
        self.db.commit()

        assignee_note = f" assigned to {assignee.username}" if assignee else ""
        self.audit.record_event(
            user_id=actor.id,
            case_id=case.id,
            case_code_requested=case.case_code,
            action="TASK_CREATE",
            resource=f"/api/v1/cases/{case.case_code}/workflow/tasks/{created.id}",
            query_summary=f"Created task '{created.task_code}' ({created.priority.value}){assignee_note}",
            decision=AuditDecision.AUTHORIZED,
            decision_reason=f"Task created: {created.title}",
        )
        return self._to_task_reads(case, [created])[0]

    def update_task(
        self,
        *,
        case: Case,
        actor: User,
        task_id: UUID,
        payload: TaskUpdateRequest,
    ) -> InvestigationTaskRead:
        locked = self.case_repo.lock_case_for_workflow(case.id)
        if locked is not None:
            case = locked
        self._require_open_case_for_work(case, action="TASK_UPDATE", actor=actor)

        task = self.task_repo.get_by_id_in_case(case.id, task_id)
        if task is None:
            raise NotFoundError(
                f"Task '{task_id}' was not found in case '{case.case_code}'",
                details={"case_code": case.case_code, "task_id": str(task_id)},
            )

        prev_status = task.status
        prev_assignee = task.assigned_to_user_id
        now = utc_now()

        if payload.title is not None:
            task.title = payload.title.strip()
        if payload.description is not None:
            task.description = payload.description.strip()
        if payload.clear_assignee:
            task.assigned_to_user_id = None
        elif payload.assigned_to_user_id is not None:
            assignee = self._validate_case_assignee(
                case=case,
                user_id=payload.assigned_to_user_id,
                actor=actor,
            )
            task.assigned_to_user_id = assignee.id
        if payload.priority is not None:
            task.priority = payload.priority
        if payload.clear_due_at:
            task.due_at = None
        elif payload.due_at is not None:
            task.due_at = _norm_dt(payload.due_at)
        if payload.completion_notes is not None:
            task.completion_notes = payload.completion_notes.strip()
        if payload.status is not None:
            task.status = payload.status
            if payload.status == TaskStatus.COMPLETED:
                task.completed_at = now
            elif prev_status == TaskStatus.COMPLETED:
                task.completed_at = None

        task.updated_at = now
        self.db.flush()
        self.db.commit()
        self.db.refresh(task)

        action_name = "TASK_UPDATE"
        if payload.status == TaskStatus.COMPLETED and prev_status != TaskStatus.COMPLETED:
            action_name = "TASK_COMPLETE"
        elif task.assigned_to_user_id != prev_assignee:
            action_name = "TASK_REASSIGN"

        self.audit.record_event(
            user_id=actor.id,
            case_id=case.id,
            case_code_requested=case.case_code,
            action=action_name,
            resource=f"/api/v1/cases/{case.case_code}/workflow/tasks/{task.id}",
            query_summary=f"Updated '{task.task_code}': status {prev_status.value}->{task.status.value}, priority={task.priority.value}",
            decision=AuditDecision.AUTHORIZED,
            decision_reason=task.completion_notes or f"Task {task.task_code} updated",
        )
        return self._to_task_reads(case, [task])[0]

    # ------------------------------------------------------------------
    # Evidence Review Workflow (Never modifies EvidenceRecord or ProvenanceBlock)
    # ------------------------------------------------------------------
    def list_evidence_review_queue(self, *, case: Case) -> list[EvidenceReviewQueueEntry]:
        entries = self.ev_review_repo.list_queue_for_case(case.id)
        out: list[EvidenceReviewQueueEntry] = []
        for ev, blk, reviews in entries:
            current_status = reviews[0].review_status if reviews else EvidenceReviewStatus.PENDING_REVIEW
            out.append(
                EvidenceReviewQueueEntry(
                    evidence=EvidenceRecordRead.model_validate(ev),
                    provenance_block_index=blk.block_index if blk is not None else None,
                    provenance_block_hash=blk.block_hash if blk is not None else None,
                    current_review_status=current_status,
                    review_count=len(reviews),
                    reviews=[EvidenceReviewItemRead.model_validate(r) for r in reviews],
                    epistemic_notice=(
                        "Analyst annotations and review decisions are investigative records stored separately "
                        "from immutable observed evidence and NEVER alter provenance hashes or prove guilt."
                    ),
                )
            )
        return out

    def create_evidence_review(
        self,
        *,
        case: Case,
        actor: User,
        evidence_code: str,
        payload: EvidenceReviewCreateRequest,
    ) -> EvidenceReviewItemRead:
        locked = self.case_repo.lock_case_for_workflow(case.id)
        if locked is not None:
            case = locked
        self._require_open_case_for_work(case, action="EVIDENCE_REVIEWED", actor=actor)

        ev = self.ev_repo.get_by_code_in_case(case.id, evidence_code)
        if ev is None:
            raise NotFoundError(
                f"Evidence '{evidence_code}' was not found in case '{case.case_code}'",
                details={"case_code": case.case_code, "evidence_code": evidence_code},
            )

        review = EvidenceReview(
            case_id=case.id,
            evidence_id=ev.id,
            reviewer_user_id=actor.id,
            reviewer_username=actor.username,
            reviewer_role=actor.role.value,
            review_status=payload.review_status,
            annotation=payload.annotation.strip(),
            decision_summary=payload.decision_summary.strip() if payload.decision_summary else None,
        )
        saved = self.ev_review_repo.create(review)
        self.db.commit()

        self.audit.record_event(
            user_id=actor.id,
            case_id=case.id,
            case_code_requested=case.case_code,
            action="EVIDENCE_REVIEWED",
            resource=f"/api/v1/cases/{case.case_code}/workflow/evidence-reviews/{ev.evidence_code}",
            query_summary=f"Reviewed evidence '{ev.evidence_code}': status={saved.review_status.value}",
            decision=AuditDecision.AUTHORIZED,
            decision_reason=saved.decision_summary or f"Annotation recorded ({saved.review_status.value})",
        )
        return EvidenceReviewItemRead.model_validate(saved)

    # ------------------------------------------------------------------
    # Supervisor Readiness, Approval & Closure
    # ------------------------------------------------------------------
    def get_closure_readiness(self, *, case: Case, actor: User) -> ClosureReadinessSchema:
        task_counts = self.task_repo.summarize_counts(case.id)
        ev_counts = self.ev_review_repo.summarize_statuses(case.id)
        pending_res_count = len(
            [
                r
                for r in self.evidence_service.list_resolution_candidates(case=case)
                if r.status.value == "PENDING_REVIEW"
            ]
        )
        reports = self.report_repo.list_by_case(case.id, limit=5)
        latest_report = reports[0] if reports else None

        ev_queue = self.ev_review_repo.list_queue_for_case(case.id)
        live_prov_summary, _ = self.report_service._evaluate_case_provenance(
            case=case,
            evidence_pairs=[(ev, blk) for ev, blk, _reviews in ev_queue],
        )
        live_provenance_status = live_prov_summary.status

        submitter_username: str | None = None
        if case.submitted_for_review_by is not None:
            sub = self.user_repo.get_by_id(case.submitted_for_review_by)
            submitter_username = sub.username if sub else None

        mandatory_blockers: list[ClosureBlockerSchema] = []
        overridable_blockers: list[ClosureBlockerSchema] = []
        warnings: list[str] = []

        open_or_active = task_counts["open"] + task_counts["in_progress"]
        blocked_count = task_counts["blocked"]
        pending_reviews_count = ev_counts["pending_review"] + ev_counts["under_review"]
        further_inv_count = ev_counts["requires_further_investigation"]

        # Tier 1: Mandatory non-overridable blockers (NEVER closable, even with exception)
        if blocked_count > 0:
            mandatory_blockers.append(
                ClosureBlockerSchema(
                    code="BLOCKED_TASKS",
                    severity="MANDATORY_BLOCKER",
                    title="Blocked investigative tasks present",
                    detail=f"{blocked_count} task(s) are currently BLOCKED and must be resolved, completed, or cancelled before closure.",
                )
            )

        if live_provenance_status == "FAILED":
            mandatory_blockers.append(
                ClosureBlockerSchema(
                    code="PROVENANCE_FAILED",
                    severity="MANDATORY_BLOCKER",
                    title="Live cryptographic provenance check failed",
                    detail=(
                        f"Live SHA-256 hash-chain verification returned FAILED "
                        f"({live_prov_summary.issue_count} integrity issue(s)). Case cannot be closed with integrity failures."
                    ),
                )
            )
        elif live_provenance_status == "UNAVAILABLE":
            mandatory_blockers.append(
                ClosureBlockerSchema(
                    code="PROVENANCE_UNAVAILABLE",
                    severity="MANDATORY_BLOCKER",
                    title="Evidence provenance unavailable",
                    detail="Live SHA-256 provenance verification is UNAVAILABLE (no anchored case evidence blocks exist).",
                )
            )

        if latest_report is None:
            mandatory_blockers.append(
                ClosureBlockerSchema(
                    code="NO_FROZEN_REPORT",
                    severity="MANDATORY_BLOCKER",
                    title="Missing Milestone 9 frozen report",
                    detail="At least one frozen Milestone 9 investigation report is required prior to closure approval.",
                )
            )
        elif latest_report.provenance_status == "FAILED":
            mandatory_blockers.append(
                ClosureBlockerSchema(
                    code="REPORT_PROVENANCE_FAILED",
                    severity="MANDATORY_BLOCKER",
                    title="Latest report records failed provenance",
                    detail=f"Latest frozen report {latest_report.report_code} recorded provenance FAILED.",
                )
            )
        elif latest_report.provenance_status != "VERIFIED":
            mandatory_blockers.append(
                ClosureBlockerSchema(
                    code="REPORT_PROVENANCE_UNAVAILABLE",
                    severity="MANDATORY_BLOCKER",
                    title="Latest report provenance not verified",
                    detail=f"Latest frozen report {latest_report.report_code} provenance status is {latest_report.provenance_status}.",
                )
            )

        # Tier 2: Overridable readiness blockers (blocked unless explicit supervisor exception + justification)
        if open_or_active > 0:
            overridable_blockers.append(
                ClosureBlockerSchema(
                    code="OPEN_TASKS",
                    severity="OVERRIDABLE_BLOCKER",
                    title="Open or in-progress tasks remain",
                    detail=f"{open_or_active} task(s) remain OPEN/IN_PROGRESS ({task_counts['overdue']} overdue).",
                )
            )
        if pending_reviews_count > 0 or further_inv_count > 0:
            overridable_blockers.append(
                ClosureBlockerSchema(
                    code="PENDING_EVIDENCE_REVIEWS",
                    severity="OVERRIDABLE_BLOCKER",
                    title="Evidence review backlog or flagged items",
                    detail=(
                        f"{pending_reviews_count} evidence item(s) remain PENDING_REVIEW/UNDER_REVIEW and "
                        f"{further_inv_count} require further investigation."
                    ),
                )
            )
        if pending_res_count > 0:
            overridable_blockers.append(
                ClosureBlockerSchema(
                    code="UNRESOLVED_ENTITY_CANDIDATES",
                    severity="OVERRIDABLE_BLOCKER",
                    title="Unresolved entity resolution candidates",
                    detail=f"{pending_res_count} entity resolution candidate(s) remain PENDING_REVIEW.",
                )
            )

        # Warnings mirror blocker/backlog visibility for existing callers + non-blocking signals
        for b in mandatory_blockers + overridable_blockers:
            warnings.append(b.detail)

        digest_material = {
            "case_code": case.case_code,
            "lifecycle_status": case.lifecycle_status.value,
            "workflow_version": case.workflow_version,
            "open_tasks_count": open_or_active,
            "blocked_tasks_count": blocked_count,
            "overdue_tasks_count": task_counts["overdue"],
            "completed_tasks_count": task_counts["completed"],
            "pending_evidence_reviews_count": pending_reviews_count,
            "requires_further_investigation_count": further_inv_count,
            "total_evidence_count": ev_counts["total"],
            "unresolved_entity_candidates_count": pending_res_count,
            "reports_count": len(reports),
            "latest_report_code": latest_report.report_code if latest_report else None,
            "latest_report_provenance_status": (
                latest_report.provenance_status if latest_report else None
            ),
            "live_provenance_status": live_provenance_status,
        }
        readiness_digest = hash_canonical_payload(digest_material)

        can_review = (
            actor.role == UserRole.SUPERVISOR
            and case.lifecycle_status == CaseLifecycleStatus.UNDER_REVIEW
        )

        return ClosureReadinessSchema(
            case_code=case.case_code,
            lifecycle_status=case.lifecycle_status,
            workflow_version=case.workflow_version,
            submitted_for_review_by_username=submitter_username,
            submitted_for_review_at=_norm_dt(case.submitted_for_review_at),
            open_tasks_count=open_or_active,
            blocked_tasks_count=blocked_count,
            overdue_tasks_count=task_counts["overdue"],
            completed_tasks_count=task_counts["completed"],
            pending_evidence_reviews_count=pending_reviews_count,
            requires_further_investigation_count=further_inv_count,
            total_evidence_count=ev_counts["total"],
            unresolved_entity_candidates_count=pending_res_count,
            reports_count=len(reports),
            latest_report_code=latest_report.report_code if latest_report else None,
            latest_report_provenance_status=latest_report.provenance_status if latest_report else None,
            live_provenance_status=live_provenance_status,
            mandatory_blockers=mandatory_blockers,
            overridable_blockers=overridable_blockers,
            is_ready_without_exception=(not mandatory_blockers and not overridable_blockers),
            can_close_with_exception=(len(mandatory_blockers) == 0),
            readiness_digest=readiness_digest,
            warnings=warnings,
            can_supervisor_review=can_review,
        )

    def list_supervisor_reviews(self, *, case: Case) -> list[CaseSupervisorReviewRead]:
        rows = self.sup_review_repo.list_for_case(case.id)
        return [CaseSupervisorReviewRead.model_validate(r) for r in rows]

    def submit_supervisor_review(
        self,
        *,
        case: Case,
        actor: User,
        payload: SupervisorReviewCreateRequest,
    ) -> CaseSupervisorReviewRead:
        """Record supervisor decision with separation-of-duties, serialized lock, and closure policy gating."""
        resource = f"/api/v1/cases/{case.case_code}/workflow/supervisor-review"
        locked_case = self.case_repo.lock_case_for_workflow(case.id)
        if locked_case is not None:
            case = locked_case

        if actor.role != UserRole.SUPERVISOR:
            self.db.rollback()
            self.audit.record_event(
                user_id=actor.id,
                case_id=case.id,
                case_code_requested=case.case_code,
                action="SUPERVISOR_DECISION",
                resource=resource,
                query_summary=f"Denied supervisor closure decision by non-supervisor '{actor.username}' ({actor.role.value})",
                decision=AuditDecision.DENIED,
                decision_reason="Separation of duties: only an assigned Supervisor can issue closure approval decisions",
            )
            raise AuthorizationDeniedError(
                "Only an assigned supervisor can issue closure approval decisions.",
                details={"case_code": case.case_code, "role": actor.role.value},
            )

        if case.lifecycle_status != CaseLifecycleStatus.UNDER_REVIEW:
            self.db.rollback()
            self.audit.record_event(
                user_id=actor.id,
                case_id=case.id,
                case_code_requested=case.case_code,
                action="SUPERVISOR_DECISION",
                resource=resource,
                query_summary=f"Rejected supervisor review because lifecycle is {case.lifecycle_status.value}",
                decision=AuditDecision.DENIED,
                decision_reason="Case must be in UNDER_REVIEW state before supervisor decision",
            )
            raise ConflictError(
                f"Case '{case.case_code}' must be UNDER_REVIEW for supervisor decision (current: {case.lifecycle_status.value}).",
                details={"lifecycle_status": case.lifecycle_status.value},
            )

        if (
            payload.decision == SupervisorReviewDecision.APPROVED_FOR_CLOSURE
            and case.submitted_for_review_by is not None
            and case.submitted_for_review_by == actor.id
        ):
            self.db.rollback()
            self.audit.record_event(
                user_id=actor.id,
                case_id=case.id,
                case_code_requested=case.case_code,
                action="SUPERVISOR_DECISION",
                resource=resource,
                query_summary=f"Denied self-approval closure attempt by submitter '{actor.username}'",
                decision=AuditDecision.DENIED,
                decision_reason="Separation of duties: actor cannot approve their own closure review submission",
            )
            raise AuthorizationDeniedError(
                "Separation of duties: you cannot approve your own closure submission.",
                details={"case_code": case.case_code},
            )

        expected_version = payload.expected_version if payload.expected_version is not None else case.workflow_version
        if expected_version != case.workflow_version:
            self.db.rollback()
            self.audit.record_event(
                user_id=actor.id,
                case_id=case.id,
                case_code_requested=case.case_code,
                action="SUPERVISOR_DECISION",
                resource=resource,
                query_summary="Supervisor decision rejected due to stale workflow_version",
                decision=AuditDecision.DENIED,
                decision_reason=f"Expected workflow_version {expected_version}, got {case.workflow_version}",
            )
            raise ConflictError(
                f"Workflow version conflict: expected {expected_version}, current {case.workflow_version}.",
                details={"expected_version": expected_version, "current_version": case.workflow_version},
            )

        # Recompute closure readiness INSIDE the serialized case transaction lock
        readiness = self.get_closure_readiness(case=case, actor=actor)
        exception_approved = False
        cleaned_justification: str | None = None
        overridden_blockers: list[str] = []

        if payload.decision == SupervisorReviewDecision.APPROVED_FOR_CLOSURE:
            if payload.expected_readiness_digest is not None and not hmac.compare_digest(
                payload.expected_readiness_digest,
                readiness.readiness_digest,
            ):
                self.db.rollback()
                self.audit.record_event(
                    user_id=actor.id,
                    case_id=case.id,
                    case_code_requested=case.case_code,
                    action="SUPERVISOR_DECISION",
                    resource=resource,
                    query_summary="Closure approval rejected due to stale readiness snapshot",
                    decision=AuditDecision.DENIED,
                    decision_reason=(
                        f"Stale readiness snapshot: expected digest {payload.expected_readiness_digest[:12]}..., "
                        f"current post-lock digest {readiness.readiness_digest[:12]}..."
                    ),
                )
                raise ConflictError(
                    "Closure readiness state changed since your last check; refresh readiness and review again.",
                    details={
                        "reason": "STALE_READINESS_SNAPSHOT",
                        "expected_readiness_digest": payload.expected_readiness_digest,
                        "current_readiness_digest": readiness.readiness_digest,
                    },
                )

            if readiness.mandatory_blockers:
                blocker_codes = [b.code for b in readiness.mandatory_blockers]
                self.db.rollback()
                self.audit.record_event(
                    user_id=actor.id,
                    case_id=case.id,
                    case_code_requested=case.case_code,
                    action="SUPERVISOR_DECISION",
                    resource=resource,
                    query_summary=f"Closure approval blocked by mandatory gate(s): {', '.join(blocker_codes)}",
                    decision=AuditDecision.DENIED,
                    decision_reason="; ".join(b.detail for b in readiness.mandatory_blockers)[:500],
                )
                raise ClosureReadinessBlockedError(
                    f"Case closure blocked by mandatory policy gate(s): {', '.join(blocker_codes)}.",
                    details={
                        "mandatory_blockers": [b.model_dump() for b in readiness.mandatory_blockers],
                        "overridable_blockers": [b.model_dump() for b in readiness.overridable_blockers],
                        "readiness_digest": readiness.readiness_digest,
                    },
                )

            if readiness.overridable_blockers:
                blocker_codes = [b.code for b in readiness.overridable_blockers]
                if not payload.allow_readiness_exception:
                    self.db.rollback()
                    self.audit.record_event(
                        user_id=actor.id,
                        case_id=case.id,
                        case_code_requested=case.case_code,
                        action="SUPERVISOR_DECISION",
                        resource=resource,
                        query_summary=f"Closure approval blocked pending resolution or supervisor exception: {', '.join(blocker_codes)}",
                        decision=AuditDecision.DENIED,
                        decision_reason="; ".join(b.detail for b in readiness.overridable_blockers)[:500],
                    )
                    raise ClosureReadinessBlockedError(
                        f"Case closure blocked by unresolved readiness item(s): {', '.join(blocker_codes)}. "
                        "Resolve items or submit an explicit documented supervisor exception.",
                        details={
                            "mandatory_blockers": [],
                            "overridable_blockers": [b.model_dump() for b in readiness.overridable_blockers],
                            "readiness_digest": readiness.readiness_digest,
                        },
                    )

                cleaned_justification = (payload.exception_justification or "").strip()
                if len(cleaned_justification) < 15:
                    self.db.rollback()
                    self.audit.record_event(
                        user_id=actor.id,
                        case_id=case.id,
                        case_code_requested=case.case_code,
                        action="SUPERVISOR_DECISION",
                        resource=resource,
                        query_summary="Closure exception rejected: missing/insufficient exception justification",
                        decision=AuditDecision.DENIED,
                        decision_reason="Supervisor readiness exception requires a non-empty justification of at least 15 characters",
                    )
                    raise InvalidWorkflowError(
                        "Approving closure with readiness exception requires an explicit exception justification of at least 15 characters.",
                        details={"overridable_blockers": blocker_codes},
                    )

                exception_approved = True
                overridden_blockers = blocker_codes

        now = utc_now()
        target_status = (
            CaseLifecycleStatus.CLOSED
            if payload.decision == SupervisorReviewDecision.APPROVED_FOR_CLOSURE
            else CaseLifecycleStatus.ACTIVE
        )
        notes = payload.notes.strip()

        updated_case = self.case_repo.atomic_transition_lifecycle(
            case_id=case.id,
            expected_from_status=CaseLifecycleStatus.UNDER_REVIEW,
            expected_version=expected_version,
            new_status=target_status,
            actor_id=actor.id,
            reason=f"Supervisor decision ({payload.decision.value}): {notes}",
            now=now,
            clear_submission=(target_status == CaseLifecycleStatus.ACTIVE),
            closure_decision=payload.decision,
            closed_by=actor.id if target_status == CaseLifecycleStatus.CLOSED else None,
            closed_at=now if target_status == CaseLifecycleStatus.CLOSED else None,
        )
        if updated_case is None:
            self.db.rollback()
            self.audit.record_event(
                user_id=actor.id,
                case_id=case.id,
                case_code_requested=case.case_code,
                action="SUPERVISOR_DECISION",
                resource=resource,
                query_summary="Concurrent supervisor decision collision",
                decision=AuditDecision.DENIED,
                decision_reason="Concurrent modification detected during supervisor decision",
            )
            raise ConflictError(
                "Concurrent modification detected during supervisor decision; refresh state and retry."
            )

        # Also update persisted case review notes cleanly for existing Overview compatibility
        self.case_repo.update_review(
            updated_case,
            review_notes=notes,
            reviewed_by=actor.id,
        )

        sup_review = self.sup_review_repo.create(
            CaseSupervisorReview(
                case_id=case.id,
                reviewer_user_id=actor.id,
                reviewer_username=actor.username,
                submitted_by_user_id=case.submitted_for_review_by,
                decision=payload.decision,
                notes=notes,
                exception_approved=exception_approved,
                exception_justification=cleaned_justification,
                overridden_blockers=overridden_blockers,
                readiness_digest=readiness.readiness_digest,
                readiness_snapshot=readiness.model_dump(mode="json"),
            )
        )
        self.db.commit()

        exc_summary = (
            f" [EXCEPTION OVERRIDE: {', '.join(overridden_blockers)}]"
            if exception_approved
            else ""
        )
        exc_reason = (
            f"Exception justification: {cleaned_justification} | Notes: {notes}"
            if exception_approved
            else notes
        )
        self.audit.record_event(
            user_id=actor.id,
            case_id=case.id,
            case_code_requested=case.case_code,
            action="SUPERVISOR_DECISION",
            resource=resource,
            query_summary=f"Supervisor decision {payload.decision.value} -> lifecycle {target_status.value}{exc_summary}",
            decision=AuditDecision.AUTHORIZED,
            decision_reason=exc_reason[:500],
        )
        return CaseSupervisorReviewRead.model_validate(sup_review)

    # ------------------------------------------------------------------
    # Activity Timeline (Strictly AuditLog-Backed, Case-Scoped)
    # ------------------------------------------------------------------
    def get_activity_timeline(
        self,
        *,
        case: Case,
        action: str | None = None,
        decision: AuditDecision | None = None,
        start_at: datetime | None = None,
        end_at: datetime | None = None,
        limit: int = 25,
        offset: int = 0,
    ) -> CaseActivityTimelineResponse:
        total, rows = self.timeline_repo.query_case_activity(
            case.id,
            action=action,
            decision=decision,
            start_at=_norm_dt(start_at),
            end_at=_norm_dt(end_at),
            limit=limit,
            offset=offset,
        )
        items = [
            ActivityTimelineItemSchema(
                id=entry.id,
                audit_code=entry.audit_code,
                user_id=entry.user_id,
                actor_username=username,
                case_code_requested=entry.case_code_requested,
                action=entry.action,
                resource=entry.resource,
                query_summary=entry.query_summary,
                decision=entry.decision,
                decision_reason=entry.decision_reason,
                created_at=_norm_dt(entry.created_at) or entry.created_at,
            )
            for entry, username in rows
        ]
        return CaseActivityTimelineResponse(
            case_code=case.case_code,
            total=total,
            limit=limit,
            offset=offset,
            items=items,
        )

    # ------------------------------------------------------------------
    # Consolidated Handover Summary (Non-Mutating)
    # ------------------------------------------------------------------
    def build_handover_summary(
        self,
        *,
        case: Case,
        actor: User,
        analyst_notes: str | None = None,
    ) -> CaseHandoverSummary:
        now = utc_now()
        team = self.case_service.list_assignments(case=case)
        task_counts = self.task_repo.summarize_counts(case.id, now=now)
        all_tasks = self._to_task_reads(case, self.task_repo.list_for_case(case.id, limit=200), now=now)
        open_tasks = [t for t in all_tasks if t.status not in (TaskStatus.COMPLETED, TaskStatus.CANCELLED)]
        completed_tasks = [t for t in all_tasks if t.status == TaskStatus.COMPLETED]

        ev_counts = self.ev_review_repo.summarize_statuses(case.id)
        res_candidates = self.evidence_service.list_resolution_candidates(case=case)
        pending_res = [r for r in res_candidates if r.status.value == "PENDING_REVIEW"]

        graph_resp = self.graph_service.get_temporal_graph(case=case, include_isolated=True)
        reports = self.report_repo.list_by_case(case.id, limit=5)
        latest_report = reports[0] if reports else None

        prov_status = latest_report.provenance_status if latest_report else (
            "UNAVAILABLE" if ev_counts["total"] == 0 else "NOT_YET_SUMMARIZED_IN_REPORT"
        )
        timeline = self.get_activity_timeline(case=case, limit=15, offset=0)

        missing_notices: list[str] = []
        if ev_counts["total"] == 0:
            missing_notices.append("No evidence records have been ingested into this case.")
        if ev_counts["pending_review"] > 0:
            missing_notices.append(f"{ev_counts['pending_review']} evidence item(s) remain PENDING_REVIEW.")
        if latest_report is None:
            missing_notices.append("No frozen Milestone 9 investigation report exists yet.")

        outstanding: list[str] = []
        if open_tasks:
            outstanding.append(f"{len(open_tasks)} investigation task(s) remain unfinished ({task_counts['overdue']} overdue).")
        if ev_counts["requires_further_investigation"] > 0:
            outstanding.append(f"{ev_counts['requires_further_investigation']} evidence artifact(s) flagged REQUIRES_FURTHER_INVESTIGATION.")
        if pending_res:
            outstanding.append(f"{len(pending_res)} candidate entity resolution pair(s) await human review.")
        if not outstanding:
            outstanding.append("No pending workflow items flagged; supervisor judgment remains required for substantive completeness.")

        return CaseHandoverSummary(
            case_code=case.case_code,
            case_title=case.title,
            case_description=case.description,
            lifecycle_status=case.lifecycle_status,
            workflow_version=case.workflow_version,
            generated_at=now,
            author_username=actor.username,
            author_role=actor.role.value,
            is_synthetic_demo=case.is_synthetic_demo,
            team_members=[
                {
                    "username": a.get("target_username"),
                    "full_name": a.get("target_full_name"),
                    "role": a.get("target_role"),
                    "access_level": a["access_level"].value if hasattr(a["access_level"], "value") else a["access_level"],
                }
                for a in team
            ],
            task_summary=task_counts,
            open_tasks=open_tasks[:50],
            completed_tasks=completed_tasks[:50],
            evidence_review_summary=ev_counts,
            unresolved_entity_candidates_count=len(pending_res),
            graph_findings_summary={
                "node_count": graph_resp.node_count,
                "observation_count": graph_resp.observation_count,
                "projected_edge_count": graph_resp.projected_edge_count,
                "community_count": graph_resp.community_count,
                "network_density": round(float(graph_resp.network_density), 6),
                "bridge_node_count": len(graph_resp.bridge_entity_ids),
                "restraint_note": "Network metrics prioritize review and are NOT probabilities of guilt.",
            },
            latest_report_reference=(
                {
                    "report_id": str(latest_report.id),
                    "report_code": latest_report.report_code,
                    "report_version": latest_report.report_version,
                    "provenance_status": latest_report.provenance_status,
                    "generated_at": _norm_dt(latest_report.generated_at).isoformat() if latest_report.generated_at else None,
                }
                if latest_report
                else None
            ),
            provenance_status=prov_status,
            recent_activity=timeline.items,
            outstanding_questions=outstanding,
            missing_information_notices=missing_notices,
            analyst_handover_notes=analyst_notes.strip() if analyst_notes else None,
            restraint_and_completeness_notice=(
                "Task completion does NOT establish case completeness, corroboration, or suspect culpability. "
                "Observed records remain separated from analytical inferences and unresolved candidates."
            ),
        )

    def export_handover_json(
        self,
        *,
        case: Case,
        actor: User,
        analyst_notes: str | None = None,
    ) -> tuple[bytes, str]:
        summary = self.build_handover_summary(case=case, actor=actor, analyst_notes=analyst_notes)
        payload_bytes = summary.model_dump_json(indent=2).encode("utf-8")
        clean_code = _SAFE_FILENAME_RE.sub("_", case.case_code).strip("._") or "case"
        filename = f"{clean_code}_handover_v{case.workflow_version}.json"
        self.audit.record_event(
            user_id=actor.id,
            case_id=case.id,
            case_code_requested=case.case_code,
            action="HANDOVER_EXPORT_JSON",
            resource=f"/api/v1/cases/{case.case_code}/workflow/handover/export/json",
            query_summary=f"Exported handover JSON summary ({len(payload_bytes)} bytes)",
            decision=AuditDecision.AUTHORIZED,
            decision_reason="Handover summary JSON generated from persisted workflow data",
        )
        return payload_bytes, filename

    def export_handover_pdf(
        self,
        *,
        case: Case,
        actor: User,
        analyst_notes: str | None = None,
    ) -> tuple[bytes, str]:
        summary = self.build_handover_summary(case=case, actor=actor, analyst_notes=analyst_notes)
        pdf_bytes = render_case_handover_pdf(summary)
        clean_code = _SAFE_FILENAME_RE.sub("_", case.case_code).strip("._") or "case"
        filename = f"{clean_code}_handover_v{case.workflow_version}.pdf"
        self.audit.record_event(
            user_id=actor.id,
            case_id=case.id,
            case_code_requested=case.case_code,
            action="HANDOVER_EXPORT_PDF",
            resource=f"/api/v1/cases/{case.case_code}/workflow/handover/export/pdf",
            query_summary=f"Exported handover PDF summary ({len(pdf_bytes)} bytes)",
            decision=AuditDecision.AUTHORIZED,
            decision_reason="Handover summary PDF generated from persisted workflow data",
        )
        return pdf_bytes, filename
