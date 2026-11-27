"""Idempotent deterministic synthetic data seeder for Nexus-CrimeNet 2.0.

Recreates the synthetic FIR-402 ("Interstate Extortion Network") and FIR-999
(restricted case) scenarios from the original SIH prototype without hardcoding
passwords into source control.
"""

import argparse
import json
import os
import secrets
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import hash_password
from app.db.session import SessionLocal
from app.domain.enums import (
    AccessLevel,
    BatchStatus,
    CaseStatus,
    EntityType,
    EvidenceSourceType,
    RelationshipType,
    UserRole,
)
from app.domain.provenance import hash_canonical_payload
from app.models import (
    Case,
    CaseAssignment,
    Entity,
    EvidenceRecord,
    IngestionBatch,
    ProvenanceBlock,
    Relationship,
    SourceRecord,
    User,
)


@dataclass
class SeedResult:
    """Summary of seeded/existing records and generated dev passwords."""

    users_created: int = 0
    cases_created: int = 0
    assignments_created: int = 0
    entities_created: int = 0
    evidence_created: int = 0
    relationships_created: int = 0
    provenance_blocks_created: int = 0
    generated_passwords: dict[str, str] = field(default_factory=dict)


def _ts(iso_str: str) -> datetime:
    return datetime.fromisoformat(iso_str.replace("Z", "+00:00"))


# Deterministic FIR-402 synthetic entities derived from legacy_sih_prototype/backend/data.py
FIR402_ENTITIES: list[dict[str, Any]] = [
    {"ref": "P01", "type": EntityType.PERSON, "key": "person:p01_arjun_mehta", "label": "Arjun Mehta", "attrs": {"role_hint": "Primary Subject / Investigation Priority", "city": "New Delhi"}},
    {"ref": "P02", "type": EntityType.PERSON, "key": "person:p02_bilal_khan", "label": "Bilal Khan", "attrs": {"role_hint": "Potential Bridge / Logistics Intermediary", "city": "Gurugram"}},
    {"ref": "P03", "type": EntityType.PERSON, "key": "person:p03_chandan_verma", "label": "Chandan Verma", "attrs": {"role_hint": "Shell Business Operator / Subgroup Coordinator", "city": "Noida"}},
    {"ref": "P04", "type": EntityType.PERSON, "key": "person:p04_deepak_rao", "label": "Deepak Rao", "attrs": {"role_hint": "Transport Fleet Manager", "city": "Noida"}},
    {"ref": "P05", "type": EntityType.PERSON, "key": "person:p05_esha_singh", "label": "Esha Singh", "attrs": {"role_hint": "Safehouse Lessor / Property Custodian", "city": "Noida"}},
    {"ref": "P06", "type": EntityType.PERSON, "key": "person:p06_farhan_ali", "label": "Farhan Ali", "attrs": {"role_hint": "Call Coordination Associate", "city": "Faridabad"}},
    {"ref": "P07", "type": EntityType.PERSON, "key": "person:p07_gaurav_sharma", "label": "Gaurav Sharma", "attrs": {"role_hint": "Account Mule / Transactor", "city": "Ghaziabad"}},
    {"ref": "PH01", "type": EntityType.PHONE, "key": "phone:+919811023451", "label": "+91 98110 23451 (Arjun)", "attrs": {"number": "+91 98110 23451"}},
    {"ref": "PH02", "type": EntityType.PHONE, "key": "phone:+919872054321", "label": "+91 98720 54321 (Bilal - Old)", "attrs": {"number": "+91 98720 54321"}},
    {"ref": "PH03", "type": EntityType.PHONE, "key": "phone:+919823011223", "label": "+91 98230 11223 (Chandan)", "attrs": {"number": "+91 98230 11223"}},
    {"ref": "PH04", "type": EntityType.PHONE, "key": "phone:+919834099887", "label": "+91 98340 99887 (Deepak)", "attrs": {"number": "+91 98340 99887"}},
    {"ref": "PH05", "type": EntityType.PHONE, "key": "phone:+919855044332", "label": "+91 98550 44332 (Esha)", "attrs": {"number": "+91 98550 44332"}},
    {"ref": "PH06", "type": EntityType.PHONE, "key": "phone:+919872054999", "label": "+91 98720 54999 (Bilal - New)", "attrs": {"number": "+91 98720 54999"}},
    {"ref": "PH07", "type": EntityType.PHONE, "key": "phone:+919899066778", "label": "+91 98990 66778 (Farhan)", "attrs": {"number": "+91 98990 66778"}},
    {"ref": "PH08", "type": EntityType.PHONE, "key": "phone:+919812377889", "label": "+91 98123 77889 (Gaurav)", "attrs": {"number": "+91 98123 77889"}},
    {"ref": "VH01", "type": EntityType.VEHICLE, "key": "vehicle:dl01ab4321", "label": "DL01AB4321 (White Scorpio SUV)", "attrs": {"reg_number": "DL01AB4321"}},
    {"ref": "VH02", "type": EntityType.VEHICLE, "key": "vehicle:hr26dk8899", "label": "HR26DK8899 (Dark Sedan)", "attrs": {"reg_number": "HR26DK8899"}},
    {"ref": "VH03", "type": EntityType.VEHICLE, "key": "vehicle:up16z1234", "label": "UP16Z1234 (Commercial Delivery Van)", "attrs": {"reg_number": "UP16Z1234"}},
    {"ref": "UPI01", "type": EntityType.FINANCIAL_ACCOUNT, "key": "upi:mehta.arjun@okhdfc", "label": "mehta.arjun@okhdfc", "attrs": {"bank": "HDFC Bank"}},
    {"ref": "UPI02", "type": EntityType.FINANCIAL_ACCOUNT, "key": "upi:bk.logistics@okicici", "label": "bk.logistics@okicici", "attrs": {"bank": "ICICI Bank"}},
    {"ref": "UPI03", "type": EntityType.FINANCIAL_ACCOUNT, "key": "upi:verma.trading@axisbank", "label": "verma.trading@axisbank", "attrs": {"bank": "Axis Bank"}},
    {"ref": "UPI04", "type": EntityType.FINANCIAL_ACCOUNT, "key": "upi:rao.trans@sbi", "label": "rao.trans@sbi", "attrs": {"bank": "State Bank of India"}},
    {"ref": "LOC01", "type": EntityType.LOCATION, "key": "location:loc01_connaught_place", "label": "Connaught Place, New Delhi", "attrs": {"zone": "Demand/Threat Zone"}},
    {"ref": "LOC02", "type": EntityType.LOCATION, "key": "location:loc02_sector18_noida", "label": "Sector 18, Noida", "attrs": {"zone": "Safehouse / Hub"}},
    {"ref": "LOC03", "type": EntityType.LOCATION, "key": "location:loc03_cyber_hub_gurugram", "label": "Cyber Hub, Gurugram", "attrs": {"zone": "Intermediary Meeting Area"}},
]

