"""Integration tests for Milestone 3 graph intelligence API endpoints on seeded FIR-402 & FIR-999."""

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Case, Entity
from tests.conftest import login_as


def _entity_id(db: Session, case_code: str, canonical_key: str) -> str:
    case = db.scalar(select(Case).where(Case.case_code == case_code))
    assert case is not None
    ent = db.scalar(
        select(Entity).where(Entity.case_id == case.id, Entity.canonical_key == canonical_key)
    )
    assert ent is not None
    return str(ent.id)


def test_fir402_temporal_graph_preserves_all_22_observations_and_bridge_metrics(
    seeded_client: TestClient,
    db_session: Session,
    test_passwords: dict[str, str],
) -> None:
    token = login_as(seeded_client, "Analyst-007", test_passwords["Analyst-007"])
    headers = {"Authorization": f"Bearer {token}"}

    # Full FIR-402 graph preserves all 22 historical observations without overwriting E10/E22
    resp = seeded_client.get("/api/v1/cases/FIR-402/graph", headers=headers)
    assert resp.status_code == 200
    body = resp.json()
    assert body["case_code"] == "FIR-402"
    assert body["observation_count"] == 22
    assert body["projected_edge_count"] == 21  # P02->P03 E10 (Feb) and E22 (Apr) aggregate to 1 projected edge
    assert body["community_count"] >= 3
    assert body["network_density"] > 0

    bilal_id = _entity_id(db_session, "FIR-402", "person:p02_bilal_khan")
    assert bilal_id in body["bridge_entity_ids"]

    # Entity-level metrics endpoint for Bilal Khan
    m_resp = seeded_client.get(
        f"/api/v1/cases/FIR-402/entities/{bilal_id}/network-metrics",
        headers=headers,
    )
    assert m_resp.status_code == 200
    m_body = m_resp.json()
    assert m_body["metrics"]["is_bridge"] is True
    assert m_body["metrics"]["betweenness_centrality"] > 0.3
    # Verify BOTH Feb UPI-881 and Apr UPI-940 observations are present on Bilal
    ev_codes = {obs["evidence_code"] for obs in m_body["incident_observations"]}
    assert {"CDR-1827", "UPI-881", "UPI-940", "CDR-3105"}.issubset(ev_codes)

    # January temporal filter returns strictly Jan observations
    jan_resp = seeded_client.get(
        "/api/v1/cases/FIR-402/graph",
        headers=headers,
        params={"start_at": "2026-01-01T00:00:00Z", "end_at": "2026-01-31T23:59:59Z"},
    )
    assert jan_resp.status_code == 200
    assert jan_resp.json()["observation_count"] == 6


def test_fir402_hidden_link_discovery_and_temporal_continuity(
    seeded_client: TestClient,
    db_session: Session,
    test_passwords: dict[str, str],
) -> None:
    token = login_as(seeded_client, "Analyst-007", test_passwords["Analyst-007"])
    headers = {"Authorization": f"Bearer {token}"}

    arjun_id = _entity_id(db_session, "FIR-402", "person:p01_arjun_mehta")
    bilal_id = _entity_id(db_session, "FIR-402", "person:p02_bilal_khan")
    chandan_id = _entity_id(db_session, "FIR-402", "person:p03_chandan_verma")

    hl_resp = seeded_client.get(
        "/api/v1/cases/FIR-402/analysis/hidden-links",
        headers=headers,
        params={"source_entity_id": arjun_id, "target_entity_id": chandan_id, "max_hops": 4},
    )
    assert hl_resp.status_code == 200
    hl_body = hl_resp.json()
    assert hl_body["direct_observation_count"] == 0
    assert hl_body["paths_found"] >= 1

    top_path = hl_body["paths"][0]
    assert top_path["path_entity_ids"] == [arjun_id, bilal_id, chandan_id]
    assert top_path["hop_count"] == 2
    assert 0.0 < top_path["ranking_score"] <= 0.95
    assert any(c["code"] == "NO_DIRECT_OBSERVATION" for c in top_path["contradictory_signals"])

    # Continuity comparison: Jan 2026 vs Apr 2026 detects PH02 -> PH06 burner shift
    cont_resp = seeded_client.get(
        "/api/v1/cases/FIR-402/analysis/continuity",
        headers=headers,
        params={
            "baseline_start": "2026-01-01T00:00:00Z",
            "baseline_end": "2026-01-31T23:59:59Z",
            "comparison_start": "2026-04-01T00:00:00Z",
            "comparison_end": "2026-04-30T23:59:59Z",
            "min_jaccard": 0.25,
        },
    )
    assert cont_resp.status_code == 200
    cont_body = cont_resp.json()
    ph02_id = _entity_id(db_session, "FIR-402", "phone:+919872054321")
    ph06_id = _entity_id(db_session, "FIR-402", "phone:+919872054999")

    assert ph02_id in cont_body["disappeared_entity_ids"]
    assert ph06_id in cont_body["new_entity_ids"]
    assert any(
        c["retired_entity_id"] == ph02_id and c["candidate_entity_id"] == ph06_id
        for c in cont_body["continuity_candidates"]
    )


