"""Pydantic v2 schemas for ingestion, entity resolution, evidence intelligence, ML eval, and provenance."""

from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.domain.entity_resolution import (
    normalize_indian_phone,
    normalize_location,
    normalize_person_name,
    normalize_upi_vpa,
    normalize_vehicle_reg,
)
from app.domain.enums import EntityType, ResolutionCandidateStatus
from app.schemas.graph import PathExplanationSchema, SignalItemSchema


# ---------------------------------------------------------------------------
# Part 1: Synthetic Data Ingestion Schemas
# ---------------------------------------------------------------------------
class _BaseIngestionRecord(BaseModel):
    external_record_id: str = Field(min_length=2, max_length=128)
    source_agency: str = Field(min_length=2, max_length=255)
    occurred_at: datetime


class FIRIngestionRecord(_BaseIngestionRecord):
    source_type: Literal["FIR"] = "FIR"
    title: str = Field(min_length=3, max_length=255)
    narrative: str = Field(min_length=10, max_length=5000)
    suspect_name: str = Field(min_length=2, max_length=150)
    phone_number: str | None = None
    vehicle_reg: str | None = None
    location_name: str | None = None

    @field_validator("suspect_name")
    @classmethod
    def _validate_person(cls, v: str) -> str:
        normalize_person_name(v)
        return v

    @field_validator("phone_number")
    @classmethod
    def _validate_phone(cls, v: str | None) -> str | None:
        if v is not None:
            normalize_indian_phone(v)
        return v

    @field_validator("vehicle_reg")
    @classmethod
    def _validate_vehicle(cls, v: str | None) -> str | None:
        if v is not None:
            normalize_vehicle_reg(v)
        return v

    @field_validator("location_name")
    @classmethod
    def _validate_location(cls, v: str | None) -> str | None:
        if v is not None:
            normalize_location(v)
        return v


class CDRIngestionRecord(_BaseIngestionRecord):
    source_type: Literal["CDR"] = "CDR"
    caller_phone: str
    receiver_phone: str
    caller_name: str | None = None
    receiver_name: str | None = None
    duration_sec: int = Field(ge=0, le=86400)
    cell_tower: str | None = Field(default=None, max_length=128)
    location_name: str | None = None

    @field_validator("caller_phone", "receiver_phone")
    @classmethod
    def _validate_phone(cls, v: str) -> str:
        normalize_indian_phone(v)
        return v

    @field_validator("caller_name", "receiver_name")
    @classmethod
    def _validate_names(cls, v: str | None) -> str | None:
        if v is not None:
            normalize_person_name(v)
        return v


class UPIIngestionRecord(_BaseIngestionRecord):
    source_type: Literal["UPI"] = "UPI"
    sender_vpa: str
    receiver_vpa: str
    sender_name: str | None = None
    receiver_name: str | None = None
    amount_inr: float = Field(gt=0.0, le=100_000_000.0)
    reference_no: str = Field(min_length=3, max_length=128)
    remarks: str | None = Field(default=None, max_length=500)

    @field_validator("sender_vpa", "receiver_vpa")
    @classmethod
    def _validate_vpa(cls, v: str) -> str:
        normalize_upi_vpa(v)
        return v

    @field_validator("sender_name", "receiver_name")
    @classmethod
    def _validate_names(cls, v: str | None) -> str | None:
        if v is not None:
            normalize_person_name(v)
        return v


class ANPRIngestionRecord(_BaseIngestionRecord):
    source_type: Literal["VEHICLE_ANPR"] = "VEHICLE_ANPR"
    vehicle_reg: str
    toll_location: str = Field(min_length=2, max_length=255)
    driver_name: str | None = None
    speed_kmh: float | None = Field(default=None, ge=0.0, le=300.0)

    @field_validator("vehicle_reg")
    @classmethod
    def _validate_vehicle(cls, v: str) -> str:
        normalize_vehicle_reg(v)
        return v

    @field_validator("toll_location")
    @classmethod
    def _validate_location(cls, v: str) -> str:
        normalize_location(v)
        return v

    @field_validator("driver_name")
    @classmethod
    def _validate_driver(cls, v: str | None) -> str | None:
        if v is not None:
            normalize_person_name(v)
        return v