FIR402_EVIDENCE: list[dict[str, Any]] = [
    {
        "code": "FIR-402",
        "type": EvidenceSourceType.FIR,
        "agency": "Synthetic State Police Crime Branch / CCTNS Node DL-04",
        "occurred_at": "2026-01-10T10:30:00Z",
        "payload": {
            "evidence_id": "FIR-402",
            "title": "FIR No. 402/2026: Synthetic Interstate Extortion Scenario",
            "narrative": "Complainant reported extortion calls traced to +91 98110 23451 associated with Arjun Mehta near Connaught Place, New Delhi.",
        },
    },
    {
        "code": "CDR-1827",
        "type": EvidenceSourceType.CDR,
        "agency": "Synthetic Telecom Gateway",
        "occurred_at": "2026-01-14T11:42:00Z",
        "payload": {"evidence_id": "CDR-1827", "caller": "+91 98110 23451", "receiver": "+91 98720 54321", "duration_sec": 340, "cell_tower": "TWR-DL-CP-42"},
    },
    {
        "code": "CDR-1828",
        "type": EvidenceSourceType.CDR,
        "agency": "Synthetic Telecom Gateway",
        "occurred_at": "2026-01-15T19:15:00Z",
        "payload": {"evidence_id": "CDR-1828", "caller": "+91 98720 54321", "receiver": "+91 98110 23451", "duration_sec": 520, "cell_tower": "TWR-GGN-CYB-09"},
    },
    {
        "code": "UPI-881",
        "type": EvidenceSourceType.UPI,
        "agency": "Synthetic Financial Switch Audit",
        "occurred_at": "2026-02-10T14:22:15Z",
        "payload": {"evidence_id": "UPI-881", "sender_vpa": "bk.logistics@okicici", "receiver_vpa": "verma.trading@axisbank", "amount_inr": 150000.0},
    },
    {
        "code": "UPI-882",
        "type": EvidenceSourceType.UPI,
        "agency": "Synthetic Financial Switch Audit",
        "occurred_at": "2026-02-18T16:45:00Z",
        "payload": {"evidence_id": "UPI-882", "sender_vpa": "bk.logistics@okicici", "receiver_vpa": "verma.trading@axisbank", "amount_inr": 200000.0},
    },
    {
        "code": "LOC-442",
        "type": EvidenceSourceType.LOCATION_GEO,
        "agency": "Synthetic Cellular Geofencing",
        "occurred_at": "2026-03-04T12:00:00Z",
        "payload": {"evidence_id": "LOC-442", "location": "Sector 18, Noida", "participants": ["Chandan Verma", "Deepak Rao"]},
    },
    {
        "code": "ANPR-501",
        "type": EvidenceSourceType.VEHICLE_ANPR,
        "agency": "Synthetic Highway ANPR",
        "occurred_at": "2026-03-04T11:20:00Z",
        "payload": {"evidence_id": "ANPR-501", "vehicle_reg": "DL01AB4321", "toll_location": "DND Flyway Plaza - Sector 18 Exit"},
    },
    {
        "code": "CDR-2041",
        "type": EvidenceSourceType.CDR,
        "agency": "Synthetic Telecom Gateway",
        "occurred_at": "2026-03-05T14:10:00Z",
        "payload": {"evidence_id": "CDR-2041", "caller": "+91 98340 99887", "receiver": "+91 98550 44332", "duration_sec": 180},
    },
    {
        "code": "CDR-3105",
        "type": EvidenceSourceType.CDR,
        "agency": "Synthetic Telecom Gateway",
        "occurred_at": "2026-04-02T10:15:00Z",
        "payload": {"evidence_id": "CDR-3105", "caller": "+91 98720 54999", "receiver": "+91 98110 23451", "duration_sec": 415, "cell_tower": "TWR-GGN-CYB-09"},
    },
    {
        "code": "UPI-940",
        "type": EvidenceSourceType.UPI,
        "agency": "Synthetic Financial Switch Audit",
        "occurred_at": "2026-04-06T18:30:00Z",
        "payload": {"evidence_id": "UPI-940", "sender_vpa": "bk.logistics@okicici", "receiver_vpa": "verma.trading@axisbank", "amount_inr": 180000.0},
    },
]

# All 22 individual dated relationship observations preserved intact (no edge collapsing)
FIR402_RELATIONSHIPS: list[dict[str, Any]] = [
    {"code": "E01", "src": "P01", "tgt": "PH01", "type": RelationshipType.OWNS_PHONE, "label": "Registered Phone", "w": 1.0, "ev": "FIR-402", "at": "2026-01-10T10:30:00Z"},
    {"code": "E02", "src": "P01", "tgt": "UPI01", "type": RelationshipType.OWNS_ACCOUNT, "label": "Bank Account", "w": 1.0, "ev": "FIR-402", "at": "2026-01-10T10:30:00Z"},
    {"code": "E03", "src": "P01", "tgt": "LOC01", "type": RelationshipType.ASSOCIATED_LOCATION, "label": "Extortion Incident", "w": 0.85, "ev": "FIR-402", "at": "2026-01-10T10:30:00Z"},
    {"code": "E04", "src": "P02", "tgt": "PH02", "type": RelationshipType.OWNS_PHONE, "label": "Active Device", "w": 1.0, "ev": "CDR-1827", "at": "2026-01-14T11:42:00Z"},
    {"code": "E05", "src": "P01", "tgt": "P02", "type": RelationshipType.CDR_CALL, "label": "Repeated CDR Calls (4x)", "w": 0.90, "ev": "CDR-1827", "at": "2026-01-14T11:42:00Z"},
    {"code": "E06", "src": "P02", "tgt": "VH02", "type": RelationshipType.OWNS_VEHICLE, "label": "Vehicle Reg", "w": 0.80, "ev": "CDR-1828", "at": "2026-01-15T19:15:00Z"},
    {"code": "E07", "src": "P02", "tgt": "UPI02", "type": RelationshipType.OWNS_ACCOUNT, "label": "Intermediary Account", "w": 1.0, "ev": "UPI-881", "at": "2026-02-10T14:22:15Z"},
    {"code": "E08", "src": "P03", "tgt": "UPI03", "type": RelationshipType.OWNS_ACCOUNT, "label": "Shell Account", "w": 1.0, "ev": "UPI-881", "at": "2026-02-10T14:22:15Z"},
    {"code": "E09", "src": "P03", "tgt": "PH03", "type": RelationshipType.OWNS_PHONE, "label": "Registered Phone", "w": 1.0, "ev": "UPI-881", "at": "2026-02-10T14:22:15Z"},
    {"code": "E10", "src": "P02", "tgt": "P03", "type": RelationshipType.UPI_TRANSFER, "label": "UPI Transfer ₹1.5L", "w": 0.88, "ev": "UPI-881", "at": "2026-02-10T14:22:15Z"},
    {"code": "E11", "src": "UPI02", "tgt": "UPI03", "type": RelationshipType.UPI_TRANSFER, "label": "Transfers ₹1.5L + ₹2.0L", "w": 0.92, "ev": "UPI-882", "at": "2026-02-18T16:45:00Z"},
    {"code": "E12", "src": "P04", "tgt": "VH01", "type": RelationshipType.OWNS_VEHICLE, "label": "Fleet Vehicle", "w": 1.0, "ev": "ANPR-501", "at": "2026-03-04T11:20:00Z"},
    {"code": "E13", "src": "P04", "tgt": "PH04", "type": RelationshipType.OWNS_PHONE, "label": "Registered Phone", "w": 1.0, "ev": "CDR-2041", "at": "2026-03-05T14:10:00Z"},
    {"code": "E14", "src": "P03", "tgt": "P04", "type": RelationshipType.LOGISTICS_SIGHTING, "label": "Shared Vehicle & ANPR", "w": 0.82, "ev": "ANPR-501", "at": "2026-03-04T11:20:00Z"},
    {"code": "E15", "src": "P03", "tgt": "LOC02", "type": RelationshipType.ASSOCIATED_LOCATION, "label": "Safehouse Co-presence", "w": 0.85, "ev": "LOC-442", "at": "2026-03-04T12:00:00Z"},
    {"code": "E16", "src": "P04", "tgt": "LOC02", "type": RelationshipType.ASSOCIATED_LOCATION, "label": "Safehouse Co-presence", "w": 0.85, "ev": "LOC-442", "at": "2026-03-04T12:00:00Z"},
    {"code": "E17", "src": "P05", "tgt": "PH05", "type": RelationshipType.OWNS_PHONE, "label": "Registered Phone", "w": 1.0, "ev": "CDR-2041", "at": "2026-03-05T14:10:00Z"},
    {"code": "E18", "src": "P04", "tgt": "P05", "type": RelationshipType.CDR_CALL, "label": "Logistics Call", "w": 0.75, "ev": "CDR-2041", "at": "2026-03-05T14:10:00Z"},
    {"code": "E19", "src": "P05", "tgt": "LOC02", "type": RelationshipType.PROPERTY_CUSTODY, "label": "Property Custody", "w": 0.80, "ev": "LOC-442", "at": "2026-03-06T09:00:00Z"},
    {"code": "E20", "src": "P02", "tgt": "PH06", "type": RelationshipType.POTENTIAL_CONTINUITY, "label": "Burner Shift (+91 98720 54999)", "w": 0.78, "ev": "CDR-3105", "at": "2026-04-02T10:15:00Z"},
    {"code": "E21", "src": "PH06", "tgt": "P01", "type": RelationshipType.CDR_CALL, "label": "Re-established Contact", "w": 0.85, "ev": "CDR-3105", "at": "2026-04-02T10:15:00Z"},
    {"code": "E22", "src": "P02", "tgt": "P03", "type": RelationshipType.UPI_TRANSFER, "label": "Recurring Transfer ₹1.8L", "w": 0.89, "ev": "UPI-940", "at": "2026-04-06T18:30:00Z"},
]


