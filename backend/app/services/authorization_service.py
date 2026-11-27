"""Centralized RBAC and case-bound authorization service."""

from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.core.exceptions import AuthorizationDeniedError, NotFoundError
from app.domain.enums import AuditDecision, UserRole
from app.domain.permissions import (
    ADMIN_CASE_BYPASS_PERMISSIONS,
    Permission,
    assignment_satisfies_permission,
    role_has_permission,
)
from app.models.case import Case, CaseAssignment
from app.models.user import User
from app.repositories.case_repo import CaseAssignmentRepository, CaseRepository
from app.services.audit_service import AuditService


@dataclass(frozen=True)
class CaseAccessContext:
    """Verified authorization context passed into protected case-scoped routes."""

    user: User
    case: Case
    assignment: CaseAssignment | None


class AuthorizationService:
    """Single source of truth for RBAC and case-bound authorization checks."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.case_repo = CaseRepository(db)
        self.assignment_repo = CaseAssignmentRepository(db)
        self.audit = AuditService(db)

    def authorize_global_permission(
        self,
        *,
        user: User,
        permission: Permission,
        action: str,
        resource: str,
    ) -> None:
        """Enforce a non-case-bound role permission (e.g., admin operations)."""
        if not user.is_active or not role_has_permission(user.role, permission):
            self.audit.record_event(
                user_id=user.id,
                case_id=None,
                case_code_requested="SYSTEM",
                action=action,
                resource=resource,
                query_summary=f"User '{user.username}' attempted {action} requiring {permission.value}",
                decision=AuditDecision.DENIED,
                decision_reason=f"Role '{user.role.value}' lacks permission '{permission.value}'",
            )
            raise AuthorizationDeniedError(
                f"Permission '{permission.value}' required",
                details={"required_permission": permission.value},
            )

    def authorize_case_access(
        self,
        *,
        user: User,
        case_code: str,
        permission: Permission,
        action: str,
        resource: str,
        query_summary: str | None = None,
    ) -> CaseAccessContext:
        """Enforce user -> role permission -> existing case -> case assignment/admin access."""
        summary = query_summary or f"{action} on case '{case_code}'"

        if not user.is_active or not role_has_permission(user.role, permission):
            self.audit.record_event(
                user_id=user.id,
                case_id=None,
                case_code_requested=case_code,
                action=action,
                resource=resource,
                query_summary=summary,
                decision=AuditDecision.DENIED,
                decision_reason=f"Role '{user.role.value}' lacks permission '{permission.value}'",
            )
            raise AuthorizationDeniedError(
                f"Role '{user.role.value}' lacks permission '{permission.value}'",
                details={"case_code": case_code, "required_permission": permission.value},
            )

        case = self.case_repo.get_by_code(case_code)
        if case is None:
            self.audit.record_event(
                user_id=user.id,
                case_id=None,
                case_code_requested=case_code,
                action=action,
                resource=resource,
                query_summary=summary,
                decision=AuditDecision.DENIED,
                decision_reason=f"Requested case '{case_code}' does not exist",
            )
            raise NotFoundError(
                f"Case '{case_code}' was not found",
                details={"case_code": case_code},
            )

        if user.role == UserRole.ADMIN and permission in ADMIN_CASE_BYPASS_PERMISSIONS:
            self.audit.record_event(
                user_id=user.id,
                case_id=case.id,
                case_code_requested=case.case_code,
                action=action,
                resource=resource,
                query_summary=summary,
                decision=AuditDecision.AUTHORIZED,
                decision_reason="Authorized via explicit ADMIN administrative permission",
            )
            return CaseAccessContext(user=user, case=case, assignment=None)

        assignment = self.assignment_repo.get_active_assignment(user.id, case.id)
        if assignment is None:
            self.audit.record_event(
                user_id=user.id,
                case_id=case.id,
                case_code_requested=case.case_code,
                action=action,
                resource=resource,
                query_summary=summary,
                decision=AuditDecision.DENIED,
                decision_reason=f"No active case assignment for user '{user.username}' on '{case.case_code}'",
            )
            raise AuthorizationDeniedError(
                f"No active authorization for requested case '{case.case_code}'",
                details={"case_code": case.case_code},
            )

        if not assignment_satisfies_permission(assignment.access_level, permission):
            self.audit.record_event(
                user_id=user.id,
                case_id=case.id,
                case_code_requested=case.case_code,
                action=action,
                resource=resource,
                query_summary=summary,
                decision=AuditDecision.DENIED,
                decision_reason=(
                    f"Assignment access_level '{assignment.access_level.value}' "
                    f"insufficient for '{permission.value}'"
                ),
            )
            raise AuthorizationDeniedError(
                f"Case assignment access level '{assignment.access_level.value}' insufficient",
                details={"case_code": case.case_code, "access_level": assignment.access_level.value},
            )

        self.audit.record_event(
            user_id=user.id,
            case_id=case.id,
            case_code_requested=case.case_code,
            action=action,
            resource=resource,
            query_summary=summary,
            decision=AuditDecision.AUTHORIZED,
            decision_reason=f"Active case assignment ({assignment.access_level.value}) verified",
        )
        return CaseAccessContext(user=user, case=case, assignment=assignment)
