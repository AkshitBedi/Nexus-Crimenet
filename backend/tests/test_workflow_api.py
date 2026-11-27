"""Comprehensive unit & API tests for Milestone 10 workflow, assignments, tasks, evidence review, closure, timeline, and handover."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from uuid import UUID

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.domain.enums import AuditDecision, CaseLifecycleStatus
from app.models import AuditLog, Case, EvidenceRecord, ProvenanceBlock, User
from app.schemas.workflow import CaseLifecycleTransitionRequest
from app.services.workflow_service import WorkflowService
from tests.conftest import login_as


def test_case_lifecycle_transitions_guards_reopen_block_and_concurrency(
    seeded_client: TestClient,
    db_engine,
    db_session: Session,
    test_passwords: dict[str, str],
) -> None:
    admin_token = login_as(seeded_client, "Admin-01", test_passwords["Admin-01"])
    analyst_token = login_as(seeded_client, "Analyst-007", test_passwords["Analyst-007"])
    sup_token = login_as(seeded_client, "Supervisor-01", test_passwords["Supervisor-01"])

    # Create a DRAFT case and assign Analyst-007 and Supervisor-01
    create_resp = seeded_client.post(
        "/api/v1/cases",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={
            "case_code": "FIR-810",
            "title": "Lifecycle State Verification Case",
            "lifecycle_status": "DRAFT",
        },
    )
    assert create_resp.status_code == 201
    assert create_resp.json()["lifecycle_status"] == "DRAFT"

    analyst = db_session.scalar(select(User).where(User.username == "Analyst-007"))
    sup = db_session.scalar(select(User).where(User.username == "Supervisor-01"))
    assert analyst is not None and sup is not None
    for uid in (analyst.id, sup.id):
        assert (
            seeded_client.post(
                "/api/v1/cases/FIR-810/assignments",
                headers={"Authorization": f"Bearer {admin_token}"},
                json={"user_id": str(uid), "access_level": "ANALYZE"},
            ).status_code
            == 201
        )

    a_hdr = {"Authorization": f"Bearer {analyst_token}"}
    s_hdr = {"Authorization": f"Bearer {sup_token}"}

    # Arbitrary skip DRAFT -> CLOSED blocked (409) and audited as DENIED
    skip_resp = seeded_client.post(
        "/api/v1/cases/FIR-810/workflow/lifecycle",
        headers=s_hdr,
        json={"target_status": "CLOSED", "reason": "Try invalid direct closure"},
    )
    assert skip_resp.status_code == 409

    # DRAFT -> ACTIVE by Analyst succeeds cleanly
    act_resp = seeded_client.post(
        "/api/v1/cases/FIR-810/workflow/lifecycle",
        headers=a_hdr,
        json={"target_status": "ACTIVE", "reason": "Initial intake validated", "expected_version": 1},
    )
    assert act_resp.status_code == 200
    assert act_resp.json()["previous_status"] == "DRAFT"
    assert act_resp.json()["lifecycle_status"] == "ACTIVE"
    assert act_resp.json()["workflow_version"] == 2

    # Concurrent transition race on ACTIVE -> UNDER_REVIEW at version=2
    SessionFactory = sessionmaker(autocommit=False, autoflush=False, bind=db_engine, expire_on_commit=False)

    def _race(tag: str) -> str:
        with SessionFactory() as sess:
            c = sess.scalar(select(Case).where(Case.case_code == "FIR-810"))
            u = sess.scalar(select(User).where(User.username == "Analyst-007"))
            assert c is not None and u is not None
            try:
                WorkflowService(sess).transition_lifecycle(
                    case=c,
                    actor=u,
                    payload=CaseLifecycleTransitionRequest(
                        target_status=CaseLifecycleStatus.UNDER_REVIEW,
                        reason=f"Race submit {tag}",
                        expected_version=2,
                    ),
                )
                return "OK"
            except Exception as exc:
                return type(exc).__name__

    with ThreadPoolExecutor(max_workers=2) as pool:
        race_outcomes = sorted(pool.map(_race, ["A", "B"]))
    assert race_outcomes == ["ConflictError", "OK"]

    # Analyst CANNOT return UNDER_REVIEW -> ACTIVE (403) and CANNOT self-approve closure (403)
    assert (
        seeded_client.post(
            "/api/v1/cases/FIR-810/workflow/lifecycle",
            headers=a_hdr,
            json={"target_status": "ACTIVE", "reason": "Unauthorized return"},
        ).status_code
        == 403
    )
    assert (
        seeded_client.post(
            "/api/v1/cases/FIR-810/workflow/supervisor-review",
            headers=a_hdr,
            json={"decision": "APPROVED_FOR_CLOSURE", "notes": "Analyst self-approval attempt"},
        ).status_code
        == 403
    )

    # Empty case without evidence/report is blocked by UNAVAILABLE provenance & missing report (409)
    blocked_empty = seeded_client.post(
        "/api/v1/cases/FIR-810/workflow/supervisor-review",
        headers=s_hdr,
        json={
            "decision": "APPROVED_FOR_CLOSURE",
            "notes": "Should be blocked due to unavailable provenance and no report.",
            "allow_readiness_exception": True,
            "exception_justification": "Even with exception flag, unavailable provenance cannot close.",
        },
    )
    assert blocked_empty.status_code == 409
    assert blocked_empty.json()["error"]["code"] == "CLOSURE_READINESS_BLOCKED"

    # Supervisor returns UNDER_REVIEW -> ACTIVE with decision (allowed even with blockers!)
    ret_resp = seeded_client.post(
        "/api/v1/cases/FIR-810/workflow/supervisor-review",
        headers=s_hdr,
        json={"decision": "RETURNED_FOR_FURTHER_WORK", "notes": "Need secondary witness check"},
    )
    assert ret_resp.status_code == 201
    assert seeded_client.get("/api/v1/cases/FIR-810", headers=s_hdr).json()["lifecycle_status"] == "ACTIVE"

    # Ingest one synthetic evidence record, review it cleanly, and generate a verified frozen report
    ing = seeded_client.post(
        "/api/v1/cases/FIR-810/ingestion/records",
        headers=a_hdr,
        json={
            "batch_label": "FIR810 Intake",
            "source_name": "synthetic-intake",
            "records": [
                {
                    "source_type": "FIR",
                    "external_record_id": "FIR810-REC-1",
                    "source_agency": "Synthetic Test Agency",
                    "occurred_at": "2026-03-01T10:00:00Z",
                    "title": "Synthetic Intake Verification",
                    "narrative": "Corroborated synthetic test record for closure lifecycle.",
                    "suspect_name": "Test Person X",
                    "phone_number": "+919800000810",
                }
            ],
        },
    )
    assert ing.status_code == 201
    ev_code_810 = ing.json()["results"][0]["evidence_code"]
    assert (
        seeded_client.post(
            f"/api/v1/cases/FIR-810/workflow/evidence-reviews/{ev_code_810}",
            headers=a_hdr,
            json={"review_status": "REVIEWED", "annotation": "Synthetic intake verified."},
        ).status_code
        == 201
    )
    assert (
        seeded_client.post(
            "/api/v1/cases/FIR-810/reports",
            headers=a_hdr,
            json={"analyst_notes": "Clean report for FIR-810 closure."},
        ).status_code
        == 201
    )

    # Analyst resubmits ACTIVE -> UNDER_REVIEW, then Supervisor approves clean closure -> CLOSED
    assert (
        seeded_client.post(
            "/api/v1/cases/FIR-810/workflow/lifecycle",
            headers=a_hdr,
            json={"target_status": "UNDER_REVIEW", "reason": "Witness check completed"},
        ).status_code
        == 200
    )
    readiness_810 = seeded_client.get("/api/v1/cases/FIR-810/workflow/readiness", headers=s_hdr).json()
    assert readiness_810["is_ready_without_exception"] is True
    assert readiness_810["live_provenance_status"] == "VERIFIED"

    close_resp = seeded_client.post(
        "/api/v1/cases/FIR-810/workflow/supervisor-review",
        headers=s_hdr,
        json={
            "decision": "APPROVED_FOR_CLOSURE",
            "notes": "All checks reviewed and documented.",
            "expected_readiness_digest": readiness_810["readiness_digest"],
        },
    )
    assert close_resp.status_code == 201
    assert close_resp.json()["exception_approved"] is False
    case_after = seeded_client.get("/api/v1/cases/FIR-810", headers=s_hdr).json()
    assert case_after["lifecycle_status"] == "CLOSED"
    assert case_after["closure_decision"] == "APPROVED_FOR_CLOSURE"

    # Reopening CLOSED case rejected (409) & audited
    reopen_resp = seeded_client.post(
        "/api/v1/cases/FIR-810/workflow/lifecycle",
        headers=s_hdr,
        json={"target_status": "ACTIVE", "reason": "Try illegal reopen"},
    )
    assert reopen_resp.status_code == 409
    assert (
        db_session.scalar(
            select(AuditLog).where(
                AuditLog.case_code_requested == "FIR-810",
                AuditLog.action == "CASE_LIFECYCLE_TRANSITION",
                AuditLog.decision == AuditDecision.DENIED,
            )
        )
        is not None
    )


def test_assignment_constraints_disabled_user_role_compatibility_and_history(
    seeded_client: TestClient,
    db_session: Session,
    test_passwords: dict[str, str],
) -> None:
    admin_token = login_as(seeded_client, "Admin-01", test_passwords["Admin-01"])
    sup_token = login_as(seeded_client, "Supervisor-01", test_passwords["Supervisor-01"])
    a_hdr = {"Authorization": f"Bearer {admin_token}"}
    s_hdr = {"Authorization": f"Bearer {sup_token}"}

    # Create a second analyst and a disabled analyst
    u_active = seeded_client.post(
        "/api/v1/admin/users",
        headers=a_hdr,
        json={"username": "Analyst-008", "full_name": "Junior Two", "password": "secret-password-88", "role": "ANALYST"},
    ).json()
    u_disabled = seeded_client.post(
        "/api/v1/admin/users",
        headers=a_hdr,
        json={"username": "Analyst-Disabled", "full_name": "Disabled User", "password": "secret-password-99", "role": "ANALYST"},
    ).json()
    disabled_row = db_session.scalar(select(User).where(User.id == UUID(u_disabled["id"])))
    assert disabled_row is not None
    disabled_row.is_active = False
    db_session.commit()

    # Assigning disabled user fails cleanly with 422
    dis_resp = seeded_client.post(
        "/api/v1/cases/FIR-402/assignments",
        headers=s_hdr,
        json={"user_id": u_disabled["id"], "access_level": "READ"},
    )
    assert dis_resp.status_code == 422

    # Role compatibility: Admin cannot grant ADMIN access_level to an ANALYST
    incompat_resp = seeded_client.post(
        "/api/v1/cases/FIR-402/assignments",
        headers=a_hdr,
        json={"user_id": u_active["id"], "access_level": "ADMIN"},
    )
    assert incompat_resp.status_code == 422

    # Supervisor lists assignable candidates (excludes disabled user & ADMINS)
    cand_resp = seeded_client.get("/api/v1/cases/FIR-402/team/candidates", headers=s_hdr)
    assert cand_resp.status_code == 200
    cand_usernames = {u["username"] for u in cand_resp.json()}
    assert "Analyst-008" in cand_usernames
    assert "Analyst-Disabled" not in cand_usernames
    assert "Admin-01" not in cand_usernames

    # Assign & revoke Analyst-008 with explicit auditable reason
    grant = seeded_client.post(
        "/api/v1/cases/FIR-402/assignments",
        headers=s_hdr,
        json={"user_id": u_active["id"], "access_level": "ANALYZE", "reason": "Add ANPR backup"},
    )
    assert grant.status_code == 201
    assert grant.json()["target_username"] == "Analyst-008"

    revoke = seeded_client.delete(
        f"/api/v1/cases/FIR-402/assignments/{u_active['id']}?reason=Rotation+completed",
        headers=s_hdr,
    )
    assert revoke.status_code == 204

    hist = seeded_client.get("/api/v1/cases/FIR-402/assignments/history", headers=s_hdr).json()
    assert len(hist) >= 2
    assert hist[0]["action"] == "REVOKED"
    assert hist[0]["reason"] == "Rotation completed"


def test_tasks_evidence_reviews_timeline_and_handover_non_mutation(
    seeded_client: TestClient,
    db_session: Session,
    test_passwords: dict[str, str],
) -> None:
    analyst_token = login_as(seeded_client, "Analyst-007", test_passwords["Analyst-007"])
    sup_token = login_as(seeded_client, "Supervisor-01", test_passwords["Supervisor-01"])
    a_hdr = {"Authorization": f"Bearer {analyst_token}"}
    s_hdr = {"Authorization": f"Bearer {sup_token}"}

    # Generate a frozen Milestone 9 report beforehand to prove handover never mutates it
    frozen_report = seeded_client.post(
        "/api/v1/cases/FIR-402/reports",
        headers=a_hdr,
        json={"analyst_notes": "Frozen report prior to M10 workflow"},
    ).json()

    ev_digests_before = {
        e.evidence_code: e.canonical_sha256 for e in db_session.scalars(select(EvidenceRecord)).all()
    }
    block_hashes_before = {
        b.block_index: b.block_hash for b in db_session.scalars(select(ProvenanceBlock)).all()
    }

    analyst = db_session.scalar(select(User).where(User.username == "Analyst-007"))
    admin = db_session.scalar(select(User).where(User.username == "Admin-01"))
    assert analyst is not None and admin is not None

    # Assigning task to user NOT assigned to FIR-402 blocked (422)
    bad_task = seeded_client.post(
        "/api/v1/cases/FIR-402/workflow/tasks",
        headers=a_hdr,
        json={"title": "Invalid assignee task", "assigned_to_user_id": str(admin.id), "priority": "HIGH"},
    )
    assert bad_task.status_code == 422

    # Create overdue CRITICAL task + completed HIGH task
    past_due = (datetime.now(UTC) - timedelta(days=2)).isoformat()
    t1 = seeded_client.post(
        "/api/v1/cases/FIR-402/workflow/tasks",
        headers=a_hdr,
        json={
            "title": "Verify CDR cell tower overlap",
            "assigned_to_user_id": str(analyst.id),
            "priority": "CRITICAL",
            "due_at": past_due,
        },
    )
    assert t1.status_code == 201
    t1_id = t1.json()["id"]
    assert t1.json()["is_overdue"] is True

    # Complete task
    comp = seeded_client.patch(
        f"/api/v1/cases/FIR-402/workflow/tasks/{t1_id}",
        headers=a_hdr,
        json={"status": "COMPLETED", "completion_notes": "Matched TWR-GGN-CYB-09 logs."},
    )
    assert comp.status_code == 200
    assert comp.json()["status"] == "COMPLETED"
    assert comp.json()["is_overdue"] is False

    # Case isolation on tasks: cannot modify FIR-402 task via FIR-999 or nonexistent case
    assert (
        seeded_client.patch(
            f"/api/v1/cases/FIR-999/workflow/tasks/{t1_id}",
            headers=a_hdr,
            json={"status": "CANCELLED"},
        ).status_code
        == 403
    )

    # Filter tasks by status
    done_tasks = seeded_client.get(
        "/api/v1/cases/FIR-402/workflow/tasks?status=COMPLETED",
        headers=a_hdr,
    ).json()
    assert len(done_tasks) == 1

    # Evidence review queue & appending multiple review observations without mutating evidence
    q_before = seeded_client.get("/api/v1/cases/FIR-402/workflow/evidence-reviews", headers=a_hdr).json()
    assert len(q_before) > 0
    ev_code = q_before[0]["evidence"]["evidence_code"]

    r1 = seeded_client.post(
        f"/api/v1/cases/FIR-402/workflow/evidence-reviews/{ev_code}",
        headers=a_hdr,
        json={
            "review_status": "REQUIRES_FURTHER_INVESTIGATION",
            "annotation": "Timestamp cross-check pending carrier confirmation.",
            "decision_summary": "Awaiting carrier confirmation",
        },
    )
    assert r1.status_code == 201
    r2 = seeded_client.post(
        f"/api/v1/cases/FIR-402/workflow/evidence-reviews/{ev_code}",
        headers=s_hdr,
        json={
            "review_status": "REVIEWED",
            "annotation": "Carrier digest corroborated by supervisor.",
            "decision_summary": "Verified for file completeness",
        },
    )
    assert r2.status_code == 201

    q_after = seeded_client.get("/api/v1/cases/FIR-402/workflow/evidence-reviews", headers=a_hdr).json()
    target_entry = next(x for x in q_after if x["evidence"]["evidence_code"] == ev_code)
    assert target_entry["current_review_status"] == "REVIEWED"
    assert target_entry["review_count"] == 2

    # Activity timeline pagination & filtering (strictly FIR-402)
    tl = seeded_client.get(
        "/api/v1/cases/FIR-402/workflow/activity?action=TASK&limit=5&offset=0",
        headers=a_hdr,
    ).json()
    assert tl["case_code"] == "FIR-402"
    assert tl["total"] >= 2
    assert all("TASK" in item["action"] for item in tl["items"])
    assert seeded_client.get("/api/v1/cases/FIR-999/workflow/activity", headers=a_hdr).status_code == 403

    # Handover summary + JSON + PDF export
    handover = seeded_client.get(
        "/api/v1/cases/FIR-402/workflow/handover?analyst_notes=Night+shift+handoff",
        headers=a_hdr,
    )
    assert handover.status_code == 200
    h_json = handover.json()
    assert "does not establish case completeness" in h_json["restraint_and_completeness_notice"].lower()
    assert h_json["latest_report_reference"]["report_code"] == frozen_report["report_code"]
    assert h_json["analyst_handover_notes"] == "Night shift handoff"

    h_pdf = seeded_client.get(
        "/api/v1/cases/FIR-402/workflow/handover/export/pdf?analyst_notes=Night+shift+handoff",
        headers=a_hdr,
    )
    assert h_pdf.status_code == 200
    assert h_pdf.content.startswith(b"%PDF-1.4")

    # Frozen M9 report, original EvidenceRecords, and ProvenanceBlocks remain 100% untouched
    refetched_report = seeded_client.get(
        f"/api/v1/cases/FIR-402/reports/{frozen_report['id']}",
        headers=a_hdr,
    )
    assert refetched_report.status_code == 200
    assert refetched_report.json()["snapshot_sha256"] == frozen_report["snapshot_sha256"]

    db_session.expire_all()
    assert {
        e.evidence_code: e.canonical_sha256 for e in db_session.scalars(select(EvidenceRecord)).all()
    } == ev_digests_before
    assert {
        b.block_index: b.block_hash for b in db_session.scalars(select(ProvenanceBlock)).all()
    } == block_hashes_before


def test_supervisor_cannot_self_approve_if_submitter(
    seeded_client: TestClient,
    test_passwords: dict[str, str],
) -> None:
    sup_token = login_as(seeded_client, "Supervisor-01", test_passwords["Supervisor-01"])
    s_hdr = {"Authorization": f"Bearer {sup_token}"}

    # Supervisor puts FIR-402 into UNDER_REVIEW themselves
    sub = seeded_client.post(
        "/api/v1/cases/FIR-402/workflow/lifecycle",
        headers=s_hdr,
        json={"target_status": "UNDER_REVIEW", "reason": "Self-submitted check"},
    )
    assert sub.status_code == 200

    # Separation of duties blocks self-approval of APPROVED_FOR_CLOSURE (403)
    self_approve = seeded_client.post(
        "/api/v1/cases/FIR-402/workflow/supervisor-review",
        headers=s_hdr,
        json={"decision": "APPROVED_FOR_CLOSURE", "notes": "Attempting self approval"},
    )
    assert self_approve.status_code == 403


def test_closure_readiness_policy_blockers_exceptions_tamper_and_staleness(
    seeded_client: TestClient,
    db_session: Session,
    test_passwords: dict[str, str],
) -> None:
    analyst_token = login_as(seeded_client, "Analyst-007", test_passwords["Analyst-007"])
    sup_token = login_as(seeded_client, "Supervisor-01", test_passwords["Supervisor-01"])
    a_hdr = {"Authorization": f"Bearer {analyst_token}"}
    s_hdr = {"Authorization": f"Bearer {sup_token}"}

    # Ingest a fuzzy near-match record so an unresolved EntityResolutionCandidate (PENDING_REVIEW) exists
    ing_res = seeded_client.post(
        "/api/v1/cases/FIR-402/ingestion/records",
        headers=a_hdr,
        json={
            "batch_label": "closure-audit-fuzzy-intake",
            "source_name": "synthetic-audit-intake",
            "records": [
                {
                    "source_type": "FIR",
                    "external_record_id": "FIR-402-CLOSURE-CAND-1",
                    "source_agency": "Synthetic Crime Branch",
                    "occurred_at": "2026-04-10T10:00:00Z",
                    "title": "Fuzzy Candidate Mention",
                    "narrative": "Supplementary mention of Arjun K Mehta near Sector 18.",
                    "suspect_name": "Mr. Arjun K Mehta",
                    "phone_number": "098110-23451",
                }
            ],
        },
    )
    assert ing_res.status_code == 201
    assert ing_res.json()["resolution_candidates_flagged"] >= 1

    # Generate verified report for FIR-402 so provenance & report mandatory gate start clean
    rpt = seeded_client.post(
        "/api/v1/cases/FIR-402/reports",
        headers=a_hdr,
        json={"analyst_notes": "Baseline closure audit report"},
    )
    assert rpt.status_code == 201
    assert rpt.json()["provenance_status"] == "VERIFIED"

    # Create an OPEN task + move a second task to BLOCKED; leave evidence unreviewed + entity candidates pending
    t_open = seeded_client.post(
        "/api/v1/cases/FIR-402/workflow/tasks",
        headers=a_hdr,
        json={"title": "Audit Open Task", "priority": "MEDIUM"},
    ).json()
    t_blocked = seeded_client.post(
        "/api/v1/cases/FIR-402/workflow/tasks",
        headers=a_hdr,
        json={"title": "Audit Blocked Task", "priority": "HIGH"},
    ).json()
    assert (
        seeded_client.patch(
            f"/api/v1/cases/FIR-402/workflow/tasks/{t_blocked['id']}",
            headers=a_hdr,
            json={"status": "BLOCKED", "completion_notes": "Awaiting external subpoena."},
        ).status_code
        == 200
    )

    # Submit UNDER_REVIEW
    assert (
        seeded_client.post(
            "/api/v1/cases/FIR-402/workflow/lifecycle",
            headers=a_hdr,
            json={"target_status": "UNDER_REVIEW", "reason": "Submit for readiness security audit"},
        ).status_code
        == 200
    )

    r_initial = seeded_client.get("/api/v1/cases/FIR-402/workflow/readiness", headers=s_hdr).json()
    mandatory_codes = {b["code"] for b in r_initial["mandatory_blockers"]}
    overridable_codes = {b["code"] for b in r_initial["overridable_blockers"]}
    assert "BLOCKED_TASKS" in mandatory_codes
    assert {"OPEN_TASKS", "PENDING_EVIDENCE_REVIEWS", "UNRESOLVED_ENTITY_CANDIDATES"}.issubset(
        overridable_codes
    )
    assert r_initial["can_close_with_exception"] is False

    # 1. BLOCKED task rejects closure EVEN WITH exception flag + justification (409)
    res_blocked = seeded_client.post(
        "/api/v1/cases/FIR-402/workflow/supervisor-review",
        headers=s_hdr,
        json={
            "decision": "APPROVED_FOR_CLOSURE",
            "notes": "Attempt closure despite blocked task.",
            "allow_readiness_exception": True,
            "exception_justification": "Attempting to override a mandatory blocked task gate.",
        },
    )
    assert res_blocked.status_code == 409
    assert res_blocked.json()["error"]["code"] == "CLOSURE_READINESS_BLOCKED"

    # Complete the BLOCKED task so only overridable blockers remain
    assert (
        seeded_client.patch(
            f"/api/v1/cases/FIR-402/workflow/tasks/{t_blocked['id']}",
            headers=a_hdr,
            json={"status": "COMPLETED", "completion_notes": "Subpoena cleared."},
        ).status_code
        == 200
    )

    # 2. Check staleness guard: submitting old readiness_digest rejects cleanly (409)
    stale_attempt = seeded_client.post(
        "/api/v1/cases/FIR-402/workflow/supervisor-review",
        headers=s_hdr,
        json={
            "decision": "APPROVED_FOR_CLOSURE",
            "notes": "Using stale pre-completion digest.",
            "expected_readiness_digest": r_initial["readiness_digest"],
            "allow_readiness_exception": True,
            "exception_justification": "Justified override on stale digest should fail staleness check.",
        },
    )
    assert stale_attempt.status_code == 409
    assert stale_attempt.json()["error"]["details"]["reason"] == "STALE_READINESS_SNAPSHOT"

    # 3. Tamper one EvidenceRecord payload in DB -> live_provenance_status becomes FAILED -> hard block (409)
    ev_row = db_session.scalar(
        select(EvidenceRecord).join(Case, EvidenceRecord.case_id == Case.id).where(Case.case_code == "FIR-402")
    )
    assert ev_row is not None
    original_payload = dict(ev_row.raw_payload)
    ev_row.raw_payload = {**original_payload, "_tamper": "closure-audit-tamper"}
    db_session.commit()

    r_tampered = seeded_client.get("/api/v1/cases/FIR-402/workflow/readiness", headers=s_hdr).json()
    assert r_tampered["live_provenance_status"] == "FAILED"
    assert "PROVENANCE_FAILED" in {b["code"] for b in r_tampered["mandatory_blockers"]}

    tampered_close = seeded_client.post(
        "/api/v1/cases/FIR-402/workflow/supervisor-review",
        headers=s_hdr,
        json={
            "decision": "APPROVED_FOR_CLOSURE",
            "notes": "Attempt closure while live evidence provenance is compromised.",
            "allow_readiness_exception": True,
            "exception_justification": "Attempting to close despite provenance failure must fail.",
        },
    )
    assert tampered_close.status_code == 409
    assert tampered_close.json()["error"]["code"] == "CLOSURE_READINESS_BLOCKED"

    # Restore exact original payload so provenance recovers cleanly
    ev_row.raw_payload = original_payload
    db_session.commit()

    # 4. Overridable blockers (open task, pending evidence reviews, unresolved candidates) block default closure (409)
    r_fresh = seeded_client.get("/api/v1/cases/FIR-402/workflow/readiness", headers=s_hdr).json()
    assert r_fresh["live_provenance_status"] == "VERIFIED"
    assert r_fresh["can_close_with_exception"] is True

    default_blocked = seeded_client.post(
        "/api/v1/cases/FIR-402/workflow/supervisor-review",
        headers=s_hdr,
        json={
            "decision": "APPROVED_FOR_CLOSURE",
            "notes": "Closing without exception despite open task & pending reviews.",
            "expected_readiness_digest": r_fresh["readiness_digest"],
        },
    )
    assert default_blocked.status_code == 409
    assert default_blocked.json()["error"]["code"] == "CLOSURE_READINESS_BLOCKED"

    # 5. Insufficient exception justification (< 15 chars) rejected (422) & audited as DENIED
    short_exc = seeded_client.post(
        "/api/v1/cases/FIR-402/workflow/supervisor-review",
        headers=s_hdr,
        json={
            "decision": "APPROVED_FOR_CLOSURE",
            "notes": "Short exception check",
            "expected_readiness_digest": r_fresh["readiness_digest"],
            "allow_readiness_exception": True,
            "exception_justification": "too short",
        },
    )
    assert short_exc.status_code == 422

    # 6. Complete t_open and submit valid explicit exception for remaining pending evidence & candidates -> 201 CLOSED
    assert (
        seeded_client.patch(
            f"/api/v1/cases/FIR-402/workflow/tasks/{t_open['id']}",
            headers=a_hdr,
            json={"status": "COMPLETED", "completion_notes": "Closed prior to documented exception."},
        ).status_code
        == 200
    )
    r_ready_exc = seeded_client.get("/api/v1/cases/FIR-402/workflow/readiness", headers=s_hdr).json()
    exc_justification = (
        "Core FIR/CDR/UPI evidence audited cleanly; remaining secondary records and fuzzy alias candidates deferred cleanly."
    )
    exc_close = seeded_client.post(
        "/api/v1/cases/FIR-402/workflow/supervisor-review",
        headers=s_hdr,
        json={
            "decision": "APPROVED_FOR_CLOSURE",
            "notes": "Approved with documented exception.",
            "expected_readiness_digest": r_ready_exc["readiness_digest"],
            "allow_readiness_exception": True,
            "exception_justification": exc_justification,
        },
    )
    assert exc_close.status_code == 201
    exc_json = exc_close.json()
    assert exc_json["exception_approved"] is True
    assert exc_json["exception_justification"] == exc_justification
    assert set(exc_json["overridden_blockers"]) == {
        "PENDING_EVIDENCE_REVIEWS",
        "UNRESOLVED_ENTITY_CANDIDATES",
    }

    # Verify DENIED audit logs exist for every blocked attempt above
    denied_decisions = db_session.scalars(
        select(AuditLog).where(
            AuditLog.case_code_requested == "FIR-402",
            AuditLog.action == "SUPERVISOR_DECISION",
            AuditLog.decision == AuditDecision.DENIED,
        )
    ).all()
    assert len(denied_decisions) >= 4
