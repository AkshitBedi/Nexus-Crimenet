"""Protected case-scoped investigation report generation, retrieval, and export endpoints."""

from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.api.deps import require_case_access
from app.db.session import get_db
from app.domain.permissions import Permission
from app.schemas.reports import (
    InvestigationReportGenerateRequest,
    InvestigationReportRead,
    InvestigationReportSummary,
)
from app.services.authorization_service import CaseAccessContext
from app.services.report_service import ReportService

router = APIRouter(prefix="/cases/{case_code}/reports", tags=["investigation-reports"])


@router.post("", response_model=InvestigationReportRead, status_code=status.HTTP_201_CREATED)
def generate_case_report(
    payload: InvestigationReportGenerateRequest | None = None,
    ctx: CaseAccessContext = Depends(
        require_case_access(Permission.CASE_REPORT_GENERATE, action="REPORT_GENERATE_ACCESS")
    ),
    db: Session = Depends(get_db),
) -> InvestigationReportRead:
    """Generate and persist an immutable frozen investigation report snapshot for an authorized case."""
    req = payload or InvestigationReportGenerateRequest()
    service = ReportService(db)
    return service.generate_report(case=ctx.case, actor=ctx.user, payload=req)


@router.get("", response_model=list[InvestigationReportSummary])
def list_case_reports(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    ctx: CaseAccessContext = Depends(
        require_case_access(Permission.CASE_REPORT_READ, action="REPORT_LIST")
    ),
    db: Session = Depends(get_db),
) -> list[InvestigationReportSummary]:
    """List persisted frozen report snapshots for the authorized case."""
    service = ReportService(db)
    return service.list_reports(case=ctx.case, limit=limit, offset=offset)


@router.get("/{report_id}", response_model=InvestigationReportRead)
def get_case_report(
    report_id: UUID,
    ctx: CaseAccessContext = Depends(
        require_case_access(Permission.CASE_REPORT_READ, action="REPORT_READ")
    ),
    db: Session = Depends(get_db),
) -> InvestigationReportRead:
    """Retrieve a single persisted frozen investigation report snapshot by UUID within the case."""
    service = ReportService(db)
    return service.get_report(case=ctx.case, actor=ctx.user, report_id=report_id)


@router.get("/{report_id}/export/pdf")
def export_case_report_pdf(
    report_id: UUID,
    ctx: CaseAccessContext = Depends(
        require_case_access(Permission.CASE_REPORT_READ, action="REPORT_EXPORT_PDF_ACCESS")
    ),
    db: Session = Depends(get_db),
) -> Response:
    """Render and stream a bounded PDF report from the frozen persisted snapshot."""
    service = ReportService(db)
    pdf_bytes, filename, _report = service.export_report_pdf(
        case=ctx.case,
        actor=ctx.user,
        report_id=report_id,
    )
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/{report_id}/export/json")
def export_case_report_json(
    report_id: UUID,
    ctx: CaseAccessContext = Depends(
        require_case_access(Permission.CASE_REPORT_READ, action="REPORT_EXPORT_JSON_ACCESS")
    ),
    db: Session = Depends(get_db),
) -> Response:
    """Export the frozen versioned report document as downloadable application/json."""
    service = ReportService(db)
    json_bytes, filename, _report = service.export_report_json(
        case=ctx.case,
        actor=ctx.user,
        report_id=report_id,
    )
    return Response(
        content=json_bytes,
        media_type="application/json",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )
