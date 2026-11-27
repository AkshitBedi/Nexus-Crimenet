"""Application service orchestrating case-scoped graph intelligence queries."""

import time
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.exceptions import NexusError, NotFoundError
from app.domain.enums import EntityType, RelationshipType
from app.domain.graph_builder import build_temporal_graph
from app.domain.graph_models import (
    GraphEntityNode,
    GraphObservationEdge,
    TemporalGraphSnapshot,
)
from app.domain.graph_projection import build_analytical_projection
from app.domain.path_discovery import discover_hidden_paths
from app.domain.temporal_analysis import compare_temporal_windows
from app.models.case import Case
from app.repositories.investigation_repo import EntityRepository, RelationshipRepository
from app.schemas.graph import (
    AggregatedEdgeSchema,
    CentralityDeltaSchema,
    CommunityChangeSchema,
    ContinuityCandidateSchema,
    EntityNetworkMetricsResponse,
    FrequencyDeltaSchema,
    GraphNodeMetricsSchema,
    GraphObservationSchema,
    HiddenLinkDiscoveryResponse,
    PathExplanationSchema,
    ScoreBreakdownSchema,
    SignalItemSchema,
    TemporalContinuityAnalysisResponse,
    TemporalGraphResponse,
)

AGGREGATION_METHODOLOGY = (
    "Directed dated observations are preserved in a NetworkX MultiDiGraph keyed by observation ID. "
    "For centrality and community projection, parallel edges between two entities are deduplicated by "
    "source_record_id (taking max weight per source) and combined via bounded noisy-OR."
)

PATH_METHODOLOGY = (
    "Documented weighted ranking over candidate simple paths (0.30*strength + 0.25*evidence_diversity + "
    "0.20*temporal_relevance + 0.25*hop_parsimony - contradiction_penalty). Repeated observations from "
    "the same source record are deduplicated and do not count as independent corroboration."
)


class BadGraphQueryError(NexusError):
    """Raised when temporal query bounds or path endpoints are invalid."""

    status_code = 422
    error_code = "INVALID_GRAPH_QUERY"


