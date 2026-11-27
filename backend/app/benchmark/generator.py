"""Deterministic synthetic investigation dataset generator (Phase 12A)."""

import random
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from typing import Any

from app.benchmark.schemas import (
    BENCHMARK_SCHEMA_VERSION,
    AlgorithmInputBundle,
    AlgorithmObservationLinkInput,
    AlgorithmSurfaceEntityInput,
    BenchmarkGeneratorConfig,
    DatasetManifest,
    DatasetRecordCounts,
    ExpectedAnalyticalFinding,
    GeneratedDatasetBundle,
    GeneratedSourceObservation,
    GroundTruthBundle,
    GroundTruthCanonicalEntity,
    GroundTruthEntityPair,
    GroundTruthMention,
    GroundTruthRelationship,
    GroundTruthScenarioSummary,
    GroundTruthTemporalPattern,
    deterministic_id,
)
from app.benchmark.synthetic_names import (
    AGENCIES_BY_TYPE,
    CITY_ZONES,
    FIR_TEMPLATES,
    FIRST_NAMES,
    HONORIFIC_PREFIXES,
    LAST_NAMES,
    MERCHANT_PREFIXES,
    MIDDLE_INITIALS,
    UPI_HANDLES,
)
from app.domain.entity_resolution import normalize_entity
from app.domain.enums import EntityType, EvidenceSourceType, RelationshipType
from app.domain.provenance import canonical_json, sha256_digest
from app.schemas.milestone4 import (
    ANPRIngestionRecord,
    CDRIngestionRecord,
    FIRIngestionRecord,
    SyntheticIngestionRecord,
    UPIIngestionRecord,
)


def _format_phone_variant(digits10: str, style: int) -> str:
    """Render valid Indian 10-digit number under diverse formatting conventions."""
    if style == 0:
        return f"+91 {digits10[:5]} {digits10[5:]}"
    if style == 1:
        return f"0{digits10}"
    if style == 2:
        return f"{digits10[:5]}-{digits10[5:]}"
    if style == 3:
        return f"+91-{digits10}"
    return f"({digits10[:5]}) {digits10[5:]}"


def _format_plate_variant(plate_compact: str, style: int) -> str:
    """Render valid Indian registration plate under formatting noise."""
    st, dist, series, num = plate_compact[:2], plate_compact[2:4], plate_compact[4:-4], plate_compact[-4:]
    if style == 0:
        return plate_compact
    if style == 1:
        return f"{st}-{dist}-{series}-{num}"
    return f"{st} {dist} {series} {num}"


def _make_person_typo(name: str, rng: random.Random) -> str:
    """Create a mild realistic orthographic typo / token abbreviation preserving valid normalization."""
    parts = name.split()
    if len(parts) >= 2 and rng.random() < 0.45:
        # Initial + surname or transposed tokens
        if rng.random() < 0.55:
            return f"{parts[0][0]}. {parts[-1]}"
        return f"{parts[-1]} {parts[0]}"
    last = parts[-1]
    if len(last) >= 4:
        # Adjacent character swap or doubled vowel
        idx = rng.randint(1, len(last) - 2)
        swapped = last[:idx] + last[idx + 1] + last[idx] + last[idx + 2 :]
        if swapped.lower() != last.lower():
            return " ".join([*parts[:-1], swapped])
    return " ".join([*parts[:-1], f"{last}a"])


def _build_unlabelled_algorithm_inputs(
    *,
    dataset_id: str,
    seed: int,
    observations: list[GeneratedSourceObservation],
) -> AlgorithmInputBundle:
    """Build strictly unlabelled algorithm inputs solely by parsing observable Layer 1 payloads."""
    entity_map: dict[str, AlgorithmSurfaceEntityInput] = {}
    observed_forms: dict[str, set[str]] = defaultdict(set)
    entity_obs: dict[str, list[str]] = defaultdict(list)
    links: list[AlgorithmObservationLinkInput] = []

    def touch(etype: EntityType, raw_val: str, obs_id: str) -> AlgorithmSurfaceEntityInput:
        norm = normalize_entity(etype, raw_val)
        key = norm.canonical_key
        observed_forms[key].add(raw_val)
        if obs_id not in entity_obs[key]:
            entity_obs[key].append(obs_id)
        if key not in entity_map:
            entity_map[key] = AlgorithmSurfaceEntityInput(
                surface_key=key,
                entity_type=etype,
                canonical_key_normalized=key,
                display_label=norm.display_label,
                attributes={"observed_forms": []},
                observation_ids=[],
            )
        return entity_map[key]

    def emit_link(
        obs: GeneratedSourceObservation,
        src: AlgorithmSurfaceEntityInput,
        tgt: AlgorithmSurfaceEntityInput,
        rtype: RelationshipType,
        weight: float,
    ) -> None:
        if src.surface_key == tgt.surface_key:
            return
        links.append(
            AlgorithmObservationLinkInput(
                observation_id=obs.observation_id,
                external_record_id=obs.record.external_record_id,
                source_type=EvidenceSourceType(obs.record.source_type),
                source_agency=obs.record.source_agency,
                occurred_at=obs.record.occurred_at,
                source_surface_key=src.surface_key,
                target_surface_key=tgt.surface_key,
                relation_type=rtype,
                weight=round(weight, 4),
                attributes={"batch_label": obs.batch_label},
            )
        )

    for obs in observations:
        rec = obs.record
        if isinstance(rec, FIRIngestionRecord):
            p = touch(EntityType.PERSON, rec.suspect_name, obs.observation_id)
            if rec.phone_number:
                ph = touch(EntityType.PHONE, rec.phone_number, obs.observation_id)
                emit_link(obs, p, ph, RelationshipType.OWNS_PHONE, 0.90)
            if rec.vehicle_reg:
                vh = touch(EntityType.VEHICLE, rec.vehicle_reg, obs.observation_id)
                emit_link(obs, p, vh, RelationshipType.OWNS_VEHICLE, 0.85)
            if rec.location_name:
                loc = touch(EntityType.LOCATION, rec.location_name, obs.observation_id)
                emit_link(obs, p, loc, RelationshipType.ASSOCIATED_LOCATION, 0.85)

        elif isinstance(rec, CDRIngestionRecord):
            c_ph = touch(EntityType.PHONE, rec.caller_phone, obs.observation_id)
            r_ph = touch(EntityType.PHONE, rec.receiver_phone, obs.observation_id)
            call_w = min(0.95, 0.65 + (min(rec.duration_sec, 600) / 2000.0))
            emit_link(obs, c_ph, r_ph, RelationshipType.CDR_CALL, call_w)
            if rec.caller_name:
                cp = touch(EntityType.PERSON, rec.caller_name, obs.observation_id)
                emit_link(obs, cp, c_ph, RelationshipType.OWNS_PHONE, 0.95)
            if rec.receiver_name:
                rp = touch(EntityType.PERSON, rec.receiver_name, obs.observation_id)
                emit_link(obs, rp, r_ph, RelationshipType.OWNS_PHONE, 0.95)
            if rec.location_name:
                loc = touch(EntityType.LOCATION, rec.location_name, obs.observation_id)
                emit_link(obs, c_ph, loc, RelationshipType.ASSOCIATED_LOCATION, 0.75)

        elif isinstance(rec, UPIIngestionRecord):
            s_acc = touch(EntityType.FINANCIAL_ACCOUNT, rec.sender_vpa, obs.observation_id)
            r_acc = touch(EntityType.FINANCIAL_ACCOUNT, rec.receiver_vpa, obs.observation_id)
            txn_w = min(0.95, 0.70 + (min(rec.amount_inr, 500_000.0) / 2_000_000.0))
            emit_link(obs, s_acc, r_acc, RelationshipType.UPI_TRANSFER, txn_w)
            if rec.sender_name:
                sp = touch(EntityType.PERSON, rec.sender_name, obs.observation_id)
                emit_link(obs, sp, s_acc, RelationshipType.OWNS_ACCOUNT, 0.95)
            if rec.receiver_name:
                rp = touch(EntityType.PERSON, rec.receiver_name, obs.observation_id)
                emit_link(obs, rp, r_acc, RelationshipType.OWNS_ACCOUNT, 0.95)

        elif isinstance(rec, ANPRIngestionRecord):
            vh = touch(EntityType.VEHICLE, rec.vehicle_reg, obs.observation_id)
            loc = touch(EntityType.LOCATION, rec.toll_location, obs.observation_id)
            emit_link(obs, vh, loc, RelationshipType.LOGISTICS_SIGHTING, 0.85)
            if rec.driver_name:
                dp = touch(EntityType.PERSON, rec.driver_name, obs.observation_id)
                emit_link(obs, dp, vh, RelationshipType.OWNS_VEHICLE, 0.80)

    entities_sorted: list[AlgorithmSurfaceEntityInput] = []
    for key in sorted(entity_map.keys()):
        ent = entity_map[key]
        ent.attributes = {"observed_forms": sorted(observed_forms[key])}
        ent.observation_ids = sorted(entity_obs[key])
        entities_sorted.append(ent)

    return AlgorithmInputBundle(
        schema_version=BENCHMARK_SCHEMA_VERSION,
        dataset_id=dataset_id,
        seed=seed,
        entities=entities_sorted,
        links=links,
    )