def _get_or_create_user(
    db: Session,
    *,
    username: str,
    full_name: str,
    role: UserRole,
    env_password: str | None,
    result: SeedResult,
    reset_password: bool = False,
) -> User:
    existing = db.scalar(select(User).where(User.username == username))
    if existing is not None:
        if reset_password:
            raw_password = env_password if env_password else secrets.token_urlsafe(14)
            existing.password_hash = hash_password(raw_password)
            if not env_password:
                result.generated_passwords[username] = raw_password
            db.flush()
        return existing

    raw_password = env_password if env_password else secrets.token_urlsafe(14)
    if not env_password:
        result.generated_passwords[username] = raw_password

    user = User(
        username=username,
        full_name=full_name,
        password_hash=hash_password(raw_password),
        role=role,
        is_active=True,
    )
    db.add(user)
    db.flush()
    result.users_created += 1
    return user


def _get_or_create_case(
    db: Session,
    *,
    case_code: str,
    title: str,
    description: str,
    status: CaseStatus,
    result: SeedResult,
) -> Case:
    existing = db.scalar(select(Case).where(Case.case_code == case_code))
    if existing is not None:
        return existing

    case = Case(
        case_code=case_code,
        title=title,
        description=description,
        status=status,
        is_synthetic_demo=True,
    )
    db.add(case)
    db.flush()
    result.cases_created += 1
    return case


def _ensure_assignment(
    db: Session,
    *,
    user: User,
    case: Case,
    access_level: AccessLevel,
    granted_by: User | None,
    result: SeedResult,
    enforce_access_level: bool = False,
) -> None:
    existing = db.scalar(
        select(CaseAssignment).where(
            CaseAssignment.user_id == user.id,
            CaseAssignment.case_id == case.id,
        )
    )
    if existing is not None:
        if enforce_access_level and existing.access_level != access_level:
            existing.access_level = access_level
            db.flush()
        return

    db.add(
        CaseAssignment(
            user_id=user.id,
            case_id=case.id,
            access_level=access_level,
            granted_by=granted_by.id if granted_by is not None else None,
        )
    )
    db.flush()
    result.assignments_created += 1


def _next_block_state(db: Session) -> tuple[int, str]:
    last_block = db.scalar(
        select(ProvenanceBlock).order_by(ProvenanceBlock.block_index.desc()).limit(1)
    )
    if last_block is None:
        return 0, "0" * 64
    return last_block.block_index + 1, last_block.block_hash


def _anchor_evidence_if_missing(
    db: Session,
    *,
    case: Case,
    evidence: EvidenceRecord,
    result: SeedResult,
) -> None:
    existing = db.scalar(
        select(ProvenanceBlock).where(ProvenanceBlock.evidence_id == evidence.id)
    )
    if existing is not None:
        return

    next_index, prev_hash = _next_block_state(db)
    anchored_at = evidence.occurred_at
    block_hash = hash_canonical_payload(
        {
            "block_index": next_index,
            "case_id": str(case.id),
            "evidence_id": str(evidence.id),
            "record_hash": evidence.canonical_sha256,
            "prev_block_hash": prev_hash,
            "anchored_at": anchored_at.isoformat(),
        }
    )
    db.add(
        ProvenanceBlock(
            case_id=case.id,
            block_index=next_index,
            evidence_id=evidence.id,
            record_hash=evidence.canonical_sha256,
            prev_block_hash=prev_hash,
            block_hash=block_hash,
            anchored_at=anchored_at,
        )
    )
    db.flush()
    result.provenance_blocks_created += 1


def _seed_fir402_case_data(
    db: Session,
    *,
    case_402: Case,
    created_by_user_id: Any,
    result: SeedResult,
) -> None:
    """Idempotently populate synthetic FIR-402 batch, entities, evidence, provenance, and relationships."""
    batch_402 = db.scalar(
        select(IngestionBatch).where(
            IngestionBatch.case_id == case_402.id,
            IngestionBatch.batch_label == "synthetic-seed-fir402-v1",
        )
    )
    if batch_402 is None:
        batch_402 = IngestionBatch(
            case_id=case_402.id,
            source_name="synthetic_sih_prototype_seed",
            batch_label="synthetic-seed-fir402-v1",
            status=BatchStatus.COMPLETED,
            record_count=len(FIR402_EVIDENCE),
            created_by=created_by_user_id,
        )
        db.add(batch_402)
        db.flush()

    entity_by_ref: dict[str, Entity] = {}
    for item in FIR402_ENTITIES:
        entity = db.scalar(
            select(Entity).where(
                Entity.case_id == case_402.id,
                Entity.canonical_key == item["key"],
            )
        )
        if entity is None:
            entity = Entity(
                case_id=case_402.id,
                entity_type=item["type"],
                canonical_key=item["key"],
                display_label=item["label"],
                attributes=item["attrs"],
            )
            db.add(entity)
            db.flush()
            result.entities_created += 1
        entity_by_ref[item["ref"]] = entity

    evidence_by_code: dict[str, EvidenceRecord] = {}
    for ev_item in FIR402_EVIDENCE:
        occurred = _ts(ev_item["occurred_at"])
        payload_hash = hash_canonical_payload(ev_item["payload"])

        src_rec = db.scalar(
            select(SourceRecord).where(
                SourceRecord.case_id == case_402.id,
                SourceRecord.external_record_id == ev_item["code"],
            )
        )
        if src_rec is None:
            src_rec = SourceRecord(
                case_id=case_402.id,
                batch_id=batch_402.id,
                external_record_id=ev_item["code"],
                source_type=ev_item["type"],
                raw_content=ev_item["payload"],
                content_sha256=payload_hash,
                received_at=occurred,
            )
            db.add(src_rec)
            db.flush()

        ev_rec = db.scalar(
            select(EvidenceRecord).where(
                EvidenceRecord.case_id == case_402.id,
                EvidenceRecord.evidence_code == ev_item["code"],
            )
        )
        if ev_rec is None:
            ev_rec = EvidenceRecord(
                case_id=case_402.id,
                source_record_id=src_rec.id,
                evidence_code=ev_item["code"],
                source_type=ev_item["type"],
                source_agency=ev_item["agency"],
                occurred_at=occurred,
                raw_payload=ev_item["payload"],
                canonical_sha256=payload_hash,
            )
            db.add(ev_rec)
            db.flush()
            result.evidence_created += 1

        _anchor_evidence_if_missing(db, case=case_402, evidence=ev_rec, result=result)
        evidence_by_code[ev_item["code"]] = ev_rec

    existing_rel_codes: set[str] = set()
    for rel_row in db.scalars(select(Relationship).where(Relationship.case_id == case_402.id)):
        code = (rel_row.attributes or {}).get("seed_edge_code")
        if code:
            existing_rel_codes.add(str(code))

    for rel_item in FIR402_RELATIONSHIPS:
        if rel_item["code"] in existing_rel_codes:
            continue
        db.add(
            Relationship(
                case_id=case_402.id,
                source_entity_id=entity_by_ref[rel_item["src"]].id,
                target_entity_id=entity_by_ref[rel_item["tgt"]].id,
                evidence_id=evidence_by_code[rel_item["ev"]].id,
                relation_type=rel_item["type"],
                label=rel_item["label"],
                weight=rel_item["w"],
                occurred_at=_ts(rel_item["at"]),
                attributes={"seed_edge_code": rel_item["code"]},
            )
        )
        db.flush()
        result.relationships_created += 1


