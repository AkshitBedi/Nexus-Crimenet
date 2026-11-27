"""Case management and case-scoped investigative read services."""

from uuid import UUID

from sqlalchemy.orm import Session

from app.core.exceptions import AuthorizationDeniedError, ConflictError, NexusError, NotFoundError
from app.domain.enums import (
    AccessLevel,
    AssignmentHistoryAction,
    AuditDecision,
    EntityType,
    UserRole,
)
from app.domain.permissions import ACCESS_LEVEL_RANK
from app.models.case import Case, CaseAssignment
from app.models.entity import Entity
from app.models.evidence import EvidenceRecord
from app.models.relationship import Relationship
from app.models.user import User
from app.models.workflow import CaseAssignmentHistory
from app.repositories.case_repo import CaseAssignmentRepository, CaseRepository
from app.repositories.investigation_repo import (
    EntityRepository,
    EvidenceRepository,
    RelationshipRepository,
)
from app.repositories.user_repo import UserRepository
from app.repositories.workflow_repo import AssignmentHistoryRepository
from app.schemas.case import CaseAssignmentCreate, CaseCreate, CaseReviewRequest
from app.services.audit_service import AuditService


class InvalidAssignmentError(NexusError):
    """Raised when a case assignment violates active-user or role-compatibility rules."""

    status_code = 422
    error_code = "INVALID_ASSIGNMENT"


