"""Deterministic canonical JSON serialization and PostgreSQL SHA-256 hash-chain verification."""

import copy
import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any


def canonical_json(payload: dict[str, Any]) -> str:
    """Produce deterministic canonical JSON string regardless of dict key order."""
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)


def canonical_report_snapshot_sha256(snapshot_payload: dict[str, Any]) -> str:
    """Compute deterministic SHA-256 digest of a report snapshot without mutating caller state."""
    normalized = copy.deepcopy(snapshot_payload)
    meta = normalized.get("metadata")
    if isinstance(meta, dict):
        meta["snapshot_sha256"] = ""
    return sha256_digest(canonical_json(normalized))


def sha256_digest(text: str) -> str:
    """Compute lowercase hexadecimal SHA-256 digest."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def hash_canonical_payload(payload: dict[str, Any]) -> str:
    """Compute SHA-256 digest over a canonicalized dictionary payload."""
    return sha256_digest(canonical_json(payload))


def compute_provenance_block_hash(
    *,
    block_index: int,
    case_id: str,
    evidence_id: str,
    record_hash: str,
    prev_block_hash: str,
    anchored_at: datetime,
) -> str:
    """Compute deterministic block hash binding index, evidence hash, and previous block hash."""
    norm_ts = (
        anchored_at.replace(tzinfo=UTC)
        if anchored_at.tzinfo is None
        else anchored_at.astimezone(UTC)
    )
    return hash_canonical_payload(
        {
            "block_index": block_index,
            "case_id": case_id,
            "evidence_id": evidence_id,
            "record_hash": record_hash,
            "prev_block_hash": prev_block_hash,
            "anchored_at": norm_ts.isoformat(),
        }
    )


@dataclass(frozen=True)
class ChainBlockInput:
    """Pure input DTO representing a persisted ProvenanceBlock + its EvidenceRecord."""

    block_index: int
    case_id: str
    evidence_id: str
    evidence_code: str
    record_hash: str
    prev_block_hash: str
    block_hash: str
    anchored_at: datetime
    evidence_canonical_sha256: str
    raw_payload: dict[str, Any]


@dataclass(frozen=True)
class ChainVerificationIssue:
    """Specific integrity discrepancy detected while verifying the SHA-256 hash chain."""

    block_index: int | None
    evidence_code: str | None
    issue_type: str
    detail: str


@dataclass(frozen=True)
class ChainVerificationResult:
    """Outcome of verifying an evidence item or an entire SHA-256 provenance chain."""

    verified: bool
    status: str
    total_blocks_checked: int
    issues: list[ChainVerificationIssue]
    honesty_note: str = (
        "Verified via a PostgreSQL-backed SHA-256 hash chain for tamper-evident provenance; "
        "not immutable and not equivalent to distributed blockchain consensus."
    )


def verify_provenance_chain(blocks: list[ChainBlockInput]) -> ChainVerificationResult:
    """Verify full hash-chain linkage, sequential block indices, block hashes, and payload hashes."""
    if not blocks:
        return ChainVerificationResult(
            verified=True,
            status="EMPTY_CHAIN",
            total_blocks_checked=0,
            issues=[],
        )

    ordered = sorted(blocks, key=lambda b: b.block_index)
    issues: list[ChainVerificationIssue] = []
    expected_prev_hash = "0" * 64

    for expected_index, blk in enumerate(ordered):
        if blk.block_index != expected_index:
            issues.append(
                ChainVerificationIssue(
                    block_index=blk.block_index,
                    evidence_code=blk.evidence_code,
                    issue_type="MISSING_OR_REORDERED_BLOCK",
                    detail=(
                        f"Expected sequential block_index {expected_index}, "
                        f"found {blk.block_index}."
                    ),
                )
            )

        if blk.prev_block_hash != expected_prev_hash:
            issues.append(
                ChainVerificationIssue(
                    block_index=blk.block_index,
                    evidence_code=blk.evidence_code,
                    issue_type="PREV_HASH_MISMATCH",
                    detail=(
                        f"Block #{blk.block_index} prev_block_hash does not match "
                        f"preceding block hash."
                    ),
                )
            )

        recomputed_payload_hash = hash_canonical_payload(blk.raw_payload)
        if recomputed_payload_hash != blk.record_hash or recomputed_payload_hash != blk.evidence_canonical_sha256:
            issues.append(
                ChainVerificationIssue(
                    block_index=blk.block_index,
                    evidence_code=blk.evidence_code,
                    issue_type="PAYLOAD_HASH_MISMATCH",
                    detail=(
                        f"Evidence '{blk.evidence_code}' payload SHA-256 does not match "
                        f"anchored record_hash at block #{blk.block_index}."
                    ),
                )
            )

        recomputed_block_hash = compute_provenance_block_hash(
            block_index=blk.block_index,
            case_id=blk.case_id,
            evidence_id=blk.evidence_id,
            record_hash=blk.record_hash,
            prev_block_hash=blk.prev_block_hash,
            anchored_at=blk.anchored_at,
        )
        if recomputed_block_hash != blk.block_hash:
            issues.append(
                ChainVerificationIssue(
                    block_index=blk.block_index,
                    evidence_code=blk.evidence_code,
                    issue_type="BLOCK_HASH_MISMATCH",
                    detail=f"Block #{blk.block_index} header digest does not match stored block_hash.",
                )
            )

        expected_prev_hash = blk.block_hash

    verified = len(issues) == 0
    return ChainVerificationResult(
        verified=verified,
        status="CHAIN_VERIFIED" if verified else "INTEGRITY_MISMATCH",
        total_blocks_checked=len(ordered),
        issues=issues,
    )
