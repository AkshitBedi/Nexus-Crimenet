"""Live PostgreSQL 16 integration tests for Milestone 10 investigation workflow & closure."""

from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.exceptions import ClosureReadinessBlockedError, ConflictError
from app.db.seed import seed_database
from app.domain.enums import AuditDecision, CaseLifecycleStatus, SupervisorReviewDecision
from app.models import AuditLog, Case, EvidenceRecord, ProvenanceBlock, User
from app.schemas.workflow import (
    CaseLifecycleTransitionRequest,
    SupervisorReviewCreateRequest,
    TaskCreateRequest,
)
from app.services.workflow_service import WorkflowService
from tests.conftest import login_as

pytestmark = pytest.mark.postgres


def test_pg_concurrent_lifecycle_transitions_closure_tasks_and_audit_durability(
    pg_client: TestClient,
    pg_engine,
    pg_db_session: Session,
    pg_passwords: dict[str, str],
) -> None:
    seed_database(
        pg_db_session,
        analyst_password=pg_passwords["Analyst-007"],
        supervisor_password=pg_passwords["Supervisor-01"],
        admin_password=pg_passwords["Admin-01"],
    )

    analyst_token = login_as(pg_client, "Analyst-007", pg_passwords["Analyst-007"])
    sup_token = login_as(pg_client, "Supervisor-01", pg_passwords["Supervisor-01"])
    a_hdr = {"Authorization": f"Bearer {analyst_token}"}
    s_hdr = {"Authorization": f"Bearer {sup_token}"}

    # 1. Create & complete a task + add evidence review without mutating evidence
    analyst = pg_db_session.scalar(select(User).where(User.username == "Analyst-007"))
    assert analyst is not None

    task = pg_client.post(
        "/api/v1/cases/FIR-402/workflow/tasks",
        headers=a_hdr,
        json={"title": "PG16 Task Isolation Check", "assigned_to_user_id": str(analyst.id), "priority": "HIGH"},
    ).json()
    assert pg_client.patch(
        f"/api/v1/cases/FIR-999/workflow/tasks/{task['id']}",
        headers=a_hdr,
        json={"status": "COMPLETED"},
    ).status_code == 403

    ev_before = {
        r.evidence_code: r.canonical_sha256 for r in pg_db_session.scalars(select(EvidenceRecord)).all()
    }
    blk_before = {
        b.block_index: b.block_hash for b in pg_db_session.scalars(select(ProvenanceBlock)).all()
    }

    q = pg_client.get("/api/v1/cases/FIR-402/workflow/evidence-reviews", headers=a_hdr).json()
    ev_code = q[0]["evidence"]["evidence_code"]
    assert (
        pg_client.post(
            f"/api/v1/cases/FIR-402/workflow/evidence-reviews/{ev_code}",
            headers=a_hdr,
            json={"review_status": "REVIEWED", "annotation": "PG16 verified analyst commentary"},
        ).status_code
        == 201
    )

    # Generate frozen report + review remaining readiness state before lifecycle submission
    assert (
        pg_client.post(
            "/api/v1/cases/FIR-402/reports",
            headers=a_hdr,
            json={"analyst_notes": "PG16 closure baseline report."},
        ).status_code
        == 201
    )

    # 2. Race two threads attempting ACTIVE -> UNDER_REVIEW on PostgreSQL 16 (expected_version=1)
    PgSession = sessionmaker(autocommit=False, autoflush=False, bind=pg_engine, expire_on_commit=False)

    def _pg_transition_worker(idx: int) -> str:
        with PgSession() as sess:
            c = sess.scalar(select(Case).where(Case.case_code == "FIR-402"))
            u = sess.scalar(select(User).where(User.username == "Analyst-007"))
            assert c is not None and u is not None
            try:
                WorkflowService(sess).transition_lifecycle(
                    case=c,
                    actor=u,
                    payload=CaseLifecycleTransitionRequest(
                        target_status=CaseLifecycleStatus.UNDER_REVIEW,
                        reason=f"PG16 concurrent submit {idx}",
                        expected_version=1,
                    ),
                )
                return "COMMITTED"
            except ConflictError:
                return "CONFLICT"

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = sorted(pool.map(_pg_transition_worker, range(2)))
    assert outcomes == ["COMMITTED", "CONFLICT"]

    # 3. Without exception flag, open task / unreviewed evidence / pending entity candidates block closure (409)
    blocked_default = pg_client.post(
        "/api/v1/cases/FIR-402/workflow/supervisor-review",
        headers=s_hdr,
        json={"decision": "APPROVED_FOR_CLOSURE", "notes": "Attempting closure without exception."},
    )
    assert blocked_default.status_code == 409
    assert blocked_default.json()["error"]["code"] == "CLOSURE_READINESS_BLOCKED"

    # With explicit documented exception, Supervisor approves closure -> CLOSED cleanly on PG16
    readiness_pg = pg_client.get("/api/v1/cases/FIR-402/workflow/readiness", headers=s_hdr).json()
    sup_rev = pg_client.post(
        "/api/v1/cases/FIR-402/workflow/supervisor-review",
        headers=s_hdr,
        json={
            "decision": "APPROVED_FOR_CLOSURE",
            "notes": "PG16 closure approval confirmed with exception.",
            "expected_readiness_digest": readiness_pg["readiness_digest"],
            "allow_readiness_exception": True,
            "exception_justification": "Core evidence verified cleanly on PG16; remaining items deferred.",
        },
    )
    assert sup_rev.status_code == 201
    assert sup_rev.json()["exception_approved"] is True
    assert pg_client.get("/api/v1/cases/FIR-402", headers=s_hdr).json()["lifecycle_status"] == "CLOSED"

    # Attempted task creation on CLOSED case rejected cleanly + DENIED audit survives
    assert (
        pg_client.post(
            "/api/v1/cases/FIR-402/workflow/tasks",
            headers=a_hdr,
            json={"title": "Should fail on CLOSED", "priority": "LOW"},
        ).status_code
        == 409
    )

    pg_db_session.expire_all()
    assert {
        r.evidence_code: r.canonical_sha256 for r in pg_db_session.scalars(select(EvidenceRecord)).all()
    } == ev_before
    assert {
        b.block_index: b.block_hash for b in pg_db_session.scalars(select(ProvenanceBlock)).all()
    } == blk_before

    denied_task_audit = pg_db_session.scalar(
        select(AuditLog).where(
            AuditLog.case_code_requested == "FIR-402",
            AuditLog.action == "TASK_CREATE",
            AuditLog.decision == AuditDecision.DENIED,
        )
    )
    assert denied_task_audit is not None


