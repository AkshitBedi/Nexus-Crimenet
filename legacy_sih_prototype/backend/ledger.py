"""
Nexus-CrimeNet: Blockchain Trust & Governance Prototype
Phase 6: Fabric-Compatible Trust-Layer Prototype (Permissioned Ledger Simulation)
"""

import json
import hashlib
from datetime import datetime, timezone
from backend.data import EVIDENCE_RECORDS, AUTHORIZATION_REGISTRY

def canonical_json(data: dict) -> str:
    """Produces deterministic serialized JSON string for cryptographic hashing."""
    return json.dumps(data, sort_keys=True, separators=(',', ':'))

def sha256_hash(payload: str) -> str:
    """Computes standard SHA-256 digest."""
    return hashlib.sha256(payload.encode('utf-8')).hexdigest()

class PermissionedLedger:
    def __init__(self):
        self.evidence_chain = []
        self.audit_log = []
        self.tamper_overrides = {} # Used only for demonstration of tamper detection
        self._genesis()

    def _genesis(self):
        genesis_block = {
            "block_index": 0,
            "type": "GENESIS",
            "prev_hash": "0" * 64,
            "timestamp": "2026-01-01T00:00:00Z",
            "payload_hash": sha256_hash("NEXUS-CRIMENET-FABRIC-GENESIS-CHANNEL-FIR402"),
            "block_hash": sha256_hash("GENESIS-BLOCK-0")
        }
        self.evidence_chain.append(genesis_block)
        
        # Anchor all synthetic evidence records
        prev = genesis_block["block_hash"]
        for evid, record in EVIDENCE_RECORDS.items():
            rec_json = canonical_json(record)
            rec_hash = sha256_hash(rec_json)
            block_index = len(self.evidence_chain)
            block = {
                "block_index": block_index,
                "type": "EVIDENCE_ANCHOR",
                "evidence_id": evid,
                "case_id": record.get("case_id", "FIR-402"),
                "source": record.get("source", "Authorized Agency"),
                "record_hash": rec_hash,
                "prev_hash": prev,
                "timestamp": record.get("timestamp", datetime.now(timezone.utc).isoformat()),
            }
            block["block_hash"] = sha256_hash(canonical_json(block))
            self.evidence_chain.append(block)
            prev = block["block_hash"]

    def verify_evidence(self, evidence_id: str, test_tamper: bool = False) -> dict:
        """
        Re-hashes the current evidence record in real-time and verifies against the anchored hash.
        """
        raw_record = EVIDENCE_RECORDS.get(evidence_id)
        if not raw_record:
            return {
                "verified": False,
                "status": "NOT_FOUND",
                "status_label": "⚠ EVIDENCE NOT IN REGISTRY",
                "evidence_id": evidence_id,
                "error": f"Evidence ID '{evidence_id}' does not exist."
            }

        anchor_block = next((b for b in self.evidence_chain if b.get("evidence_id") == evidence_id), None)
        if not anchor_block:
            return {
                "verified": False,
                "status": "NOT_ANCHORED",
                "status_label": "⚠ EVIDENCE NOT ANCHORED",
                "evidence_id": evidence_id
            }

        anchored_hash = anchor_block["record_hash"]

        # If test_tamper is requested, simulate an altered record
        working_record = dict(raw_record)
        if test_tamper or evidence_id in self.tamper_overrides:
            working_record["amount_inr"] = 9999999.0
            working_record["unauthorized_edit"] = "TAMP_MALICIOUS_ALTERATION"

        current_json = canonical_json(working_record)
        computed_hash = sha256_hash(current_json)

        is_match = (computed_hash == anchored_hash)

        return {
            "verified": is_match,
            "status": "VERIFIED" if is_match else "TAMPER_DETECTED",
            "status_label": "✓ HASH VERIFIED" if is_match else "⚠ INTEGRITY MISMATCH",
            "evidence_id": evidence_id,
            "case_id": raw_record.get("case_id"),
            "source": raw_record.get("source"),
            "ledger_type": "Fabric-compatible trust-layer prototype (Permissioned Ledger)",
            "block_index": anchor_block["block_index"],
            "anchored_hash": anchored_hash,
            "computed_hash": computed_hash,
            "provenance": "✓ Verified: Provenance intact via Cryptographic Ledger Anchor Block #" + str(anchor_block["block_index"]) if is_match else "⚠ ALERT: Record hash does not match immutable ledger block!",
            "timestamp": anchor_block["timestamp"]
        }

    def toggle_tamper_demo(self, evidence_id: str, enable: bool):
        if enable:
            self.tamper_overrides[evidence_id] = True
        else:
            self.tamper_overrides.pop(evidence_id, None)

    def check_authorization(self, officer_id: str, case_id: str, query_text: str) -> dict:
        """
        Enforces case-bound query authorization check before graph query access.
        Smart-contract style policy check + immutable audit logging.
        """
        officer = AUTHORIZATION_REGISTRY.get(officer_id)
        is_officer_valid = officer is not None
        is_case_authorized = is_officer_valid and (case_id in officer.get("authorized_cases", []))

        audit_id = f"AUD-{len(self.audit_log) + 1001:04d}"
        now_ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

        if is_case_authorized:
            status = "AUTHORIZED"
            status_label = "✓ CASE AUTHORIZATION VERIFIED"
            reason = f"Active judicial/case warrant registered for {officer['role']} ({officer['officer_name']})."
        elif is_officer_valid:
            status = "DENIED"
            status_label = "✗ QUERY DENIED"
            reason = f"No active authorization for requested case ({case_id}). Access restricted by case-bound policy engine."
        else:
            status = "DENIED"
            status_label = "✗ OFFICER AUTHENTICATION FAILED"
            reason = "Invalid investigator credentials or unknown officer identity."

        audit_entry = {
            "audit_id": audit_id,
            "officer_id": officer_id,
            "officer_name": officer["officer_name"] if officer else "UNKNOWN",
            "role": officer["role"] if officer else "N/A",
            "case_id": case_id,
            "query": query_text,
            "timestamp": now_ts,
            "status": status,
            "status_label": status_label,
            "reason": reason,
            "ledger_anchor_hash": sha256_hash(f"{audit_id}-{officer_id}-{case_id}-{status}-{now_ts}")[:16] + "..."
        }

        self.audit_log.insert(0, audit_entry) # Most recent first

        return {
            "authorized": is_case_authorized,
            "status": status,
            "status_label": status_label,
            "reason": reason,
            "audit": audit_entry
        }

    def get_audit_trail(self) -> list:
        return self.audit_log

# Singleton instance
ledger_instance = PermissionedLedger()
