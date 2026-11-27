"""Tamper-evident PostgreSQL SHA-256 hash-chain provenance verification service."""

from datetime import datetime
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.exceptions import NotFoundError
from app.domain.enums import AuditDecision
from app.domain.provenance import (
    ChainBlockInput,
    ChainVerificationIssue,
    hash_canonical_payload,
    verify_provenance_chain,
)
from app.models.case import Case
from app.models.evidence import EvidenceRecord
from app.models.provenance import ProvenanceBlock
from app.models.user import User
from app.repositories.investigation_repo import EvidenceRepository
from app.repositories.provenance_repo import ProvenanceRepository
from app.schemas.milestone4 import ChainIssueSchema, EvidenceVerificationResponse
from app.services.audit_service import AuditService


class ProvenanceService:
    """Anchors evidence digests and verifies hash-chain integrity without altering stored records."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.prov_repo = ProvenanceRepository(db)
        self.evidence_repo = EvidenceRepository(db)
        self.audit = AuditService(db)

    def anchor_evidence(
        self,
        *,
        case_id: UUID,
        evidence: EvidenceRecord,
        anchored_at: datetime | None = None,
    ) -> ProvenanceBlock:
        return self.prov_repo.append_block_concurrency_safe(
            case_id=case_id,
            evidence_id=evidence.id,
            record_hash=evidence.canonical_sha256,
            anchored_at=anchored_at or evidence.occurred_at,
        )

    def verify_evidence_in_case(
        self,
        *,
        case: Case,
        actor: User,
        evidence_code: str,
        simulate_tamper: bool = False,
        verify_full_chain: bool = True,
    ) -> EvidenceVerificationResponse:
        evidence = self.evidence_repo.get_by_code_in_case(case.id, evidence_code)
        if evidence is None:
            raise NotFoundError(
                f"Evidence '{evidence_code}' was not found in case '{case.case_code}'",
                details={"case_code": case.case_code, "evidence_code": evidence_code},
            )

        target_block = self.prov_repo.get_by_evidence_id(case.id, evidence.id)

        # Build working payload in memory; tamper simulation NEVER mutates database rows
        working_payload = dict(evidence.raw_payload)
        if simulate_tamper:
            working_payload["_synthetic_tamper_simulation"] = "ALTERED_FOR_INTEGRITY_CHECK"

        recomputed_payload_hash = hash_canonical_payload(working_payload)

        issues: list[ChainVerificationIssue] = []
        total_checked = 0
        chain_verified = True

        if target_block is None:
            issues.append(
                ChainVerificationIssue(
                    block_index=None,
                    evidence_code=evidence.evidence_code,
                    issue_type="MISSING_PROVENANCE_BLOCK",
                    detail=f"No provenance block exists for evidence '{evidence.evidence_code}'.",
                )
            )
            chain_verified = False
            block_index = -1
            anchored_record_hash = ""
            block_hash = ""
            prev_block_hash = ""
        else:
            block_index = target_block.block_index
            anchored_record_hash = target_block.record_hash
            block_hash = target_block.block_hash
            prev_block_hash = target_block.prev_block_hash

            if verify_full_chain:
                rows = self.prov_repo.list_chain_with_evidence()
                chain_inputs: list[ChainBlockInput] = []
                for blk, ev in rows:
                    ev_payload = working_payload if ev.id == evidence.id else dict(ev.raw_payload)
                    chain_inputs.append(
                        ChainBlockInput(
                            block_index=blk.block_index,
                            case_id=str(blk.case_id),
                            evidence_id=str(blk.evidence_id),
                            evidence_code=(
                                ev.evidence_code if blk.case_id == case.id else "REDACTED_CROSS_CASE_BLOCK"
                            ),
                            record_hash=blk.record_hash,
                            prev_block_hash=blk.prev_block_hash,
                            block_hash=blk.block_hash,
                            anchored_at=blk.anchored_at,
                            evidence_canonical_sha256=ev.canonical_sha256,
                            raw_payload=ev_payload,
                        )
                    )
                chain_res = verify_provenance_chain(chain_inputs)
                total_checked = chain_res.total_blocks_checked
                chain_verified = chain_res.verified
                issues.extend(chain_res.issues)
            else:
                total_checked = 1
                single_res = verify_provenance_chain(
                    [
                        ChainBlockInput(
                            block_index=target_block.block_index,
                            case_id=str(target_block.case_id),
                            evidence_id=str(target_block.evidence_id),
                            evidence_code=evidence.evidence_code,
                            record_hash=target_block.record_hash,
                            prev_block_hash=target_block.prev_block_hash,
                            block_hash=target_block.block_hash,
                            anchored_at=target_block.anchored_at,
                            evidence_canonical_sha256=evidence.canonical_sha256,
                            raw_payload=working_payload,
                        )
                    ]
                )
                # Ignore genesis prev_hash mismatch if verifying single non-zero block standalone
                for iss in single_res.issues:
                    if target_block.block_index > 0 and iss.issue_type in (
                        "MISSING_OR_REORDERED_BLOCK",
                        "PREV_HASH_MISMATCH",
                    ):
                        continue
                    issues.append(iss)
                chain_verified = len(issues) == 0

        target_hash_matches = (
            target_block is not None
            and recomputed_payload_hash == target_block.record_hash
            and recomputed_payload_hash == evidence.canonical_sha256
        )
        overall_verified = target_hash_matches and chain_verified and len(issues) == 0
        status_label = "HASH_VERIFIED" if overall_verified else "INTEGRITY_MISMATCH"

        self.audit.record_event(
            user_id=actor.id,
            case_id=case.id,
            case_code_requested=case.case_code,
            action="PROVENANCE_VERIFY",
            resource=f"/api/v1/cases/{case.case_code}/evidence/{evidence.evidence_code}/verify",
            query_summary=(
                f"Verified '{evidence.evidence_code}': status={status_label}, "
                f"simulate_tamper={simulate_tamper}, blocks_checked={total_checked}"
            ),
            decision=AuditDecision.AUTHORIZED,
            decision_reason=f"Provenance verification executed ({status_label})",
        )

        return EvidenceVerificationResponse(
            case_code=case.case_code,
            evidence_code=evidence.evidence_code,
            verified=overall_verified,
            status=status_label,
            simulate_tamper=simulate_tamper,
            block_index=block_index,
            anchored_record_hash=anchored_record_hash,
            recomputed_payload_hash=recomputed_payload_hash,
            block_hash=block_hash,
            prev_block_hash=prev_block_hash,
            chain_verified=chain_verified,
            total_blocks_checked=total_checked,
            issues=[
                ChainIssueSchema(
                    block_index=i.block_index,
                    evidence_code=i.evidence_code,
                    issue_type=i.issue_type,
                    detail=i.detail,
                )
                for i in issues
            ],
            honesty_note=(
                "PostgreSQL-backed SHA-256 hash chain for tamper-evident provenance; "
                "not immutable and not equivalent to distributed blockchain consensus."
            ),
        )