class _BenchmarkWorldBuilder:
    """Internal generator keeping canonical ground truth strictly isolated during construction."""

    def __init__(self, config: BenchmarkGeneratorConfig) -> None:
        self.config = config
        self.seed = config.seed
        self.rng = random.Random(config.seed)
        self.base_ts = config.reference_start_at

        self._phone_seq = 0
        self._plate_seq = 0
        self._vpa_seq = 0
        self._obs_seq = 0
        self._rel_seq = 0
        self._pair_seq = 0
        self._pattern_seq = 0
        self._finding_seq = 0
        self._ext_seq = 0

        self.used_person_keys: set[str] = set()
        self.used_vpa_keys: set[str] = set()
        self.canonical_entities: dict[str, GroundTruthCanonicalEntity] = {}
        self.surface_mentions: dict[str, GroundTruthMention] = {}

        # Canonical actor fixtures
        self.actor_pool: list[dict[str, str]] = []
        self.locations: list[dict[str, str]] = []

        self.observations: list[GeneratedSourceObservation] = []
        self.obs_is_duplicate: set[str] = set()
        self.obs_has_noise: set[str] = set()
        self.obs_has_missing_attr: set[str] = set()
        self.conflicting_obs_ids: list[str] = []
        self.duplicate_obs_pairs: list[tuple[str, str]] = []

        self.equiv_pairs: list[GroundTruthEntityPair] = []
        self.non_equiv_pairs: list[GroundTruthEntityPair] = []
        self.planted_rels: list[GroundTruthRelationship] = []
        self.decoy_rels: list[GroundTruthRelationship] = []
        self.non_rels: list[GroundTruthRelationship] = []
        self.temporal_patterns: list[GroundTruthTemporalPattern] = []
        self.scenarios: list[GroundTruthScenarioSummary] = []

    def _next_phone(self) -> tuple[str, str]:
        """Generate unique valid Indian 10-digit phone and its canonical record."""
        self._phone_seq += 1
        prefix_digit = ("9", "8", "7", "6")[self._phone_seq % 4]
        mid = 810_000_000 + ((self._phone_seq * 7919) % 180_000_000)
        digits10 = f"{prefix_digit}{mid:09d}"
        norm = normalize_entity(EntityType.PHONE, f"+91{digits10}")
        canon_id = deterministic_id(self.seed, "can_ph", digits10)
        self.canonical_entities[canon_id] = GroundTruthCanonicalEntity(
            canonical_id=canon_id,
            entity_type=EntityType.PHONE,
            canonical_name=norm.display_label,
            primary_identifiers={"digits10": digits10, "canonical_key": norm.canonical_key},
            surface_keys=[norm.canonical_key],
        )
        self._register_mention(canon_id, EntityType.PHONE, norm.display_label, is_noisy=False)
        return canon_id, digits10

    def _next_sequential_phone_pair(self) -> tuple[tuple[str, str], tuple[str, str]]:
        """Generate two unrelated phones differing by only 1 trailing digit for hard-negative ER."""
        self._phone_seq += 2
        base_mid = 820_000_100 + ((self._phone_seq * 101) % 150_000_000)
        d1 = f"9{base_mid:09d}"
        d2 = f"9{base_mid + 1:09d}"
        out: list[tuple[str, str]] = []
        for digits10 in (d1, d2):
            norm = normalize_entity(EntityType.PHONE, f"+91{digits10}")
            canon_id = deterministic_id(self.seed, "can_ph_seq", digits10)
            self.canonical_entities[canon_id] = GroundTruthCanonicalEntity(
                canonical_id=canon_id,
                entity_type=EntityType.PHONE,
                canonical_name=norm.display_label,
                primary_identifiers={"digits10": digits10, "canonical_key": norm.canonical_key},
                surface_keys=[norm.canonical_key],
            )
            self._register_mention(canon_id, EntityType.PHONE, norm.display_label, is_noisy=False)
            out.append((canon_id, digits10))
        return out[0], out[1]

    def _next_vehicle(self) -> tuple[str, str]:
        self._plate_seq += 1
        states = ("DL", "HR", "UP", "MH", "KA", "RJ")
        st = states[self._plate_seq % len(states)]
        dist = 1 + (self._plate_seq % 28)
        s1 = chr(ord("A") + ((self._plate_seq // 100) % 26))
        s2 = chr(ord("A") + ((self._plate_seq // 4) % 26))
        num = 1000 + ((self._plate_seq * 137) % 8999)
        compact = f"{st}{dist:02d}{s1}{s2}{num}"
        norm = normalize_entity(EntityType.VEHICLE, compact)
        canon_id = deterministic_id(self.seed, "can_vh", compact)
        self.canonical_entities[canon_id] = GroundTruthCanonicalEntity(
            canonical_id=canon_id,
            entity_type=EntityType.VEHICLE,
            canonical_name=norm.display_label,
            primary_identifiers={"plate": compact, "canonical_key": norm.canonical_key},
            surface_keys=[norm.canonical_key],
        )
        self._register_mention(canon_id, EntityType.VEHICLE, norm.display_label, is_noisy=False)
        return canon_id, compact

    def _next_vpa(self, stem: str | None = None, *, is_merchant: bool = False) -> tuple[str, str]:
        self._vpa_seq += 1
        handle = UPI_HANDLES[self._vpa_seq % len(UPI_HANDLES)]
        if stem is None:
            if is_merchant:
                prefix = MERCHANT_PREFIXES[self._vpa_seq % len(MERCHANT_PREFIXES)]
                local = f"{prefix}{self._vpa_seq}"
            else:
                local = f"acct.u{self._vpa_seq:04d}"
        else:
            local = f"{stem}.{self._vpa_seq}"
        vpa = f"{local}@{handle}".lower()
        while f"upi:{vpa}" in self.used_vpa_keys:
            self._vpa_seq += 1
            vpa = f"{local}{self._vpa_seq}@{handle}".lower()
        self.used_vpa_keys.add(f"upi:{vpa}")
        norm = normalize_entity(EntityType.FINANCIAL_ACCOUNT, vpa)
        canon_id = deterministic_id(self.seed, "can_upi", vpa)
        self.canonical_entities[canon_id] = GroundTruthCanonicalEntity(
            canonical_id=canon_id,
            entity_type=EntityType.FINANCIAL_ACCOUNT,
            canonical_name=norm.display_label,
            primary_identifiers={"vpa": vpa, "canonical_key": norm.canonical_key},
            surface_keys=[norm.canonical_key],
        )
        self._register_mention(canon_id, EntityType.FINANCIAL_ACCOUNT, vpa, is_noisy=False)
        return canon_id, vpa

    def _next_unique_person(self, *, scenario_id: str | None = None, background: bool = False) -> dict[str, str]:
        idx = len(self.actor_pool) + 1
        first = FIRST_NAMES[(idx * 7 + self.seed) % len(FIRST_NAMES)]
        mid = MIDDLE_INITIALS[(idx * 3 + self.seed) % len(MIDDLE_INITIALS)]
        last = LAST_NAMES[(idx * 11 + self.seed) % len(LAST_NAMES)]
        candidate_name = f"{first} {mid} {last}"
        suffix = 0
        while normalize_entity(EntityType.PERSON, candidate_name).canonical_key in self.used_person_keys:
            suffix += 1
            candidate_name = f"{first} {mid}{suffix} {last}"
        norm = normalize_entity(EntityType.PERSON, candidate_name)
        self.used_person_keys.add(norm.canonical_key)

        ph_id, digits10 = self._next_phone()
        upi_id, vpa = self._next_vpa(stem=f"{first.lower()}.{last.lower()}")
        vh_id, plate = self._next_vehicle()

        canon_id = deterministic_id(self.seed, "can_person", norm.canonical_key)
        self.canonical_entities[canon_id] = GroundTruthCanonicalEntity(
            canonical_id=canon_id,
            entity_type=EntityType.PERSON,
            canonical_name=norm.display_label,
            primary_identifiers={
                "canonical_key": norm.canonical_key,
                "phone": f"+91{digits10}",
                "vpa": vpa,
                "vehicle": plate,
            },
            surface_keys=[norm.canonical_key],
            scenario_ids=[scenario_id] if scenario_id else [],
            is_background_noise=background,
        )
        self._register_mention(canon_id, EntityType.PERSON, norm.display_label, is_noisy=False)

        actor = {
            "person_id": canon_id,
            "name": norm.display_label,
            "person_surface": norm.canonical_key,
            "phone_id": ph_id,
            "digits10": digits10,
            "phone_surface": f"phone:+91{digits10}",
            "upi_id": upi_id,
            "vpa": vpa,
            "upi_surface": f"upi:{vpa}",
            "vehicle_id": vh_id,
            "plate": plate,
            "vehicle_surface": f"vehicle:{plate.lower()}",
            "zone_idx": str(idx % len(self.locations)),
        }
        self.actor_pool.append(actor)
        return actor

    def _register_mention(
        self,
        canonical_id: str,
        entity_type: EntityType,
        raw_value: str,
        *,
        obs_id: str | None = None,
        is_noisy: bool = False,
        noise_kind: str | None = None,
    ) -> str:
        norm = normalize_entity(entity_type, raw_value)
        skey = norm.canonical_key
        mention = self.surface_mentions.get(skey)
        if mention is None:
            mention = GroundTruthMention(
                surface_key=skey,
                canonical_id=canonical_id,
                entity_type=entity_type,
                observed_label=norm.display_label,
                is_noisy_variant=is_noisy,
                noise_kinds=[noise_kind] if noise_kind else [],
                observation_ids=[obs_id] if obs_id else [],
            )
            self.surface_mentions[skey] = mention
            can_ent = self.canonical_entities.get(canonical_id)
            if can_ent is not None and skey not in can_ent.surface_keys:
                can_ent.surface_keys.append(skey)
        else:
            if obs_id and obs_id not in mention.observation_ids:
                mention.observation_ids.append(obs_id)
            if is_noisy:
                mention.is_noisy_variant = True
            if noise_kind and noise_kind not in mention.noise_kinds:
                mention.noise_kinds.append(noise_kind)
        return skey

    def _tag_scenario_entity(self, canon_id: str, scenario_id: str) -> None:
        can_ent = self.canonical_entities.get(canon_id)
        if can_ent is not None and scenario_id not in can_ent.scenario_ids:
            can_ent.scenario_ids.append(scenario_id)

    def _init_locations(self) -> None:
        for state_code, zone_name in CITY_ZONES:
            norm = normalize_entity(EntityType.LOCATION, zone_name)
            canon_id = deterministic_id(self.seed, "can_loc", norm.canonical_key)
            self.canonical_entities[canon_id] = GroundTruthCanonicalEntity(
                canonical_id=canon_id,
                entity_type=EntityType.LOCATION,
                canonical_name=norm.display_label,
                primary_identifiers={"state": state_code, "canonical_key": norm.canonical_key},
                surface_keys=[norm.canonical_key],
            )
            self._register_mention(canon_id, EntityType.LOCATION, norm.display_label, is_noisy=False)
            self.locations.append(
                {
                    "id": canon_id,
                    "state": state_code,
                    "name": zone_name,
                    "surface": norm.canonical_key,
                }
            )

    def _emit_observation(
        self,
        *,
        record: SyntheticIngestionRecord,
        batch_label: str,
        mentions: list[tuple[str, EntityType, str, bool, str | None]],
        has_missing_attr: bool = False,
        is_noisy: bool = False,
        is_duplicate_of: str | None = None,
        is_conflicting: bool = False,
    ) -> str:
        self._obs_seq += 1
        obs_id = deterministic_id(self.seed, "obs", self._obs_seq, record.external_record_id)
        src_name = f"synthetic_{record.source_type.lower()}_stream"
        self.observations.append(
            GeneratedSourceObservation(
                observation_id=obs_id,
                batch_label=batch_label,
                source_name=src_name,
                record=record,
            )
        )
        for can_id, etype, raw_val, noisy_flag, noise_kind in mentions:
            self._register_mention(
                can_id,
                etype,
                raw_val,
                obs_id=obs_id,
                is_noisy=noisy_flag,
                noise_kind=noise_kind,
            )
        if has_missing_attr:
            self.obs_has_missing_attr.add(obs_id)
        if is_noisy or any(m[3] for m in mentions):
            self.obs_has_noise.add(obs_id)
        if is_duplicate_of is not None:
            self.obs_is_duplicate.add(obs_id)
            self.duplicate_obs_pairs.append((is_duplicate_of, obs_id))
        if is_conflicting:
            self.conflicting_obs_ids.append(obs_id)
        return obs_id

    def _next_ext_id(self, prefix: str) -> str:
        self._ext_seq += 1
        return f"SYN-{prefix}-{self.seed}-{self._ext_seq:05d}"

    def _pick_agency(self, source_type: str) -> str:
        choices = AGENCIES_BY_TYPE[source_type]
        return choices[self.rng.randrange(len(choices))]

    def _build_scenario_a(self, cluster_count: int) -> None:
        """Scenario A: Shared infrastructure (true multi-source links vs fleet/merchant/recycled decoys)."""
        scenario_id = "SCENARIO_A"
        scen_entities: list[str] = []
        scen_obs: list[str] = []
        findings: list[ExpectedAnalyticalFinding] = []

        for idx in range(cluster_count):
            a = self._next_unique_person(scenario_id=scenario_id)
            b = self._next_unique_person(scenario_id=scenario_id)
            bystander_1 = self._next_unique_person(scenario_id=scenario_id)
            bystander_2 = self._next_unique_person(scenario_id=scenario_id)
            loc = self.locations[idx % len(self.locations)]
            day_offset = 2 + (idx * 3) % 55
            ts0 = self.base_ts + timedelta(days=day_offset, hours=9, minutes=(idx * 7) % 50)

            # Shared operational mule UPI account between Actor A and Actor B
            shared_upi_id, shared_vpa = self._next_vpa(stem=f"shared.ops{idx + 1}")
            self._tag_scenario_entity(shared_upi_id, scenario_id)

            # Shared merchant UPI decoy used incidentally by Actor A and unrelated Bystander 1
            merchant_upi_id, merchant_vpa = self._next_vpa(is_merchant=True)
            self._tag_scenario_entity(merchant_upi_id, scenario_id)

            # Shared commercial delivery vehicle decoy driven by unrelated shift drivers B and Bystander 2
            fleet_vh_id, fleet_plate = self._next_vehicle()
            self._tag_scenario_entity(fleet_vh_id, scenario_id)

            scen_entities.extend(
                [a["person_id"], b["person_id"], bystander_1["person_id"], bystander_2["person_id"], shared_upi_id, merchant_upi_id, fleet_vh_id, loc["id"]]
            )

            # True operational signal: FIR cites Actor A, CDR links A->B phones, UPI passes through shared_vpa -> B's VPA
            o1 = self._emit_observation(
                batch_label="regional-fir-feed",
                record=FIRIngestionRecord(
                    external_record_id=self._next_ext_id("FIR"),
                    source_agency=self._pick_agency("FIR"),
                    occurred_at=ts0,
                    title=f"Regional Incident Filing R-{idx + 1:03d}",
                    narrative=FIR_TEMPLATES[idx % len(FIR_TEMPLATES)].format(name=a["name"], loc=loc["name"]),
                    suspect_name=a["name"],
                    phone_number=_format_phone_variant(a["digits10"], idx % 4),
                    vehicle_reg=a["plate"],
                    location_name=loc["name"],
                ),
                mentions=[
                    (a["person_id"], EntityType.PERSON, a["name"], False, None),
                    (a["phone_id"], EntityType.PHONE, a["digits10"], idx % 4 != 0, "phone_format"),
                    (a["vehicle_id"], EntityType.VEHICLE, a["plate"], False, None),
                    (loc["id"], EntityType.LOCATION, loc["name"], False, None),
                ],
            )
            o2 = self._emit_observation(
                batch_label="telecom-cdr-feed",
                record=CDRIngestionRecord(
                    external_record_id=self._next_ext_id("CDR"),
                    source_agency=self._pick_agency("CDR"),
                    occurred_at=ts0 + timedelta(minutes=18),
                    caller_phone=_format_phone_variant(a["digits10"], 0),
                    receiver_phone=_format_phone_variant(b["digits10"], 1),
                    caller_name=a["name"],
                    receiver_name=b["name"],
                    duration_sec=210 + (idx * 19) % 300,
                    cell_tower=f"TWR-{loc['state']}-{idx + 10}",
                    location_name=loc["name"],
                ),
                mentions=[
                    (a["phone_id"], EntityType.PHONE, a["digits10"], False, None),
                    (b["phone_id"], EntityType.PHONE, b["digits10"], True, "phone_format"),
                    (a["person_id"], EntityType.PERSON, a["name"], False, None),
                    (b["person_id"], EntityType.PERSON, b["name"], False, None),
                    (loc["id"], EntityType.LOCATION, loc["name"], False, None),
                ],
            )
            o3 = self._emit_observation(
                batch_label="npci-upi-feed",
                record=UPIIngestionRecord(
                    external_record_id=self._next_ext_id("UPI"),
                    source_agency=self._pick_agency("UPI"),
                    occurred_at=ts0 + timedelta(minutes=34),
                    sender_vpa=a["vpa"],
                    receiver_vpa=shared_vpa,
                    sender_name=a["name"],
                    receiver_name=b["name"],
                    amount_inr=round(25000.0 + (idx * 4500.0), 2),
                    reference_no=f"NPCI-TX-{self.seed}-{idx:04d}-1",
                    remarks="Commercial settlement tranche",
                ),
                mentions=[
                    (a["upi_id"], EntityType.FINANCIAL_ACCOUNT, a["vpa"], False, None),
                    (shared_upi_id, EntityType.FINANCIAL_ACCOUNT, shared_vpa, False, None),
                    (a["person_id"], EntityType.PERSON, a["name"], False, None),
                    (b["person_id"], EntityType.PERSON, b["name"], False, None),
                ],
            )
            o4 = self._emit_observation(
                batch_label="npci-upi-feed",
                record=UPIIngestionRecord(
                    external_record_id=self._next_ext_id("UPI"),
                    source_agency=self._pick_agency("UPI"),
                    occurred_at=ts0 + timedelta(minutes=49),
                    sender_vpa=shared_vpa,
                    receiver_vpa=b["vpa"],
                    sender_name=None,
                    receiver_name=b["name"],
                    amount_inr=round(24000.0 + (idx * 4300.0), 2),
                    reference_no=f"NPCI-TX-{self.seed}-{idx:04d}-2",
                    remarks="Commercial settlement tranche",
                ),
                mentions=[
                    (shared_upi_id, EntityType.FINANCIAL_ACCOUNT, shared_vpa, False, None),
                    (b["upi_id"], EntityType.FINANCIAL_ACCOUNT, b["vpa"], False, None),
                    (b["person_id"], EntityType.PERSON, b["name"], False, None),
                ],
                has_missing_attr=True,
            )

            # Decoy 1: Unrelated Bystander 1 and Actor A both buy goods at public merchant_vpa
            d1 = self._emit_observation(
                batch_label="npci-retail-feed",
                record=UPIIngestionRecord(
                    external_record_id=self._next_ext_id("UPI"),
                    source_agency=self._pick_agency("UPI"),
                    occurred_at=ts0 + timedelta(hours=3),
                    sender_vpa=a["vpa"],
                    receiver_vpa=merchant_vpa,
                    sender_name=a["name"],
                    receiver_name=None,
                    amount_inr=340.0 + (idx * 17) % 450,
                    reference_no=f"NPCI-RT-{self.seed}-{idx:04d}-A",
                    remarks="Retail merchant purchase settlement",
                ),
                mentions=[
                    (a["upi_id"], EntityType.FINANCIAL_ACCOUNT, a["vpa"], False, None),
                    (merchant_upi_id, EntityType.FINANCIAL_ACCOUNT, merchant_vpa, False, None),
                    (a["person_id"], EntityType.PERSON, a["name"], False, None),
                ],
                has_missing_attr=True,
            )
            d2 = self._emit_observation(
                batch_label="npci-retail-feed",
                record=UPIIngestionRecord(
                    external_record_id=self._next_ext_id("UPI"),
                    source_agency=self._pick_agency("UPI"),
                    occurred_at=ts0 + timedelta(hours=3, minutes=22),
                    sender_vpa=bystander_1["vpa"],
                    receiver_vpa=merchant_vpa,
                    sender_name=bystander_1["name"],
                    receiver_name=None,
                    amount_inr=215.0 + (idx * 13) % 300,
                    reference_no=f"NPCI-RT-{self.seed}-{idx:04d}-B",
                    remarks="Retail merchant purchase settlement",
                ),
                mentions=[
                    (bystander_1["upi_id"], EntityType.FINANCIAL_ACCOUNT, bystander_1["vpa"], False, None),
                    (merchant_upi_id, EntityType.FINANCIAL_ACCOUNT, merchant_vpa, False, None),
                    (bystander_1["person_id"], EntityType.PERSON, bystander_1["name"], False, None),
                ],
                has_missing_attr=True,
            )

            # Decoy 2: Shift fleet vehicle driven days apart by Actor B and unrelated Bystander 2
            d3 = self._emit_observation(
                batch_label="corridor-anpr-feed",
                record=ANPRIngestionRecord(
                    external_record_id=self._next_ext_id("ANPR"),
                    source_agency=self._pick_agency("VEHICLE_ANPR"),
                    occurred_at=ts0 + timedelta(days=1, hours=2),
                    vehicle_reg=_format_plate_variant(fleet_plate, 0),
                    toll_location=loc["name"],
                    driver_name=b["name"],
                    speed_kmh=58.5,
                ),
                mentions=[
                    (fleet_vh_id, EntityType.VEHICLE, fleet_plate, False, None),
                    (loc["id"], EntityType.LOCATION, loc["name"], False, None),
                    (b["person_id"], EntityType.PERSON, b["name"], False, None),
                ],
            )
            d4 = self._emit_observation(
                batch_label="corridor-anpr-feed",
                record=ANPRIngestionRecord(
                    external_record_id=self._next_ext_id("ANPR"),
                    source_agency=self._pick_agency("VEHICLE_ANPR"),
                    occurred_at=ts0 + timedelta(days=4, hours=5),
                    vehicle_reg=_format_plate_variant(fleet_plate, 1),
                    toll_location=loc["name"],
                    driver_name=bystander_2["name"],
                    speed_kmh=64.0,
                ),
                mentions=[
                    (fleet_vh_id, EntityType.VEHICLE, fleet_plate, True, "vehicle_format"),
                    (loc["id"], EntityType.LOCATION, loc["name"], False, None),
                    (bystander_2["person_id"], EntityType.PERSON, bystander_2["name"], False, None),
                ],
            )

            scen_obs.extend([o1, o2, o3, o4, d1, d2, d3, d4])

            self._rel_seq += 1
            self.planted_rels.append(
                GroundTruthRelationship(
                    relationship_id=deterministic_id(self.seed, "rel_a", self._rel_seq),
                    canonical_id_a=a["person_id"],
                    canonical_id_b=b["person_id"],
                    surface_key_a=a["person_surface"],
                    surface_key_b=b["person_surface"],
                    relation_category="PLANTED_OPERATIONAL",
                    relation_type=RelationshipType.UPI_TRANSFER,
                    scenario_id=scenario_id,
                    supporting_observation_ids=[o1, o2, o3, o4],
                    distinct_modalities=[EvidenceSourceType.FIR, EvidenceSourceType.CDR, EvidenceSourceType.UPI],
                    expected_corroborated=True,
                    explanation="Multi-source coordination between Actor A and B via CDR call + shared settlement VPA.",
                )
            )
            self._rel_seq += 1
            self.decoy_rels.append(
                GroundTruthRelationship(
                    relationship_id=deterministic_id(self.seed, "rel_dec_m", self._rel_seq),
                    canonical_id_a=a["person_id"],
                    canonical_id_b=bystander_1["person_id"],
                    surface_key_a=a["person_surface"],
                    surface_key_b=bystander_1["person_surface"],
                    relation_category="DECOY_SHARED_INFRA",
                    relation_type=RelationshipType.UPI_TRANSFER,
                    scenario_id=scenario_id,
                    supporting_observation_ids=[d1, d2],
                    distinct_modalities=[EvidenceSourceType.UPI],
                    expected_corroborated=False,
                    explanation="Coincidental retail merchant UPI destination shared by unrelated payers.",
                )
            )
            self._rel_seq += 1
            self.decoy_rels.append(
                GroundTruthRelationship(
                    relationship_id=deterministic_id(self.seed, "rel_dec_v", self._rel_seq),
                    canonical_id_a=b["person_id"],
                    canonical_id_b=bystander_2["person_id"],
                    surface_key_a=b["person_surface"],
                    surface_key_b=bystander_2["person_surface"],
                    relation_category="DECOY_SHARED_INFRA",
                    relation_type=RelationshipType.OWNS_VEHICLE,
                    scenario_id=scenario_id,
                    supporting_observation_ids=[d3, d4],
                    distinct_modalities=[EvidenceSourceType.VEHICLE_ANPR],
                    expected_corroborated=False,
                    explanation="Shift rotation on shared commercial fleet vehicle across disjoint days.",
                )
            )

            self._finding_seq += 1
            findings.append(
                ExpectedAnalyticalFinding(
                    finding_id=deterministic_id(self.seed, "find_a", self._finding_seq),
                    scenario_id=scenario_id,
                    finding_type="MULTI_SOURCE_BRIDGE",
                    summary=f"Surface multi-source bridge {a['name']} <-> {b['name']} while filtering retail/fleet decoys.",
                    involved_canonical_ids=[a["person_id"], b["person_id"], shared_upi_id],
                    supporting_observation_ids=[o1, o2, o3, o4],
                )
            )

        self.scenarios.append(
            GroundTruthScenarioSummary(
                scenario_id=scenario_id,
                scenario_code="SCENARIO_A_SHARED_INFRA",
                title="Shared Infrastructure & Misleading Decoy Overlap",
                description="Contrasts true operational bridge infrastructure against commercial merchant VPAs and shift vehicles.",
                canonical_entity_ids=sorted(set(scen_entities)),
                observation_ids=scen_obs,
                expected_findings=findings,
            )
        )

    def _build_scenario_b(self, episode_count: int) -> None:
        """Scenario B: Temporal coordination sequences vs unrelated rush-hour commuter bursts."""
        scenario_id = "SCENARIO_B"
        scen_entities: list[str] = []
        scen_obs: list[str] = []
        findings: list[ExpectedAnalyticalFinding] = []

        for idx in range(episode_count):
            coord = self._next_unique_person(scenario_id=scenario_id)
            broker = self._next_unique_person(scenario_id=scenario_id)
            courier = self._next_unique_person(scenario_id=scenario_id)
            commuter_1 = self._next_unique_person(scenario_id=scenario_id)
            commuter_2 = self._next_unique_person(scenario_id=scenario_id)
            toll_loc = self.locations[(idx + 3) % len(self.locations)]
            scen_entities.extend([coord["person_id"], broker["person_id"], courier["person_id"], commuter_1["person_id"], commuter_2["person_id"], toll_loc["id"]])

            pattern_obs: list[str] = []
            first_ts = self.base_ts + timedelta(days=5 + (idx * 2) % 40, hours=14)
            # Repeat 3 coordinated multi-modal bursts (~35 min span each) across campaign dates
            for rep in range(3):
                win_start = first_ts + timedelta(days=rep * 7)
                c_obs = self._emit_observation(
                    batch_label="telecom-cdr-feed",
                    record=CDRIngestionRecord(
                        external_record_id=self._next_ext_id("CDR"),
                        source_agency=self._pick_agency("CDR"),
                        occurred_at=win_start,
                        caller_phone=_format_phone_variant(coord["digits10"], 0),
                        receiver_phone=_format_phone_variant(broker["digits10"], 0),
                        caller_name=coord["name"],
                        receiver_name=broker["name"],
                        duration_sec=95 + rep * 25,
                        cell_tower=f"TWR-N-{idx + 1}",
                        location_name=toll_loc["name"],
                    ),
                    mentions=[
                        (coord["phone_id"], EntityType.PHONE, coord["digits10"], False, None),
                        (broker["phone_id"], EntityType.PHONE, broker["digits10"], False, None),
                        (coord["person_id"], EntityType.PERSON, coord["name"], False, None),
                        (broker["person_id"], EntityType.PERSON, broker["name"], False, None),
                        (toll_loc["id"], EntityType.LOCATION, toll_loc["name"], False, None),
                    ],
                )
                u_obs = self._emit_observation(
                    batch_label="npci-upi-feed",
                    record=UPIIngestionRecord(
                        external_record_id=self._next_ext_id("UPI"),
                        source_agency=self._pick_agency("UPI"),
                        occurred_at=win_start + timedelta(minutes=12),
                        sender_vpa=broker["vpa"],
                        receiver_vpa=courier["vpa"],
                        sender_name=broker["name"],
                        receiver_name=None if rep % 2 == 1 else courier["name"],
                        amount_inr=round(18000.0 + rep * 2500.0, 2),
                        reference_no=f"NPCI-TX-{self.seed}-{idx:04d}-{rep}",
                        remarks="Logistics freight transfer",
                    ),
                    mentions=[
                        (broker["upi_id"], EntityType.FINANCIAL_ACCOUNT, broker["vpa"], False, None),
                        (courier["upi_id"], EntityType.FINANCIAL_ACCOUNT, courier["vpa"], False, None),
                        (broker["person_id"], EntityType.PERSON, broker["name"], False, None),
                        *([(courier["person_id"], EntityType.PERSON, courier["name"], False, None)] if rep % 2 == 0 else []),
                    ],
                    has_missing_attr=(rep % 2 == 1),
                )
                a_obs = self._emit_observation(
                    batch_label="corridor-anpr-feed",
                    record=ANPRIngestionRecord(
                        external_record_id=self._next_ext_id("ANPR"),
                        source_agency=self._pick_agency("VEHICLE_ANPR"),
                        occurred_at=win_start + timedelta(minutes=27),
                        vehicle_reg=_format_plate_variant(courier["plate"], rep % 2),
                        toll_location=toll_loc["name"],
                        driver_name=courier["name"],
                        speed_kmh=72.0 + rep,
                    ),
                    mentions=[
                        (courier["vehicle_id"], EntityType.VEHICLE, courier["plate"], rep % 2 != 0, "vehicle_format"),
                        (toll_loc["id"], EntityType.LOCATION, toll_loc["name"], False, None),
                        (courier["person_id"], EntityType.PERSON, courier["name"], False, None),
                    ],
                )
                pattern_obs.extend([c_obs, u_obs, a_obs])

            scen_obs.extend(pattern_obs)
            self._pattern_seq += 1
            self.temporal_patterns.append(
                GroundTruthTemporalPattern(
                    pattern_id=deterministic_id(self.seed, "pat_pos", self._pattern_seq),
                    scenario_id=scenario_id,
                    pattern_kind="COORDINATED_MULTI_MODAL_SEQUENCE",
                    is_meaningful_pattern=True,
                    participant_canonical_ids=[coord["person_id"], broker["person_id"], courier["person_id"]],
                    observation_ids=pattern_obs,
                    window_start=first_ts,
                    window_end=first_ts + timedelta(days=14, minutes=35),
                    description="Repeated CDR -> UPI -> ANPR dispatch cadence within 30-min sub-windows.",
                )
            )
            self._rel_seq += 1
            self.planted_rels.append(
                GroundTruthRelationship(
                    relationship_id=deterministic_id(self.seed, "rel_b_coord", self._rel_seq),
                    canonical_id_a=coord["person_id"],
                    canonical_id_b=courier["person_id"],
                    surface_key_a=coord["person_surface"],
                    surface_key_b=courier["person_surface"],
                    relation_category="PLANTED_OPERATIONAL",
                    relation_type=RelationshipType.LOGISTICS_SIGHTING,
                    scenario_id=scenario_id,
                    supporting_observation_ids=pattern_obs,
                    distinct_modalities=[EvidenceSourceType.CDR, EvidenceSourceType.UPI, EvidenceSourceType.VEHICLE_ANPR],
                    expected_corroborated=True,
                    explanation="Coordinated 2-hop CDR -> UPI -> ANPR operational chain through Broker.",
                )
            )

            # Coincidental background rush-hour activity in the SAME window at the SAME toll plaza
            burst_start = first_ts + timedelta(minutes=8)
            noise_a1 = self._emit_observation(
                batch_label="corridor-anpr-feed",
                record=ANPRIngestionRecord(
                    external_record_id=self._next_ext_id("ANPR"),
                    source_agency=self._pick_agency("VEHICLE_ANPR"),
                    occurred_at=burst_start,
                    vehicle_reg=commuter_1["plate"],
                    toll_location=toll_loc["name"],
                    driver_name=commuter_1["name"],
                    speed_kmh=62.5,
                ),
                mentions=[
                    (commuter_1["vehicle_id"], EntityType.VEHICLE, commuter_1["plate"], False, None),
                    (toll_loc["id"], EntityType.LOCATION, toll_loc["name"], False, None),
                    (commuter_1["person_id"], EntityType.PERSON, commuter_1["name"], False, None),
                ],
            )
            noise_a2 = self._emit_observation(
                batch_label="corridor-anpr-feed",
                record=ANPRIngestionRecord(
                    external_record_id=self._next_ext_id("ANPR"),
                    source_agency=self._pick_agency("VEHICLE_ANPR"),
                    occurred_at=burst_start + timedelta(minutes=6),
                    vehicle_reg=commuter_2["plate"],
                    toll_location=toll_loc["name"],
                    driver_name=commuter_2["name"],
                    speed_kmh=66.0,
                ),
                mentions=[
                    (commuter_2["vehicle_id"], EntityType.VEHICLE, commuter_2["plate"], False, None),
                    (toll_loc["id"], EntityType.LOCATION, toll_loc["name"], False, None),
                    (commuter_2["person_id"], EntityType.PERSON, commuter_2["name"], False, None),
                ],
            )
            noise_c = self._emit_observation(
                batch_label="telecom-cdr-feed",
                record=CDRIngestionRecord(
                    external_record_id=self._next_ext_id("CDR"),
                    source_agency=self._pick_agency("CDR"),
                    occurred_at=burst_start + timedelta(minutes=11),
                    caller_phone=_format_phone_variant(commuter_1["digits10"], 0),
                    receiver_phone=_format_phone_variant(commuter_2["digits10"], 0),
                    caller_name=None,
                    receiver_name=None,
                    duration_sec=14,
                    location_name=toll_loc["name"],
                ),
                mentions=[
                    (commuter_1["phone_id"], EntityType.PHONE, commuter_1["digits10"], False, None),
                    (commuter_2["phone_id"], EntityType.PHONE, commuter_2["digits10"], False, None),
                    (toll_loc["id"], EntityType.LOCATION, toll_loc["name"], False, None),
                ],
                has_missing_attr=True,
            )
            scen_obs.extend([noise_a1, noise_a2, noise_c])
            self._pattern_seq += 1
            self.temporal_patterns.append(
                GroundTruthTemporalPattern(
                    pattern_id=deterministic_id(self.seed, "pat_bg", self._pattern_seq),
                    scenario_id=scenario_id,
                    pattern_kind="COINCIDENTAL_BACKGROUND_BURST",
                    is_meaningful_pattern=False,
                    participant_canonical_ids=[commuter_1["person_id"], commuter_2["person_id"]],
                    observation_ids=[noise_a1, noise_a2, noise_c],
                    window_start=burst_start,
                    window_end=burst_start + timedelta(minutes=15),
                    description="Coincidental rush-hour toll co-occurrence + brief wrong-number/unrelated call.",
                )
            )
            self._rel_seq += 1
            self.non_rels.append(
                GroundTruthRelationship(
                    relationship_id=deterministic_id(self.seed, "rel_b_noise", self._rel_seq),
                    canonical_id_a=commuter_1["person_id"],
                    canonical_id_b=commuter_2["person_id"],
                    surface_key_a=commuter_1["person_surface"],
                    surface_key_b=commuter_2["person_surface"],
                    relation_category="NOISE_NON_RELATIONSHIP",
                    relation_type=RelationshipType.ASSOCIATED_LOCATION,
                    scenario_id=scenario_id,
                    supporting_observation_ids=[noise_a1, noise_a2],
                    distinct_modalities=[EvidenceSourceType.VEHICLE_ANPR],
                    expected_corroborated=False,
                    explanation="Unrelated highway commuters passing the same toll plaza during peak hour.",
                )
            )

            self._finding_seq += 1
            findings.append(
                ExpectedAnalyticalFinding(
                    finding_id=deterministic_id(self.seed, "find_b", self._finding_seq),
                    scenario_id=scenario_id,
                    finding_type="TEMPORAL_SEQUENCE",
                    summary=f"Identify recurring CDR->UPI->ANPR sequence among {coord['name']}, {broker['name']}, and {courier['name']}.",
                    involved_canonical_ids=[coord["person_id"], broker["person_id"], courier["person_id"]],
                    supporting_observation_ids=pattern_obs[:3],
                )
            )

        self.scenarios.append(
            GroundTruthScenarioSummary(
                scenario_id=scenario_id,
                scenario_code="SCENARIO_B_TEMPORAL_COORD",
                title="Recurring Temporal Coordination vs Commuter Bursts",
                description="Separates multi-modal recurring operational windows from overlapping rush-hour coincidences.",
                canonical_entity_ids=sorted(set(scen_entities)),
                observation_ids=scen_obs,
                expected_findings=findings,
            )
        )

    def _build_scenario_c(self, group_count: int) -> None:
        """Scenario C: Noisy identity aliases (positive equivalence) + lookalike near-misses (negatives)."""
        scenario_id = "SCENARIO_C"
        scen_entities: list[str] = []
        scen_obs: list[str] = []
        findings: list[ExpectedAnalyticalFinding] = []

        for idx in range(group_count):
            actor = self._next_unique_person(scenario_id=scenario_id)
            # Hard-negative lookalike Person sharing surname & initial stem
            parts = actor["name"].split()
            alt_mid = MIDDLE_INITIALS[(MIDDLE_INITIALS.index(parts[1][0]) + 1) % len(MIDDLE_INITIALS)] if len(parts) == 3 and parts[1][0] in MIDDLE_INITIALS else "Z"
            lookalike_name = f"{parts[0]} {alt_mid}x {parts[-1]}"
            look_norm = normalize_entity(EntityType.PERSON, lookalike_name)
            while look_norm.canonical_key in self.used_person_keys:
                lookalike_name = f"{parts[0]} {alt_mid}z{idx} {parts[-1]}"
                look_norm = normalize_entity(EntityType.PERSON, lookalike_name)
            self.used_person_keys.add(look_norm.canonical_key)

            # Distinct sequential SIM phone near-miss for lookalike
            ph_seq_a, ph_seq_b = self._next_sequential_phone_pair()
            upi_look_id, upi_look_vpa = self._next_vpa(stem=f"{parts[0].lower()}.{parts[-1].lower()}x")

            look_canon_id = deterministic_id(self.seed, "can_look", look_norm.canonical_key)
            self.canonical_entities[look_canon_id] = GroundTruthCanonicalEntity(
                canonical_id=look_canon_id,
                entity_type=EntityType.PERSON,
                canonical_name=look_norm.display_label,
                primary_identifiers={"canonical_key": look_norm.canonical_key, "phone": f"+91{ph_seq_b[1]}", "vpa": upi_look_vpa},
                surface_keys=[look_norm.canonical_key],
                scenario_ids=[scenario_id],
            )
            self._register_mention(look_canon_id, EntityType.PERSON, look_norm.display_label, is_noisy=False)

            scen_entities.extend([actor["person_id"], look_canon_id, ph_seq_a[0], ph_seq_b[0], upi_look_id])

            # 1) Honorific + clean observation for Actor
            loc = self.locations[idx % len(self.locations)]
            ts0 = self.base_ts + timedelta(days=10 + (idx % 45), hours=11, minutes=(idx * 5) % 55)
            honorific_name = f"{HONORIFIC_PREFIXES[idx % len(HONORIFIC_PREFIXES)]} {actor['name']}"
            o_clean = self._emit_observation(
                batch_label="regional-fir-feed",
                record=FIRIngestionRecord(
                    external_record_id=self._next_ext_id("FIR"),
                    source_agency=self._pick_agency("FIR"),
                    occurred_at=ts0,
                    title=f"Station Diary Entry SD-{idx + 1:03d}",
                    narrative=FIR_TEMPLATES[idx % len(FIR_TEMPLATES)].format(name=honorific_name, loc=loc["name"]),
                    suspect_name=honorific_name,
                    phone_number=_format_phone_variant(actor["digits10"], 2),
                    vehicle_reg=_format_plate_variant(actor["plate"], 1),
                    location_name=loc["name"],
                ),
                mentions=[
                    (actor["person_id"], EntityType.PERSON, honorific_name, True, "honorific_prefix"),
                    (actor["phone_id"], EntityType.PHONE, actor["digits10"], True, "phone_format"),
                    (actor["vehicle_id"], EntityType.VEHICLE, actor["plate"], True, "vehicle_format"),
                    (loc["id"], EntityType.LOCATION, loc["name"], False, None),
                ],
            )

            # 2) Typo / abbreviation variant referencing SAME canonical Actor (positive alias!)
            typo_name = _make_person_typo(actor["name"], self.rng)
            typo_skey = normalize_entity(EntityType.PERSON, typo_name).canonical_key
            if typo_skey == actor["person_surface"] or typo_skey in self.used_person_keys:
                typo_name = f"{parts[0]} {parts[-1]}x"
                typo_skey = normalize_entity(EntityType.PERSON, typo_name).canonical_key
            self.used_person_keys.add(typo_skey)

            o_alias = self._emit_observation(
                batch_label="npci-upi-feed",
                record=UPIIngestionRecord(
                    external_record_id=self._next_ext_id("UPI"),
                    source_agency=self._pick_agency("UPI"),
                    occurred_at=ts0 + timedelta(hours=4),
                    sender_vpa=actor["vpa"],
                    receiver_vpa=upi_look_vpa,
                    sender_name=typo_name,
                    receiver_name=look_norm.display_label,
                    amount_inr=round(1250.0 + (idx * 75.0), 2),
                    reference_no=f"NPCI-TX-{self.seed}-{idx:04d}-9",
                    remarks=None,
                ),
                mentions=[
                    (actor["upi_id"], EntityType.FINANCIAL_ACCOUNT, actor["vpa"], False, None),
                    (upi_look_id, EntityType.FINANCIAL_ACCOUNT, upi_look_vpa, False, None),
                    (actor["person_id"], EntityType.PERSON, typo_name, True, "name_typo_or_abbrev"),
                    (look_canon_id, EntityType.PERSON, look_norm.display_label, False, None),
                ],
                has_missing_attr=True,
                is_noisy=True,
            )

            # 3) Missing-attribute CDR with sequential near-miss phones (non-match test)
            o_near_miss = self._emit_observation(
                batch_label="telecom-cdr-feed",
                record=CDRIngestionRecord(
                    external_record_id=self._next_ext_id("CDR"),
                    source_agency=self._pick_agency("CDR"),
                    occurred_at=ts0 + timedelta(days=1, hours=2),
                    caller_phone=_format_phone_variant(ph_seq_a[1], 3),
                    receiver_phone=_format_phone_variant(ph_seq_b[1], 4),
                    caller_name=None,
                    receiver_name=look_norm.display_label,
                    duration_sec=65 + idx % 120,
                    cell_tower=None,
                    location_name=loc["name"],
                ),
                mentions=[
                    (ph_seq_a[0], EntityType.PHONE, ph_seq_a[1], True, "phone_format"),
                    (ph_seq_b[0], EntityType.PHONE, ph_seq_b[1], True, "phone_format"),
                    (look_canon_id, EntityType.PERSON, look_norm.display_label, False, None),
                    (loc["id"], EntityType.LOCATION, loc["name"], False, None),
                ],
                has_missing_attr=True,
            )

            # 4) Exact duplicate replay of o_alias (reused external_record_id & identical payload)
            if idx % 2 == 0:
                dup_src = next(o for o in self.observations if o.observation_id == o_alias)
                o_dup = self._emit_observation(
                    batch_label="npci-upi-retransmit",
                    record=dup_src.record.model_copy(deep=True),
                    mentions=[
                        (actor["person_id"], EntityType.PERSON, typo_name, True, "duplicate_retransmission"),
                    ],
                    is_duplicate_of=o_alias,
                )
                scen_obs.append(o_dup)

            scen_obs.extend([o_clean, o_alias, o_near_miss])

            self._pair_seq += 1
            self.equiv_pairs.append(
                GroundTruthEntityPair(
                    pair_id=deterministic_id(self.seed, "eq_p", self._pair_seq),
                    surface_key_a=actor["person_surface"],
                    surface_key_b=typo_skey,
                    canonical_id_a=actor["person_id"],
                    canonical_id_b=actor["person_id"],
                    entity_type=EntityType.PERSON,
                    is_equivalent=True,
                    difficulty="TYPO_OR_ABBREVIATION",
                    scenario_id=scenario_id,
                    notes=f"Same canonical person rendered as '{actor['name']}' vs noisy alias '{typo_name}'.",
                )
            )
            self._pair_seq += 1
            self.non_equiv_pairs.append(
                GroundTruthEntityPair(
                    pair_id=deterministic_id(self.seed, "neq_p", self._pair_seq),
                    surface_key_a=actor["person_surface"],
                    surface_key_b=look_norm.canonical_key,
                    canonical_id_a=actor["person_id"],
                    canonical_id_b=look_canon_id,
                    entity_type=EntityType.PERSON,
                    is_equivalent=False,
                    difficulty="LOOKALIKE_NON_MATCH",
                    scenario_id=scenario_id,
                    notes=f"Distinct people with near-identical name stems '{actor['name']}' vs '{look_norm.display_label}'.",
                )
            )
            self._pair_seq += 1
            self.non_equiv_pairs.append(
                GroundTruthEntityPair(
                    pair_id=deterministic_id(self.seed, "neq_ph", self._pair_seq),
                    surface_key_a=normalize_entity(EntityType.PHONE, ph_seq_a[1]).canonical_key,
                    surface_key_b=normalize_entity(EntityType.PHONE, ph_seq_b[1]).canonical_key,
                    canonical_id_a=ph_seq_a[0],
                    canonical_id_b=ph_seq_b[0],
                    entity_type=EntityType.PHONE,
                    is_equivalent=False,
                    difficulty="SEQUENTIAL_IDENTIFIER_NEAR_MISS",
                    scenario_id=scenario_id,
                    notes="Sequential telecom MSISDN batch allocation belonging to separate devices.",
                )
            )

            self._finding_seq += 1
            findings.append(
                ExpectedAnalyticalFinding(
                    finding_id=deterministic_id(self.seed, "find_c", self._finding_seq),
                    scenario_id=scenario_id,
                    finding_type="IDENTITY_ALIAS_CLUSTER",
                    summary=f"Flag alias '{typo_name}' <-> '{actor['name']}' for review without auto-merging '{look_norm.display_label}'.",
                    involved_canonical_ids=[actor["person_id"], look_canon_id],
                    supporting_observation_ids=[o_clean, o_alias],
                )
            )

        self.scenarios.append(
            GroundTruthScenarioSummary(
                scenario_id=scenario_id,
                scenario_code="SCENARIO_C_NOISY_RESOLUTION",
                title="Noisy Identity Aliases, Duplicates & Lookalike Non-Matches",
                description="Supplies spelling/initial variants, formatting shifts, missing fields, duplicates, and hard-negative pairs.",
                canonical_entity_ids=sorted(set(scen_entities)),
                observation_ids=scen_obs,
                expected_findings=findings,
            )
        )

    def _populate_background_entities_and_traffic(self) -> None:
        """Scale canonical population to target_entities and observation volume to target_observations."""
        while len(self.canonical_entities) < self.config.target_entities:
            self._next_unique_person(scenario_id="BACKGROUND", background=True)

        # Skewed power-law weights across actor pool for hub vs sparse regional topology
        n_actors = len(self.actor_pool)
        weights = [1.0 / ((i + 1) ** 0.72) for i in range(n_actors)]
        bg_obs_ids: list[str] = []

        # Create conflicting geographic sightings for realism
        conflict_budget = max(4, int(self.config.target_observations * 0.015))
        conflicts_added = 0

        while len(self.observations) < self.config.target_observations:
            # Periodic duplicate injection matching configurable duplicate_rate
            if (
                len(self.observations) >= 25
                and self.rng.random() < self.config.duplicate_rate
            ):
                src_obs = self.observations[self.rng.randrange(len(self.observations))]
                dup_record = src_obs.record.model_copy(deep=True)
                # Mix exact-ID idempotent replays and distinct-ID cross-feed duplicates
                if self.rng.random() < 0.50:
                    dup_record.external_record_id = self._next_ext_id("DUP")
                d_id = self._emit_observation(
                    batch_label="stream-retransmit-feed",
                    record=dup_record,
                    mentions=[],
                    is_duplicate_of=src_obs.observation_id,
                )
                bg_obs_ids.append(d_id)
                continue

            actor_a = self.rng.choices(self.actor_pool, weights=weights, k=1)[0]
            actor_b = self.rng.choices(self.actor_pool, weights=weights, k=1)[0]
            if actor_a["person_id"] == actor_b["person_id"]:
                actor_b = self.actor_pool[(self.actor_pool.index(actor_a) + 1) % n_actors]

            loc = self.locations[self.rng.randrange(len(self.locations))]
            day_off = self.rng.randint(0, 89)
            sec_off = self.rng.randint(0, 86399)
            ts = self.base_ts + timedelta(days=day_off, seconds=sec_off)
            omit_attr = self.rng.random() < self.config.missing_attribute_rate
            add_noise = self.rng.random() < self.config.noise_rate

            # Emit balanced 4-modality background stream (CDR ~44%, UPI ~31%, ANPR ~18%, FIR ~7%)
            roll = self.rng.random()
            if roll < 0.07:
                name_val = _make_person_typo(actor_a["name"], self.rng) if add_noise else actor_a["name"]
                ph_style = self.rng.randint(0, 4) if add_noise else 0
                obs_id = self._emit_observation(
                    batch_label="background-fir-stream",
                    record=FIRIngestionRecord(
                        external_record_id=self._next_ext_id("FIR-BG"),
                        source_agency=self._pick_agency("FIR"),
                        occurred_at=ts,
                        title=f"Synthetic Filing BG-{len(self.observations) + 1}",
                        narrative=FIR_TEMPLATES[self.rng.randrange(len(FIR_TEMPLATES))].format(
                            name=name_val, loc=loc["name"]
                        ),
                        suspect_name=name_val,
                        phone_number=None if omit_attr else _format_phone_variant(actor_a["digits10"], ph_style),
                        vehicle_reg=None if omit_attr else _format_plate_variant(actor_a["plate"], 1 if add_noise else 0),
                        location_name=loc["name"],
                    ),
                    mentions=[
                        (actor_a["person_id"], EntityType.PERSON, name_val, name_val != actor_a["name"], "bg_typo" if name_val != actor_a["name"] else None),
                        (loc["id"], EntityType.LOCATION, loc["name"], False, None),
                        *([(actor_a["phone_id"], EntityType.PHONE, actor_a["digits10"], ph_style != 0, "phone_format")] if not omit_attr else []),
                        *([(actor_a["vehicle_id"], EntityType.VEHICLE, actor_a["plate"], add_noise, "vehicle_format")] if not omit_attr else []),
                    ],
                    has_missing_attr=omit_attr,
                    is_noisy=add_noise,
                )
            elif roll < 0.51:
                p1_style = self.rng.randint(0, 4) if add_noise else 0
                p2_style = self.rng.randint(0, 4) if add_noise else 0
                obs_id = self._emit_observation(
                    batch_label="background-cdr-stream",
                    record=CDRIngestionRecord(
                        external_record_id=self._next_ext_id("CDR-BG"),
                        source_agency=self._pick_agency("CDR"),
                        occurred_at=ts,
                        caller_phone=_format_phone_variant(actor_a["digits10"], p1_style),
                        receiver_phone=_format_phone_variant(actor_b["digits10"], p2_style),
                        caller_name=None if omit_attr else actor_a["name"],
                        receiver_name=None if omit_attr else actor_b["name"],
                        duration_sec=int(self.rng.expovariate(1 / 180.0)) % 3600,
                        cell_tower=None if omit_attr else f"TWR-{loc['state']}-{self.rng.randint(10, 99)}",
                        location_name=loc["name"],
                    ),
                    mentions=[
                        (actor_a["phone_id"], EntityType.PHONE, actor_a["digits10"], p1_style != 0, "phone_format"),
                        (actor_b["phone_id"], EntityType.PHONE, actor_b["digits10"], p2_style != 0, "phone_format"),
                        (loc["id"], EntityType.LOCATION, loc["name"], False, None),
                        *([(actor_a["person_id"], EntityType.PERSON, actor_a["name"], False, None)] if not omit_attr else []),
                        *([(actor_b["person_id"], EntityType.PERSON, actor_b["name"], False, None)] if not omit_attr else []),
                    ],
                    has_missing_attr=omit_attr,
                    is_noisy=add_noise,
                )
            elif roll < 0.82:
                obs_id = self._emit_observation(
                    batch_label="background-upi-stream",
                    record=UPIIngestionRecord(
                        external_record_id=self._next_ext_id("UPI-BG"),
                        source_agency=self._pick_agency("UPI"),
                        occurred_at=ts,
                        sender_vpa=actor_a["vpa"],
                        receiver_vpa=actor_b["vpa"],
                        sender_name=None if omit_attr else actor_a["name"],
                        receiver_name=None if omit_attr else actor_b["name"],
                        amount_inr=round(100.0 + (self.rng.paretovariate(1.6) * 450.0) % 250_000.0, 2),
                        reference_no=f"NPCI-BG-{self.seed}-{len(self.observations) + 1:06d}",
                        remarks=None if omit_attr else "Synthetic routine transfer",
                    ),
                    mentions=[
                        (actor_a["upi_id"], EntityType.FINANCIAL_ACCOUNT, actor_a["vpa"], False, None),
                        (actor_b["upi_id"], EntityType.FINANCIAL_ACCOUNT, actor_b["vpa"], False, None),
                        *([(actor_a["person_id"], EntityType.PERSON, actor_a["name"], False, None)] if not omit_attr else []),
                        *([(actor_b["person_id"], EntityType.PERSON, actor_b["name"], False, None)] if not omit_attr else []),
                    ],
                    has_missing_attr=omit_attr,
                    is_noisy=add_noise,
                )
            else:
                obs_id = self._emit_observation(
                    batch_label="background-anpr-stream",
                    record=ANPRIngestionRecord(
                        external_record_id=self._next_ext_id("ANPR-BG"),
                        source_agency=self._pick_agency("VEHICLE_ANPR"),
                        occurred_at=ts,
                        vehicle_reg=_format_plate_variant(actor_a["plate"], self.rng.randint(0, 2) if add_noise else 0),
                        toll_location=loc["name"],
                        driver_name=None if omit_attr else actor_a["name"],
                        speed_kmh=None if omit_attr else round(40.0 + self.rng.uniform(0.0, 55.0), 1),
                    ),
                    mentions=[
                        (actor_a["vehicle_id"], EntityType.VEHICLE, actor_a["plate"], add_noise, "vehicle_format"),
                        (loc["id"], EntityType.LOCATION, loc["name"], False, None),
                        *([(actor_a["person_id"], EntityType.PERSON, actor_a["name"], False, None)] if not omit_attr else []),
                    ],
                    has_missing_attr=omit_attr,
                    is_noisy=add_noise,
                )
                # Inject a distant conflicting toll sighting 5 minutes later in another state
                if conflicts_added < conflict_budget and len(self.observations) < self.config.target_observations:
                    far_loc = self.locations[(self.locations.index(loc) + 9) % len(self.locations)]
                    c_obs = self._emit_observation(
                        batch_label="corridor-anpr-stream",
                        record=ANPRIngestionRecord(
                            external_record_id=self._next_ext_id("ANPR"),
                            source_agency=self._pick_agency("VEHICLE_ANPR"),
                            occurred_at=ts + timedelta(minutes=5),
                            vehicle_reg=_format_plate_variant(actor_a["plate"], 1),
                            toll_location=far_loc["name"],
                            driver_name=actor_a["name"],
                            speed_kmh=68.0,
                        ),
                        mentions=[
                            (actor_a["vehicle_id"], EntityType.VEHICLE, actor_a["plate"], True, "vehicle_format"),
                            (far_loc["id"], EntityType.LOCATION, far_loc["name"], False, None),
                            (actor_a["person_id"], EntityType.PERSON, actor_a["name"], False, None),
                        ],
                        is_noisy=True,
                        is_conflicting=True,
                    )
                    conflicts_added += 1
                    bg_obs_ids.append(c_obs)

            bg_obs_ids.append(obs_id)

        self.scenarios.append(
            GroundTruthScenarioSummary(
                scenario_id="BACKGROUND",
                scenario_code="BACKGROUND_NOISE",
                title="Realistic Background Multi-Source Activity",
                description="Heavy-tailed background telecom, payment, FIR, and ANPR traffic with missingness and duplicates.",
                canonical_entity_ids=sorted(
                    cid for cid, ent in self.canonical_entities.items() if ent.is_background_noise
                ),
                observation_ids=bg_obs_ids,
                expected_findings=[],
            )
        )

    def build(self, *, generated_at: datetime | None = None) -> GeneratedDatasetBundle:
        self._init_locations()
        self._build_scenario_a(self.config.scenario_a_clusters)
        self._build_scenario_b(self.config.scenario_b_episodes)
        self._build_scenario_c(self.config.scenario_c_groups)
        self._populate_background_entities_and_traffic()

        # Sort scenarios deterministically and finalize counts
        source_obs_list = self.observations
        alg_inputs = _build_unlabelled_algorithm_inputs(
            dataset_id=self.config.dataset_id or f"bench-{self.seed}",
            seed=self.seed,
            observations=source_obs_list,
        )

        ground_truth = GroundTruthBundle(
            schema_version=BENCHMARK_SCHEMA_VERSION,
            dataset_id=self.config.dataset_id or f"bench-{self.seed}",
            seed=self.seed,
            canonical_entities=[self.canonical_entities[k] for k in sorted(self.canonical_entities.keys())],
            surface_mentions=[self.surface_mentions[k] for k in sorted(self.surface_mentions.keys())],
            entity_equivalence_pairs=self.equiv_pairs,
            entity_non_equivalence_pairs=self.non_equiv_pairs,
            planted_relationships=self.planted_rels,
            decoy_relationships=self.decoy_rels,
            non_relationships=self.non_rels,
            temporal_patterns=self.temporal_patterns,
            scenarios=self.scenarios,
            duplicate_observation_pairs=self.duplicate_obs_pairs,
            conflicting_observation_ids=self.conflicting_obs_ids,
        )

        obs_by_type: dict[str, int] = defaultdict(int)
        for obs in source_obs_list:
            obs_by_type[obs.record.source_type] += 1

        # Deterministic SHA-256 digests over serialized canonical artifacts
        source_jsonl = "\n".join(
            canonical_json(item.model_dump(mode="json")) for item in source_obs_list
        )
        alg_json = canonical_json(alg_inputs.model_dump(mode="json"))
        gt_json = canonical_json(ground_truth.model_dump(mode="json"))

        artifact_checksums = {
            "source_observations.jsonl": sha256_digest(source_jsonl),
            "algorithm_inputs.json": sha256_digest(alg_json),
            "ground_truth.json": sha256_digest(gt_json),
        }
        logical_checksum = sha256_digest(
            canonical_json(
                {
                    "schema_version": BENCHMARK_SCHEMA_VERSION,
                    "config": self.config.model_dump(mode="json"),
                    "artifact_checksums": artifact_checksums,
                }
            )
        )

        counts = DatasetRecordCounts(
            canonical_entities=len(ground_truth.canonical_entities),
            observable_surface_entities=len(alg_inputs.entities),
            total_observations=len(source_obs_list),
            observations_by_source_type=dict(sorted(obs_by_type.items())),
            algorithm_links=len(alg_inputs.links),
            duplicate_observations=len(self.obs_is_duplicate),
            noisy_observations=len(self.obs_has_noise),
            missing_attribute_observations=len(self.obs_has_missing_attr),
            conflicting_observations=len(self.conflicting_obs_ids),
            entity_equivalence_pairs=len(self.equiv_pairs),
            entity_non_equivalence_pairs=len(self.non_equiv_pairs),
            planted_relationships=len(self.planted_rels),
            decoy_relationships=len(self.decoy_rels),
            non_relationships=len(self.non_rels),
            meaningful_temporal_patterns=sum(
                1 for p in self.temporal_patterns if p.is_meaningful_pattern
            ),
            coincidental_temporal_patterns=sum(
                1 for p in self.temporal_patterns if not p.is_meaningful_pattern
            ),
            scenario_count=len(self.scenarios),
        )

        manifest = DatasetManifest(
            schema_version=BENCHMARK_SCHEMA_VERSION,
            dataset_id=self.config.dataset_id or f"bench-{self.seed}",
            seed=self.seed,
            config=self.config,
            generated_at=generated_at or datetime.now(UTC),
            logical_checksum_sha256=logical_checksum,
            artifact_checksums=artifact_checksums,
            counts=counts,
        )

        return GeneratedDatasetBundle(
            manifest=manifest,
            source_observations=source_obs_list,
            algorithm_inputs=alg_inputs,
            ground_truth=ground_truth,
        )


def generate_synthetic_dataset(
    config: BenchmarkGeneratorConfig | None = None,
    *,
    generated_at: datetime | None = None,
) -> GeneratedDatasetBundle:
    """Generate a reproducible synthetic investigation dataset with strictly separate ground truth."""
    cfg = config or BenchmarkGeneratorConfig()
    builder = _BenchmarkWorldBuilder(cfg)
    return builder.build(generated_at=generated_at)


def serialize_source_observations_jsonl(observations: list[GeneratedSourceObservation]) -> str:
    """Serialize source observations deterministically as canonical JSON Lines."""
    return "\n".join(canonical_json(obs.model_dump(mode="json")) for obs in observations)


def serialize_json_deterministic(model_obj: Any) -> str:
    """Serialize Pydantic model deterministically for reproducible file export & hashing."""
    return canonical_json(model_obj.model_dump(mode="json"))
