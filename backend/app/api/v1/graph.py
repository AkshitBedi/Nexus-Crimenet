"""Protected case-scoped graph intelligence and temporal analysis endpoints."""

from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import require_case_access
from app.db.session import get_db
from app.domain.enums import EntityType, RelationshipType
from app.domain.permissions import Permission
from app.schemas.graph import (
    EntityNetworkMetricsResponse,
    HiddenLinkDiscoveryResponse,
    TemporalContinuityAnalysisResponse,
    TemporalGraphResponse,
)
from app.services.authorization_service import CaseAccessContext
from app.services.graph_service import GraphIntelligenceService

router = APIRouter(prefix="/cases/{case_code}", tags=["graph-intelligence"])


@router.get("/graph", response_model=TemporalGraphResponse)
def get_temporal_graph(
    start_at: datetime | None = Query(default=None),
    end_at: datetime | None = Query(default=None),
    entity_types: list[EntityType] | None = Query(default=None),
    relation_types: list[RelationshipType] | None = Query(default=None),
    include_isolated: bool = Query(default=False),
    ctx: CaseAccessContext = Depends(
        require_case_access(Permission.CASE_ENTITY_READ, action="GRAPH_QUERY")
    ),
    db: Session = Depends(get_db),
) -> TemporalGraphResponse:
    """Return temporal MultiDiGraph observations and analytical projection metrics."""
    service = GraphIntelligenceService(db)
    return service.get_temporal_graph(
        case=ctx.case,
        start_at=start_at,
        end_at=end_at,
        entity_types=set(entity_types) if entity_types else None,
        relation_types=set(relation_types) if relation_types else None,
        include_isolated=include_isolated,
    )


@router.get("/entities/{entity_id}/network-metrics", response_model=EntityNetworkMetricsResponse)
def get_entity_network_metrics(
    entity_id: UUID,
    start_at: datetime | None = Query(default=None),
    end_at: datetime | None = Query(default=None),
    ctx: CaseAccessContext = Depends(
        require_case_access(Permission.CASE_ENTITY_READ, action="ENTITY_METRICS_QUERY")
    ),
    db: Session = Depends(get_db),
) -> EntityNetworkMetricsResponse:
    """Return centrality, community membership, and incident observations for one entity."""
    service = GraphIntelligenceService(db)
    return service.get_entity_network_metrics(
        case=ctx.case,
        entity_id=entity_id,
        start_at=start_at,
        end_at=end_at,
    )


@router.get("/analysis/hidden-links", response_model=HiddenLinkDiscoveryResponse)
def discover_hidden_links(
    source_entity_id: UUID = Query(...),
    target_entity_id: UUID = Query(...),
    max_hops: int = Query(default=4, ge=1, le=6),
    max_paths: int = Query(default=5, ge=1, le=10),
    start_at: datetime | None = Query(default=None),
    end_at: datetime | None = Query(default=None),
    ctx: CaseAccessContext = Depends(
        require_case_access(Permission.CASE_ANALYSIS_RUN, action="HIDDEN_LINK_DISCOVERY")
    ),
    db: Session = Depends(get_db),
) -> HiddenLinkDiscoveryResponse:
    """Discover and explain ranked candidate multi-hop paths between two case entities."""
    service = GraphIntelligenceService(db)
    return service.discover_hidden_links(
        case=ctx.case,
        source_entity_id=source_entity_id,
        target_entity_id=target_entity_id,
        max_hops=max_hops,
        max_paths=max_paths,
        start_at=start_at,
        end_at=end_at,
    )


@router.get("/analysis/continuity", response_model=TemporalContinuityAnalysisResponse)
def analyze_temporal_continuity(
    baseline_start: datetime = Query(...),
    baseline_end: datetime = Query(...),
    comparison_start: datetime = Query(...),
    comparison_end: datetime = Query(...),
    min_jaccard: float = Query(default=0.25, ge=0.0, le=1.0),
    ctx: CaseAccessContext = Depends(
        require_case_access(Permission.CASE_ANALYSIS_RUN, action="TEMPORAL_CONTINUITY_ANALYSIS")
    ),
    db: Session = Depends(get_db),
) -> TemporalContinuityAnalysisResponse:
    """Compare two temporal graph windows and detect structural deltas and continuity candidates."""
    service = GraphIntelligenceService(db)
    return service.analyze_temporal_continuity(
        case=ctx.case,
        baseline_start=baseline_start,
        baseline_end=baseline_end,
        comparison_start=comparison_start,
        comparison_end=comparison_end,
        min_jaccard=min_jaccard,
    )
