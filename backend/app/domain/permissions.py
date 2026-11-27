"""Explicit Role-Based Access Control (RBAC) permission matrix."""

from enum import StrEnum

from app.domain.enums import AccessLevel, UserRole


class Permission(StrEnum):
    CASE_READ = "CASE_READ"
    CASE_ENTITY_READ = "CASE_ENTITY_READ"
    CASE_EVIDENCE_READ = "CASE_EVIDENCE_READ"
    CASE_EVIDENCE_VERIFY = "CASE_EVIDENCE_VERIFY"
    CASE_ANALYSIS_RUN = "CASE_ANALYSIS_RUN"
    CASE_INGEST_SYNTHETIC = "CASE_INGEST_SYNTHETIC"
    CASE_REPORT_READ = "CASE_REPORT_READ"
    CASE_REPORT_GENERATE = "CASE_REPORT_GENERATE"
    CASE_WORKFLOW_READ = "CASE_WORKFLOW_READ"
    CASE_TASK_WRITE = "CASE_TASK_WRITE"
    CASE_EVIDENCE_REVIEW = "CASE_EVIDENCE_REVIEW"
    CASE_LIFECYCLE_ADVANCE = "CASE_LIFECYCLE_ADVANCE"
    CASE_REVIEW = "CASE_REVIEW"
    CASE_ASSIGNMENT_MANAGE = "CASE_ASSIGNMENT_MANAGE"
    CASE_AUDIT_READ = "CASE_AUDIT_READ"
    CASE_CREATE = "CASE_CREATE"
    USER_MANAGE = "USER_MANAGE"


ROLE_PERMISSIONS: dict[UserRole, frozenset[Permission]] = {
    UserRole.ANALYST: frozenset(
        {
            Permission.CASE_READ,
            Permission.CASE_ENTITY_READ,
            Permission.CASE_EVIDENCE_READ,
            Permission.CASE_EVIDENCE_VERIFY,
            Permission.CASE_ANALYSIS_RUN,
            Permission.CASE_INGEST_SYNTHETIC,
            Permission.CASE_REPORT_READ,
            Permission.CASE_REPORT_GENERATE,
            Permission.CASE_WORKFLOW_READ,
            Permission.CASE_TASK_WRITE,
            Permission.CASE_EVIDENCE_REVIEW,
            Permission.CASE_LIFECYCLE_ADVANCE,
        }
    ),
    UserRole.SUPERVISOR: frozenset(
        {
            Permission.CASE_READ,
            Permission.CASE_ENTITY_READ,
            Permission.CASE_EVIDENCE_READ,
            Permission.CASE_EVIDENCE_VERIFY,
            Permission.CASE_ANALYSIS_RUN,
            Permission.CASE_INGEST_SYNTHETIC,
            Permission.CASE_REPORT_READ,
            Permission.CASE_REPORT_GENERATE,
            Permission.CASE_WORKFLOW_READ,
            Permission.CASE_TASK_WRITE,
            Permission.CASE_EVIDENCE_REVIEW,
            Permission.CASE_LIFECYCLE_ADVANCE,
            Permission.CASE_REVIEW,
            Permission.CASE_ASSIGNMENT_MANAGE,
            Permission.CASE_AUDIT_READ,
        }
    ),
    UserRole.ADMIN: frozenset(
        {
            Permission.CASE_READ,
            Permission.CASE_CREATE,
            Permission.CASE_REVIEW,
            Permission.CASE_ASSIGNMENT_MANAGE,
            Permission.CASE_AUDIT_READ,
            Permission.USER_MANAGE,
        }
    ),
}

# Permissions granted solely by administrative role without requiring a CaseAssignment row
ADMIN_CASE_BYPASS_PERMISSIONS: frozenset[Permission] = frozenset(
    {
        Permission.CASE_READ,
        Permission.CASE_REVIEW,
        Permission.CASE_ASSIGNMENT_MANAGE,
        Permission.CASE_AUDIT_READ,
    }
)

# Minimum CaseAssignment.access_level required per case-scoped permission
PERMISSION_MIN_ACCESS_LEVEL: dict[Permission, AccessLevel] = {
    Permission.CASE_READ: AccessLevel.READ,
    Permission.CASE_ENTITY_READ: AccessLevel.READ,
    Permission.CASE_EVIDENCE_READ: AccessLevel.READ,
    Permission.CASE_EVIDENCE_VERIFY: AccessLevel.ANALYZE,
    Permission.CASE_ANALYSIS_RUN: AccessLevel.ANALYZE,
    Permission.CASE_INGEST_SYNTHETIC: AccessLevel.ANALYZE,
    Permission.CASE_REPORT_READ: AccessLevel.READ,
    Permission.CASE_REPORT_GENERATE: AccessLevel.ANALYZE,
    Permission.CASE_WORKFLOW_READ: AccessLevel.READ,
    Permission.CASE_TASK_WRITE: AccessLevel.ANALYZE,
    Permission.CASE_EVIDENCE_REVIEW: AccessLevel.ANALYZE,
    Permission.CASE_LIFECYCLE_ADVANCE: AccessLevel.ANALYZE,
    Permission.CASE_REVIEW: AccessLevel.ANALYZE,
    Permission.CASE_ASSIGNMENT_MANAGE: AccessLevel.ANALYZE,
    Permission.CASE_AUDIT_READ: AccessLevel.READ,
}

ACCESS_LEVEL_RANK: dict[AccessLevel, int] = {
    AccessLevel.READ: 1,
    AccessLevel.ANALYZE: 2,
    AccessLevel.ADMIN: 3,
}


def role_has_permission(role: UserRole, permission: Permission) -> bool:
    """Return True if the user role grants the requested permission."""
    return permission in ROLE_PERMISSIONS.get(role, frozenset())


def assignment_satisfies_permission(
    access_level: AccessLevel,
    permission: Permission,
) -> bool:
    """Return True if a CaseAssignment access level covers the permission."""
    required = PERMISSION_MIN_ACCESS_LEVEL.get(permission, AccessLevel.ADMIN)
    return ACCESS_LEVEL_RANK[access_level] >= ACCESS_LEVEL_RANK[required]
