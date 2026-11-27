"""Temporal NetworkX MultiDiGraph construction preserving every dated observation."""

from datetime import UTC, datetime

import networkx as nx

from app.domain.enums import EntityType, RelationshipType
from app.domain.graph_models import (
    GraphEntityNode,
    GraphObservationEdge,
    TemporalGraphSnapshot,
)


def _normalize_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def build_temporal_graph(
    entities: list[GraphEntityNode],
    observations: list[GraphObservationEdge],
    *,
    start_at: datetime | None = None,
    end_at: datetime | None = None,
    entity_types: set[EntityType] | None = None,
    relation_types: set[RelationshipType] | None = None,
    include_isolated: bool = False,
) -> TemporalGraphSnapshot:
    """Construct a MultiDiGraph preserving individual dated directed observations.

    Rules:
    - Each observation is keyed by its unique `observation_id` so multiple dated
      interactions between the same (source, target) pair are never collapsed.
    - Date filtering includes observations where `start_at <= occurred_at <= end_at`.
    - When `include_isolated=False`, nodes with zero incident edges in the filtered
      window are omitted; `include_isolated=True` retains all type-filtered entities.
    """
    norm_start = _normalize_utc(start_at)
    norm_end = _normalize_utc(end_at)
    if norm_start is not None and norm_end is not None and norm_start > norm_end:
        raise ValueError("start_at must be earlier than or equal to end_at")

    multi_graph = nx.MultiDiGraph()
    entities_by_id: dict[str, GraphEntityNode] = {}

    for ent in entities:
        if entity_types is not None and ent.entity_type not in entity_types:
            continue
        entities_by_id[ent.entity_id] = ent
        multi_graph.add_node(
            ent.entity_id,
            entity_type=ent.entity_type,
            canonical_key=ent.canonical_key,
            display_label=ent.display_label,
            attributes=dict(ent.attributes),
        )

    for obs in observations:
        if obs.source_entity_id not in entities_by_id or obs.target_entity_id not in entities_by_id:
            continue
        if obs.source_entity_id == obs.target_entity_id:
            continue
        if relation_types is not None and obs.relation_type not in relation_types:
            continue

        occ_utc = _normalize_utc(obs.occurred_at)
        assert occ_utc is not None
        if norm_start is not None and occ_utc < norm_start:
            continue
        if norm_end is not None and occ_utc > norm_end:
            continue

        multi_graph.add_edge(
            obs.source_entity_id,
            obs.target_entity_id,
            key=obs.observation_id,
            observation=obs,
            observation_id=obs.observation_id,
            relation_type=obs.relation_type,
            label=obs.label,
            weight=float(obs.weight),
            occurred_at=occ_utc,
            evidence_id=obs.evidence_id,
            evidence_code=obs.evidence_code,
            source_type=obs.source_type,
            source_agency=obs.source_agency,
            source_record_id=obs.source_record_id,
            provenance_block_index=obs.provenance_block_index,
            provenance_block_hash=obs.provenance_block_hash,
            attributes=dict(obs.attributes),
        )

    if not include_isolated and multi_graph.number_of_nodes() > 0:
        isolated_nodes = [n for n in multi_graph.nodes() if multi_graph.degree(n) == 0]
        multi_graph.remove_nodes_from(isolated_nodes)

    return TemporalGraphSnapshot(
        multi_graph=multi_graph,
        start_at=norm_start,
        end_at=norm_end,
        node_count=multi_graph.number_of_nodes(),
        observation_count=multi_graph.number_of_edges(),
    )
