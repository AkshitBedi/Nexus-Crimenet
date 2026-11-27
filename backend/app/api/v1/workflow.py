"""Protected case-scoped workflow lifecycle, tasks, evidence review, supervisor closure, timeline, and handover routes."""

from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.api.deps import require_case_access
from app.db.session import get_db
from app.domain.enums import AuditDecision, TaskPriority, TaskStatus
from app.domain.permissions import Permission
from app.schemas.workflow import (
    CaseActivityTimelineResponse,
    CaseHandoverSummary,
    CaseLifecycleTransitionRequest,
    CaseLifecycleTransitionResponse,
    CaseSupervisorReviewRead,
    ClosureReadinessSchema,
    EvidenceReviewCreateRequest,
    EvidenceReviewItemRead,
    EvidenceReviewQueueEntry,
    InvestigationTaskRead,
    SupervisorReviewCreateRequest,
    TaskCreateRequest,
    TaskUpdateRequest,
)
from app.services.authorization_service import CaseAccessContext
from app.services.workflow_service import WorkflowService

router = APIRouter(prefix="/cases/{case_code}/workflow", tags=["investigation-workflow"])


@router.post("/lifecycle", response_model=CaseLifecycleTransitionResponse)
def transition_case_lifecycle(
    payload: CaseLifecycleTransitionRequest,
    ctx: CaseAccessContext = Depends(
        require_case_access(Permission.CASE_LIFECYCLE_ADVANCE, action="CASE_LIFECYCLE_REQUEST")
    ),
    db: Session = Depends(get_db),
) -> CaseLifecycleTransitionResponse:
    """Advance or return persisted case lifecycle state via concurrency-safe transition rules."""
    service = WorkflowService(db)
    return service.transition_lifecycle(case=ctx.case, actor=ctx.user, payload=payload)


@router.get("/tasks", response_model=list[InvestigationTaskRead])
def list_workflow_tasks(
    status_filter: TaskStatus | None = Query(default=None, alias="status"),
    priority: TaskPriority | None = Query(default=None),
    assigned_to_user_id: UUID | None = Query(default=None),
    overdue_only: bool = Query(default=False),
    ctx: CaseAccessContext = Depends(
        require_case_access(Permission.CASE_WORKFLOW_READ, action="TASK_LIST")
    ),
    db: Session = Depends(get_db),
) -> list[InvestigationTaskRead]:
    """List case-scoped investigation tasks with filtering and server-computed overdue flags."""
    service = WorkflowService(db)
    return service.list_tasks(
        case=ctx.case,
        status=status_filter,
        priority=priority,
        assigned_to_user_id=assigned_to_user_id,
        overdue_only=overdue_only,
    )


@router.post("/tasks", response_model=InvestigationTaskRead, status_code=status.HTTP_201_CREATED)
def create_workflow_task(
    payload: TaskCreateRequest,
    ctx: CaseAccessContext = Depends(
        require_case_access(Permission.CASE_TASK_WRITE, action="TASK_CREATE_ACCESS")
    ),
    db: Session = Depends(get_db),
) -> InvestigationTaskRead:
    """Create a case-scoped investigation task and validate any assignee belongs to the case."""
    service = WorkflowService(db)
    return service.create_task(case=ctx.case, actor=ctx.user, payload=payload)


@router.patch("/tasks/{task_id}", response_model=InvestigationTaskRead)
def update_workflow_task(
    task_id: UUID,
    payload: TaskUpdateRequest,
    ctx: CaseAccessContext = Depends(
        require_case_access(Permission.CASE_TASK_WRITE, action="TASK_UPDATE_ACCESS")
    ),
    db: Session = Depends(get_db),
) -> InvestigationTaskRead:
    """Update status, priority, due date, assignee, or completion notes for a case task."""
    service = WorkflowService(db)
    return service.update_task(case=ctx.case, actor=ctx.user, task_id=task_id, payload=payload)


@router.get("/evidence-reviews", response_model=list[EvidenceReviewQueueEntry])
def list_evidence_review_queue(
    ctx: CaseAccessContext = Depends(
        require_case_access(Permission.CASE_EVIDENCE_READ, action="EVIDENCE_REVIEW_QUEUE")
    ),
    db: Session = Depends(get_db),
) -> list[EvidenceReviewQueueEntry]:
    """List persisted case evidence alongside separate analyst/supervisor review history."""
    service = WorkflowService(db)
    return service.list_evidence_review_queue(case=ctx.case)


@router.post(
    "/evidence-reviews/{evidence_code}",
    response_model=EvidenceReviewItemRead,
    status_code=status.HTTP_201_CREATED,
)
def add_evidence_review_entry(
    evidence_code: str,
    payload: EvidenceReviewCreateRequest,
    ctx: CaseAccessContext = Depends(
        require_case_access(Permission.CASE_EVIDENCE_REVIEW, action="EVIDENCE_REVIEW_ADD")
    ),
    db: Session = Depends(get_db),
) -> EvidenceReviewItemRead:
    """Append an analyst/supervisor review annotation & decision without altering original evidence."""
    service = WorkflowService(db)
    return service.create_evidence_review(
        case=ctx.case,
        actor=ctx.user,
        evidence_code=evidence_code,
        payload=payload,
    )


