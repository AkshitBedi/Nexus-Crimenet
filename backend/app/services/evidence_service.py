"""Evidence intelligence, entity-resolution review, and experimental ML orchestration."""

from datetime import datetime
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.exceptions import NotFoundError
from app.domain.enums import AuditDecision, ResolutionCandidateStatus
from app.domain.evidence_intelligence import evaluate_evidence_between_entities
from app.domain.experimental_ml import run_experimental_ml_evaluation
from app.domain.graph_builder import build_temporal_graph
from app.domain.graph_projection import build_analytical_projection
from app.models import EntityResolutionCandidate
from app.models.case import Case
from app.models.user import User
from app.repositories.case_repo import CaseRepository
from app.repositories.ingestion_repo import IngestionRepository
from app.repositories.investigation_repo import EntityRepository
from app.schemas.milestone4 import (
    CalibrationBinSchema,
    EvidenceEvaluationResponse,
    ExperimentalMLEvaluationResponse,
    FeatureContributionSchema,
    FeatureImportanceSchema,
)
from app.services.audit_service import AuditService
from app.services.graph_service import BadGraphQueryError, GraphIntelligenceService


class EvidenceIntelligenceService:
    """Service layer for evidence evaluation, resolution candidate review, and experimental ML."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.entity_repo = EntityRepository(db)
        self.ingestion_repo = IngestionRepository(db)
        self.graph_service = GraphIntelligenceService(db)
        self.audit = AuditService(db)

    def evaluate_entities(
        self,
        *,
        case: Case,
        source_entity_id: UUID,
        target_entity_id: UUID,
        max_hops: int = 4,
        max_paths: int = 5,
        start_at: datetime | None = None,
        end_at: datetime | None = None,
    ) -> EvidenceEvaluationResponse:
        if source_entity_id == target_entity_id:
            raise BadGraphQueryError("source_entity_id and target_entity_id must differ")
        if start_at and end_at and start_at > end_at:
            raise BadGraphQueryError("start_at must be earlier than or equal to end_at")

        src_ent = self.entity_repo.get_by_id_in_case(case.id, source_entity_id)
        if src_ent is None:
            raise NotFoundError(
                f"Source entity '{source_entity_id}' not found in case '{case.case_code}'",
                details={"case_code": case.case_code, "entity_id": str(source_entity_id)},
            )
        tgt_ent = self.entity_repo.get_by_id_in_case(case.id, target_entity_id)
        if tgt_ent is None:
            raise NotFoundError(
                f"Target entity '{target_entity_id}' not found in case '{case.case_code}'",
                details={"case_code": case.case_code, "entity_id": str(target_entity_id)},
            )

        nodes, observations = self.graph_service._load_domain_inputs(
            case,
            start_at=start_at,
            end_at=end_at,
        )
        snapshot = build_temporal_graph(
            nodes,
            observations,
            start_at=start_at,
            end_at=end_at,
            include_isolated=False,
        )
        proj = build_analytical_projection(snapshot.multi_graph)

        res = evaluate_evidence_between_entities(
            snapshot,
            proj,
            source_entity_id=str(source_entity_id),
            target_entity_id=str(target_entity_id),
            source_label=src_ent.display_label,
            target_label=tgt_ent.display_label,
            max_hops=max_hops,
            max_paths=max_paths,
            reference_time=end_at,
        )

        # Reuse graph_service path schema formatter via discover_hidden_links or direct mapping
        hidden_resp = self.graph_service.discover_hidden_links(
            case=case,
            source_entity_id=source_entity_id,
            target_entity_id=target_entity_id,
            max_hops=max_hops,
            max_paths=max_paths,
            start_at=start_at,
            end_at=end_at,
        )

        from app.schemas.graph import SignalItemSchema

        return EvidenceEvaluationResponse(
            case_code=case.case_code,
            source_entity_id=source_entity_id,
            target_entity_id=target_entity_id,
            source_label=res.source_label,
            target_label=res.target_label,
            connected=res.connected,
            ranking_score=res.ranking_score,
            restraint_applied=res.restraint_applied,
            restraint_status=res.restraint_status,
            assessment_summary=res.assessment_summary,
            best_path=hidden_resp.paths[0] if hidden_resp.paths else None,
            candidate_paths=hidden_resp.paths,
            supporting_signals=[
                SignalItemSchema(
                    code=s.code,
                    summary=s.summary,
                    detail=s.detail,
                    evidence_codes=list(s.evidence_codes),
                )
                for s in res.supporting_signals
            ],
            contradictory_signals=[
                SignalItemSchema(
                    code=c.code,
                    summary=c.summary,
                    detail=c.detail,
                    evidence_codes=list(c.evidence_codes),
                )
                for c in res.contradictory_signals
            ],
            evidence_references=res.evidence_references,
            feature_contributions=[
                FeatureContributionSchema(
                    feature=fc.feature,
                    raw_value=fc.raw_value,
                    weight=fc.weight,
                    contribution=fc.contribution,
                    description=fc.description,
                )
                for fc in res.feature_contributions
            ],
            independent_source_count=res.independent_source_count,
            repeated_source_deduplicated_count=res.repeated_source_deduplicated_count,
            analytical_limitations=res.analytical_limitations,
        )

    def run_experimental_ml(
        self,
        *,
        n_samples: int = 600,
        seed: int = 42,
    ) -> ExperimentalMLEvaluationResponse:
        ev = run_experimental_ml_evaluation(n_samples=n_samples, seed=seed)
        return ExperimentalMLEvaluationResponse(
            status=ev.status,
            model_name=ev.model_name,
            random_seed=ev.random_seed,
            total_samples=ev.total_samples,
            train_samples=ev.train_samples,
            test_samples=ev.test_samples,
            positive_rate_test=ev.positive_rate_test,
            accuracy=ev.accuracy,
            precision=ev.precision,
            recall=ev.recall,
            f1=ev.f1,
            roc_auc=ev.roc_auc,
            brier_score=ev.brier_score,
            calibration_bins=[
                CalibrationBinSchema(
                    mean_predicted_probability=b.mean_predicted_probability,
                    fraction_of_positives=b.fraction_of_positives,
                )
                for b in ev.calibration_bins
            ],
            feature_importances=[
                FeatureImportanceSchema(
                    feature=fi.feature,
                    standardized_coefficient=fi.standardized_coefficient,
                )
                for fi in ev.feature_importances
            ],
            label_assumptions=ev.label_assumptions,
            disclaimer=ev.disclaimer,
        )

    def list_resolution_candidates(
        self,
        *,
        case: Case,
        status: ResolutionCandidateStatus | None = None,
    ) -> list[EntityResolutionCandidate]:
        return self.ingestion_repo.list_resolution_candidates(case.id, status=status)

    def review_resolution_candidate(
        self,
        *,
        case: Case,
        actor: User,
        candidate_id: UUID,
        new_status: ResolutionCandidateStatus,
    ) -> EntityResolutionCandidate:
        CaseRepository(self.db).lock_case_for_workflow(case.id)
        row = self.ingestion_repo.get_resolution_candidate_in_case(case.id, candidate_id)
        if row is None:
            raise NotFoundError(
                f"Resolution candidate '{candidate_id}' not found in case '{case.case_code}'",
                details={"case_code": case.case_code, "candidate_id": str(candidate_id)},
            )
        row.status = new_status
        row.reviewed_by = actor.id
        self.db.commit()
        self.db.refresh(row)

        self.audit.record_event(
            user_id=actor.id,
            case_id=case.id,
            case_code_requested=case.case_code,
            action="ENTITY_RESOLUTION_REVIEW",
            resource=f"/api/v1/cases/{case.case_code}/entity-resolution/candidates/{candidate_id}",
            query_summary=f"Reviewed resolution candidate {candidate_id}: status={new_status.value}",
            decision=AuditDecision.AUTHORIZED,
            decision_reason="Human review of candidate entity match recorded (no auto-merge)",
        )
        return row