def test_pg_closure_readiness_race_mandatory_blockers_and_audit_integrity(
    pg_client: TestClient,
    pg_engine,
    pg_db_session: Session,
    pg_passwords: dict[str, str],
) -> None:
    """Verify PostgreSQL 16 advisory/FOR UPDATE lock serializes closure against concurrent readiness mutations."""
    seed_database(
        pg_db_session,
        analyst_password=pg_passwords["Analyst-007"],
        supervisor_password=pg_passwords["Supervisor-01"],
        admin_password=pg_passwords["Admin-01"],
    )
    analyst_token = login_as(pg_client, "Analyst-007", pg_passwords["Analyst-007"])
    sup_token = login_as(pg_client, "Supervisor-01", pg_passwords["Supervisor-01"])
    admin_token = login_as(pg_client, "Admin-01", pg_passwords["Admin-01"])
    a_hdr = {"Authorization": f"Bearer {analyst_token}"}
    s_hdr = {"Authorization": f"Bearer {sup_token}"}
    ad_hdr = {"Authorization": f"Bearer {admin_token}"}

    # Create clean case FIR-820 with 1 evidence record, reviewed cleanly, verified report
    assert (
        pg_client.post(
            "/api/v1/cases",
            headers=ad_hdr,
            json={"case_code": "FIR-820", "title": "PG16 Closure Race Case", "lifecycle_status": "ACTIVE"},
        ).status_code
        == 201
    )
    analyst = pg_db_session.scalar(select(User).where(User.username == "Analyst-007"))
    sup = pg_db_session.scalar(select(User).where(User.username == "Supervisor-01"))
    assert analyst is not None and sup is not None
    for uid in (analyst.id, sup.id):
        assert (
            pg_client.post(
                "/api/v1/cases/FIR-820/assignments",
                headers=ad_hdr,
                json={"user_id": str(uid), "access_level": "ANALYZE"},
            ).status_code
            == 201
        )

    ing = pg_client.post(
        "/api/v1/cases/FIR-820/ingestion/records",
        headers=a_hdr,
        json={
            "batch_label": "FIR820 Race",
            "source_name": "synthetic-intake",
            "records": [
                {
                    "source_type": "FIR",
                    "external_record_id": "FIR820-REC-1",
                    "source_agency": "Synthetic Test Agency",
                    "occurred_at": "2026-03-01T10:00:00Z",
                    "title": "Race Verification Record",
                    "narrative": "Initial clean evidence.",
                    "suspect_name": "Race Person",
                    "phone_number": "+919800000820",
                }
            ],
        },
    )
    assert ing.status_code == 201
    ev_code = ing.json()["results"][0]["evidence_code"]
    assert (
        pg_client.post(
            f"/api/v1/cases/FIR-820/workflow/evidence-reviews/{ev_code}",
            headers=a_hdr,
            json={"review_status": "REVIEWED", "annotation": "Clean baseline."},
        ).status_code
        == 201
    )
    assert (
        pg_client.post(
            "/api/v1/cases/FIR-820/reports",
            headers=a_hdr,
            json={"analyst_notes": "Clean PG16 race report."},
        ).status_code
        == 201
    )
    assert (
        pg_client.post(
            "/api/v1/cases/FIR-820/workflow/lifecycle",
            headers=a_hdr,
            json={"target_status": "UNDER_REVIEW", "reason": "Ready for race test"},
        ).status_code
        == 200
    )

    readiness_before = pg_client.get("/api/v1/cases/FIR-820/workflow/readiness", headers=s_hdr).json()
    assert readiness_before["is_ready_without_exception"] is True
    pre_digest = readiness_before["readiness_digest"]

    PgSession = sessionmaker(autocommit=False, autoflush=False, bind=pg_engine, expire_on_commit=False)

    def _task_creator() -> str:
        with PgSession() as sess:
            c = sess.scalar(select(Case).where(Case.case_code == "FIR-820"))
            u = sess.scalar(select(User).where(User.username == "Analyst-007"))
            assert c is not None and u is not None
            try:
                WorkflowService(sess).create_task(
                    case=c,
                    actor=u,
                    payload=TaskCreateRequest(title="Late Open Task During Closure", priority="HIGH"),
                )
                return "TASK_CREATED"
            except ConflictError:
                return "TASK_REJECTED_CLOSED"

    def _closure_approver() -> str:
        with PgSession() as sess:
            c = sess.scalar(select(Case).where(Case.case_code == "FIR-820"))
            u = sess.scalar(select(User).where(User.username == "Supervisor-01"))
            assert c is not None and u is not None
            try:
                WorkflowService(sess).submit_supervisor_review(
                    case=c,
                    actor=u,
                    payload=SupervisorReviewCreateRequest(
                        decision=SupervisorReviewDecision.APPROVED_FOR_CLOSURE,
                        notes="Concurrent closure without exception",
                        expected_readiness_digest=pre_digest,
                    ),
                )
                return "CLOSED"
            except (ClosureReadinessBlockedError, ConflictError) as exc:
                return f"REJECTED:{type(exc).__name__}"

    with ThreadPoolExecutor(max_workers=2) as pool:
        f_task = pool.submit(_task_creator)
        f_close = pool.submit(_closure_approver)
        task_res, close_res = f_task.result(), f_close.result()

    # Exact mutual-exclusion invariant:
    # - Either closure won the PG lock -> closed cleanly -> task creation rejected CLOSED
    # - Or task creator won the PG lock -> closure recomputed post-lock readiness & rejected stale/blocked!
    assert (task_res, close_res) in {
        ("TASK_REJECTED_CLOSED", "CLOSED"),
        ("TASK_CREATED", "REJECTED:ConflictError"),
        ("TASK_CREATED", "REJECTED:ClosureReadinessBlockedError"),
    }