class CaseService:
    """Orchestrates case queries, creation, review, and assignment lifecycle."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.repo = CaseRepository(db)
        self.assignment_repo = CaseAssignmentRepository(db)
        self.history_repo = AssignmentHistoryRepository(db)
        self.user_repo = UserRepository(db)
        self.audit = AuditService(db)

    def list_cases_for_user(self, user: User, *, limit: int = 50, offset: int = 0) -> list[Case]:
        if user.role == UserRole.ADMIN:
            return self.repo.list_all(limit=limit, offset=offset)
        return self.repo.list_assigned_to_user(user.id, limit=limit, offset=offset)

    def create_case(self, *, actor: User, payload: CaseCreate) -> Case:
        existing = self.repo.get_by_code(payload.case_code)
        if existing is not None:
            raise ConflictError(
                f"Case '{payload.case_code}' already exists",
                details={"case_code": payload.case_code},
            )

        case = Case(
            case_code=payload.case_code,
            title=payload.title,
            description=payload.description,
            is_synthetic_demo=payload.is_synthetic_demo,
            lifecycle_status=payload.lifecycle_status,
        )
        created = self.repo.create(case)
        self.db.commit()

        self.audit.record_event(
            user_id=actor.id,
            case_id=created.id,
            case_code_requested=created.case_code,
            action="ADMIN_CASE_CREATE",
            resource="/api/v1/cases",
            query_summary=f"Created case '{created.case_code}'",
            decision=AuditDecision.AUTHORIZED,
            decision_reason="Administrator case creation",
        )
        return created

    def review_case(self, *, actor: User, case: Case, payload: CaseReviewRequest) -> Case:
        updated = self.repo.update_review(
            case,
            review_notes=payload.review_notes,
            reviewed_by=actor.id,
            status=payload.status,
        )
        self.db.commit()

        self.audit.record_event(
            user_id=actor.id,
            case_id=updated.id,
            case_code_requested=updated.case_code,
            action="CASE_REVIEW",
            resource=f"/api/v1/cases/{updated.case_code}/review",
            query_summary=f"Reviewed case '{updated.case_code}' (status={updated.status.value})",
            decision=AuditDecision.AUTHORIZED,
            decision_reason="Supervisor/Admin case review persisted",
        )
        return updated

    def list_assignments(self, *, case: Case) -> list[dict]:
        rows = self.assignment_repo.list_for_case(case.id)
        user_ids: set[UUID] = set()
        for a in rows:
            user_ids.add(a.user_id)
            if a.granted_by:
                user_ids.add(a.granted_by)
        users_by_id: dict[UUID, User] = {}
        for uid in user_ids:
            u = self.user_repo.get_by_id(uid)
            if u is not None:
                users_by_id[uid] = u

        enriched: list[dict] = []
        for a in rows:
            target = users_by_id.get(a.user_id)
            grantor = users_by_id.get(a.granted_by) if a.granted_by else None
            enriched.append(
                {
                    "id": a.id,
                    "user_id": a.user_id,
                    "case_id": a.case_id,
                    "access_level": a.access_level,
                    "granted_by": a.granted_by,
                    "granted_at": a.granted_at,
                    "expires_at": a.expires_at,
                    "target_username": target.username if target else None,
                    "target_full_name": target.full_name if target else None,
                    "target_role": target.role if target else None,
                    "target_is_active": target.is_active if target else None,
                    "granted_by_username": grantor.username if grantor else None,
                }
            )
        return enriched

    def list_assignable_users(self, *, actor: User) -> list[User]:
        users = self.user_repo.list_all(limit=200)
        return [
            u
            for u in users
            if u.is_active and (actor.role == UserRole.ADMIN or u.role != UserRole.ADMIN)
        ]

    def list_assignment_history(self, *, case: Case) -> list[CaseAssignmentHistory]:
        return self.history_repo.list_for_case(case.id)

    def assign_user_to_case(
        self,
        *,
        actor: User,
        actor_assignment: CaseAssignment | None,
        case: Case,
        payload: CaseAssignmentCreate,
    ) -> dict:
        if actor.role != UserRole.ADMIN:
            if payload.access_level == AccessLevel.ADMIN:
                self.audit.record_event(
                    user_id=actor.id,
                    case_id=case.id,
                    case_code_requested=case.case_code,
                    action="CASE_ASSIGNMENT_GRANT",
                    resource=f"/api/v1/cases/{case.case_code}/assignments",
                    query_summary=f"Denied attempt by '{actor.username}' to grant ADMIN case access",
                    decision=AuditDecision.DENIED,
                    decision_reason="Only administrators can grant administrative-level case access",
                )
                raise AuthorizationDeniedError(
                    "Only administrators can grant administrative-level case access",
                    details={"case_code": case.case_code, "requested_level": payload.access_level.value},
                )

            if (
                actor_assignment is None
                or ACCESS_LEVEL_RANK[payload.access_level] > ACCESS_LEVEL_RANK[actor_assignment.access_level]
            ):
                self.audit.record_event(
                    user_id=actor.id,
                    case_id=case.id,
                    case_code_requested=case.case_code,
                    action="CASE_ASSIGNMENT_GRANT",
                    resource=f"/api/v1/cases/{case.case_code}/assignments",
                    query_summary=f"Denied attempt by '{actor.username}' to grant level exceeding own authority",
                    decision=AuditDecision.DENIED,
                    decision_reason="Cannot grant case access level exceeding actor's own authority",
                )
                raise AuthorizationDeniedError(
                    "Cannot grant case permissions exceeding your own authority",
                    details={"case_code": case.case_code, "requested_level": payload.access_level.value},
                )

        target_user = self.user_repo.get_by_id(payload.user_id)
        if target_user is None:
            raise NotFoundError(
                "Target user not found",
                details={"user_id": str(payload.user_id)},
            )
        if not target_user.is_active:
            self.audit.record_event(
                user_id=actor.id,
                case_id=case.id,
                case_code_requested=case.case_code,
                action="CASE_ASSIGNMENT_GRANT",
                resource=f"/api/v1/cases/{case.case_code}/assignments",
                query_summary=f"Rejected assignment of disabled user '{target_user.username}'",
                decision=AuditDecision.DENIED,
                decision_reason="Cannot assign a disabled user account to an investigation case",
            )
            raise InvalidAssignmentError(
                f"Target user '{target_user.username}' is disabled and cannot be assigned.",
                details={"user_id": str(target_user.id), "is_active": False},
            )

        existing_target_assignment = self.assignment_repo.get_by_user_and_case(target_user.id, case.id)
        if (
            actor.role != UserRole.ADMIN
            and existing_target_assignment is not None
            and existing_target_assignment.access_level == AccessLevel.ADMIN
        ):
            self.audit.record_event(
                user_id=actor.id,
                case_id=case.id,
                case_code_requested=case.case_code,
                action="CASE_ASSIGNMENT_GRANT",
                resource=f"/api/v1/cases/{case.case_code}/assignments",
                query_summary=f"Denied attempt by '{actor.username}' to modify ADMIN assignment",
                decision=AuditDecision.DENIED,
                decision_reason="Only administrators can modify administrative-level assignments",
            )
            raise AuthorizationDeniedError(
                "Only administrators can modify administrative-level case assignments",
                details={"case_code": case.case_code, "user_id": str(target_user.id)},
            )

        # Role compatibility check (separation of duties)
        if payload.access_level == AccessLevel.ADMIN and target_user.role != UserRole.ADMIN:
            self.audit.record_event(
                user_id=actor.id,
                case_id=case.id,
                case_code_requested=case.case_code,
                action="CASE_ASSIGNMENT_GRANT",
                resource=f"/api/v1/cases/{case.case_code}/assignments",
                query_summary=f"Rejected incompatible ADMIN case access for non-admin user '{target_user.username}'",
                decision=AuditDecision.DENIED,
                decision_reason="Only users with ADMIN system role may receive ADMIN case access level",
            )
            raise InvalidAssignmentError(
                f"User '{target_user.username}' (role={target_user.role.value}) cannot hold ADMIN case access.",
                details={"role": target_user.role.value, "access_level": payload.access_level.value},
            )
        if target_user.role == UserRole.ADMIN and payload.access_level != AccessLevel.ADMIN:
            self.audit.record_event(
                user_id=actor.id,
                case_id=case.id,
                case_code_requested=case.case_code,
                action="CASE_ASSIGNMENT_GRANT",
                resource=f"/api/v1/cases/{case.case_code}/assignments",
                query_summary=f"Rejected incompatible investigative assignment for ADMIN user '{target_user.username}'",
                decision=AuditDecision.DENIED,
                decision_reason="System administrators must hold ADMIN access level under separation of duties",
            )
            raise InvalidAssignmentError(
                "System administrators cannot be assigned to operational READ/ANALYZE investigative slots.",
                details={"role": target_user.role.value, "access_level": payload.access_level.value},
            )

        history_action = (
            AssignmentHistoryAction.UPDATED
            if existing_target_assignment is not None
            else AssignmentHistoryAction.ASSIGNED
        )
        assignment = self.assignment_repo.upsert(
            user_id=target_user.id,
            case_id=case.id,
            access_level=payload.access_level,
            granted_by=actor.id,
            expires_at=payload.expires_at,
        )
        self.history_repo.create(
            CaseAssignmentHistory(
                case_id=case.id,
                target_user_id=target_user.id,
                target_username=target_user.username,
                action=history_action,
                access_level=payload.access_level,
                actor_user_id=actor.id,
                actor_username=actor.username,
                reason=payload.reason.strip() if payload.reason else None,
            )
        )
        self.db.commit()

        self.audit.record_event(
            user_id=actor.id,
            case_id=case.id,
            case_code_requested=case.case_code,
            action="CASE_ASSIGNMENT_GRANT",
            resource=f"/api/v1/cases/{case.case_code}/assignments",
            query_summary=(
                f"{history_action.value} '{target_user.username}' on '{case.case_code}' "
                f"with level {payload.access_level.value}"
            ),
            decision=AuditDecision.AUTHORIZED,
            decision_reason=payload.reason.strip() if payload.reason else "Case assignment updated",
        )
        return {
            "id": assignment.id,
            "user_id": assignment.user_id,
            "case_id": assignment.case_id,
            "access_level": assignment.access_level,
            "granted_by": assignment.granted_by,
            "granted_at": assignment.granted_at,
            "expires_at": assignment.expires_at,
            "target_username": target_user.username,
            "target_full_name": target_user.full_name,
            "target_role": target_user.role,
            "target_is_active": target_user.is_active,
            "granted_by_username": actor.username,
        }

    def revoke_user_assignment(
        self,
        *,
        actor: User,
        case: Case,
        target_user_id: UUID,
        reason: str | None = None,
    ) -> None:
        assignment = self.assignment_repo.get_by_user_and_case(target_user_id, case.id)
        if assignment is None:
            raise NotFoundError(
                "Case assignment not found",
                details={"case_code": case.case_code, "user_id": str(target_user_id)},
            )

        if actor.role != UserRole.ADMIN and assignment.access_level == AccessLevel.ADMIN:
            self.audit.record_event(
                user_id=actor.id,
                case_id=case.id,
                case_code_requested=case.case_code,
                action="CASE_ASSIGNMENT_REVOKE",
                resource=f"/api/v1/cases/{case.case_code}/assignments/{target_user_id}",
                query_summary=f"Denied attempt by '{actor.username}' to revoke ADMIN assignment",
                decision=AuditDecision.DENIED,
                decision_reason="Only administrators can revoke administrative-level assignments",
            )
            raise AuthorizationDeniedError(
                "Only administrators can revoke administrative-level case assignments",
                details={"case_code": case.case_code, "user_id": str(target_user_id)},
            )

        target_user = self.user_repo.get_by_id(target_user_id)
        target_username = target_user.username if target_user else str(target_user_id)
        clean_reason = reason.strip() if reason and reason.strip() else "Assignment revoked by authorized reviewer"

        self.history_repo.create(
            CaseAssignmentHistory(
                case_id=case.id,
                target_user_id=target_user_id,
                target_username=target_username,
                action=AssignmentHistoryAction.REVOKED,
                access_level=assignment.access_level,
                actor_user_id=actor.id,
                actor_username=actor.username,
                reason=clean_reason,
            )
        )
        self.assignment_repo.delete(assignment)
        self.db.commit()

        self.audit.record_event(
            user_id=actor.id,
            case_id=case.id,
            case_code_requested=case.case_code,
            action="CASE_ASSIGNMENT_REVOKE",
            resource=f"/api/v1/cases/{case.case_code}/assignments/{target_user_id}",
            query_summary=f"Revoked assignment for '{target_username}' on '{case.case_code}'",
            decision=AuditDecision.AUTHORIZED,
            decision_reason=clean_reason,
        )


class InvestigationReadService:
    """Case-scoped read service for entities, dated relationships, and evidence."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.entity_repo = EntityRepository(db)
        self.rel_repo = RelationshipRepository(db)
        self.evidence_repo = EvidenceRepository(db)

    def list_entities(
        self,
        *,
        case: Case,
        query: str | None = None,
        entity_type: EntityType | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[Entity]:
        return self.entity_repo.list_by_case(
            case.id,
            query=query,
            entity_type=entity_type,
            limit=limit,
            offset=offset,
        )

    def list_relationships(
        self,
        *,
        case: Case,
        limit: int = 200,
        offset: int = 0,
    ) -> list[Relationship]:
        return self.rel_repo.list_by_case(case.id, limit=limit, offset=offset)

    def list_evidence(
        self,
        *,
        case: Case,
        limit: int = 100,
        offset: int = 0,
    ) -> list[EvidenceRecord]:
        return self.evidence_repo.list_by_case(case.id, limit=limit, offset=offset)

    def get_evidence(self, *, case: Case, evidence_code: str) -> EvidenceRecord:
        record = self.evidence_repo.get_by_code_in_case(case.id, evidence_code)
        if record is None:
            raise NotFoundError(
                f"Evidence '{evidence_code}' was not found in case '{case.case_code}'",
                details={"case_code": case.case_code, "evidence_code": evidence_code},
            )
        return record