class GraphIntelligenceService:
    """Loads persisted case-scoped records and executes pure graph domain analytics."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.entity_repo = EntityRepository(db)
        self.rel_repo = RelationshipRepository(db)

    def _load_domain_inputs(
        self,
        case: Case,
        *,
        start_at: datetime | None = None,
        end_at: datetime | None = None,
        entity_types: set[EntityType] | None = None,
        relation_types: set[RelationshipType] | None = None,
    ) -> tuple[list[GraphEntityNode], list[GraphObservationEdge]]:
        entity_rows = self.entity_repo.list_all_for_case(case.id, entity_types=entity_types)
        obs_tuples = self.rel_repo.list_graph_observations(
            case.id,
            start_at=start_at,
            end_at=end_at,
            relation_types=relation_types,
        )

        nodes = [
            GraphEntityNode(
                entity_id=str(e.id),
                entity_type=e.entity_type,
                canonical_key=e.canonical_key,
                display_label=e.display_label,
                attributes=dict(e.attributes or {}),
            )
            for e in entity_rows
        ]
        observations = [
            GraphObservationEdge(
                observation_id=str(rel.id),
                source_entity_id=str(rel.source_entity_id),
                target_entity_id=str(rel.target_entity_id),
                relation_type=rel.relation_type,
                label=rel.label,
                weight=float(rel.weight),
                occurred_at=(
                    rel.occurred_at.replace(tzinfo=UTC)
                    if rel.occurred_at.tzinfo is None
                    else rel.occurred_at.astimezone(UTC)
                ),
                evidence_id=str(ev.id),
                evidence_code=ev.evidence_code,
                source_type=ev.source_type,
                source_agency=ev.source_agency,
                source_record_id=str(ev.source_record_id) if ev.source_record_id else None,
                provenance_block_index=prov.block_index if prov is not None else None,
                provenance_block_hash=prov.block_hash if prov is not None else None,
                attributes=dict(rel.attributes or {}),
            )
            for rel, ev, prov in obs_tuples
        ]
        return nodes, observations

    @staticmethod
    def _to_observation_schema(obs: GraphObservationEdge) -> GraphObservationSchema:
        return GraphObservationSchema(
            observation_id=UUID(obs.observation_id),
            source_entity_id=UUID(obs.source_entity_id),
            target_entity_id=UUID(obs.target_entity_id),
            relation_type=obs.relation_type,
            label=obs.label,
            weight=obs.weight,
            occurred_at=obs.occurred_at,
            evidence_id=UUID(obs.evidence_id),
            evidence_code=obs.evidence_code,
            source_type=obs.source_type,
            source_agency=obs.source_agency,
            source_record_id=UUID(obs.source_record_id) if obs.source_record_id else None,
            provenance_block_index=obs.provenance_block_index,
            provenance_block_hash=obs.provenance_block_hash,
        )

    @staticmethod
    def _to_node_metrics_schema(
        snapshot: TemporalGraphSnapshot,
        entity_id: str,
        m,
    ) -> GraphNodeMetricsSchema:
        node_data = snapshot.multi_graph.nodes[entity_id]
        return GraphNodeMetricsSchema(
            entity_id=UUID(entity_id),
            canonical_key=str(node_data["canonical_key"]),
            display_label=m.display_label,
            entity_type=m.entity_type,
            attributes=dict(node_data.get("attributes", {})),
            pagerank=m.pagerank,
            betweenness_centrality=m.betweenness_centrality,
            in_degree=m.in_degree,
            out_degree=m.out_degree,
            total_degree=m.total_degree,
            weighted_degree=m.weighted_degree,
            community_id=m.community_id,
            is_articulation_point=m.is_articulation_point,
            is_bridge=m.is_bridge,
        )

    def get_temporal_graph(
        self,
        *,
        case: Case,
        start_at: datetime | None = None,
        end_at: datetime | None = None,
        entity_types: set[EntityType] | None = None,
        relation_types: set[RelationshipType] | None = None,
        include_isolated: bool = False,
    ) -> TemporalGraphResponse:
        t0 = time.perf_counter()
        if start_at and end_at and start_at > end_at:
            raise BadGraphQueryError("start_at must be earlier than or equal to end_at")

        nodes, observations = self._load_domain_inputs(
            case,
            start_at=start_at,
            end_at=end_at,
            entity_types=entity_types,
            relation_types=relation_types,
        )
        snapshot = build_temporal_graph(
            nodes,
            observations,
            start_at=start_at,
            end_at=end_at,
            entity_types=entity_types,
            relation_types=relation_types,
            include_isolated=include_isolated,
        )
        proj = build_analytical_projection(snapshot.multi_graph)

        obs_schemas = [
            self._to_observation_schema(data["observation"])
            for _u, _v, data in snapshot.multi_graph.edges(data=True)
        ]
        obs_schemas.sort(key=lambda o: (o.occurred_at, str(o.observation_id)))

        node_schemas = [
            self._to_node_metrics_schema(snapshot, nid, m)
            for nid, m in proj.metrics_by_entity.items()
        ]
        agg_schemas = [
            AggregatedEdgeSchema(
                source_entity_id=UUID(e.source_entity_id),
                target_entity_id=UUID(e.target_entity_id),
                observation_count=e.observation_count,
                distinct_evidence_count=e.distinct_evidence_count,
                distinct_source_count=e.distinct_source_count,
                aggregated_weight=e.aggregated_weight,
                distance_weight=e.distance_weight,
                relation_types=list(e.relation_types),
                evidence_codes=list(e.evidence_codes),
                earliest_at=e.earliest_at,
                latest_at=e.latest_at,
            )
            for e in proj.aggregated_edges
        ]

        elapsed_ms = round((time.perf_counter() - t0) * 1000, 3)
        return TemporalGraphResponse(
            case_code=case.case_code,
            start_at=snapshot.start_at,
            end_at=snapshot.end_at,
            node_count=snapshot.node_count,
            observation_count=snapshot.observation_count,
            projected_edge_count=proj.projection.number_of_edges(),
            community_count=proj.community_count,
            network_density=proj.network_density,
            connected_component_count=proj.connected_component_count,
            average_degree=proj.average_degree,
            bridge_entity_ids=[UUID(b) for b in proj.bridge_entity_ids],
            nodes=node_schemas,
            observations=obs_schemas,
            aggregated_edges=agg_schemas,
            aggregation_methodology=AGGREGATION_METHODOLOGY,
            computation_ms=elapsed_ms,
        )

    def get_entity_network_metrics(
        self,
        *,
        case: Case,
        entity_id: UUID,
        start_at: datetime | None = None,
        end_at: datetime | None = None,
    ) -> EntityNetworkMetricsResponse:
        t0 = time.perf_counter()
        if start_at and end_at and start_at > end_at:
            raise BadGraphQueryError("start_at must be earlier than or equal to end_at")

        target_ent = self.entity_repo.get_by_id_in_case(case.id, entity_id)
        if target_ent is None:
            raise NotFoundError(
                f"Entity '{entity_id}' not found in case '{case.case_code}'",
                details={"case_code": case.case_code, "entity_id": str(entity_id)},
            )

        nodes, observations = self._load_domain_inputs(case, start_at=start_at, end_at=end_at)
        snapshot = build_temporal_graph(
            nodes,
            observations,
            start_at=start_at,
            end_at=end_at,
            include_isolated=True,
        )
        proj = build_analytical_projection(snapshot.multi_graph)

        eid_str = str(entity_id)
        metrics = proj.metrics_by_entity[eid_str]
        node_schema = self._to_node_metrics_schema(snapshot, eid_str, metrics)

        incident: list[GraphObservationSchema] = []
        for u, v, data in snapshot.multi_graph.edges(data=True):
            if u == eid_str or v == eid_str:
                incident.append(self._to_observation_schema(data["observation"]))
        incident.sort(key=lambda o: (o.occurred_at, str(o.observation_id)))

        elapsed_ms = round((time.perf_counter() - t0) * 1000, 3)
        return EntityNetworkMetricsResponse(
            case_code=case.case_code,
            metrics=node_schema,
            incident_observations=incident,
            network_density=proj.network_density,
            community_count=proj.community_count,
            computation_ms=elapsed_ms,
        )

    def discover_hidden_links(
        self,
        *,
        case: Case,
        source_entity_id: UUID,
        target_entity_id: UUID,
        max_hops: int = 4,
        max_paths: int = 5,
        start_at: datetime | None = None,
        end_at: datetime | None = None,
    ) -> HiddenLinkDiscoveryResponse:
        t0 = time.perf_counter()
        if source_entity_id == target_entity_id:
            raise BadGraphQueryError("source_entity_id and target_entity_id must differ")
        if start_at and end_at and start_at > end_at:
            raise BadGraphQueryError("start_at must be earlier than or equal to end_at")

        # Validate BOTH entities strictly belong to this case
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

        nodes, observations = self._load_domain_inputs(case, start_at=start_at, end_at=end_at)
        snapshot = build_temporal_graph(
            nodes,
            observations,
            start_at=start_at,
            end_at=end_at,
            include_isolated=False,
        )
        proj = build_analytical_projection(snapshot.multi_graph)

        src_str = str(source_entity_id)
        tgt_str = str(target_entity_id)

        direct_count = 0
        if snapshot.multi_graph.has_edge(src_str, tgt_str):
            direct_count += len(snapshot.multi_graph[src_str][tgt_str])
        if snapshot.multi_graph.has_edge(tgt_str, src_str):
            direct_count += len(snapshot.multi_graph[tgt_str][src_str])

        explanations = discover_hidden_paths(
            snapshot,
            proj,
            source_entity_id=src_str,
            target_entity_id=tgt_str,
            max_hops=max_hops,
            max_paths=max_paths,
            reference_time=end_at,
        )

        path_schemas = [
            PathExplanationSchema(
                rank=p.rank,
                ranking_score=p.ranking_score,
                hop_count=p.hop_count,
                is_direct=p.is_direct,
                path_entity_ids=[UUID(nid) for nid in p.path_entity_ids],
                path_labels=p.path_labels,
                observations=[self._to_observation_schema(obs) for obs in p.observations],
                supporting_signals=[
                    SignalItemSchema(
                        code=s.code,
                        summary=s.summary,
                        detail=s.detail,
                        evidence_codes=list(s.evidence_codes),
                    )
                    for s in p.supporting_signals
                ],
                contradictory_signals=[
                    SignalItemSchema(
                        code=c.code,
                        summary=c.summary,
                        detail=c.detail,
                        evidence_codes=list(c.evidence_codes),
                    )
                    for c in p.contradictory_signals
                ],
                independent_source_count=p.independent_source_count,
                repeated_source_deduplicated_count=p.repeated_source_deduplicated_count,
                score_breakdown=ScoreBreakdownSchema(
                    relationship_strength=p.score_breakdown.relationship_strength,
                    evidence_diversity=p.score_breakdown.evidence_diversity,
                    temporal_relevance=p.score_breakdown.temporal_relevance,
                    hop_score=p.score_breakdown.hop_score,
                    contradiction_penalty=p.score_breakdown.contradiction_penalty,
                    final_score=p.score_breakdown.final_score,
                ),
                analytical_limitations=p.analytical_limitations,
            )
            for p in explanations
        ]

        elapsed_ms = round((time.perf_counter() - t0) * 1000, 3)
        return HiddenLinkDiscoveryResponse(
            case_code=case.case_code,
            source_entity_id=source_entity_id,
            target_entity_id=target_entity_id,
            max_hops=max_hops,
            paths_found=len(path_schemas),
            direct_observation_count=direct_count,
            paths=path_schemas,
            methodology_note=PATH_METHODOLOGY,
            computation_ms=elapsed_ms,
        )

    def analyze_temporal_continuity(
        self,
        *,
        case: Case,
        baseline_start: datetime,
        baseline_end: datetime,
        comparison_start: datetime,
        comparison_end: datetime,
        min_jaccard: float = 0.25,
    ) -> TemporalContinuityAnalysisResponse:
        t0 = time.perf_counter()
        if baseline_start > baseline_end:
            raise BadGraphQueryError("baseline_start must be earlier than or equal to baseline_end")
        if comparison_start > comparison_end:
            raise BadGraphQueryError("comparison_start must be earlier than or equal to comparison_end")

        min_t = min(baseline_start, comparison_start)
        max_t = max(baseline_end, comparison_end)
        nodes, observations = self._load_domain_inputs(case, start_at=min_t, end_at=max_t)
        entities_by_id = {n.entity_id: n for n in nodes}

        base_snap = build_temporal_graph(
            nodes, observations, start_at=baseline_start, end_at=baseline_end, include_isolated=False
        )
        comp_snap = build_temporal_graph(
            nodes, observations, start_at=comparison_start, end_at=comparison_end, include_isolated=False
        )

        base_proj = build_analytical_projection(base_snap.multi_graph)
        comp_proj = build_analytical_projection(comp_snap.multi_graph)

        diff = compare_temporal_windows(
            all_entities=entities_by_id,
            baseline_snapshot=base_snap,
            baseline_projection=base_proj,
            comparison_snapshot=comp_snap,
            comparison_projection=comp_proj,
            min_continuity_jaccard=min_jaccard,
        )

        elapsed_ms = round((time.perf_counter() - t0) * 1000, 3)
        return TemporalContinuityAnalysisResponse(
            case_code=case.case_code,
            baseline_start=baseline_start,
            baseline_end=baseline_end,
            comparison_start=comparison_start,
            comparison_end=comparison_end,
            baseline_node_count=base_snap.node_count,
            baseline_observation_count=base_snap.observation_count,
            comparison_node_count=comp_snap.node_count,
            comparison_observation_count=comp_snap.observation_count,
            new_entity_ids=[UUID(x) for x in diff.new_entity_ids],
            disappeared_entity_ids=[UUID(x) for x in diff.disappeared_entity_ids],
            new_observation_ids=[UUID(x) for x in diff.new_observation_ids],
            disappeared_relation_signatures=diff.disappeared_relation_signatures,
            frequency_changes=[
                FrequencyDeltaSchema(
                    entity_a_id=UUID(f.entity_a_id),
                    entity_b_id=UUID(f.entity_b_id),
                    entity_a_label=f.entity_a_label,
                    entity_b_label=f.entity_b_label,
                    baseline_count=f.baseline_count,
                    comparison_count=f.comparison_count,
                    delta=f.delta,
                )
                for f in diff.frequency_changes
            ],
            centrality_changes=[
                CentralityDeltaSchema(
                    entity_id=UUID(c.entity_id),
                    display_label=c.display_label,
                    baseline_pagerank=c.baseline_pagerank,
                    comparison_pagerank=c.comparison_pagerank,
                    delta_pagerank=c.delta_pagerank,
                    baseline_betweenness=c.baseline_betweenness,
                    comparison_betweenness=c.comparison_betweenness,
                    delta_betweenness=c.delta_betweenness,
                )
                for c in diff.centrality_changes
            ],
            community_changes=[
                CommunityChangeSchema(
                    entity_id=UUID(cc.entity_id),
                    display_label=cc.display_label,
                    baseline_community_id=cc.baseline_community_id,
                    comparison_community_id=cc.comparison_community_id,
                    transition_type=cc.transition_type,
                )
                for cc in diff.community_changes
            ],
            continuity_candidates=[
                ContinuityCandidateSchema(
                    retired_entity_id=UUID(cand.retired_entity_id),
                    retired_entity_label=cand.retired_entity_label,
                    candidate_entity_id=UUID(cand.candidate_entity_id),
                    candidate_entity_label=cand.candidate_entity_label,
                    entity_type=cand.entity_type,
                    jaccard_similarity=cand.jaccard_similarity,
                    shared_neighbor_ids=[UUID(n) for n in cand.shared_neighbor_ids],
                    shared_neighbor_labels=cand.shared_neighbor_labels,
                    low_support_caution=cand.low_support_caution,
                    assessment=cand.assessment,
                )
                for cand in diff.continuity_candidates
            ],
            alerts=diff.alerts,
            computation_ms=elapsed_ms,
        )
