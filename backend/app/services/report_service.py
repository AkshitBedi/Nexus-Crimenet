"""Service layer orchestrating case-scoped report generation, frozen snapshots, and exports."""

from __future__ import annotations

import hmac
import re
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import UUID, uuid4

from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.core.exceptions import NotFoundError, ReportIntegrityError
from app.domain.enums import AuditDecision, EntityType, ResolutionCandidateStatus
from app.domain.pdf_renderer import render_investigation_report_pdf
from app.domain.provenance import (
    ChainBlockInput,
    canonical_report_snapshot_sha256,
    hash_canonical_payload,
    verify_provenance_chain,
)
from app.models.base import utc_now
from app.models.case import Case
from app.models.report import InvestigationReport
from app.models.user import User
from app.repositories.provenance_repo import ProvenanceRepository
from app.repositories.report_repo import ReportRepository
from app.schemas.case import CaseRead
from app.schemas.graph import GraphNodeMetricsSchema
from app.schemas.milestone4 import ChainIssueSchema
from app.schemas.reports import (
    REPORT_SCHEMA_VERSION,
    InvestigationReportDocument,
    InvestigationReportGenerateRequest,
    InvestigationReportRead,
    InvestigationReportSummary,
    ReportActorSchema,
    ReportAggregatedRelationshipSchema,
    ReportEntityIntelligenceSchema,
    ReportEntityItemSchema,
    ReportEvidenceAssessmentSchema,
    ReportEvidenceItemSchema,
    ReportExecutiveSummarySchema,
    ReportLimitationsSchema,
    ReportMetadataSchema,
    ReportNetworkAnalysisSchema,
    ReportObservedRelationshipSchema,
    ReportPairwiseEvaluationSchema,
    ReportPathFindingSchema,
    ReportProvenanceSummarySchema,
    ReportRelationshipIntelligenceSchema,
    ReportResolutionCandidateSchema,
    ReportTemporalAnalysisSchema,
)
from app.services.audit_service import AuditService
from app.services.evidence_service import EvidenceIntelligenceService
from app.services.graph_service import (
    AGGREGATION_METHODOLOGY,
    PATH_METHODOLOGY,
    BadGraphQueryError,
    GraphIntelligenceService,
)

MAX_REPORT_ENTITIES = 500
MAX_REPORT_OBSERVED_RELS = 500
MAX_REPORT_AGG_RELS = 300
MAX_REPORT_EVIDENCE = 300
MAX_REPORT_CANDIDATES = 200

_SYNTHETIC_DISCLAIMER = (
    "SYNTHETIC DEMONSTRATION DATA ONLY: All entities, identifiers, communications, financial transfers, "
    "ANPR sightings, and investigative findings in this report originate strictly from persisted synthetic "
    "case records in Nexus-CrimeNet 2.0. Analytical metrics prioritize investigative review leads and NEVER "
    "establish guilt, criminal liability, or legal probable cause."
)
_SCORING_RESTRAINT_NOTICE = (
    "Structural centrality scores (PageRank, betweenness, articulation/bridge flags) and multi-hop path "
    "rankings are deterministic analytical prioritization signals over observed case relationships. They are "
    "NOT probabilities of criminality, guilt, or culpability."
)
_CONTINUITY_DISCLAIMER = (
    "TEMPORAL CONTINUITY HYPOTHESES ONLY: Jaccard neighborhood similarity compares retired vs. newly observed "
    "entities strictly as exploratory hypotheses for human verification. NEVER interpret or present a continuity "
    "candidate as a confirmed identity match or alias."
)
_EVIDENCE_EVAL_METHODOLOGY = (
    "Deterministic pairwise evidence evaluation combining path connectivity, independent source-record "
    "corroboration (deduplicated by source_record_id), temporal alignment, contradictory signal detection, "
    "and explicit analytical restraint flags."
)
_SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9_.-]+")


def _safe_download_filename(case_code: str, report_code: str, ext: str) -> str:
    clean_case = _SAFE_FILENAME_RE.sub("_", case_code).strip("._") or "case"
    clean_report = _SAFE_FILENAME_RE.sub("_", report_code).strip("._") or "report"
    return f"{clean_case}_{clean_report}.{ext}"


