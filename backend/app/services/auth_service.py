"""Authentication and administrative user lifecycle service."""

from datetime import datetime
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.exceptions import AuthenticationError, ConflictError, NotFoundError
from app.core.security import TokenPayload, create_access_token, hash_password, verify_password
from app.domain.enums import AuditDecision, UserRole
from app.models.auth import RevokedToken
from app.models.user import User
from app.repositories.user_repo import RevokedTokenRepository, UserRepository
from app.schemas.auth import UserCreateRequest
from app.services.audit_service import AuditService


class AuthService:
    """Handles login, token revocation, and admin-managed user accounts."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.user_repo = UserRepository(db)
        self.revoked_repo = RevokedTokenRepository(db)
        self.audit = AuditService(db)

    def authenticate(self, *, username: str, password: str) -> tuple[str, datetime, User]:
        user = self.user_repo.get_by_username(username)
        if user is None or not user.is_active or not verify_password(password, user.password_hash):
            self.audit.record_event(
                user_id=user.id if user is not None else None,
                case_id=None,
                case_code_requested="SYSTEM",
                action="LOGIN_FAILED",
                resource="/api/v1/auth/login",
                query_summary=f"Failed login attempt for username '{username}'",
                decision=AuditDecision.DENIED,
                decision_reason="Invalid username/password or inactive account",
            )
            raise AuthenticationError("Invalid username or password")

        token, _jti, expires_at = create_access_token(
            user_id=user.id,
            username=user.username,
            role=user.role,
        )
        self.audit.record_event(
            user_id=user.id,
            case_id=None,
            case_code_requested="SYSTEM",
            action="LOGIN_SUCCESS",
            resource="/api/v1/auth/login",
            query_summary=f"User '{user.username}' authenticated",
            decision=AuditDecision.AUTHORIZED,
            decision_reason="Argon2 password verified and JWT issued",
        )
        return token, expires_at, user

    def logout(self, *, user: User, token_payload: TokenPayload) -> None:
        if not self.revoked_repo.is_revoked(token_payload.jti):
            self.revoked_repo.revoke(
                RevokedToken(
                    jti=token_payload.jti,
                    user_id=user.id,
                    expires_at=token_payload.expires_at,
                )
            )
            self.db.commit()

        self.audit.record_event(
            user_id=user.id,
            case_id=None,
            case_code_requested="SYSTEM",
            action="LOGOUT",
            resource="/api/v1/auth/logout",
            query_summary=f"User '{user.username}' revoked active access token",
            decision=AuditDecision.AUTHORIZED,
            decision_reason="Token JTI added to revocation registry",
        )

    def list_users(self, *, limit: int = 100, offset: int = 0) -> list[User]:
        return self.user_repo.list_all(limit=limit, offset=offset)

    def create_user(self, *, actor: User, payload: UserCreateRequest) -> User:
        if self.user_repo.get_by_username(payload.username) is not None:
            raise ConflictError(
                f"User '{payload.username}' already exists",
                details={"username": payload.username},
            )

        user = User(
            username=payload.username,
            full_name=payload.full_name,
            password_hash=hash_password(payload.password),
            role=payload.role,
            is_active=True,
        )
        created = self.user_repo.create(user)
        self.db.commit()

        self.audit.record_event(
            user_id=actor.id,
            case_id=None,
            case_code_requested="SYSTEM",
            action="ADMIN_USER_CREATE",
            resource="/api/v1/admin/users",
            query_summary=f"Admin '{actor.username}' created user '{created.username}' ({created.role.value})",
            decision=AuditDecision.AUTHORIZED,
            decision_reason="Administrator user provisioning",
        )
        return created

    def update_user_role(self, *, actor: User, target_user_id: UUID, role: UserRole) -> User:
        user = self.user_repo.get_by_id(target_user_id)
        if user is None:
            raise NotFoundError("Target user not found", details={"user_id": str(target_user_id)})

        previous_role = user.role
        updated = self.user_repo.update_role(user, role)
        self.db.commit()

        self.audit.record_event(
            user_id=actor.id,
            case_id=None,
            case_code_requested="SYSTEM",
            action="ADMIN_USER_ROLE_UPDATE",
            resource=f"/api/v1/admin/users/{target_user_id}/role",
            query_summary=(
                f"Admin '{actor.username}' changed role for '{updated.username}' "
                f"from {previous_role.value} to {role.value}"
            ),
            decision=AuditDecision.AUTHORIZED,
            decision_reason="Administrator role update",
        )
        return updated