def test_graph_endpoints_enforce_auth_case_isolation_and_entity_scoping(
    seeded_client: TestClient,
    db_session: Session,
    test_passwords: dict[str, str],
) -> None:
    token = login_as(seeded_client, "Analyst-007", test_passwords["Analyst-007"])
    headers = {"Authorization": f"Bearer {token}"}

    arjun_id = _entity_id(db_session, "FIR-402", "person:p01_arjun_mehta")
    bilal_id = _entity_id(db_session, "FIR-402", "person:p02_bilal_khan")
    restricted_id = _entity_id(db_session, "FIR-999", "person:fir999_restricted_subject")

    # 1. Unauthenticated access -> 401
    assert seeded_client.get("/api/v1/cases/FIR-402/graph").status_code == 401
    assert seeded_client.get(f"/api/v1/cases/FIR-402/entities/{arjun_id}/network-metrics").status_code == 401
    assert (
        seeded_client.get(
            "/api/v1/cases/FIR-402/analysis/hidden-links",
            params={"source_entity_id": arjun_id, "target_entity_id": bilal_id},
        ).status_code
        == 401
    )
    assert (
        seeded_client.get(
            "/api/v1/cases/FIR-402/analysis/continuity",
            params={
                "baseline_start": "2026-01-01T00:00:00Z",
                "baseline_end": "2026-01-31T23:59:59Z",
                "comparison_start": "2026-04-01T00:00:00Z",
                "comparison_end": "2026-04-30T23:59:59Z",
            },
        ).status_code
        == 401
    )

    # 2. Analyst-007 denied on FIR-999 -> 403
    assert seeded_client.get("/api/v1/cases/FIR-999/graph", headers=headers).status_code == 403
    assert (
        seeded_client.get(
            f"/api/v1/cases/FIR-999/entities/{restricted_id}/network-metrics",
            headers=headers,
        ).status_code
        == 403
    )
    assert (
        seeded_client.get(
            "/api/v1/cases/FIR-999/analysis/hidden-links",
            headers=headers,
            params={"source_entity_id": restricted_id, "target_entity_id": bilal_id},
        ).status_code
        == 403
    )
    assert (
        seeded_client.get(
            "/api/v1/cases/FIR-999/analysis/continuity",
            headers=headers,
            params={
                "baseline_start": "2026-01-01T00:00:00Z",
                "baseline_end": "2026-01-31T23:59:59Z",
                "comparison_start": "2026-04-01T00:00:00Z",
                "comparison_end": "2026-04-30T23:59:59Z",
            },
        ).status_code
        == 403
    )

    # 3. Cross-case entity UUID supplied under authorized FIR-402 -> 404 (no cross-case leakage)
    assert (
        seeded_client.get(
            f"/api/v1/cases/FIR-402/entities/{restricted_id}/network-metrics",
            headers=headers,
        ).status_code
        == 404
    )
    assert (
        seeded_client.get(
            "/api/v1/cases/FIR-402/analysis/hidden-links",
            headers=headers,
            params={"source_entity_id": arjun_id, "target_entity_id": restricted_id},
        ).status_code
        == 404
    )
