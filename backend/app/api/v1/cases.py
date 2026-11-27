"""Case-bound protected investigative, review, assignment, and audit endpoints."""

from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_case_access, require_permission
from app.db.session import get_db
from app.domain.enums import EntityType
from app.domain.permissions import Permission
from app.models.user import User
from app.schemas.case import (
    CaseAssignmentCreate,
    CaseAssignmentRead,
    CaseCreate,
    CaseRead,
    CaseReviewRequest,
)
from app.schemas.investigation import (
    AuditLogRead,
    EntityRead,
    EvidenceRecordRead,
    RelationshipRead,
)
from app.schemas.workflow import AssignableUserRead, CaseAssignmentHistoryRead
from app.services.audit_service import AuditService
from app.services.authorization_service import CaseAccessContext
from app.services.case_service import CaseService, InvestigationReadService

router = APIRouter(prefix="/cases", tags=["cases"])


@router.get("", response_model=list[CaseRead])
def list_cases(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[CaseRead]:
    """List cases visible to the authenticated user (assigned cases, or all for ADMIN)."""
    service = CaseService(db)
    return [CaseRead.model_validate(c) for c in service.list_cases_for_user(user, limit=limit, offset=offset)]


@router.post("", response_model=CaseRead, status_code=status.HTTP_201_CREATED)
def create_case(
    payload: CaseCreate,
    admin: User = Depends(require_permission(Permission.CASE_CREATE, action="ADMIN_CASE_CREATE")),
    db: Session = Depends(get_db),
) -> CaseRead:
    """Create a synthetic investigation case (ADMIN only)."""
    service = CaseService(db)
    return CaseRead.model_validate(service.create_case(actor=admin, payload=payload))


@router.get("/{case_code}", response_model=CaseRead)
def get_case(
    ctx: CaseAccessContext = Depends(require_case_access(Permission.CASE_READ, action="CASE_READ")),
) -> CaseRead:
    """Retrieve a single authorized case."""
    return CaseRead.model_validate(ctx.case)


@router.patch("/{case_code}/review", response_model=CaseRead)
def review_case(
    payload: CaseReviewRequest,
    ctx: CaseAccessContext = Depends(require_case_access(Permission.CASE_REVIEW, action="CASE_REVIEW")),
    db: Session = Depends(get_db),
) -> CaseRead:
    """Record supervisor/admin review notes and optional status transition."""
    service = CaseService(db)
    updated = service.review_case(actor=ctx.user, case=ctx.case, payload=payload)
    return CaseRead.model_validate(updated)


@router.get("/{case_code}/assignments", response_model=list[CaseAssignmentRead])
def list_case_assignments(
    ctx: CaseAccessContext = Depends(
        require_case_access(Permission.CASE_ASSIGNMENT_MANAGE, action="CASE_ASSIGNMENT_LIST")
    ),
    db: Session = Depends(get_db),
) -> list[CaseAssignmentRead]:
    """List active assignments for the authorized case (SUPERVISOR/ADMIN)."""
    service = CaseService(db)
    return [CaseAssignmentRead.model_validate(a) for a in service.list_assignments(case=ctx.case)]


@router.post(
    "/{case_code}/assignments",
    response_model=CaseAssignmentRead,
    status_code=status.HTTP_201_CREATED,
)
def assign_user_to_case(
    payload: CaseAssignmentCreate,
    ctx: CaseAccessContext = Depends(
        require_case_access(Permission.CASE_ASSIGNMENT_MANAGE, action="CASE_ASSIGNMENT_GRANT")
    ),
    db: Session = Depends(get_db),
) -> CaseAssignmentRead:
    """Grant or update a user's assignment on this case (SUPERVISOR/ADMIN)."""
    service = CaseService(db)
    assignment = service.assign_user_to_case(
        actor=ctx.user,
        actor_assignment=ctx.assignment,
        case=ctx.case,
        payload=payload,
    )
    return CaseAssignmentRead.model_validate(assignment)


@router.delete("/{case_code}/assignments/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_user_assignment(
    user_id: UUID,
    reason: str | None = Query(default=None, max_length=500),
    ctx: CaseAccessContext = Depends(
        require_case_access(Permission.CASE_ASSIGNMENT_MANAGE, action="CASE_ASSIGNMENT_REVOKE")
    ),
    db: Session = Depends(get_db),
) -> Response:
    """Revoke a user's assignment from this case with an auditable reason (SUPERVISOR/ADMIN)."""
    service = CaseService(db)
    service.revoke_user_assignment(actor=ctx.user, case=ctx.case, target_user_id=user_id, reason=reason)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{case_code}/assignments/history", response_model=list[CaseAssignmentHistoryRead])
def list_case_assignment_history(
    ctx: CaseAccessContext = Depends(
        require_case_access(Permission.CASE_ASSIGNMENT_MANAGE, action="CASE_ASSIGNMENT_HISTORY")
    ),
    db: Session = Depends(get_db),
) -> list[CaseAssignmentHistoryRead]:
    """List persisted assignment grant, update, and revocation history for this case."""
    service = CaseService(db)
    return [CaseAssignmentHistoryRead.model_validate(h) for h in service.list_assignment_history(case=ctx.case)]


@router.get("/{case_code}/team/candidates", response_model=list[AssignableUserRead])
def list_assignable_team_candidates(
    ctx: CaseAccessContext = Depends(
        require_case_access(Permission.CASE_ASSIGNMENT_MANAGE, action="CASE_ASSIGNMENT_CANDIDATES")
    ),
    db: Session = Depends(get_db),
) -> list[AssignableUserRead]:
    """List active system users eligible for assignment management by supervisors/admins."""
    service = CaseService(db)
    return [AssignableUserRead.model_validate(u) for u in service.list_assignable_users(actor=ctx.user)]


@router.get("/{case_code}/entities", response_model=list[EntityRead])
def list_case_entities(
    q: str | None = Query(default=None, max_length=120),
    entity_type: EntityType | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    ctx: CaseAccessContext = Depends(
        require_case_access(Permission.CASE_ENTITY_READ, action="CASE_ENTITY_LIST")
    ),
    db: Session = Depends(get_db),
) -> list[EntityRead]:
    """List case-scoped entities."""
    service = InvestigationReadService(db)
    rows = service.list_entities(
        case=ctx.case,
        query=q,
        entity_type=entity_type,
        limit=limit,
        offset=offset,
    )
    return [EntityRead.model_validate(row) for row in rows]


@router.get("/{case_code}/relationships", response_model=list[RelationshipRead])
def list_case_relationships(
    limit: int = Query(default=200, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    ctx: CaseAccessContext = Depends(
        require_case_access(Permission.CASE_ENTITY_READ, action="CASE_RELATIONSHIP_LIST")
    ),
    db: Session = Depends(get_db),
) -> list[RelationshipRead]:
    """List individual dated relationship observations strictly within the case."""
    service = InvestigationReadService(db)
    rows = service.list_relationships(case=ctx.case, limit=limit, offset=offset)
    return [RelationshipRead.model_validate(row) for row in rows]


@router.get("/{case_code}/evidence", response_model=list[EvidenceRecordRead])
def list_case_evidence(
    limit: int = Query(default=100, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    ctx: CaseAccessContext = Depends(
        require_case_access(Permission.CASE_EVIDENCE_READ, action="EVIDENCE_LIST")
    ),
    db: Session = Depends(get_db),
) -> list[EvidenceRecordRead]:
    """List case-scoped evidence records."""
    service = InvestigationReadService(db)
    rows = service.list_evidence(case=ctx.case, limit=limit, offset=offset)
    return [EvidenceRecordRead.model_validate(row) for row in rows]


@router.get("/{case_code}/evidence/{evidence_code}", response_model=EvidenceRecordRead)
def get_case_evidence_detail(
    evidence_code: str,
    ctx: CaseAccessContext = Depends(
        require_case_access(Permission.CASE_EVIDENCE_READ, action="EVIDENCE_ACCESS")
    ),
    db: Session = Depends(get_db),
) -> EvidenceRecordRead:
    """Retrieve a single case-scoped evidence record."""
    service = InvestigationReadService(db)
    record = service.get_evidence(case=ctx.case, evidence_code=evidence_code)
    return EvidenceRecordRead.model_validate(record)


@router.get("/{case_code}/audit", response_model=list[AuditLogRead])
def list_case_audit_logs(
    limit: int = Query(default=100, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    ctx: CaseAccessContext = Depends(
        require_case_access(Permission.CASE_AUDIT_READ, action="AUDIT_READ")
    ),
    db: Session = Depends(get_db),
) -> list[AuditLogRead]:
    """List persistent authorization/audit events for the case (SUPERVISOR/ADMIN)."""
    service = AuditService(db)
    rows = service.list_case_audit_logs(case_code=ctx.case.case_code, limit=limit, offset=offset)
    return [AuditLogRead.model_validate(row) for row in rows]