@router.get("/readiness", response_model=ClosureReadinessSchema)
def get_case_closure_readiness(
    ctx: CaseAccessContext = Depends(
        require_case_access(Permission.CASE_WORKFLOW_READ, action="CLOSURE_READINESS_READ")
    ),
    db: Session = Depends(get_db),
) -> ClosureReadinessSchema:
    """Return real persisted closure-readiness metrics, pending reviews, and provenance status."""
    service = WorkflowService(db)
    return service.get_closure_readiness(case=ctx.case, actor=ctx.user)


@router.get("/supervisor-reviews", response_model=list[CaseSupervisorReviewRead])
def list_case_supervisor_reviews(
    ctx: CaseAccessContext = Depends(
        require_case_access(Permission.CASE_WORKFLOW_READ, action="SUPERVISOR_REVIEWS_LIST")
    ),
    db: Session = Depends(get_db),
) -> list[CaseSupervisorReviewRead]:
    """List persisted supervisor closure approval and return decisions for this case."""
    service = WorkflowService(db)
    return service.list_supervisor_reviews(case=ctx.case)


@router.post(
    "/supervisor-review",
    response_model=CaseSupervisorReviewRead,
    status_code=status.HTTP_201_CREATED,
)
def submit_case_supervisor_review(
    payload: SupervisorReviewCreateRequest,
    ctx: CaseAccessContext = Depends(
        require_case_access(Permission.CASE_REVIEW, action="SUPERVISOR_DECISION_ACCESS")
    ),
    db: Session = Depends(get_db),
) -> CaseSupervisorReviewRead:
    """Record supervisor closure approval or return-for-further-work decision."""
    service = WorkflowService(db)
    return service.submit_supervisor_review(case=ctx.case, actor=ctx.user, payload=payload)


@router.get("/activity", response_model=CaseActivityTimelineResponse)
def get_case_activity_timeline(
    action: str | None = Query(default=None, max_length=64),
    decision: AuditDecision | None = Query(default=None),
    start_at: datetime | None = Query(default=None),
    end_at: datetime | None = Query(default=None),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    ctx: CaseAccessContext = Depends(
        require_case_access(Permission.CASE_WORKFLOW_READ, action="WORKFLOW_ACTIVITY_READ")
    ),
    db: Session = Depends(get_db),
) -> CaseActivityTimelineResponse:
    """Return paginated, filtered persisted AuditLog activity strictly for this case."""
    service = WorkflowService(db)
    return service.get_activity_timeline(
        case=ctx.case,
        action=action,
        decision=decision,
        start_at=start_at,
        end_at=end_at,
        limit=limit,
        offset=offset,
    )


@router.get("/handover", response_model=CaseHandoverSummary)
def get_case_handover_summary(
    analyst_notes: str | None = Query(default=None, max_length=3000),
    ctx: CaseAccessContext = Depends(
        require_case_access(Permission.CASE_WORKFLOW_READ, action="HANDOVER_READ")
    ),
    db: Session = Depends(get_db),
) -> CaseHandoverSummary:
    """Consolidate live case handover dossier from persisted operational and analytical records."""
    service = WorkflowService(db)
    return service.build_handover_summary(
        case=ctx.case,
        actor=ctx.user,
        analyst_notes=analyst_notes,
    )


@router.get("/handover/export/json")
def export_case_handover_json(
    analyst_notes: str | None = Query(default=None, max_length=3000),
    ctx: CaseAccessContext = Depends(
        require_case_access(Permission.CASE_WORKFLOW_READ, action="HANDOVER_EXPORT_JSON_ACCESS")
    ),
    db: Session = Depends(get_db),
) -> Response:
    """Download consolidated case handover summary as application/json."""
    service = WorkflowService(db)
    json_bytes, filename = service.export_handover_json(
        case=ctx.case,
        actor=ctx.user,
        analyst_notes=analyst_notes,
    )
    return Response(
        content=json_bytes,
        media_type="application/json",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/handover/export/pdf")
def export_case_handover_pdf(
    analyst_notes: str | None = Query(default=None, max_length=3000),
    ctx: CaseAccessContext = Depends(
        require_case_access(Permission.CASE_WORKFLOW_READ, action="HANDOVER_EXPORT_PDF_ACCESS")
    ),
    db: Session = Depends(get_db),
) -> Response:
    """Download consolidated case handover summary rendered as bounded application/pdf."""
    service = WorkflowService(db)
    pdf_bytes, filename = service.export_handover_pdf(
        case=ctx.case,
        actor=ctx.user,
        analyst_notes=analyst_notes,
    )
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )
