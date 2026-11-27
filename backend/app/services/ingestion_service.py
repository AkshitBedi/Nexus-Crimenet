"""Transactional synthetic data ingestion and non-merging entity resolution service."""

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError
from app.domain.entity_resolution import compute_candidate_match, normalize_entity
from app.domain.enums import (
    AuditDecision,
    BatchStatus,
    EntityType,
    EvidenceSourceType,
    RelationshipType,
)
from app.domain.provenance import hash_canonical_payload
from app.models import Entity, EvidenceRecord, IngestionBatch, Relationship, SourceRecord
from app.models.case import Case
from app.models.user import User
from app.repositories.ingestion_repo import IngestionRepository
from app.repositories.investigation_repo import EvidenceRepository
from app.repositories.provenance_repo import ProvenanceRepository
from app.schemas.milestone4 import (
    ANPRIngestionRecord,
    CDRIngestionRecord,
    FIRIngestionRecord,
    IngestionBatchRequest,
    IngestionBatchResponse,
    IngestionRecordResultSchema,
    SyntheticIngestionRecord,
    UPIIngestionRecord,
)
from app.services.audit_service import AuditService
from app.services.provenance_service import ProvenanceService


def _utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


class IngestionService:
    """Ingests structured synthetic records transactionally with idempotency and provenance."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.repo = IngestionRepository(db)
        self.evidence_repo = EvidenceRepository(db)
        self.prov_repo = ProvenanceRepository(db)
        self.provenance = ProvenanceService(db)
        self.audit = AuditService(db)

    def _upsert_entity_and_scan_candidates(
        self,
        *,
        case_id: UUID,
        entity_type: EntityType,
        raw_value: str,
        attributes: dict,
        seen_at: datetime,
    ) -> tuple[Entity, int, int]:
        """Normalize value, upsert exact canonical match, and scan for non-merged candidates."""
        norm = normalize_entity(entity_type, raw_value)
        entity, created = self.repo.upsert_exact_entity(
            case_id=case_id,
            entity_type=norm.entity_type,
            canonical_key=norm.canonical_key,
            display_label=norm.display_label,
            attributes=attributes,
            seen_at=seen_at,
        )

        candidates_flagged = 0
        if created:
            peers = self.repo.list_entities_by_type_in_case(case_id, norm.entity_type)
            for peer in peers:
                if peer.id == entity.id:
                    continue
                match = compute_candidate_match(
                    norm.entity_type,
                    label_a=entity.display_label,
                    canonical_a=entity.canonical_key,
                    label_b=peer.display_label,
                    canonical_b=peer.canonical_key,
                )
                if match is not None:
                    _row, cand_created = self.repo.upsert_resolution_candidate(
                        case_id=case_id,
                        entity_a_id=entity.id,
                        entity_b_id=peer.id,
                        entity_type=norm.entity_type,
                        similarity_score=match.similarity_score,
                        feature_breakdown=match.feature_breakdown,
                        explanation=match.explanation,
                    )
                    if cand_created:
                        candidates_flagged += 1

        return entity, (1 if created else 0), candidates_flagged

    def _extract_entities_and_relationships(
        self,
        *,
        case_id: UUID,
        record: SyntheticIngestionRecord,
        evidence: EvidenceRecord,
        occurred_at: datetime,
    ) -> tuple[int, int, int]:
        entities_created = 0
        rels_created = 0
        cands_flagged = 0

        def touch(etype: EntityType, raw_val: str, attrs: dict | None = None) -> Entity:
            nonlocal entities_created, cands_flagged
            ent, e_cnt, c_cnt = self._upsert_entity_and_scan_candidates(
                case_id=case_id,
                entity_type=etype,
                raw_value=raw_val,
                attributes=attrs or {},
                seen_at=occurred_at,
            )
            entities_created += e_cnt
            cands_flagged += c_cnt
            return ent

        def add_rel(src: Entity, tgt: Entity, rtype: RelationshipType, label: str, weight: float) -> None:
            nonlocal rels_created
            if src.id == tgt.id:
                return
            self.repo.create_relationship(
                Relationship(
                    case_id=case_id,
                    source_entity_id=src.id,
                    target_entity_id=tgt.id,
                    evidence_id=evidence.id,
                    relation_type=rtype,
                    label=label,
                    weight=weight,
                    occurred_at=occurred_at,
                    attributes={"ingested_external_id": record.external_record_id},
                )
            )
            rels_created += 1

        if isinstance(record, FIRIngestionRecord):
            person = touch(EntityType.PERSON, record.suspect_name, {"source": "FIR"})
            if record.phone_number:
                phone = touch(EntityType.PHONE, record.phone_number)
                add_rel(person, phone, RelationshipType.OWNS_PHONE, "Phone Cited in FIR", 0.90)
            if record.vehicle_reg:
                veh = touch(EntityType.VEHICLE, record.vehicle_reg)
                add_rel(person, veh, RelationshipType.OWNS_VEHICLE, "Vehicle Cited in FIR", 0.85)
            if record.location_name:
                loc = touch(EntityType.LOCATION, record.location_name)
                add_rel(person, loc, RelationshipType.ASSOCIATED_LOCATION, "Incident Location", 0.85)

        elif isinstance(record, CDRIngestionRecord):
            caller_ph = touch(EntityType.PHONE, record.caller_phone)
            recv_ph = touch(EntityType.PHONE, record.receiver_phone)
            call_weight = min(0.95, round(0.65 + (min(record.duration_sec, 600) / 2000.0), 4))
            add_rel(
                caller_ph,
                recv_ph,
                RelationshipType.CDR_CALL,
                f"CDR Call ({record.duration_sec}s)",
                call_weight,
            )
            if record.caller_name:
                caller_p = touch(EntityType.PERSON, record.caller_name)
                add_rel(caller_p, caller_ph, RelationshipType.OWNS_PHONE, "Registered Caller", 0.95)
            if record.receiver_name:
                recv_p = touch(EntityType.PERSON, record.receiver_name)
                add_rel(recv_p, recv_ph, RelationshipType.OWNS_PHONE, "Registered Receiver", 0.95)
            if record.location_name:
                loc = touch(EntityType.LOCATION, record.location_name)
                add_rel(caller_ph, loc, RelationshipType.ASSOCIATED_LOCATION, f"Tower {record.cell_tower or 'Cell'}", 0.75)

        elif isinstance(record, UPIIngestionRecord):
            sender_acc = touch(EntityType.FINANCIAL_ACCOUNT, record.sender_vpa)
            recv_acc = touch(EntityType.FINANCIAL_ACCOUNT, record.receiver_vpa)
            txn_weight = min(0.95, round(0.70 + (min(record.amount_inr, 500_000.0) / 2_000_000.0), 4))
            add_rel(
                sender_acc,
                recv_acc,
                RelationshipType.UPI_TRANSFER,
                f"UPI Transfer ₹{record.amount_inr:,.0f}",
                txn_weight,
            )
            if record.sender_name:
                sp = touch(EntityType.PERSON, record.sender_name)
                add_rel(sp, sender_acc, RelationshipType.OWNS_ACCOUNT, "Account Holder", 0.95)
            if record.receiver_name:
                rp = touch(EntityType.PERSON, record.receiver_name)
                add_rel(rp, recv_acc, RelationshipType.OWNS_ACCOUNT, "Account Holder", 0.95)

        elif isinstance(record, ANPRIngestionRecord):
            veh = touch(EntityType.VEHICLE, record.vehicle_reg)
            loc = touch(EntityType.LOCATION, record.toll_location)
            add_rel(veh, loc, RelationshipType.LOGISTICS_SIGHTING, "ANPR Toll Capture", 0.85)
            if record.driver_name:
                drv = touch(EntityType.PERSON, record.driver_name)
                add_rel(drv, veh, RelationshipType.OWNS_VEHICLE, "Driver / Vehicle Sighting", 0.80)

        return entities_created, rels_created, cands_flagged

    def ingest_batch(
        self,
        *,
        case: Case,
        actor: User,
        payload: IngestionBatchRequest,
    ) -> IngestionBatchResponse:
        results: list[IngestionRecordResultSchema] = []
        ingested_count = 0
        replay_count = 0
        total_entities = 0
        total_rels = 0
        total_cands = 0

        try:
            batch = self.repo.create_batch(
                IngestionBatch(
                    case_id=case.id,
                    source_name=payload.source_name,
                    batch_label=payload.batch_label,
                    status=BatchStatus.PENDING,
                    record_count=len(payload.records),
                    created_by=actor.id,
                )
            )

            for rec in payload.records:
                raw_dict = rec.model_dump(mode="json")
                content_hash = hash_canonical_payload(raw_dict)
                occurred_at = _utc(rec.occurred_at)

                existing_src = self.repo.get_source_record_by_external_id(
                    case.id,
                    rec.external_record_id,
                )
                if existing_src is not None:
                    if existing_src.content_sha256 != content_hash:
                        raise ConflictError(
                            (
                                f"External record ID '{rec.external_record_id}' already exists in case "
                                f"'{case.case_code}' with a different payload digest"
                            ),
                            details={
                                "case_code": case.case_code,
                                "external_record_id": rec.external_record_id,
                            },
                        )

                    existing_ev = self.evidence_repo.get_by_code_in_case(
                        case.id, rec.external_record_id
                    )
                    existing_blk = (
                        self.prov_repo.get_by_evidence_id(case.id, existing_ev.id)
                        if existing_ev is not None
                        else None
                    )
                    replay_count += 1
                    results.append(
                        IngestionRecordResultSchema(
                            external_record_id=rec.external_record_id,
                            source_type=rec.source_type,
                            status="IDEMPOTENT_REPLAY",
                            evidence_code=(
                                existing_ev.evidence_code
                                if existing_ev
                                else rec.external_record_id
                            ),
                            canonical_sha256=existing_src.content_sha256,
                            provenance_block_index=(
                                existing_blk.block_index if existing_blk else -1
                            ),
                            entities_created=0,
                            relationships_created=0,
                            resolution_candidates_flagged=0,
                        )
                    )
                    continue

                src_type = EvidenceSourceType(rec.source_type)
                src_row = self.repo.create_source_record(
                    SourceRecord(
                        case_id=case.id,
                        batch_id=batch.id,
                        external_record_id=rec.external_record_id,
                        source_type=src_type,
                        raw_content=raw_dict,
                        content_sha256=content_hash,
                        received_at=occurred_at,
                    )
                )
                ev_row = self.repo.create_evidence_record(
                    EvidenceRecord(
                        case_id=case.id,
                        source_record_id=src_row.id,
                        evidence_code=rec.external_record_id,
                        source_type=src_type,
                        source_agency=rec.source_agency,
                        occurred_at=occurred_at,
                        raw_payload=raw_dict,
                        canonical_sha256=content_hash,
                    )
                )
                blk = self.provenance.anchor_evidence(
                    case_id=case.id,
                    evidence=ev_row,
                    anchored_at=occurred_at,
                )

                e_cnt, r_cnt, c_cnt = self._extract_entities_and_relationships(
                    case_id=case.id,
                    record=rec,
                    evidence=ev_row,
                    occurred_at=occurred_at,
                )
                ingested_count += 1
                total_entities += e_cnt
                total_rels += r_cnt
                total_cands += c_cnt

                results.append(
                    IngestionRecordResultSchema(
                        external_record_id=rec.external_record_id,
                        source_type=rec.source_type,
                        status="INGESTED",
                        evidence_code=ev_row.evidence_code,
                        canonical_sha256=content_hash,
                        provenance_block_index=blk.block_index,
                        entities_created=e_cnt,
                        relationships_created=r_cnt,
                        resolution_candidates_flagged=c_cnt,
                    )
                )

            batch.status = BatchStatus.COMPLETED
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise

        self.audit.record_event(
            user_id=actor.id,
            case_id=case.id,
            case_code_requested=case.case_code,
            action="SYNTHETIC_INGESTION",
            resource=f"/api/v1/cases/{case.case_code}/ingestion/records",
            query_summary=(
                f"Batch '{payload.batch_label}': ingested={ingested_count}, "
                f"replays={replay_count}, entities={total_entities}, rels={total_rels}"
            ),
            decision=AuditDecision.AUTHORIZED,
            decision_reason="Synthetic ingestion batch persisted and provenance anchored",
        )

        return IngestionBatchResponse(
            batch_id=batch.id,
            case_code=case.case_code,
            batch_label=batch.batch_label,
            ingested_count=ingested_count,
            idempotent_replay_count=replay_count,
            entities_created=total_entities,
            relationships_created=total_rels,
            resolution_candidates_flagged=total_cands,
            results=results,
        )
