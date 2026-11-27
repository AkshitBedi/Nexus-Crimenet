"""Case-scoped ingestion, entity resolution, evidence intelligence, experimental ML, and provenance routes."""

from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import require_case_access
from app.db.session import get_db
from app.domain.enums import ResolutionCandidateStatus
from app.domain.experimental_ml import ExperimentalMLUnavailableError
from app.domain.permissions import Permission
from app.schemas.milestone4 import (
    EntityResolutionCandidateRead,
    EntityResolutionReviewRequest,
    EvidenceEvaluationResponse,
    EvidenceVerificationResponse,
    ExperimentalMLEvaluationResponse,
    IngestionBatchRequest,
    IngestionBatchResponse,
    VerifyEvidenceRequest,
)
from app.services.authorization_service import CaseAccessContext
from app.services.evidence_service import EvidenceIntelligenceService
from app.services.ingestion_service import IngestionService
from app.services.provenance_service import ProvenanceService

router = APIRouter(prefix="/cases/{case_code}", tags=["ingestion-evidence-provenance"])


@router.post(
    "/ingestion/records",
    response_model=IngestionBatchResponse,
    status_code=status.HTTP_201_CREATED,
)
def ingest_synthetic_records(
    payload: IngestionBatchRequest,
    ctx: CaseAccessContext = Depends(
        require_case_access(Permission.CASE_INGEST_SYNTHETIC, action="SYNTHETIC_INGESTION")
    ),
    db: Session = Depends(get_db),
) -> IngestionBatchResponse:
    """Ingest synthetic FIR/CDR/UPI/ANPR records with normalization, resolution, and provenance."""
    service = IngestionService(db)
    return service.ingest_batch(case=ctx.case, actor=ctx.user, payload=payload)


@router.get("/entity-resolution/candidates", response_model=list[EntityResolutionCandidateRead])
def list_entity_resolution_candidates(
    status_filter: ResolutionCandidateStatus | None = Query(default=None, alias="status"),
    ctx: CaseAccessContext = Depends(
        require_case_access(Permission.CASE_ENTITY_READ, action="ENTITY_RESOLUTION_LIST")
    ),
    db: Session = Depends(get_db),
) -> list[EntityResolutionCandidateRead]:
    """List candidate entity resolution matches pending investigator review."""
    service = EvidenceIntelligenceService(db)
    rows = service.list_resolution_candidates(case=ctx.case, status=status_filter)
    return [EntityResolutionCandidateRead.model_validate(r) for r in rows]


@router.patch(
    "/entity-resolution/candidates/{candidate_id}",
    response_model=EntityResolutionCandidateRead,
)
def review_entity_resolution_candidate(
    candidate_id: UUID,
    payload: EntityResolutionReviewRequest,
    ctx: CaseAccessContext = Depends(
        require_case_access(Permission.CASE_REVIEW, action="ENTITY_RESOLUTION_REVIEW")
    ),
    db: Session = Depends(get_db),
) -> EntityResolutionCandidateRead:
    """Record human review decision for a candidate entity match (never auto-merges)."""
    service = EvidenceIntelligenceService(db)
    updated = service.review_resolution_candidate(
        case=ctx.case,
        actor=ctx.user,
        candidate_id=candidate_id,
        new_status=payload.status,
    )
    return EntityResolutionCandidateRead.model_validate(updated)


@router.get("/analysis/evidence-evaluation", response_model=EvidenceEvaluationResponse)
def evaluate_evidence(
    source_entity_id: UUID = Query(...),
    target_entity_id: UUID = Query(...),
    max_hops: int = Query(default=4, ge=1, le=6),
    max_paths: int = Query(default=5, ge=1, le=10),
    start_at: datetime | None = Query(default=None),
    end_at: datetime | None = Query(default=None),
    ctx: CaseAccessContext = Depends(
        require_case_access(Permission.CASE_ANALYSIS_RUN, action="EVIDENCE_EVALUATION")
    ),
    db: Session = Depends(get_db),
) -> EvidenceEvaluationResponse:
    """Evaluate supporting/contradictory signals and restraint policy between two case entities."""
    service = EvidenceIntelligenceService(db)
    return service.evaluate_entities(
        case=ctx.case,
        source_entity_id=source_entity_id,
        target_entity_id=target_entity_id,
        max_hops=max_hops,
        max_paths=max_paths,
        start_at=start_at,
        end_at=end_at,
    )


@router.get("/analysis/experimental-ml", response_model=ExperimentalMLEvaluationResponse)
def get_experimental_ml_evaluation(
    n_samples: int = Query(default=600, ge=100, le=5000),
    seed: int = Query(default=42, ge=0, le=100000),
    _ctx: CaseAccessContext = Depends(
        require_case_access(Permission.CASE_ANALYSIS_RUN, action="EXPERIMENTAL_ML_EVAL")
    ),
    db: Session = Depends(get_db),
) -> ExperimentalMLEvaluationResponse:
    """Run reproducible synthetic Logistic Regression benchmark (isolated from live scoring)."""
    service = EvidenceIntelligenceService(db)
    try:
        return service.run_experimental_ml(n_samples=n_samples, seed=seed)
    except ExperimentalMLUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
            detail=str(exc),
        ) from exc


@router.post("/evidence/{evidence_code}/verify", response_model=EvidenceVerificationResponse)
def verify_evidence_provenance(
    evidence_code: str,
    payload: VerifyEvidenceRequest | None = None,
    ctx: CaseAccessContext = Depends(
        require_case_access(Permission.CASE_EVIDENCE_VERIFY, action="PROVENANCE_VERIFY")
    ),
    db: Session = Depends(get_db),
) -> EvidenceVerificationResponse:
    """Recompute SHA-256 payload digest and verify PostgreSQL hash-chain linkage."""
    req = payload or VerifyEvidenceRequest()
    service = ProvenanceService(db)
    return service.verify_evidence_in_case(
        case=ctx.case,
        actor=ctx.user,
        evidence_code=evidence_code,
        simulate_tamper=req.simulate_tamper,
        verify_full_chain=req.verify_full_chain,
    )
