"""Separate-transaction audit logging service."""

from uuid import UUID, uuid4

from sqlalchemy.orm import Session, sessionmaker

from app.domain.enums import AuditDecision
from app.domain.provenance import hash_canonical_payload
from app.models.audit import AuditLog
from app.models.base import utc_now
from app.repositories.audit_repo import AuditRepository


class AuditService:
    """Persists audit events in an isolated transaction so denied requests survive rollbacks."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self._audit_session_factory = sessionmaker(
            autocommit=False,
            autoflush=False,
            bind=db.get_bind(),
            expire_on_commit=False,
        )

    def record_event(
        self,
        *,
        user_id: UUID | None,
        case_id: UUID | None,
        case_code_requested: str,
        action: str,
        resource: str,
        query_summary: str,
        decision: AuditDecision,
        decision_reason: str,
    ) -> AuditLog:
        """Write an AuditLog row in a dedicated transaction that commits immediately."""
        created_at = utc_now()
        audit_code = f"AUD-{uuid4().hex[:12].upper()}"
        entry_hash = hash_canonical_payload(
            {
                "audit_code": audit_code,
                "user_id": str(user_id) if user_id else None,
                "case_id": str(case_id) if case_id else None,
                "case_code_requested": case_code_requested,
                "action": action,
                "resource": resource,
                "query_summary": query_summary,
                "decision": decision.value,
                "decision_reason": decision_reason,
                "created_at": created_at.isoformat(),
            }
        )

        entry = AuditLog(
            audit_code=audit_code,
            user_id=user_id,
            case_id=case_id,
            case_code_requested=case_code_requested,
            action=action,
            resource=resource,
            query_summary=query_summary[:500],
            decision=decision,
            decision_reason=decision_reason[:500],
            entry_hash=entry_hash,
            created_at=created_at,
        )

        audit_db = self._audit_session_factory()
        try:
            repo = AuditRepository(audit_db)
            saved = repo.create(entry)
            audit_db.commit()
            return saved
        except Exception:
            audit_db.rollback()
            raise
        finally:
            audit_db.close()

    def list_case_audit_logs(
        self,
        *,
        case_code: str,
        limit: int = 100,
        offset: int = 0,
    ) -> list[AuditLog]:
        repo = AuditRepository(self.db)
        return repo.list_by_case_code(case_code, limit=limit, offset=offset)