def _norm_dt(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


class ReportService:
    """Builds frozen case-scoped reports and generates bounded JSON/PDF exports."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.repo = ReportRepository(db)
        self.prov_repo = ProvenanceRepository(db)
        self.graph_service = GraphIntelligenceService(db)
        self.evidence_service = EvidenceIntelligenceService(db)
        self.audit = AuditService(db)

    def generate_report(
        self,
        *,
        case: Case,
        actor: User,
        payload: InvestigationReportGenerateRequest,
    ) -> InvestigationReportRead:
        """Compile a bounded snapshot from persisted case data, verify provenance, persist, and audit."""
        report_id = uuid4()
        generated_at = utc_now()
        report_code = f"RPT-{generated_at.strftime('%Y%m%d')}-{report_id.hex[:6].upper()}"

        try:
            self._validate_request_options(case=case, payload=payload)
            counts = self.repo.count_case_records(case.id)

            entities = self.repo.list_bounded_entities(case.id, limit=MAX_REPORT_ENTITIES)
            entity_map = {e.id: e for e in entities}

            evidence_pairs = self.repo.list_bounded_evidence_with_blocks(
                case.id,
                limit=MAX_REPORT_EVIDENCE,
            )
            candidates = self.repo.list_case_resolution_candidates(
                case.id,
                limit=MAX_REPORT_CANDIDATES,
            )

            # Reuse graph intelligence service (single bulk observation load)
            graph_resp = self.graph_service.get_temporal_graph(
                case=case,
                include_isolated=True,
            )

            # Map entity_id -> evidence codes & evidence_id -> related entities cleanly
            ev_codes_by_entity: dict[UUID, set[str]] = defaultdict(set)
            entities_by_evidence: dict[UUID, list[str]] = defaultdict(list)
            rel_count_by_evidence: dict[UUID, int] = defaultdict(int)

            for obs in graph_resp.observations:
                ev_codes_by_entity[obs.source_entity_id].add(obs.evidence_code)
                ev_codes_by_entity[obs.target_entity_id].add(obs.evidence_code)
                rel_count_by_evidence[obs.evidence_id] += 1
                src_lbl = entity_map[obs.source_entity_id].display_label if obs.source_entity_id in entity_map else str(obs.source_entity_id)
                tgt_lbl = entity_map[obs.target_entity_id].display_label if obs.target_entity_id in entity_map else str(obs.target_entity_id)
                if src_lbl not in entities_by_evidence[obs.evidence_id]:
                    entities_by_evidence[obs.evidence_id].append(src_lbl)
                if tgt_lbl not in entities_by_evidence[obs.evidence_id]:
                    entities_by_evidence[obs.evidence_id].append(tgt_lbl)

            candidate_count_by_entity: dict[UUID, int] = defaultdict(int)
            pending_candidates_by_entity: dict[UUID, int] = defaultdict(int)
            pending_resolution_count = 0
            for cand in candidates:
                candidate_count_by_entity[cand.source_entity_id] += 1
                candidate_count_by_entity[cand.candidate_entity_id] += 1
                if cand.status == ResolutionCandidateStatus.PENDING_REVIEW:
                    pending_resolution_count += 1
                    pending_candidates_by_entity[cand.source_entity_id] += 1
                    pending_candidates_by_entity[cand.candidate_entity_id] += 1

            # C. Entity intelligence
            entity_items: list[ReportEntityItemSchema] = []
            for ent in entities:
                c_cnt = candidate_count_by_entity.get(ent.id, 0)
                p_cnt = pending_candidates_by_entity.get(ent.id, 0)
                if p_cnt > 0:
                    res_status = f"UNRESOLVED ({p_cnt} pending candidate match{'es' if p_cnt != 1 else ''})"
                elif c_cnt > 0:
                    res_status = f"HUMAN_REVIEWED ({c_cnt} candidate{'s' if c_cnt != 1 else ''})"
                else:
                    res_status = "NO_CANDIDATE_MATCHES"
                entity_items.append(
                    ReportEntityItemSchema(
                        entity_id=ent.id,
                        entity_type=ent.entity_type,
                        canonical_key=ent.canonical_key,
                        display_label=ent.display_label,
                        attributes=dict(ent.attributes or {}),
                        first_seen_at=_norm_dt(ent.first_seen_at),
                        last_seen_at=_norm_dt(ent.last_seen_at),
                        evidence_codes=sorted(ev_codes_by_entity.get(ent.id, set())),
                        resolution_status=res_status,
                        resolution_candidate_count=c_cnt,
                    )
                )

            res_cand_schemas = [
                ReportResolutionCandidateSchema(
                    candidate_id=cand.id,
                    source_entity_id=cand.source_entity_id,
                    source_entity_label=(
                        entity_map[cand.source_entity_id].display_label
                        if cand.source_entity_id in entity_map
                        else str(cand.source_entity_id)
                    ),
                    candidate_entity_id=cand.candidate_entity_id,
                    candidate_entity_label=(
                        entity_map[cand.candidate_entity_id].display_label
                        if cand.candidate_entity_id in entity_map
                        else str(cand.candidate_entity_id)
                    ),
                    entity_type=cand.entity_type,
                    similarity_score=float(cand.similarity_score),
                    status=cand.status,
                    explanation=cand.explanation,
                )
                for cand in candidates
            ]

            entity_section = ReportEntityIntelligenceSchema(
                total_count=counts["entities"],
                included_count=len(entity_items),
                truncated=counts["entities"] > len(entity_items),
                items=entity_items,
                resolution_candidates=res_cand_schemas,
            )

            # D. Relationship intelligence (explicitly separating observed vs. aggregated)
            label_lookup: dict[UUID, str] = {n.entity_id: n.display_label for n in graph_resp.nodes}
            for ent in entities:
                label_lookup.setdefault(ent.id, ent.display_label)

            observed_rels = [
                ReportObservedRelationshipSchema(
                    observation_id=obs.observation_id,
                    source_entity_id=obs.source_entity_id,
                    source_label=label_lookup.get(obs.source_entity_id, str(obs.source_entity_id)),
                    target_entity_id=obs.target_entity_id,
                    target_label=label_lookup.get(obs.target_entity_id, str(obs.target_entity_id)),
                    relation_type=obs.relation_type,
                    direction="DIRECTED",
                    label=obs.label,
                    weight=float(obs.weight),
                    occurred_at=_norm_dt(obs.occurred_at) or generated_at,
                    evidence_code=obs.evidence_code,
                    source_type=obs.source_type,
                    source_agency=obs.source_agency,
                )
                for obs in graph_resp.observations[:MAX_REPORT_OBSERVED_RELS]
            ]

            aggregated_rels = [
                ReportAggregatedRelationshipSchema(
                    source_entity_id=edge.source_entity_id,
                    source_label=label_lookup.get(edge.source_entity_id, str(edge.source_entity_id)),
                    target_entity_id=edge.target_entity_id,
                    target_label=label_lookup.get(edge.target_entity_id, str(edge.target_entity_id)),
                    observation_count=edge.observation_count,
                    distinct_evidence_count=edge.distinct_evidence_count,
                    distinct_source_count=edge.distinct_source_count,
                    aggregated_weight=float(edge.aggregated_weight),
                    relation_types=list(edge.relation_types),
                    evidence_codes=list(edge.evidence_codes),
                    earliest_at=_norm_dt(edge.earliest_at) or generated_at,
                    latest_at=_norm_dt(edge.latest_at) or generated_at,
                )
                for edge in graph_resp.aggregated_edges[:MAX_REPORT_AGG_RELS]
            ]

            relationship_section = ReportRelationshipIntelligenceSchema(
                observed_total_count=len(graph_resp.observations),
                observed_included_count=len(observed_rels),
                observed_truncated=len(graph_resp.observations) > len(observed_rels),
                observed_relationships=observed_rels,
                aggregated_total_count=len(graph_resp.aggregated_edges),
                aggregated_included_count=len(aggregated_rels),
                aggregated_truncated=len(graph_resp.aggregated_edges) > len(aggregated_rels),
                analytical_aggregated_relationships=aggregated_rels,
                distinction_note=(
                    "Observed relationships are individual dated records directly backed by a single evidence artifact. "
                    "Analytical aggregated relationships summarize parallel directed observations between two entities "
                    "using source-deduplicated bounded noisy-OR projection and MUST NOT be treated as new evidence."
                ),
            )

            # E. Network analysis & optional/auto hidden-link paths
            sorted_nodes: list[GraphNodeMetricsSchema] = sorted(
                graph_resp.nodes,
                key=lambda n: (-n.pagerank, -n.betweenness_centrality, n.display_label),
            )
            bridge_labels = [n.display_label for n in sorted_nodes if n.is_bridge]

            hidden_findings, pairwise_eval, analyzed_pair_label = self._compute_network_findings(
                case=case,
                sorted_nodes=sorted_nodes,
                payload=payload,
            )

            network_section = ReportNetworkAnalysisSchema(
                methodology_note=f"{AGGREGATION_METHODOLOGY} {PATH_METHODOLOGY}",
                scoring_restraint_notice=_SCORING_RESTRAINT_NOTICE,
                global_metrics={
                    "node_count": graph_resp.node_count,
                    "observation_count": graph_resp.observation_count,
                    "projected_edge_count": graph_resp.projected_edge_count,
                    "community_count": graph_resp.community_count,
                    "network_density": round(float(graph_resp.network_density), 6),
                    "connected_component_count": graph_resp.connected_component_count,
                    "average_degree": round(float(graph_resp.average_degree), 6),
                },
                top_entities=sorted_nodes[:25],
                bridge_nodes=bridge_labels,
                analyzed_pair_label=analyzed_pair_label,
                hidden_link_findings=hidden_findings,
                evidence_evaluation_highlights=pairwise_eval,
            )

            # F. Evidence assessment + read-only whole-chain provenance verification
            prov_summary, per_evidence_status = self._evaluate_case_provenance(
                case=case,
                evidence_pairs=evidence_pairs,
            )

            evidence_items: list[ReportEvidenceItemSchema] = []
            for ev, blk in evidence_pairs:
                evidence_items.append(
                    ReportEvidenceItemSchema(
                        evidence_id=ev.id,
                        evidence_code=ev.evidence_code,
                        source_type=ev.source_type,
                        source_agency=ev.source_agency,
                        occurred_at=_norm_dt(ev.occurred_at) or generated_at,
                        ingested_at=_norm_dt(ev.ingested_at) or generated_at,
                        canonical_sha256=ev.canonical_sha256,
                        related_entity_labels=sorted(entities_by_evidence.get(ev.id, [])),
                        related_relationship_count=rel_count_by_evidence.get(ev.id, 0),
                        provenance_block_index=blk.block_index if blk is not None else None,
                        provenance_block_hash=blk.block_hash if blk is not None else None,
                        provenance_status=per_evidence_status.get(ev.evidence_code, "UNAVAILABLE"),
                    )
                )

            evidence_section = ReportEvidenceAssessmentSchema(
                total_count=counts["evidence"],
                included_count=len(evidence_items),
                truncated=counts["evidence"] > len(evidence_items),
                evaluation_methodology=_EVIDENCE_EVAL_METHODOLOGY,
                evidence_items=evidence_items,
                provenance_verification=prov_summary,
            )

            # G. Temporal analysis
            temporal_section = self._compute_temporal_section(
                case=case,
                observations=graph_resp.observations,
                label_lookup=label_lookup,
                payload=payload,
            )

            # H. Limitations & analyst notes + B. Executive summary
            limitations_section = self._build_limitations_section(
                case=case,
                counts=counts,
                entity_section=entity_section,
                relationship_section=relationship_section,
                evidence_section=evidence_section,
                pairwise_eval=pairwise_eval,
                pending_resolution_count=pending_resolution_count,
                analyst_notes=payload.analyst_notes,
            )
            exec_summary = self._build_executive_summary(
                case=case,
                counts=counts,
                graph_resp=graph_resp,
                bridge_labels=bridge_labels,
                pending_resolution_count=pending_resolution_count,
                prov_summary=prov_summary,
                hidden_findings=hidden_findings,
                temporal_section=temporal_section,
                limitations=limitations_section,
            )

            # Assemble document and freeze immutable snapshot
            case_read = CaseRead.model_validate(case)
            cleaned_notes = payload.analyst_notes.strip() if payload.analyst_notes else None
            limitations_section.analyst_notes = cleaned_notes

            def _build_orm_report(next_version: int) -> InvestigationReport:
                # Build draft doc without snapshot_sha256, hash canonical document dict, then stamp sha256
                placeholder_sha = "0" * 64
                metadata = ReportMetadataSchema(
                    report_id=report_id,
                    report_code=report_code,
                    report_schema_version=REPORT_SCHEMA_VERSION,
                    report_version=next_version,
                    case_code=case.case_code,
                    case_title=case.title,
                    case_status=case.status,
                    case_description=case.description,
                    generated_at=generated_at,
                    generated_by=ReportActorSchema(
                        user_id=actor.id,
                        username=actor.username,
                        role=actor.role.value,
                    ),
                    is_synthetic_demo=case.is_synthetic_demo,
                    synthetic_disclaimer=_SYNTHETIC_DISCLAIMER,
                    snapshot_sha256=placeholder_sha,
                )
                doc = InvestigationReportDocument(
                    report_schema_version=REPORT_SCHEMA_VERSION,
                    metadata=metadata,
                    case_information=case_read,
                    executive_summary=exec_summary,
                    entity_intelligence=entity_section,
                    relationship_intelligence=relationship_section,
                    network_analysis=network_section,
                    evidence_assessment=evidence_section,
                    temporal_analysis=temporal_section,
                    limitations_and_notes=limitations_section,
                )
                doc_dict = doc.model_dump(mode="json")
                snapshot_sha = canonical_report_snapshot_sha256(doc_dict)
                doc_dict["metadata"]["snapshot_sha256"] = snapshot_sha

                return InvestigationReport(
                    id=report_id,
                    report_code=report_code,
                    case_id=case.id,
                    case_code=case.case_code,
                    report_schema_version=REPORT_SCHEMA_VERSION,
                    report_version=next_version,
                    generated_by_user_id=actor.id,
                    generated_by_username=actor.username,
                    generated_by_role=actor.role.value,
                    provenance_status=prov_summary.status,
                    snapshot_sha256=snapshot_sha,
                    snapshot_payload=doc_dict,
                    generated_at=generated_at,
                )

            saved = self.repo.create_versioned_report_concurrency_safe(
                case_id=case.id,
                builder=_build_orm_report,
            )
            self.db.commit()
            self.db.refresh(saved)

            self.audit.record_event(
                user_id=actor.id,
                case_id=case.id,
                case_code_requested=case.case_code,
                action="REPORT_GENERATE",
                resource=f"/api/v1/cases/{case.case_code}/reports",
                query_summary=(
                    f"Generated report '{saved.report_code}' (id={saved.id}, v{saved.report_version}, "
                    f"provenance={saved.provenance_status})"
                ),
                decision=AuditDecision.AUTHORIZED,
                decision_reason=f"Report {saved.report_code} snapshot generated and frozen cleanly",
            )

            return self._to_report_read(saved)

        except Exception as exc:
            self.db.rollback()
            self.audit.record_event(
                user_id=actor.id,
                case_id=case.id,
                case_code_requested=case.case_code,
                action="REPORT_GENERATE",
                resource=f"/api/v1/cases/{case.case_code}/reports",
                query_summary=f"Failed report generation attempt for case '{case.case_code}' (report_code={report_code})",
                decision=AuditDecision.DENIED,
                decision_reason=f"Report generation failed cleanly without evidence mutation: {type(exc).__name__}: {str(exc)[:250]}",
            )
            raise

    def list_reports(
        self,
        *,
        case: Case,
        limit: int = 50,
        offset: int = 0,
    ) -> list[InvestigationReportSummary]:
        rows = self.repo.list_by_case(case.id, limit=limit, offset=offset)
        summaries: list[InvestigationReportSummary] = []
        for row in rows:
            exec_sum = (row.snapshot_payload or {}).get("executive_summary", {})
            summaries.append(
                InvestigationReportSummary(
                    id=row.id,
                    report_code=row.report_code,
                    case_code=row.case_code,
                    report_schema_version=row.report_schema_version,
                    report_version=row.report_version,
                    generated_by_username=row.generated_by_username,
                    generated_by_role=row.generated_by_role,
                    provenance_status=row.provenance_status,
                    snapshot_sha256=row.snapshot_sha256,
                    generated_at=_norm_dt(row.generated_at) or row.generated_at,
                    entity_count=int(exec_sum.get("entity_count", 0)),
                    relationship_count=int(exec_sum.get("relationship_count", 0)),
                    evidence_count=int(exec_sum.get("evidence_count", 0)),
                )
            )
        return summaries

    def get_report(self, *, case: Case, actor: User, report_id: UUID) -> InvestigationReportRead:
        row = self.repo.get_by_id_in_case(case.id, report_id)
        if row is None:
            raise NotFoundError(
                f"Report '{report_id}' was not found in case '{case.case_code}'",
                details={"case_code": case.case_code, "report_id": str(report_id)},
            )
        return self._verify_and_read_report(
            row=row,
            case=case,
            actor=actor,
            action="REPORT_READ",
            resource=f"/api/v1/cases/{case.case_code}/reports/{report_id}",
        )

    def export_report_json(
        self,
        *,
        case: Case,
        actor: User,
        report_id: UUID,
    ) -> tuple[bytes, str, InvestigationReportRead]:
        row = self.repo.get_by_id_in_case(case.id, report_id)
        if row is None:
            raise NotFoundError(
                f"Report '{report_id}' was not found in case '{case.case_code}'",
                details={"case_code": case.case_code, "report_id": str(report_id)},
            )
        resource = f"/api/v1/cases/{case.case_code}/reports/{report_id}/export/json"
        report_read = self._verify_and_read_report(
            row=row,
            case=case,
            actor=actor,
            action="REPORT_EXPORT_JSON",
            resource=resource,
        )
        payload_bytes = report_read.document.model_dump_json(indent=2).encode("utf-8")
        filename = _safe_download_filename(case.case_code, report_read.report_code, "json")

        self.audit.record_event(
            user_id=actor.id,
            case_id=case.id,
            case_code_requested=case.case_code,
            action="REPORT_EXPORT_JSON",
            resource=resource,
            query_summary=f"Exported JSON report '{report_read.report_code}' (id={report_id}, bytes={len(payload_bytes)})",
            decision=AuditDecision.AUTHORIZED,
            decision_reason=f"Frozen JSON export generated for {report_read.report_code}",
        )
        return payload_bytes, filename, report_read

    def export_report_pdf(
        self,
        *,
        case: Case,
        actor: User,
        report_id: UUID,
    ) -> tuple[bytes, str, InvestigationReportRead]:
        row = self.repo.get_by_id_in_case(case.id, report_id)
        if row is None:
            raise NotFoundError(
                f"Report '{report_id}' was not found in case '{case.case_code}'",
                details={"case_code": case.case_code, "report_id": str(report_id)},
            )
        resource = f"/api/v1/cases/{case.case_code}/reports/{report_id}/export/pdf"
        report_read = self._verify_and_read_report(
            row=row,
            case=case,
            actor=actor,
            action="REPORT_EXPORT_PDF",
            resource=resource,
        )
        try:
            pdf_bytes = render_investigation_report_pdf(report_read.document)
        except Exception as exc:
            self.audit.record_event(
                user_id=actor.id,
                case_id=case.id,
                case_code_requested=case.case_code,
                action="REPORT_EXPORT_PDF",
                resource=resource,
                query_summary=f"PDF export failed for report '{report_read.report_code}' (id={report_id})",
                decision=AuditDecision.DENIED,
                decision_reason=f"PDF rendering error: {type(exc).__name__}: {str(exc)[:250]}",
            )
            raise

        filename = _safe_download_filename(case.case_code, report_read.report_code, "pdf")
        self.audit.record_event(
            user_id=actor.id,
            case_id=case.id,
            case_code_requested=case.case_code,
            action="REPORT_EXPORT_PDF",
            resource=resource,
            query_summary=f"Exported PDF report '{report_read.report_code}' (id={report_id}, bytes={len(pdf_bytes)})",
            decision=AuditDecision.AUTHORIZED,
            decision_reason=f"Bounded PDF export generated for {report_read.report_code}",
        )
        return pdf_bytes, filename, report_read

    def _verify_and_read_report(
        self,
        *,
        row: InvestigationReport,
        case: Case,
        actor: User,
        action: str,
        resource: str,
    ) -> InvestigationReportRead:
        """Verify canonical SHA-256 snapshot digest and ORM consistency before returning/exporting."""
        raw = row.snapshot_payload
        reason: str | None = None

        if not isinstance(raw, dict) or not isinstance(raw.get("metadata"), dict):
            reason = "Stored report snapshot payload is malformed or missing metadata section"
        else:
            meta = raw["metadata"]
            embedded_sha = str(meta.get("snapshot_sha256") or "")
            if not row.snapshot_sha256 or not hmac.compare_digest(embedded_sha, row.snapshot_sha256):
                reason = "Stored snapshot metadata SHA-256 does not match report snapshot_sha256 column"
            elif (
                meta.get("report_code") != row.report_code
                or meta.get("case_code") != case.case_code
                or meta.get("report_version") != row.report_version
            ):
                reason = "Stored snapshot metadata fields diverge from authoritative database report columns"
            else:
                recomputed = canonical_report_snapshot_sha256(raw)
                if not hmac.compare_digest(recomputed, row.snapshot_sha256):
                    reason = (
                        f"Recomputed canonical SHA-256 ({recomputed[:12]}...) does not match "
                        f"anchored digest ({row.snapshot_sha256[:12]}...)"
                    )

        if reason is None:
            try:
                return self._to_report_read(row)
            except ValidationError as exc:
                reason = f"Stored snapshot failed schema validation: {exc.error_count()} validation error(s)"

        self.audit.record_event(
            user_id=actor.id,
            case_id=case.id,
            case_code_requested=case.case_code,
            action=action,
            resource=resource,
            query_summary=f"Snapshot integrity check FAILED for report '{row.report_code}' (id={row.id})",
            decision=AuditDecision.DENIED,
            decision_reason=f"Report snapshot integrity verification failed: {reason}"[:500],
        )
        raise ReportIntegrityError(
            "Stored report snapshot failed SHA-256 integrity verification and cannot be served.",
            details={
                "case_code": case.case_code,
                "report_id": str(row.id),
                "report_code": row.report_code,
                "reason": reason,
            },
        )

    @staticmethod
    def _to_report_read(row: InvestigationReport) -> InvestigationReportRead:
        doc = InvestigationReportDocument.model_validate(row.snapshot_payload)
        return InvestigationReportRead(
            id=row.id,
            report_code=row.report_code,
            case_id=row.case_id,
            case_code=row.case_code,
            report_schema_version=row.report_schema_version,
            report_version=row.report_version,
            generated_by_username=row.generated_by_username,
            generated_by_role=row.generated_by_role,
            provenance_status=row.provenance_status,
            snapshot_sha256=row.snapshot_sha256,
            generated_at=_norm_dt(row.generated_at) or row.generated_at,
            document=doc,
        )

    def _validate_request_options(
        self,
        *,
        case: Case,
        payload: InvestigationReportGenerateRequest,
    ) -> None:
        if (payload.focus_source_entity_id is None) != (payload.focus_target_entity_id is None):
            raise BadGraphQueryError(
                "Both focus_source_entity_id and focus_target_entity_id must be provided together."
            )
        if (
            payload.focus_source_entity_id is not None
            and payload.focus_source_entity_id == payload.focus_target_entity_id
        ):
            raise BadGraphQueryError("focus_source_entity_id and focus_target_entity_id must differ.")

        temporal_fields = (
            payload.baseline_start,
            payload.baseline_end,
            payload.comparison_start,
            payload.comparison_end,
        )
        if any(f is not None for f in temporal_fields) and not all(f is not None for f in temporal_fields):
            raise BadGraphQueryError(
                "All four temporal window bounds (baseline_start/end and comparison_start/end) must be provided together."
            )
        if payload.baseline_start and payload.baseline_end and payload.baseline_start > payload.baseline_end:
            raise BadGraphQueryError("baseline_start must be earlier than or equal to baseline_end.")
        if payload.comparison_start and payload.comparison_end and payload.comparison_start > payload.comparison_end:
            raise BadGraphQueryError("comparison_start must be earlier than or equal to comparison_end.")

    def _compute_network_findings(
        self,
        *,
        case: Case,
        sorted_nodes: list[GraphNodeMetricsSchema],
        payload: InvestigationReportGenerateRequest,
    ) -> tuple[
        list[ReportPathFindingSchema],
        ReportPairwiseEvaluationSchema | None,
        str | None,
    ]:
        if not payload.include_hidden_paths or len(sorted_nodes) < 2:
            return [], None, None

        src_id = payload.focus_source_entity_id
        tgt_id = payload.focus_target_entity_id
        if src_id is None or tgt_id is None:
            person_nodes = [n for n in sorted_nodes if n.entity_type == EntityType.PERSON and n.total_degree > 0]
            candidates = person_nodes if len(person_nodes) >= 2 else [n for n in sorted_nodes if n.total_degree > 0]
            if len(candidates) < 2:
                return [], None, None
            src_id = candidates[0].entity_id
            tgt_id = candidates[-1].entity_id if candidates[-1].entity_id != src_id else candidates[1].entity_id

        hidden_resp = self.graph_service.discover_hidden_links(
            case=case,
            source_entity_id=src_id,
            target_entity_id=tgt_id,
            max_hops=payload.max_hops,
            max_paths=5,
        )
        ev_eval = self.evidence_service.evaluate_entities(
            case=case,
            source_entity_id=src_id,
            target_entity_id=tgt_id,
            max_hops=payload.max_hops,
            max_paths=5,
        )

        findings = [
            ReportPathFindingSchema(
                rank=p.rank,
                ranking_score=p.ranking_score,
                hop_count=p.hop_count,
                is_direct=p.is_direct,
                path_labels=p.path_labels,
                evidence_codes=sorted({obs.evidence_code for obs in p.observations}),
                independent_source_count=p.independent_source_count,
                repeated_source_deduplicated_count=p.repeated_source_deduplicated_count,
                score_breakdown=p.score_breakdown,
                supporting_signals=p.supporting_signals,
                contradictory_signals=p.contradictory_signals,
                analytical_limitations=p.analytical_limitations,
            )
            for p in hidden_resp.paths
        ]

        pairwise = ReportPairwiseEvaluationSchema(
            source_entity_id=ev_eval.source_entity_id,
            target_entity_id=ev_eval.target_entity_id,
            source_label=ev_eval.source_label,
            target_label=ev_eval.target_label,
            connected=ev_eval.connected,
            ranking_score=ev_eval.ranking_score,
            restraint_applied=ev_eval.restraint_applied,
            restraint_status=ev_eval.restraint_status,
            assessment_summary=ev_eval.assessment_summary,
            supporting_signals=ev_eval.supporting_signals,
            contradictory_signals=ev_eval.contradictory_signals,
            evidence_references=ev_eval.evidence_references,
            feature_contributions=ev_eval.feature_contributions,
            independent_source_count=ev_eval.independent_source_count,
            repeated_source_deduplicated_count=ev_eval.repeated_source_deduplicated_count,
            analytical_limitations=ev_eval.analytical_limitations,
        )
        return findings, pairwise, f"{ev_eval.source_label} <-> {ev_eval.target_label}"

    def _evaluate_case_provenance(
        self,
        *,
        case: Case,
        evidence_pairs: list[tuple],
    ) -> tuple[
        ReportProvenanceSummarySchema,
        dict[str, Literal["VERIFIED", "FAILED", "UNAVAILABLE"]],
    ]:
        if not evidence_pairs:
            return (
                ReportProvenanceSummarySchema(
                    status="UNAVAILABLE",
                    verified=False,
                    case_block_count=0,
                    total_chain_blocks_checked=0,
                    issue_count=0,
                    issues=[],
                    tamper_evident_notice=(
                        "Provenance verification UNAVAILABLE: no persisted evidence records or SHA-256 "
                        "provenance blocks exist in this case."
                    ),
                    honesty_note=(
                        "PostgreSQL-backed SHA-256 hash chain provides tamper-evident provenance; "
                        "not immutable storage and not distributed blockchain consensus."
                    ),
                ),
                {},
            )

        rows = self.prov_repo.list_chain_with_evidence()
        case_block_count = sum(1 for blk, _ev in rows if blk.case_id == case.id)

        chain_inputs: list[ChainBlockInput] = []
        for blk, ev in rows:
            chain_inputs.append(
                ChainBlockInput(
                    block_index=blk.block_index,
                    case_id=str(blk.case_id),
                    evidence_id=str(blk.evidence_id),
                    evidence_code=(ev.evidence_code if blk.case_id == case.id else "REDACTED_CROSS_CASE_BLOCK"),
                    record_hash=blk.record_hash,
                    prev_block_hash=blk.prev_block_hash,
                    block_hash=blk.block_hash,
                    anchored_at=blk.anchored_at,
                    evidence_canonical_sha256=ev.canonical_sha256,
                    raw_payload=dict(ev.raw_payload or {}),
                )
            )

        chain_res = verify_provenance_chain(chain_inputs)
        issues: list[ChainIssueSchema] = [
            ChainIssueSchema(
                block_index=i.block_index,
                evidence_code=i.evidence_code,
                issue_type=i.issue_type,
                detail=i.detail,
            )
            for i in chain_res.issues
        ]

        per_item_status: dict[str, Literal["VERIFIED", "FAILED", "UNAVAILABLE"]] = {}
        failing_codes = {i.evidence_code for i in chain_res.issues if i.evidence_code}

        for ev, blk in evidence_pairs:
            if blk is None:
                issues.append(
                    ChainIssueSchema(
                        block_index=None,
                        evidence_code=ev.evidence_code,
                        issue_type="MISSING_PROVENANCE_BLOCK",
                        detail=f"Evidence '{ev.evidence_code}' has no anchored SHA-256 provenance block.",
                    )
                )
                per_item_status[ev.evidence_code] = "FAILED"
            elif ev.evidence_code in failing_codes:
                per_item_status[ev.evidence_code] = "FAILED"
            elif hash_canonical_payload(dict(ev.raw_payload or {})) != blk.record_hash:
                issues.append(
                    ChainIssueSchema(
                        block_index=blk.block_index,
                        evidence_code=ev.evidence_code,
                        issue_type="PAYLOAD_DIGEST_MISMATCH",
                        detail=f"Evidence '{ev.evidence_code}' canonical digest differs from provenance block #{blk.block_index}.",
                    )
                )
                per_item_status[ev.evidence_code] = "FAILED"
            else:
                per_item_status[ev.evidence_code] = "VERIFIED" if chain_res.verified else "FAILED"

        overall_ok = (
            case_block_count > 0
            and chain_res.verified
            and len(issues) == 0
            and all(v == "VERIFIED" for v in per_item_status.values())
        )
        status_label: Literal["VERIFIED", "FAILED", "UNAVAILABLE"] = (
            "UNAVAILABLE"
            if case_block_count == 0 and len(issues) == 0
            else ("VERIFIED" if overall_ok else "FAILED")
        )
        notice = (
            f"SHA-256 hash chain verified across {chain_res.total_blocks_checked} chain block(s) "
            f"({case_block_count} in case '{case.case_code}')."
            if status_label == "VERIFIED"
            else f"Provenance integrity check detected {len(issues)} issue(s) across {case_block_count} case block(s)."
        )
        return (
            ReportProvenanceSummarySchema(
                status=status_label,
                verified=status_label == "VERIFIED",
                case_block_count=case_block_count,
                total_chain_blocks_checked=chain_res.total_blocks_checked,
                issue_count=len(issues),
                issues=issues,
                tamper_evident_notice=notice,
                honesty_note=(
                    "Verified read-only via PostgreSQL SHA-256 hash chain (tamper-evident provenance); "
                    "not immutable storage and not distributed blockchain consensus."
                ),
            ),
            per_item_status,
        )

    def _compute_temporal_section(
        self,
        *,
        case: Case,
        observations: list,
        label_lookup: dict[UUID, str],
        payload: InvestigationReportGenerateRequest,
    ) -> ReportTemporalAnalysisSchema:
        if not observations:
            return ReportTemporalAnalysisSchema(
                status="UNAVAILABLE",
                unavailable_reason="Case contains zero dated observations.",
                earliest_observation_at=None,
                latest_observation_at=None,
                baseline_start=None,
                baseline_end=None,
                comparison_start=None,
                comparison_end=None,
                baseline_node_count=0,
                baseline_observation_count=0,
                comparison_node_count=0,
                comparison_observation_count=0,
                observed_new_entities=[],
                observed_disappeared_entities=[],
                observed_frequency_changes=[],
                observed_centrality_changes=[],
                observed_community_changes=[],
                continuity_hypotheses=[],
                continuity_hypothesis_disclaimer=_CONTINUITY_DISCLAIMER,
                alerts=[],
            )

        timestamps = sorted(_norm_dt(o.occurred_at) for o in observations)
        earliest = timestamps[0]
        latest = timestamps[-1]

        if payload.baseline_start and payload.baseline_end and payload.comparison_start and payload.comparison_end:
            b_start = _norm_dt(payload.baseline_start)
            b_end = _norm_dt(payload.baseline_end)
            c_start = _norm_dt(payload.comparison_start)
            c_end = _norm_dt(payload.comparison_end)
        else:
            assert earliest is not None and latest is not None
            if latest <= earliest:
                return ReportTemporalAnalysisSchema(
                    status="UNAVAILABLE",
                    unavailable_reason="All persisted observations share a single timestamp; at least two distinct dates are required for window comparison.",
                    earliest_observation_at=earliest,
                    latest_observation_at=latest,
                    baseline_start=None,
                    baseline_end=None,
                    comparison_start=None,
                    comparison_end=None,
                    baseline_node_count=0,
                    baseline_observation_count=0,
                    comparison_node_count=0,
                    comparison_observation_count=0,
                    observed_new_entities=[],
                    observed_disappeared_entities=[],
                    observed_frequency_changes=[],
                    observed_centrality_changes=[],
                    observed_community_changes=[],
                    continuity_hypotheses=[],
                    continuity_hypothesis_disclaimer=_CONTINUITY_DISCLAIMER,
                    alerts=[],
                )
            midpoint = earliest + (latest - earliest) / 2
            b_start = earliest
            b_end = midpoint
            c_start = midpoint + timedelta(seconds=1)
            c_end = latest
            if c_start > c_end:
                c_start = midpoint

        assert b_start and b_end and c_start and c_end
        comp = self.graph_service.analyze_temporal_continuity(
            case=case,
            baseline_start=b_start,
            baseline_end=b_end,
            comparison_start=c_start,
            comparison_end=c_end,
            min_jaccard=0.25,
        )
        return ReportTemporalAnalysisSchema(
            status="COMPUTED",
            unavailable_reason=None,
            earliest_observation_at=earliest,
            latest_observation_at=latest,
            baseline_start=_norm_dt(comp.baseline_start),
            baseline_end=_norm_dt(comp.baseline_end),
            comparison_start=_norm_dt(comp.comparison_start),
            comparison_end=_norm_dt(comp.comparison_end),
            baseline_node_count=comp.baseline_node_count,
            baseline_observation_count=comp.baseline_observation_count,
            comparison_node_count=comp.comparison_node_count,
            comparison_observation_count=comp.comparison_observation_count,
            observed_new_entities=[label_lookup.get(eid, str(eid)) for eid in comp.new_entity_ids],
            observed_disappeared_entities=[
                label_lookup.get(eid, str(eid)) for eid in comp.disappeared_entity_ids
            ],
            observed_frequency_changes=comp.frequency_changes[:25],
            observed_centrality_changes=comp.centrality_changes[:25],
            observed_community_changes=comp.community_changes[:25],
            continuity_hypotheses=comp.continuity_candidates,
            continuity_hypothesis_disclaimer=_CONTINUITY_DISCLAIMER,
            alerts=comp.alerts,
        )

    @staticmethod
    def _build_limitations_section(
        *,
        case: Case,
        counts: dict[str, int],
        entity_section: ReportEntityIntelligenceSchema,
        relationship_section: ReportRelationshipIntelligenceSchema,
        evidence_section: ReportEvidenceAssessmentSchema,
        pairwise_eval: ReportPairwiseEvaluationSchema | None,
        pending_resolution_count: int,
        analyst_notes: str | None,
    ) -> ReportLimitationsSchema:
        missing_notices: list[str] = []
        if counts["evidence"] == 0:
            missing_notices.append("No persisted evidence records exist for this case.")
        if counts["entities"] == 0:
            missing_notices.append("No persisted entities exist for this case.")
        if counts["relationships"] == 0:
            missing_notices.append("No persisted relationship observations exist for this case.")
        if (
            entity_section.truncated
            or relationship_section.observed_truncated
            or evidence_section.truncated
        ):
            missing_notices.append(
                "One or more snapshot collections reached report size bounds and were truncated predictably."
            )
        if not missing_notices:
            missing_notices.append("All core case tables (entities, relationships, evidence) are populated within snapshot bounds.")

        unresolved_notices: list[str] = []
        if pending_resolution_count > 0:
            unresolved_notices.append(
                f"{pending_resolution_count} entity resolution candidate(s) remain PENDING_REVIEW and have NOT been auto-merged."
            )
        else:
            unresolved_notices.append("Zero pending entity resolution candidates require review.")

        conflict_notices: list[str] = []
        if pairwise_eval and pairwise_eval.contradictory_signals:
            for sig in pairwise_eval.contradictory_signals:
                conflict_notices.append(f"{sig.summary}: {sig.detail}")
        if pairwise_eval and pairwise_eval.restraint_applied:
            conflict_notices.append(
                f"Analytical restraint active ({pairwise_eval.restraint_status}): {pairwise_eval.assessment_summary}"
            )
        if not conflict_notices:
            conflict_notices.append("No unresolved pairwise contradiction alerts triggered in focused path analysis.")

        return ReportLimitationsSchema(
            analyst_notes=analyst_notes.strip() if analyst_notes else None,
            case_review_notes=case.review_notes,
            reviewed_at=_norm_dt(case.reviewed_at),
            missing_evidence_notices=missing_notices,
            unresolved_matches_notices=unresolved_notices,
            conflicting_or_restraint_notices=conflict_notices,
            synthetic_data_disclaimer=_SYNTHETIC_DISCLAIMER,
            analytical_method_limitations=[
                "Graph metrics and hidden-link scores depend strictly on ingested case boundaries and cannot account for uningested external records.",
                "Noisy-OR edge aggregation assumes conditional independence across distinct source records.",
                "Experimental synthetic-only ML evaluation metrics are excluded from investigative conclusions in this evidentiary report.",
                "PostgreSQL SHA-256 provenance chain detects tampering on anchored payloads/blocks but does not constitute external immutable storage.",
            ],
        )

    @staticmethod
    def _build_executive_summary(
        *,
        case: Case,
        counts: dict[str, int],
        graph_resp,
        bridge_labels: list[str],
        pending_resolution_count: int,
        prov_summary: ReportProvenanceSummarySchema,
        hidden_findings: list[ReportPathFindingSchema],
        temporal_section: ReportTemporalAnalysisSchema,
        limitations: ReportLimitationsSchema,
    ) -> ReportExecutiveSummarySchema:
        overview = (
            f"Case {case.case_code} ({case.title}) — Status: {case.status.value}. "
            f"{case.description or 'No persisted case description recorded.'}"
        )
        findings: list[str] = [
            f"Persisted case inventory includes {counts['entities']} entities, {counts['relationships']} relationship observations, and {counts['evidence']} evidence artifacts.",
            f"Projected analytical network comprises {graph_resp.node_count} nodes, {graph_resp.projected_edge_count} aggregated edges, and {graph_resp.community_count} detected community cluster(s).",
            f"Provenance verification status: {prov_summary.status} ({prov_summary.case_block_count} case block(s), {prov_summary.issue_count} integrity issue(s)).",
        ]
        if hidden_findings:
            top = hidden_findings[0]
            findings.append(
                f"Top candidate multi-hop path ({' -> '.join(top.path_labels)}) scored {top.ranking_score:.3f} across {top.hop_count} hop(s) and {top.independent_source_count} independent source(s) (non-probative prioritization signal)."
            )
        if temporal_section.status == "COMPUTED":
            findings.append(
                f"Temporal split comparison detected {len(temporal_section.observed_new_entities)} new entities, {len(temporal_section.observed_disappeared_entities)} inactive entities, and {len(temporal_section.continuity_hypotheses)} heuristic continuity candidate(s)."
            )

        unresolved_questions: list[str] = []
        if pending_resolution_count > 0:
            unresolved_questions.append(
                f"{pending_resolution_count} candidate entity match(es) await investigator review."
            )
        if temporal_section.continuity_hypotheses:
            unresolved_questions.append(
                f"{len(temporal_section.continuity_hypotheses)} temporal continuity hypothesis pair(s) require manual corroboration."
            )
        if not unresolved_questions:
            unresolved_questions.append("No open candidate-resolution or continuity review items flagged.")

        return ReportExecutiveSummarySchema(
            case_overview=overview,
            entity_count=counts["entities"],
            relationship_count=counts["relationships"],
            evidence_count=counts["evidence"],
            pending_resolution_count=pending_resolution_count,
            provenance_block_count=counts["provenance_blocks"],
            graph_node_count=graph_resp.node_count,
            graph_projected_edge_count=graph_resp.projected_edge_count,
            graph_community_count=graph_resp.community_count,
            network_density=round(float(graph_resp.network_density), 6),
            bridge_entity_labels=bridge_labels,
            provenance_status=prov_summary.status,
            key_findings=findings,
            important_limitations=limitations.missing_evidence_notices + [limitations.analytical_method_limitations[0]],
            unresolved_questions=unresolved_questions,
        )