def seed_database(
    db: Session,
    *,
    analyst_password: str | None = None,
    supervisor_password: str | None = None,
    admin_password: str | None = None,
    reset_passwords: bool = False,
) -> SeedResult:
    """Idempotently populate synthetic users, cases, assignments, entities, evidence, and relationships."""
    settings = get_settings()
    resolved_admin_pwd = admin_password or settings.seed_admin_password
    resolved_supervisor_pwd = supervisor_password or settings.seed_supervisor_password
    resolved_analyst_pwd = analyst_password or settings.seed_analyst_password

    if settings.environment == "production" and not (
        resolved_admin_pwd and resolved_supervisor_pwd and resolved_analyst_pwd
    ):
        missing = [
            name
            for name, val in (
                ("SEED_ADMIN_PASSWORD", resolved_admin_pwd),
                ("SEED_SUPERVISOR_PASSWORD", resolved_supervisor_pwd),
                ("SEED_ANALYST_PASSWORD", resolved_analyst_pwd),
            )
            if not val
        ]
        if reset_passwords or db.scalar(select(func.count()).select_from(User)) == 0:
            raise RuntimeError(
                f"Production seeding requires explicit environment variables: {', '.join(missing)}"
            )

    result = SeedResult()

    admin = _get_or_create_user(
        db,
        username="Admin-01",
        full_name="Admin-01 (System Administrator)",
        role=UserRole.ADMIN,
        env_password=resolved_admin_pwd,
        result=result,
        reset_password=reset_passwords,
    )
    supervisor = _get_or_create_user(
        db,
        username="Supervisor-01",
        full_name="Supervisor-01 (Case Review Supervisor)",
        role=UserRole.SUPERVISOR,
        env_password=resolved_supervisor_pwd,
        result=result,
        reset_password=reset_passwords,
    )
    analyst = _get_or_create_user(
        db,
        username="Analyst-007",
        full_name="Analyst-007 (Crime Intelligence Analyst)",
        role=UserRole.ANALYST,
        env_password=resolved_analyst_pwd,
        result=result,
        reset_password=reset_passwords,
    )

    case_402 = _get_or_create_case(
        db,
        case_code="FIR-402",
        title="Interstate Extortion Network (Synthetic Demo)",
        description="Synthetic multi-source investigation recreating FIR-402 CDR, UPI, and ANPR patterns.",
        status=CaseStatus.ACTIVE,
        result=result,
    )
    case_999 = _get_or_create_case(
        db,
        case_code="FIR-999",
        title="Restricted Financial Intelligence Case (Synthetic)",
        description="Restricted synthetic case used to verify backend case-bound access denial.",
        status=CaseStatus.RESTRICTED,
        result=result,
    )

    # Analyst-007 assigned ONLY to FIR-402
    _ensure_assignment(
        db,
        user=analyst,
        case=case_402,
        access_level=AccessLevel.ANALYZE,
        granted_by=admin,
        result=result,
    )
    # Supervisor-01 assigned to FIR-402
    _ensure_assignment(
        db,
        user=supervisor,
        case=case_402,
        access_level=AccessLevel.ANALYZE,
        granted_by=admin,
        result=result,
    )

    # Seed FIR-402 IngestionBatch and synthetic case data
    _seed_fir402_case_data(
        db,
        case_402=case_402,
        created_by_user_id=admin.id,
        result=result,
    )

    # Seed isolated restricted FIR-999 synthetic records (for authorization & leakage tests)
    batch_999 = db.scalar(
        select(IngestionBatch).where(
            IngestionBatch.case_id == case_999.id,
            IngestionBatch.batch_label == "synthetic-seed-fir999-v1",
        )
    )
    if batch_999 is None:
        batch_999 = IngestionBatch(
            case_id=case_999.id,
            source_name="synthetic_restricted_seed",
            batch_label="synthetic-seed-fir999-v1",
            status=BatchStatus.COMPLETED,
            record_count=1,
            created_by=admin.id,
        )
        db.add(batch_999)
        db.flush()

    r_person = db.scalar(
        select(Entity).where(
            Entity.case_id == case_999.id,
            Entity.canonical_key == "person:fir999_restricted_subject",
        )
    )
    if r_person is None:
        r_person = Entity(
            case_id=case_999.id,
            entity_type=EntityType.PERSON,
            canonical_key="person:fir999_restricted_subject",
            display_label="Restricted Subject Alpha (Synthetic)",
            attributes={"classification": "RESTRICTED"},
        )
        db.add(r_person)
        db.flush()
        result.entities_created += 1

    r_acct = db.scalar(
        select(Entity).where(
            Entity.case_id == case_999.id,
            Entity.canonical_key == "upi:fir999.escrow@sbi",
        )
    )
    if r_acct is None:
        r_acct = Entity(
            case_id=case_999.id,
            entity_type=EntityType.FINANCIAL_ACCOUNT,
            canonical_key="upi:fir999.escrow@sbi",
            display_label="fir999.escrow@sbi",
            attributes={"bank": "State Bank of India"},
        )
        db.add(r_acct)
        db.flush()
        result.entities_created += 1

    r_ev_payload = {"evidence_id": "EVID-999-01", "summary": "Restricted synthetic financial record"}
    r_ev_hash = hash_canonical_payload(r_ev_payload)
    r_src = db.scalar(
        select(SourceRecord).where(
            SourceRecord.case_id == case_999.id,
            SourceRecord.external_record_id == "EVID-999-01",
        )
    )
    if r_src is None:
        r_src = SourceRecord(
            case_id=case_999.id,
            batch_id=batch_999.id,
            external_record_id="EVID-999-01",
            source_type=EvidenceSourceType.UPI,
            raw_content=r_ev_payload,
            content_sha256=r_ev_hash,
            received_at=_ts("2026-03-10T08:00:00Z"),
        )
        db.add(r_src)
        db.flush()

    r_ev = db.scalar(
        select(EvidenceRecord).where(
            EvidenceRecord.case_id == case_999.id,
            EvidenceRecord.evidence_code == "EVID-999-01",
        )
    )
    if r_ev is None:
        r_ev = EvidenceRecord(
            case_id=case_999.id,
            source_record_id=r_src.id,
            evidence_code="EVID-999-01",
            source_type=EvidenceSourceType.UPI,
            source_agency="Synthetic Financial Unit",
            occurred_at=_ts("2026-03-10T08:00:00Z"),
            raw_payload=r_ev_payload,
            canonical_sha256=r_ev_hash,
        )
        db.add(r_ev)
        db.flush()
        result.evidence_created += 1

    _anchor_evidence_if_missing(db, case=case_999, evidence=r_ev, result=result)

    rel_999_count = db.scalar(
        select(func.count()).select_from(Relationship).where(Relationship.case_id == case_999.id)
    )
    if (rel_999_count or 0) == 0:
        db.add(
            Relationship(
                case_id=case_999.id,
                source_entity_id=r_person.id,
                target_entity_id=r_acct.id,
                evidence_id=r_ev.id,
                relation_type=RelationshipType.OWNS_ACCOUNT,
                label="Restricted Account Ownership",
                weight=1.0,
                occurred_at=_ts("2026-03-10T08:00:00Z"),
                attributes={"seed_edge_code": "R999-01"},
            )
        )
        db.flush()
        result.relationships_created += 1

    db.commit()
    return result


