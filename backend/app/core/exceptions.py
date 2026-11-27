"""Domain exceptions and FastAPI error response handlers."""

import logging

from fastapi import FastAPI, Request, status
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.logging import request_id_ctx

logger = logging.getLogger("nexus.errors")


class NexusError(Exception):
    """Base application exception."""

    status_code: int = status.HTTP_500_INTERNAL_SERVER_ERROR
    error_code: str = "INTERNAL_ERROR"

    def __init__(self, message: str, *, details: dict | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details or {}


class NotFoundError(NexusError):
    """Raised when a requested resource does not exist."""

    status_code = status.HTTP_404_NOT_FOUND
    error_code = "NOT_FOUND"


class ConflictError(NexusError):
    """Raised when a unique constraint or state invariant is violated."""

    status_code = status.HTTP_409_CONFLICT
    error_code = "CONFLICT"


class AuthenticationError(NexusError):
    """Raised when credentials or bearer token authentication fails."""

    status_code = status.HTTP_401_UNAUTHORIZED
    error_code = "AUTHENTICATION_FAILED"


class AuthorizationDeniedError(NexusError):
    """Raised when a user lacks permission for a case or operation."""

    status_code = status.HTTP_403_FORBIDDEN
    error_code = "CASE_ACCESS_DENIED"


class RateLimitExceededError(NexusError):
    """Raised when an authentication or API rate limit is exceeded."""

    status_code = status.HTTP_429_TOO_MANY_REQUESTS
    error_code = "RATE_LIMIT_EXCEEDED"

    def __init__(self, message: str, *, retry_after_seconds: int = 60) -> None:
        super().__init__(message, details={"retry_after_seconds": retry_after_seconds})
        self.retry_after_seconds = retry_after_seconds


class ProvenanceVerificationError(NexusError):
    """Raised when evidence hash-chain verification fails."""

    status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
    error_code = "PROVENANCE_VERIFICATION_FAILED"


class ReportIntegrityError(NexusError):
    """Raised when a persisted investigation report snapshot fails integrity verification."""

    status_code = status.HTTP_409_CONFLICT
    error_code = "REPORT_INTEGRITY_FAILED"


class ClosureReadinessBlockedError(NexusError):
    """Raised when case closure is rejected by mandatory or unapproved readiness blockers."""

    status_code = status.HTTP_409_CONFLICT
    error_code = "CLOSURE_READINESS_BLOCKED"


def _error_body(code: str, message: str, details: dict | list | None = None) -> dict:
    return {
        "error": {
            "code": code,
            "message": message,
            "details": details,
            "request_id": request_id_ctx.get(),
        }
    }


def register_exception_handlers(app: FastAPI) -> None:
    """Attach consistent JSON exception handlers to the FastAPI app."""

    @app.exception_handler(NexusError)
    async def handle_nexus_error(_: Request, exc: NexusError) -> JSONResponse:
        headers: dict[str, str] = {}
        if isinstance(exc, RateLimitExceededError):
            headers["Retry-After"] = str(exc.retry_after_seconds)
        return JSONResponse(
            status_code=exc.status_code,
            content=_error_body(exc.error_code, exc.message, exc.details),
            headers=headers,
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content=_error_body("VALIDATION_ERROR", "Request validation failed", jsonable_encoder(exc.errors())),
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_exception(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=_error_body(f"HTTP_{exc.status_code}", str(exc.detail)),
            headers=dict(exc.headers or {}),
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        logger.exception(
            "Unhandled server error",
            extra={
                "extra_fields": {
                    "method": request.method,
                    "path": request.url.path,
                    "exception_type": type(exc).__name__,
                }
            },
        )
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=_error_body("INTERNAL_ERROR", "An unexpected internal error occurred"),
        )
