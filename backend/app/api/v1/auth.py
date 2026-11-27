"""Authentication endpoints (login, logout, current profile)."""

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.api.deps import get_bearer_token_payload, get_current_user
from app.core.config import Settings, get_settings
from app.core.exceptions import RateLimitExceededError
from app.core.rate_limit import LoginRateLimiter
from app.core.security import TokenPayload
from app.db.session import get_db
from app.domain.enums import AuditDecision
from app.models.user import User
from app.schemas.auth import LoginRequest, LogoutResponse, TokenResponse
from app.schemas.case import UserRead
from app.services.audit_service import AuditService
from app.services.auth_service import AuthService

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=TokenResponse)
def login(
    request: Request,
    payload: LoginRequest,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> TokenResponse:
    """Authenticate user with Argon2 password verification, rate limiting, and JWT issuance."""
    limiter: LoginRateLimiter | None = getattr(request.app.state, "login_rate_limiter", None)
    client_ip = request.client.host if request.client else "unknown"

    if settings.rate_limit_enabled and limiter is not None:
        allowed, retry_after = limiter.check_and_record_attempt(
            client_ip=client_ip,
            username=payload.username,
        )
        if not allowed:
            AuditService(db).record_event(
                user_id=None,
                case_id=None,
                case_code_requested="SYSTEM",
                action="LOGIN_RATE_LIMITED",
                resource="/api/v1/auth/login",
                query_summary=f"Rate limit exceeded for username '{payload.username}' from {client_ip}",
                decision=AuditDecision.DENIED,
                decision_reason=f"Too many login attempts; retry after {retry_after}s",
            )
            raise RateLimitExceededError(
                "Too many login attempts. Please wait before retrying.",
                retry_after_seconds=retry_after,
            )

    service = AuthService(db)
    token, expires_at, user = service.authenticate(
        username=payload.username,
        password=payload.password,
    )
    if limiter is not None:
        limiter.reset_for_pair(client_ip=client_ip, username=payload.username)

    return TokenResponse(
        access_token=token,
        expires_at=expires_at,
        user=UserRead.model_validate(user),
    )


@router.post("/logout", response_model=LogoutResponse)
def logout(
    token_payload: TokenPayload = Depends(get_bearer_token_payload),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> LogoutResponse:
    """Revoke the current JWT access token."""
    service = AuthService(db)
    service.logout(user=user, token_payload=token_payload)
    return LogoutResponse(message="Session terminated and access token revoked")


@router.get("/me", response_model=UserRead)
def get_me(user: User = Depends(get_current_user)) -> UserRead:
    """Return the authenticated user profile without sensitive credentials."""
    return UserRead.model_validate(user)