def seed_demo_account(
    db: Session,
    *,
    demo_password: str | None = None,
    reset_password: bool = False,
) -> SeedResult:
    """Idempotently provision a read-only synthetic ANALYST demo account scoped exclusively to FIR-402.

    Never creates ADMIN or SUPERVISOR accounts and requires SEED_DEMO_PASSWORD in production.
    """
    settings = get_settings()
    resolved_demo_pwd = demo_password or settings.seed_demo_password
    existing_demo = db.scalar(select(User).where(User.username == "Demo-Analyst"))

    if settings.environment == "production" and not resolved_demo_pwd:
        if reset_password or existing_demo is None:
            raise RuntimeError(
                "Production demo seeding requires explicit SEED_DEMO_PASSWORD environment variable"
            )

    result = SeedResult()
    demo_user = _get_or_create_user(
        db,
        username="Demo-Analyst",
        full_name="Demo Analyst (Read-Only Synthetic Demo)",
        role=UserRole.ANALYST,
        env_password=resolved_demo_pwd,
        result=result,
        reset_password=reset_password,
    )
    case_402 = _get_or_create_case(
        db,
        case_code="FIR-402",
        title="Interstate Extortion Network (Synthetic Demo)",
        description="Synthetic multi-source investigation recreating FIR-402 CDR, UPI, and ANPR patterns.",
        status=CaseStatus.ACTIVE,
        result=result,
    )
    _ensure_assignment(
        db,
        user=demo_user,
        case=case_402,
        access_level=AccessLevel.READ,
        granted_by=None,
        result=result,
        enforce_access_level=True,
    )
    _seed_fir402_case_data(
        db,
        case_402=case_402,
        created_by_user_id=demo_user.id,
        result=result,
    )
    db.commit()
    return result


