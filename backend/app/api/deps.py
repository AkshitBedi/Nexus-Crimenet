"""Centralized FastAPI dependencies for authentication, RBAC, and case-bound access."""

from collections.abc import Callable

from fastapi import Depends, Path, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.exceptions import AuthenticationError
from app.core.security import TokenPayload, decode_access_token
from app.db.session import get_db
from app.domain.permissions import Permission
from app.models.user import User
from app.repositories.user_repo import RevokedTokenRepository, UserRepository
from app.services.authorization_service import AuthorizationService, CaseAccessContext

_bearer_scheme = HTTPBearer(auto_error=False)


def get_bearer_token_payload(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    db: Session = Depends(get_db),
) -> TokenPayload:
    """Extract, decode, and check revocation status of the JWT Bearer token."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise AuthenticationError("Missing or invalid bearer authentication header")

    payload = decode_access_token(credentials.credentials)

    revoked_repo = RevokedTokenRepository(db)
    if revoked_repo.is_revoked(payload.jti):
        raise AuthenticationError("Access token has been revoked")

    return payload


def get_current_user(
    payload: TokenPayload = Depends(get_bearer_token_payload),
    db: Session = Depends(get_db),
) -> User:
    """Resolve the authoritative active User record directly from the database."""
    user = UserRepository(db).get_by_id(payload.user_id)
    if user is None:
        raise AuthenticationError("Authenticated user account is missing or inactive")
    db.refresh(user)
    if not user.is_active:
        raise AuthenticationError("Authenticated user account is missing or inactive")
    return user


def require_permission(
    permission: Permission,
    *,
    action: str,
) -> Callable[..., User]:
    """Dependency enforcing a global role permission for non-case-bound endpoints."""

    def _dependency(
        request: Request,
        user: User = Depends(get_current_user),
        db: Session = Depends(get_db),
    ) -> User:
        authz = AuthorizationService(db)
        authz.authorize_global_permission(
            user=user,
            permission=permission,
            action=action,
            resource=request.url.path,
        )
        return user

    return _dependency


def require_case_access(
    permission: Permission,
    *,
    action: str,
) -> Callable[..., CaseAccessContext]:
    """Dependency enforcing authenticated user + case existence + case assignment + role permission."""

    def _dependency(
        request: Request,
        case_code: str = Path(..., min_length=3, max_length=64),
        user: User = Depends(get_current_user),
        db: Session = Depends(get_db),
    ) -> CaseAccessContext:
        authz = AuthorizationService(db)
        return authz.authorize_case_access(
            user=user,
            case_code=case_code,
            permission=permission,
            action=action,
            resource=request.url.path,
            query_summary=f"{request.method} {request.url.path}",
        )

    return _dependency
