"""Administrator-only user and role management endpoints (replaces public registration)."""

from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.deps import require_permission
from app.db.session import get_db
from app.domain.permissions import Permission
from app.models.user import User
from app.schemas.auth import UserCreateRequest, UserRoleUpdateRequest
from app.schemas.case import UserRead
from app.services.auth_service import AuthService

router = APIRouter(prefix="/admin", tags=["admin"])


@router.get("/users", response_model=list[UserRead])
def list_users(
    limit: int = Query(default=100, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    _admin: User = Depends(require_permission(Permission.USER_MANAGE, action="ADMIN_USER_LIST")),
    db: Session = Depends(get_db),
) -> list[UserRead]:
    """List user accounts (ADMIN only)."""
    service = AuthService(db)
    return [UserRead.model_validate(u) for u in service.list_users(limit=limit, offset=offset)]


@router.post("/users", response_model=UserRead, status_code=status.HTTP_201_CREATED)
def create_user(
    payload: UserCreateRequest,
    admin: User = Depends(require_permission(Permission.USER_MANAGE, action="ADMIN_USER_CREATE")),
    db: Session = Depends(get_db),
) -> UserRead:
    """Provision a new user account (ADMIN only; public registration is disabled)."""
    service = AuthService(db)
    created = service.create_user(actor=admin, payload=payload)
    return UserRead.model_validate(created)


@router.patch("/users/{user_id}/role", response_model=UserRead)
def update_user_role(
    user_id: UUID,
    payload: UserRoleUpdateRequest,
    admin: User = Depends(require_permission(Permission.USER_MANAGE, action="ADMIN_USER_ROLE_UPDATE")),
    db: Session = Depends(get_db),
) -> UserRead:
    """Update a user's RBAC role (ADMIN only)."""
    service = AuthService(db)
    updated = service.update_user_role(actor=admin, target_user_id=user_id, role=payload.role)
    return UserRead.model_validate(updated)