def write_local_dev_credentials(
    passwords: dict[str, str],
    *,
    target_path: Path | None = None,
) -> Path:
    """Persist ephemeral generated local-dev passwords to a gitignored file (dev/test only)."""
    settings = get_settings()
    if settings.environment == "production":
        raise RuntimeError("Refusing to write local dev credentials file in production environment")

    out_path = target_path or Path(settings.dev_credentials_file)
    payload = {
        "warning": "Local development synthetic credentials only. Never commit or use in production.",
        "environment": settings.environment,
        "generated_at": datetime.now(UTC).isoformat(),
        "accounts": passwords,
    }
    out_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    try:
        os.chmod(out_path, 0o600)
    except OSError:
        pass
    return out_path


def main() -> None:
    """CLI entrypoint: python -m app.db.seed [--demo-only] [--reset-passwords] [--show-dev-credentials]"""
    parser = argparse.ArgumentParser(description="Seed synthetic Nexus-CrimeNet data")
    parser.add_argument(
        "--demo-only",
        action="store_true",
        help="Idempotently provision only the read-only Demo-Analyst account and synthetic FIR-402 case.",
    )
    parser.add_argument(
        "--reset-passwords",
        action="store_true",
        help="Rotate demo account passwords (from SEED_* env vars or newly generated ephemeral secrets).",
    )
    parser.add_argument(
        "--show-dev-credentials",
        action="store_true",
        help="Print credentials stored in the local gitignored dev credentials file (dev/test only).",
    )
    args = parser.parse_args()

    settings = get_settings()
    cred_path = Path(settings.dev_credentials_file)

    if args.show_dev_credentials:
        if settings.environment == "production":
            raise SystemExit("Refusing to display dev credentials in production environment.")
        if not cred_path.exists():
            raise SystemExit(
                f"No {cred_path} found. Run `python -m app.db.seed --reset-passwords` to generate local credentials."
            )
        print(cred_path.read_text(encoding="utf-8"))
        return

    db = SessionLocal()
    try:
        res = (
            seed_demo_account(db, reset_password=args.reset_passwords)
            if args.demo_only
            else seed_database(db, reset_passwords=args.reset_passwords)
        )
        print(
            f"Seed complete: users={res.users_created}, cases={res.cases_created}, "
            f"assignments={res.assignments_created}, entities={res.entities_created}, "
            f"evidence={res.evidence_created}, relationships={res.relationships_created}, "
            f"provenance_blocks={res.provenance_blocks_created}"
        )
        if res.generated_passwords and settings.environment != "production":
            saved_path = write_local_dev_credentials(res.generated_passwords, target_path=cred_path)
            print(f"Ephemeral local-dev credentials written to gitignored {saved_path}:")
            for username, pwd in res.generated_passwords.items():
                print(f"  {username}: {pwd}")
    finally:
        db.close()


if __name__ == "__main__":
    main()