SyntheticIngestionRecord = Annotated[
    FIRIngestionRecord | CDRIngestionRecord | UPIIngestionRecord | ANPRIngestionRecord,
    Field(discriminator="source_type"),
]


class IngestionBatchRequest(BaseModel):
    batch_label: str = Field(min_length=2, max_length=128)
    source_name: str = Field(min_length=2, max_length=128)
    records: list[SyntheticIngestionRecord] = Field(min_length=1, max_length=100)


class IngestionRecordResultSchema(BaseModel):
    external_record_id: str
    source_type: str
    status: Literal["INGESTED", "IDEMPOTENT_REPLAY"]
    evidence_code: str
    canonical_sha256: str
    provenance_block_index: int
    entities_created: int
    relationships_created: int
    resolution_candidates_flagged: int


class IngestionBatchResponse(BaseModel):
    batch_id: UUID
    case_code: str
    batch_label: str
    ingested_count: int
    idempotent_replay_count: int
    entities_created: int
    relationships_created: int
    resolution_candidates_flagged: int
    results: list[IngestionRecordResultSchema]


# ---------------------------------------------------------------------------
# Part 2: Entity Resolution Candidate Schemas
# ---------------------------------------------------------------------------
class EntityResolutionCandidateRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    case_id: UUID
    source_entity_id: UUID
    candidate_entity_id: UUID
    entity_type: EntityType
    similarity_score: float
    feature_breakdown: dict[str, Any]
    explanation: str
    status: ResolutionCandidateStatus
    reviewed_by: UUID | None
    created_at: datetime


class EntityResolutionReviewRequest(BaseModel):
    status: ResolutionCandidateStatus


# ---------------------------------------------------------------------------
# Part 3: Evidence Intelligence Schemas
# ---------------------------------------------------------------------------
class FeatureContributionSchema(BaseModel):
    feature: str
    raw_value: float
    weight: float
    contribution: float
    description: str


class EvidenceEvaluationResponse(BaseModel):
    case_code: str
    source_entity_id: UUID
    target_entity_id: UUID
    source_label: str
    target_label: str
    connected: bool
    ranking_score: float
    restraint_applied: bool
    restraint_status: str
    assessment_summary: str
    best_path: PathExplanationSchema | None
    candidate_paths: list[PathExplanationSchema]
    supporting_signals: list[SignalItemSchema]
    contradictory_signals: list[SignalItemSchema]
    evidence_references: list[str]
    feature_contributions: list[FeatureContributionSchema]
    independent_source_count: int
    repeated_source_deduplicated_count: int
    analytical_limitations: list[str]


# ---------------------------------------------------------------------------
# Part 4: Experimental ML Schemas
# ---------------------------------------------------------------------------
class CalibrationBinSchema(BaseModel):
    mean_predicted_probability: float
    fraction_of_positives: float


class FeatureImportanceSchema(BaseModel):
    feature: str
    standardized_coefficient: float


class ExperimentalMLEvaluationResponse(BaseModel):
    status: str
    model_name: str
    random_seed: int
    total_samples: int
    train_samples: int
    test_samples: int
    positive_rate_test: float
    accuracy: float
    precision: float
    recall: float
    f1: float
    roc_auc: float
    brier_score: float
    calibration_bins: list[CalibrationBinSchema]
    feature_importances: list[FeatureImportanceSchema]
    label_assumptions: list[str]
    disclaimer: str


# ---------------------------------------------------------------------------
# Part 5: Cryptographic Provenance Verification Schemas
# ---------------------------------------------------------------------------
class VerifyEvidenceRequest(BaseModel):
    simulate_tamper: bool = False
    verify_full_chain: bool = True


class ChainIssueSchema(BaseModel):
    block_index: int | None
    evidence_code: str | None
    issue_type: str
    detail: str


class EvidenceVerificationResponse(BaseModel):
    case_code: str
    evidence_code: str
    verified: bool
    status: str
    simulate_tamper: bool
    block_index: int
    anchored_record_hash: str
    recomputed_payload_hash: str
    block_hash: str
    prev_block_hash: str
    chain_verified: bool
    total_blocks_checked: int
    issues: list[ChainIssueSchema]
    honesty_note: str
