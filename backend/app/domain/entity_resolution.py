"""Deterministic entity normalization, contextual candidate resolution, blocking, and collision detection."""

import re
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from difflib import SequenceMatcher
from typing import Any

from app.domain.enums import EntityType

_INDIAN_PHONE_RE = re.compile(r"^(?:\+?91|0)?([6-9]\d{9})$")
_VEHICLE_REG_RE = re.compile(r"^([A-Z]{2})[\s-]?(\d{2})[\s-]?([A-Z]{1,3})[\s-]?(\d{1,4})$")
_UPI_VPA_RE = re.compile(r"^([a-z0-9][a-z0-9._-]{1,63})@([a-z0-9][a-z0-9.-]{1,31})$")
_HONORIFICS = {"mr", "mrs", "ms", "shri", "smt", "dr", "insp", "si", "asi"}
_PERSON_MATCH_THRESHOLD = 0.65
_PHONE_CONTEXT_THRESHOLD = 0.72
_UPI_MATCH_THRESHOLD = 0.65
_VEHICLE_MATCH_THRESHOLD = 0.78


@dataclass(frozen=True)
class NormalizedEntity:
    """Normalized entity representation with canonical key and display label."""

    entity_type: EntityType
    canonical_key: str
    display_label: str
    normalized_value: str


@dataclass(frozen=True)
class CandidateMatchResult:
    """Candidate entity resolution match requiring human review (never auto-merged)."""

    similarity_score: float
    feature_breakdown: dict[str, Any]
    explanation: str


@dataclass(frozen=True)
class EntityResolutionContext:
    """Unlabelled neighborhood context for contextual candidate scoring (zero ground truth)."""

    phones: frozenset[str] = field(default_factory=frozenset)
    upis: frozenset[str] = field(default_factory=frozenset)
    vehicles: frozenset[str] = field(default_factory=frozenset)
    locations: frozenset[str] = field(default_factory=frozenset)
    persons: frozenset[str] = field(default_factory=frozenset)

    @property
    def strong_identifiers(self) -> frozenset[str]:
        return self.phones | self.upis | self.vehicles


@dataclass(frozen=True)
class EntityRecordForResolution:
    """Unlabelled entity input record for blocked contextual candidate generation."""

    surface_key: str
    entity_type: EntityType
    display_label: str
    context: EntityResolutionContext = field(default_factory=EntityResolutionContext)


@dataclass(frozen=True)
class IdentifierCollisionAlert:
    """Audit-safe alert for shared or reused identifiers (collision evidence, never identity proof)."""

    identifier_key: str
    entity_type: EntityType
    linked_person_keys: tuple[str, ...]
    collision_kind: str
    observation_count: int
    explanation: str


@dataclass(frozen=True)
class BlockedResolutionOutput:
    """Results of blocked contextual ER including pruning telemetry and collision alerts."""

    candidates: list[tuple[str, str, CandidateMatchResult]]
    collisions: list[IdentifierCollisionAlert]
    comparisons_executed: int
    unblocked_pair_space: int
    blocking_reduction_ratio: float


def normalize_indian_phone(raw: str) -> NormalizedEntity:
    """Normalize Indian mobile number to canonical +91XXXXXXXXXX format."""
    cleaned = re.sub(r"[\s().-]+", "", raw.strip())
    match = _INDIAN_PHONE_RE.match(cleaned)
    if not match:
        raise ValueError(f"Invalid Indian mobile phone number format: '{raw}'")
    digits = match.group(1)
    canonical = f"+91{digits}"
    display = f"+91 {digits[:5]} {digits[5:]}"
    return NormalizedEntity(
        entity_type=EntityType.PHONE,
        canonical_key=f"phone:{canonical}",
        display_label=display,
        normalized_value=canonical,
    )


def normalize_vehicle_reg(raw: str) -> NormalizedEntity:
    """Normalize Indian vehicle registration plate (e.g. DL01AB4321)."""
    cleaned = re.sub(r"[\s-]+", "", raw.strip().upper())
    match = _VEHICLE_REG_RE.match(cleaned)
    if not match:
        raise ValueError(f"Invalid Indian vehicle registration format: '{raw}'")
    plate = "".join(match.groups())
    return NormalizedEntity(
        entity_type=EntityType.VEHICLE,
        canonical_key=f"vehicle:{plate.lower()}",
        display_label=plate,
        normalized_value=plate,
    )


def normalize_upi_vpa(raw: str) -> NormalizedEntity:
    """Normalize UPI VPA identifier (lowercase local@handle)."""
    cleaned = raw.strip().lower()
    if not _UPI_VPA_RE.match(cleaned):
        raise ValueError(f"Invalid UPI VPA format: '{raw}'")
    return NormalizedEntity(
        entity_type=EntityType.FINANCIAL_ACCOUNT,
        canonical_key=f"upi:{cleaned}",
        display_label=cleaned,
        normalized_value=cleaned,
    )


def normalize_person_name(raw: str) -> NormalizedEntity:
    """Normalize person name by stripping common honorifics and normalizing whitespace."""
    tokens = [t for t in re.split(r"[\s,]+", raw.strip()) if t]
    stripped = [
        re.sub(r"[^\w]", "", t)
        for t in tokens
        if re.sub(r"[^\w]", "", t).lower() not in _HONORIFICS
    ]
    cleaned_tokens = [t for t in stripped if t]
    if not cleaned_tokens:
        raise ValueError(f"Person name cannot be empty after normalization: '{raw}'")
    display = " ".join(t.capitalize() for t in cleaned_tokens)
    slug = "_".join(t.lower() for t in cleaned_tokens)
    return NormalizedEntity(
        entity_type=EntityType.PERSON,
        canonical_key=f"person:{slug}",
        display_label=display,
        normalized_value=display.lower(),
    )


def normalize_location(raw: str) -> NormalizedEntity:
    """Normalize location string into canonical slug and clean display label."""
    collapsed = re.sub(r"\s+", " ", raw.strip())
    if len(collapsed) < 2:
        raise ValueError(f"Location name too short: '{raw}'")
    slug_tokens = [re.sub(r"[^a-z0-9]", "", t.lower()) for t in re.split(r"[\s,/-]+", collapsed)]
    slug = "_".join(t for t in slug_tokens if t)
    if not slug:
        raise ValueError(f"Location contains no alphanumeric characters: '{raw}'")
    return NormalizedEntity(
        entity_type=EntityType.LOCATION,
        canonical_key=f"location:{slug}",
        display_label=collapsed,
        normalized_value=collapsed.lower(),
    )


def normalize_entity(entity_type: EntityType, raw_value: str) -> NormalizedEntity:
    """Dispatch normalization by EntityType."""
    if entity_type == EntityType.PHONE:
        return normalize_indian_phone(raw_value)
    if entity_type == EntityType.VEHICLE:
        return normalize_vehicle_reg(raw_value)
    if entity_type == EntityType.FINANCIAL_ACCOUNT:
        return normalize_upi_vpa(raw_value)
    if entity_type == EntityType.PERSON:
        return normalize_person_name(raw_value)
    if entity_type == EntityType.LOCATION:
        return normalize_location(raw_value)
    collapsed = re.sub(r"\s+", " ", raw_value.strip())
    slug = re.sub(r"[^a-z0-9]+", "_", collapsed.lower()).strip("_")
    if not slug:
        raise ValueError(f"Entity value cannot be empty: '{raw_value}'")
    return NormalizedEntity(
        entity_type=entity_type,
        canonical_key=f"{entity_type.value.lower()}:{slug}",
        display_label=collapsed,
        normalized_value=collapsed.lower(),
    )


def _token_jaccard(a: str, b: str) -> float:
    ta = {t for t in re.split(r"[\s,_.-]+", a.lower()) if t}
    tb = {t for t in re.split(r"[\s,_.-]+", b.lower()) if t}
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


def _consonant_skeleton(token: str) -> str:
    """Compact consonant skeleton preserving initial char to block vowel drops and swaps."""
    cleaned = re.sub(r"[^a-z]", "", token.lower())
    if not cleaned:
        return ""
    head = cleaned[0]
    rest = re.sub(r"[aeiouhwy]", "", cleaned[1:])
    deduped = [head]
    for ch in rest:
        if ch != deduped[-1]:
            deduped.append(ch)
    return "".join(deduped)


def _damerau_levenshtein(a: str, b: str) -> int:
    """Optimal string alignment distance handling single-char typos and adjacent transpositions."""
    la, lb = len(a), len(b)
    if a == b:
        return 0
    if la == 0:
        return lb
    if lb == 0:
        return la
    d = [[0] * (lb + 1) for _ in range(la + 1)]
    for i in range(la + 1):
        d[i][0] = i
    for j in range(lb + 1):
        d[0][j] = j
    for i in range(1, la + 1):
        for j in range(1, lb + 1):
            cost = 0 if a[i - 1] == b[j - 1] else 1
            best = min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + cost)
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                best = min(best, d[i - 2][j - 2] + cost)
            d[i][j] = best
    return d[la][lb]


def _token_edit_similarity(a: str, b: str) -> float:
    max_len = max(len(a), len(b))
    if max_len == 0:
        return 0.0
    return 1.0 - (_damerau_levenshtein(a, b) / max_len)


def _person_tokens(label: str) -> list[str]:
    clean = label.split(" (")[0].strip()
    raw_tokens = [re.sub(r"[^\w]", "", t).lower() for t in re.split(r"[\s,_.-]+", clean)]
    return [t for t in raw_tokens if t and t not in _HONORIFICS]


def _initials_compatible(tok_a: str, tok_b: str) -> bool:
    if not tok_a or not tok_b:
        return False
    if tok_a == tok_b:
        return True
    if len(tok_a) == 1 and len(tok_b) >= 2 and tok_a[0] == tok_b[0]:
        return True
    if len(tok_b) == 1 and len(tok_a) >= 2 and tok_a[0] == tok_b[0]:
        return True
    return False


# ---------------------------------------------------------------------------
# Phase 12B1 Preserved Baseline Matcher (A/B Comparison Reference)
# ---------------------------------------------------------------------------
def compute_candidate_match_baseline(
    entity_type: EntityType,
    *,
    label_a: str,
    canonical_a: str,
    label_b: str,
    canonical_b: str,
) -> CandidateMatchResult | None:
    """Preserved Phase 12B1 lexical-only candidate matcher for honest A/B regression comparison."""
    if canonical_a == canonical_b:
        return None

    clean_a = label_a.split(" (")[0].strip()
    clean_b = label_b.split(" (")[0].strip()
    seq_ratio = SequenceMatcher(None, clean_a.lower(), clean_b.lower()).ratio()
    tok_jacc = _token_jaccard(clean_a, clean_b)

    if entity_type == EntityType.PERSON:
        tokens_a = [t.lower() for t in clean_a.split() if t]
        tokens_b = [t.lower() for t in clean_b.split() if t]
        last_name_match = bool(tokens_a and tokens_b and tokens_a[-1] == tokens_b[-1])
        first_initial_match = bool(
            tokens_a and tokens_b and tokens_a[0][0] == tokens_b[0][0] and last_name_match
        )
        score = round(
            min(0.99, (0.50 * seq_ratio) + (0.35 * tok_jacc) + (0.15 if first_initial_match else 0.0)),
            4,
        )
        if score >= 0.62:
            return CandidateMatchResult(
                similarity_score=score,
                feature_breakdown={
                    "sequence_ratio": round(seq_ratio, 4),
                    "token_jaccard": round(tok_jacc, 4),
                    "last_name_match": last_name_match,
                    "first_initial_match": first_initial_match,
                },
                explanation=(
                    f"Potential name similarity between '{clean_a}' and '{clean_b}' "
                    f"(score={score:.2f}); requires human verification before linking."
                ),
            )
        return None

    if entity_type == EntityType.PHONE:
        digits_a = re.sub(r"\D", "", clean_a)[-10:]
        digits_b = re.sub(r"\D", "", clean_b)[-10:]
        if len(digits_a) == 10 and len(digits_b) == 10:
            prefix_match = sum(
                1 for x, y in zip(digits_a[:7], digits_b[:7], strict=True) if x == y
            )
            digit_sim = SequenceMatcher(None, digits_a, digits_b).ratio()
            score = round((0.6 * digit_sim) + (0.4 * (prefix_match / 7.0)), 4)
            if score >= 0.72:
                return CandidateMatchResult(
                    similarity_score=score,
                    feature_breakdown={
                        "digit_sequence_ratio": round(digit_sim, 4),
                        "shared_7digit_prefix_positions": prefix_match,
                    },
                    explanation=(
                        f"Phone numbers share high digit/prefix similarity (score={score:.2f}); "
                        "may reflect sequential SIM batch, not confirmed shared ownership."
                    ),
                )
        return None

    if entity_type == EntityType.FINANCIAL_ACCOUNT:
        local_a = clean_a.split("@")[0].lower()
        local_b = clean_b.split("@")[0].lower()
        local_sim = SequenceMatcher(None, local_a, local_b).ratio()
        local_jacc = _token_jaccard(local_a, local_b)
        parts_a = [p for p in re.split(r"[._-]+", local_a) if p]
        parts_b = [p for p in re.split(r"[._-]+", local_b) if p]
        shared_stem = bool(parts_a and parts_b and parts_a[0] == parts_b[0])
        score = round(
            min(0.99, (0.60 * local_sim) + (0.25 * local_jacc) + (0.15 if shared_stem else 0.0)),
            4,
        )
        if score >= 0.65:
            return CandidateMatchResult(
                similarity_score=score,
                feature_breakdown={
                    "vpa_local_sequence_ratio": round(local_sim, 4),
                    "vpa_local_token_jaccard": round(local_jacc, 4),
                    "shared_stem_prefix": shared_stem,
                },
                explanation=(
                    f"UPI handle stems '{local_a}' and '{local_b}' share lexical similarity "
                    f"(score={score:.2f}); requires banking KYC verification."
                ),
            )
        return None

    if entity_type == EntityType.VEHICLE:
        score = round(seq_ratio, 4)
        if score >= 0.75:
            return CandidateMatchResult(
                similarity_score=score,
                feature_breakdown={"plate_sequence_ratio": score},
                explanation=(
                    f"Vehicle registrations '{clean_a}' and '{clean_b}' share close character "
                    f"similarity (score={score:.2f}); check for ANPR OCR misread."
                ),
            )
        return None

    score = round((0.55 * seq_ratio) + (0.45 * tok_jacc), 4)
    if score >= 0.65:
        return CandidateMatchResult(
            similarity_score=score,
            feature_breakdown={
                "sequence_ratio": round(seq_ratio, 4),
                "token_jaccard": round(tok_jacc, 4),
            },
            explanation=(
                f"Textual overlap between '{clean_a}' and '{clean_b}' (score={score:.2f}); "
                "candidate alias pending investigator review."
            ),
        )
    return None


# ---------------------------------------------------------------------------
# Phase 12B2A Preserved Implementation (Three-Way Comparison Reference)
# ---------------------------------------------------------------------------
def _score_person_pair_12b2a(
    *,
    clean_a: str,
    clean_b: str,
    context_a: EntityResolutionContext | None,
    context_b: EntityResolutionContext | None,
) -> CandidateMatchResult | None:
    toks_a = _person_tokens(clean_a)
    toks_b = _person_tokens(clean_b)
    if not toks_a or not toks_b:
        return None

    sorted_a = " ".join(sorted(toks_a))
    sorted_b = " ".join(sorted(toks_b))
    token_sort_sim = SequenceMatcher(None, sorted_a, sorted_b).ratio()

    first_a, last_a = toks_a[0], toks_a[-1]
    first_b, last_b = toks_b[0], toks_b[-1]

    direct_last_sim = _token_edit_similarity(last_a, last_b)
    direct_first_ok = _initials_compatible(first_a, first_b)
    direct_first_sim = 0.88 if (direct_first_ok and first_a != first_b) else _token_edit_similarity(first_a, first_b)

    swapped_match = False
    if len(toks_a) <= 2 or len(toks_b) <= 2:
        swap_last_sim = _token_edit_similarity(first_a, last_b)
        swap_first_sim = _token_edit_similarity(last_a, first_b)
        if (swap_last_sim + swap_first_sim) > (direct_last_sim + direct_first_sim + 0.20):
            swapped_match = True
            last_sim = swap_last_sim
            first_sim = swap_first_sim
            last_edit_dist = _damerau_levenshtein(first_a, last_b)
            first_compat = _initials_compatible(last_a, first_b)
            exact_last_match = first_a == last_b
        else:
            last_sim = direct_last_sim
            first_sim = direct_first_sim
            last_edit_dist = _damerau_levenshtein(last_a, last_b)
            first_compat = direct_first_ok
            exact_last_match = last_a == last_b
    else:
        last_sim = direct_last_sim
        first_sim = direct_first_sim
        last_edit_dist = _damerau_levenshtein(last_a, last_b)
        first_compat = direct_first_ok
        exact_last_match = last_a == last_b

    near_surname = last_edit_dist <= 2 and last_sim >= 0.68
    if not near_surname and token_sort_sim < 0.72:
        return None

    mids_a = toks_a[1:-1] if len(toks_a) >= 3 else []
    mids_b = toks_b[1:-1] if len(toks_b) >= 3 else []
    middle_conflict = False
    middle_bonus = 0.0
    if mids_a and mids_b:
        ma, mb = mids_a[0], mids_b[0]
        if ma == mb:
            middle_bonus = 0.08
        elif _initials_compatible(ma, mb):
            middle_bonus = 0.04
        else:
            middle_conflict = True

    shared_strong = 0
    shared_locations = 0
    conflicting_identifiers = False
    if context_a is not None and context_b is not None:
        shared_strong = len(context_a.strong_identifiers & context_b.strong_identifiers)
        shared_locations = len(context_a.locations & context_b.locations)
        disjoint_phones = bool(context_a.phones and context_b.phones and not (context_a.phones & context_b.phones))
        disjoint_upis = bool(context_a.upis and context_b.upis and not (context_a.upis & context_b.upis))
        conflicting_identifiers = disjoint_phones and disjoint_upis

    context_boost = min(0.22, (0.18 * shared_strong) + (0.04 if shared_locations >= 2 else 0.0))
    conflict_penalty = 0.0
    if middle_conflict:
        conflict_penalty += 0.34 if shared_strong == 0 else 0.14
    if conflicting_identifiers and (middle_conflict or not exact_last_match):
        conflict_penalty += 0.08

    initial_abbrev_bonus = 0.10 if (first_compat and near_surname and not middle_conflict) else 0.0
    typo_bonus = 0.08 if (last_edit_dist in (1, 2) and first_sim >= 0.85 and not middle_conflict) else 0.0
    swap_bonus = 0.10 if (swapped_match and token_sort_sim >= 0.72 and not middle_conflict) else 0.0

    raw_score = (
        (0.38 * token_sort_sim)
        + (0.30 * last_sim)
        + (0.20 * first_sim)
        + middle_bonus
        + initial_abbrev_bonus
        + typo_bonus
        + swap_bonus
        + context_boost
        - conflict_penalty
    )
    score = round(max(0.0, min(0.99, raw_score)), 4)
    if score < _PERSON_MATCH_THRESHOLD:
        return None

    return CandidateMatchResult(
        similarity_score=score,
        feature_breakdown={
            "swapped_token_order": swapped_match,
            "middle_token_conflict": middle_conflict,
            "last_name_match": exact_last_match,
            "first_initial_match": first_compat,
        },
        explanation=f"12B2A candidate '{clean_a}' <-> '{clean_b}' (score={score:.2f}).",
    )


def compute_candidate_match_12b2a(
    entity_type: EntityType,
    *,
    label_a: str,
    canonical_a: str,
    label_b: str,
    canonical_b: str,
    context_a: EntityResolutionContext | None = None,
    context_b: EntityResolutionContext | None = None,
) -> CandidateMatchResult | None:
    """Preserved Phase 12B2A matcher for three-way benchmark comparison against 12B2A.1."""
    if canonical_a == canonical_b:
        return None
    clean_a = label_a.split(" (")[0].strip()
    clean_b = label_b.split(" (")[0].strip()
    if entity_type == EntityType.PERSON:
        return _score_person_pair_12b2a(
            clean_a=clean_a,
            clean_b=clean_b,
            context_a=context_a,
            context_b=context_b,
        )
    if entity_type == EntityType.PHONE:
        digits_a = re.sub(r"\D", "", clean_a)[-10:]
        digits_b = re.sub(r"\D", "", clean_b)[-10:]
        if len(digits_a) != 10 or len(digits_b) != 10:
            return None
        shared_persons = len(context_a.persons & context_b.persons) if (context_a and context_b) else 0
        shared_assets = len(context_a.strong_identifiers & context_b.strong_identifiers) if (context_a and context_b) else 0
        prefix_match = sum(1 for x, y in zip(digits_a[:7], digits_b[:7], strict=True) if x == y)
        digit_sim = SequenceMatcher(None, digits_a, digits_b).ratio()
        is_sequential_near_miss = abs(int(digits_a) - int(digits_b)) <= 10 or (
            digits_a[:8] == digits_b[:8] and digits_a != digits_b
        )
        if is_sequential_near_miss and shared_persons == 0 and shared_assets == 0:
            return None
        context_bonus = min(0.20, 0.15 * shared_persons + 0.05 * shared_assets)
        lexical_score = (0.60 * digit_sim) + (0.25 * (prefix_match / 7.0))
        score = round(min(0.99, lexical_score + context_bonus), 4)
        if score >= _PHONE_CONTEXT_THRESHOLD and (shared_persons > 0 or not is_sequential_near_miss):
            return CandidateMatchResult(
                similarity_score=score,
                feature_breakdown={"shared_person_context": shared_persons},
                explanation=f"12B2A phone candidate (score={score:.2f}).",
            )
        return None
    if entity_type == EntityType.FINANCIAL_ACCOUNT:
        local_a = clean_a.split("@")[0].lower()
        local_b = clean_b.split("@")[0].lower()
        local_sim = SequenceMatcher(None, local_a, local_b).ratio()
        local_jacc = _token_jaccard(local_a, local_b)
        parts_a = [p for p in re.split(r"[._-]+", local_a) if p]
        parts_b = [p for p in re.split(r"[._-]+", local_b) if p]
        shared_stem = bool(parts_a and parts_b and parts_a[0] == parts_b[0])
        shared_persons = len(context_a.persons & context_b.persons) if (context_a and context_b) else 0
        score = round(
            min(0.99, (0.60 * local_sim) + (0.25 * local_jacc) + (0.15 if shared_stem else 0.0) + (0.10 if shared_persons > 0 else 0.0)),
            4,
        )
        if score >= _UPI_MATCH_THRESHOLD:
            return CandidateMatchResult(
                similarity_score=score,
                feature_breakdown={"shared_person_context": shared_persons},
                explanation=f"12B2A UPI candidate (score={score:.2f}).",
            )
        return None
    return compute_candidate_match_baseline(
        entity_type,
        label_a=label_a,
        canonical_a=canonical_a,
        label_b=label_b,
        canonical_b=canonical_b,
    )


# ---------------------------------------------------------------------------
# Phase 12B2A.1: Precision-Corrected Contextual & Conflict-Aware Resolution
# ---------------------------------------------------------------------------
def _score_person_pair(
    *,
    clean_a: str,
    clean_b: str,
    context_a: EntityResolutionContext | None,
    context_b: EntityResolutionContext | None,
) -> CandidateMatchResult | None:
    toks_a = _person_tokens(clean_a)
    toks_b = _person_tokens(clean_b)
    if not toks_a or not toks_b:
        return None

    # Order-invariant token sort similarity handles swapped "Bansal Zoya" vs "Zoya N Bansal"
    sorted_a = " ".join(sorted(toks_a))
    sorted_b = " ".join(sorted(toks_b))
    token_sort_sim = SequenceMatcher(None, sorted_a, sorted_b).ratio()

    # Compare direct (first, last) alignment and swapped (last, first) when 2-token forms exist
    first_a, last_a = toks_a[0], toks_a[-1]
    first_b, last_b = toks_b[0], toks_b[-1]

    direct_last_sim = _token_edit_similarity(last_a, last_b)
    direct_first_ok = _initials_compatible(first_a, first_b)
    direct_first_sim = 0.88 if (direct_first_ok and first_a != first_b) else _token_edit_similarity(first_a, first_b)

    swapped_match = False
    if len(toks_a) <= 2 or len(toks_b) <= 2:
        swap_last_sim = _token_edit_similarity(first_a, last_b)
        swap_first_sim = _token_edit_similarity(last_a, first_b)
        if (swap_last_sim + swap_first_sim) > (direct_last_sim + direct_first_sim + 0.20):
            swapped_match = True
            last_sim = swap_last_sim
            first_sim = swap_first_sim
            last_edit_dist = _damerau_levenshtein(first_a, last_b)
            first_compat = _initials_compatible(last_a, first_b)
            exact_last_match = first_a == last_b
        else:
            last_sim = direct_last_sim
            first_sim = direct_first_sim
            last_edit_dist = _damerau_levenshtein(last_a, last_b)
            first_compat = direct_first_ok
            exact_last_match = last_a == last_b
    else:
        last_sim = direct_last_sim
        first_sim = direct_first_sim
        last_edit_dist = _damerau_levenshtein(last_a, last_b)
        first_compat = direct_first_ok
        exact_last_match = last_a == last_b

    # Require substantive surname/last-token alignment AND first-token compatibility
    # (prevents different surnames like Sahrma/Vamra or different first names sharing a surname)
    near_surname = last_edit_dist <= 2 and last_sim >= 0.65
    if not near_surname:
        return None
    if not swapped_match and not first_compat and first_sim < 0.60:
        return None

    # Detect explicit and asymmetric middle-token conflicts
    mids_a = toks_a[1:-1] if len(toks_a) >= 3 else []
    mids_b = toks_b[1:-1] if len(toks_b) >= 3 else []
    middle_conflict = False
    asymmetric_middle = bool(mids_a) != bool(mids_b)
    middle_bonus = 0.0
    if mids_a and mids_b:
        ma, mb = mids_a[0], mids_b[0]
        if ma == mb:
            middle_bonus = 0.08
        elif _initials_compatible(ma, mb):
            middle_bonus = 0.04
        else:
            middle_conflict = True

    # Shared neighborhood context (never auto-merges; boosts genuine corroboration or flags collision)
    has_context = context_a is not None and context_b is not None
    shared_strong = 0
    shared_locations = 0
    conflicting_identifiers = False
    if has_context:
        assert context_a is not None and context_b is not None
        shared_strong = len(context_a.strong_identifiers & context_b.strong_identifiers)
        shared_locations = len(context_a.locations & context_b.locations)
        disjoint_phones = bool(context_a.phones and context_b.phones and not (context_a.phones & context_b.phones))
        disjoint_upis = bool(context_a.upis and context_b.upis and not (context_a.upis & context_b.upis))
        conflicting_identifiers = disjoint_phones and disjoint_upis

    # Ambiguous swapped-name matches (2-token vs 3-token, e.g. 'Kapoor Rakesh' vs 'Rakesh Px Kapoor')
    # require strong corroborating context; without shared context they are not confident candidates.
    if swapped_match and asymmetric_middle and shared_strong == 0:
        return None

    context_boost = min(0.22, (0.18 * shared_strong) + (0.04 if shared_locations >= 2 else 0.0))
    conflict_penalty = 0.0
    if middle_conflict:
        conflict_penalty += 0.34 if shared_strong == 0 else 0.14
    if asymmetric_middle and shared_strong == 0:
        extra_mid = (mids_a or mids_b)[0]
        has_initial_first = min(len(first_a), len(first_b)) == 1
        if has_initial_first and has_context:
            # Initial-only 2-token ('A. Kapoor') vs unrelated 3-token ('Aarav M Kapoor') without shared context
            conflict_penalty += 0.28
        elif len(extra_mid) >= 2:
            # Distinct multi-char middle token ('Rakesh Px Kapoor' vs 'Rakesh Kapoor')
            conflict_penalty += 0.22
        elif has_context and conflicting_identifiers:
            conflict_penalty += 0.22
        else:
            conflict_penalty += 0.06
    if conflicting_identifiers and (middle_conflict or not exact_last_match):
        conflict_penalty += 0.08

    # Initial abbreviation compatibility ("A. Kapoor" vs "Anirudh S Kapoor")
    initial_abbrev_bonus = 0.10 if (first_compat and near_surname and not middle_conflict) else 0.0
    typo_bonus = 0.08 if (last_edit_dist in (1, 2) and first_sim >= 0.85 and not middle_conflict) else 0.0
    swap_bonus = 0.10 if (swapped_match and token_sort_sim >= 0.72 and not middle_conflict and (not asymmetric_middle or shared_strong > 0)) else 0.0

    raw_score = (
        (0.38 * token_sort_sim)
        + (0.30 * last_sim)
        + (0.20 * first_sim)
        + middle_bonus
        + initial_abbrev_bonus
        + typo_bonus
        + swap_bonus
        + context_boost
        - conflict_penalty
    )
    score = round(max(0.0, min(0.99, raw_score)), 4)
    if score < _PERSON_MATCH_THRESHOLD:
        return None

    notes: list[str] = []
    if swapped_match:
        notes.append("token-reordered name")
    elif last_edit_dist in (1, 2):
        notes.append(f"surname edit distance={last_edit_dist}")
    elif first_compat and first_a != first_b:
        notes.append("compatible initial abbreviation")
    if shared_strong > 0:
        notes.append(f"{shared_strong} shared strong identifier neighbor(s)")
    if middle_conflict:
        notes.append("middle-token mismatch penalty applied")
    if asymmetric_middle:
        notes.append("asymmetric middle-token penalty applied")

    detail = f" ({', '.join(notes)})" if notes else ""
    return CandidateMatchResult(
        similarity_score=score,
        feature_breakdown={
            "token_sort_similarity": round(token_sort_sim, 4),
            "first_token_similarity": round(first_sim, 4),
            "last_token_similarity": round(last_sim, 4),
            "last_name_match": exact_last_match,
            "last_edit_distance": last_edit_dist,
            "first_initial_match": first_compat,
            "swapped_token_order": swapped_match,
            "middle_token_conflict": middle_conflict,
            "asymmetric_middle_token": asymmetric_middle,
            "shared_strong_context_count": shared_strong,
            "shared_location_count": shared_locations,
            "conflicting_identifiers": conflicting_identifiers,
        },
        explanation=(
            f"Candidate person alias '{clean_a}' <-> '{clean_b}'{detail}, "
            f"score={score:.2f}; flagged strictly for human review (never auto-merged)."
        ),
    )


def compute_candidate_match(
    entity_type: EntityType,
    *,
    label_a: str,
    canonical_a: str,
    label_b: str,
    canonical_b: str,
    context_a: EntityResolutionContext | None = None,
    context_b: EntityResolutionContext | None = None,
) -> CandidateMatchResult | None:
    """Compute contextual similarity between non-identical entities of the same type.

    Returns a CandidateMatchResult if similarity exceeds review threshold, else None.
    Uncertain matches are NEVER auto-merged; they are surfaced strictly for review.
    """
    if canonical_a == canonical_b:
        return None

    clean_a = label_a.split(" (")[0].strip()
    clean_b = label_b.split(" (")[0].strip()

    if entity_type == EntityType.PERSON:
        return _score_person_pair(
            clean_a=clean_a,
            clean_b=clean_b,
            context_a=context_a,
            context_b=context_b,
        )

    if entity_type == EntityType.PHONE:
        digits_a = re.sub(r"\D", "", clean_a)[-10:]
        digits_b = re.sub(r"\D", "", clean_b)[-10:]
        if len(digits_a) != 10 or len(digits_b) != 10:
            return None

        # Distinct normalized 10-digit Indian phone numbers with zero shared owner/asset context
        # reflect independent SIM allocations rather than equivalent identifiers.
        shared_persons = len(context_a.persons & context_b.persons) if (context_a and context_b) else 0
        shared_assets = (
            len(context_a.strong_identifiers & context_b.strong_identifiers)
            if (context_a and context_b)
            else 0
        )
        if shared_persons == 0 and shared_assets == 0:
            return None

        prefix_match = sum(1 for x, y in zip(digits_a[:7], digits_b[:7], strict=True) if x == y)
        digit_sim = SequenceMatcher(None, digits_a, digits_b).ratio()
        context_bonus = min(0.20, 0.15 * shared_persons + 0.05 * shared_assets)
        lexical_score = (0.60 * digit_sim) + (0.25 * (prefix_match / 7.0))
        score = round(min(0.99, lexical_score + context_bonus), 4)
        if score >= _PHONE_CONTEXT_THRESHOLD:
            return CandidateMatchResult(
                similarity_score=score,
                feature_breakdown={
                    "digit_sequence_ratio": round(digit_sim, 4),
                    "shared_7digit_prefix_positions": prefix_match,
                    "shared_person_context": shared_persons,
                    "shared_asset_context": shared_assets,
                },
                explanation=(
                    f"Phone numbers share digit/context overlap (score={score:.2f}, "
                    f"shared_persons={shared_persons}); requires subscriber verification."
                ),
            )
        return None

    if entity_type == EntityType.FINANCIAL_ACCOUNT:
        local_a = clean_a.split("@")[0].lower()
        local_b = clean_b.split("@")[0].lower()
        local_sim = SequenceMatcher(None, local_a, local_b).ratio()
        local_jacc = _token_jaccard(local_a, local_b)
        parts_a = [p for p in re.split(r"[._-]+", local_a) if p]
        parts_b = [p for p in re.split(r"[._-]+", local_b) if p]
        shared_stem = bool(parts_a and parts_b and parts_a[0] == parts_b[0])
        has_context = context_a is not None and context_b is not None
        shared_persons = len(context_a.persons & context_b.persons) if has_context and context_a and context_b else 0

        # Distinct numeric suffixes with zero shared owner context indicate different accounts
        disjoint_owner_penalty = 0.18 if (has_context and shared_persons == 0) else 0.0
        score = round(
            max(
                0.0,
                min(
                    0.99,
                    (0.60 * local_sim)
                    + (0.25 * local_jacc)
                    + (0.15 if shared_stem else 0.0)
                    + (0.10 if shared_persons > 0 else 0.0)
                    - disjoint_owner_penalty,
                ),
            ),
            4,
        )
        if score >= _UPI_MATCH_THRESHOLD:
            return CandidateMatchResult(
                similarity_score=score,
                feature_breakdown={
                    "vpa_local_sequence_ratio": round(local_sim, 4),
                    "vpa_local_token_jaccard": round(local_jacc, 4),
                    "shared_stem_prefix": shared_stem,
                    "shared_person_context": shared_persons,
                },
                explanation=(
                    f"UPI handle stems '{local_a}' and '{local_b}' share lexical similarity "
                    f"(score={score:.2f}); requires banking KYC verification."
                ),
            )
        return None

    if entity_type == EntityType.VEHICLE:
        seq_ratio = SequenceMatcher(None, clean_a.lower(), clean_b.lower()).ratio()
        shared_persons = len(context_a.persons & context_b.persons) if (context_a and context_b) else 0
        score = round(min(0.99, seq_ratio + (0.10 if shared_persons > 0 else 0.0)), 4)
        if score >= _VEHICLE_MATCH_THRESHOLD:
            return CandidateMatchResult(
                similarity_score=score,
                feature_breakdown={
                    "plate_sequence_ratio": round(seq_ratio, 4),
                    "shared_person_context": shared_persons,
                },
                explanation=(
                    f"Vehicle registrations '{clean_a}' and '{clean_b}' share close character "
                    f"similarity (score={score:.2f}); check for ANPR OCR misread."
                ),
            )
        return None

    seq_ratio = SequenceMatcher(None, clean_a.lower(), clean_b.lower()).ratio()
    tok_jacc = _token_jaccard(clean_a, clean_b)
    score = round((0.55 * seq_ratio) + (0.45 * tok_jacc), 4)
    if score >= 0.65:
        return CandidateMatchResult(
            similarity_score=score,
            feature_breakdown={
                "sequence_ratio": round(seq_ratio, 4),
                "token_jaccard": round(tok_jacc, 4),
            },
            explanation=(
                f"Textual overlap between '{clean_a}' and '{clean_b}' (score={score:.2f}); "
                "candidate alias pending investigator review."
            ),
        )
    return None


# ---------------------------------------------------------------------------
# Phase 12B2A: Blocking Keys & Shared/Reused Identifier Collision Detection
# ---------------------------------------------------------------------------
def generate_blocking_keys(record: EntityRecordForResolution) -> set[str]:
    """Generate deterministic blocking keys to prune unrestricted O(N^2) comparisons."""
    keys: set[str] = set()
    clean = record.display_label.split(" (")[0].strip()

    if record.entity_type == EntityType.PERSON:
        toks = _person_tokens(clean)
        for tok in toks:
            if len(tok) >= 3:
                keys.add(f"tok:{tok}")
            skel = _consonant_skeleton(tok)
            if len(skel) >= 2:
                keys.add(f"skel:{skel}")
        if len(toks) >= 2:
            # First-initial + surname skeleton block catches "A. Kapoor" <-> "Anirudh S Kapoor"
            last_skel = _consonant_skeleton(toks[-1])
            if last_skel:
                keys.add(f"init:{toks[0][0]}_{last_skel}")
                keys.add(f"init:{toks[-1][0]}_{_consonant_skeleton(toks[0])}")
        for asset_key in record.context.strong_identifiers:
            keys.add(f"ctx:{asset_key}")
        return keys

    if record.entity_type == EntityType.PHONE:
        digits = re.sub(r"\D", "", clean)[-10:]
        if len(digits) == 10:
            keys.add(f"ph6:{digits[:6]}")
        for pkey in record.context.persons:
            keys.add(f"ctx:{pkey}")
        return keys

    if record.entity_type == EntityType.FINANCIAL_ACCOUNT:
        local = clean.split("@")[0].lower()
        for part in re.split(r"[._-]+", local):
            if len(part) >= 3:
                keys.add(f"upi:{part}")
                skel = _consonant_skeleton(part)
                if len(skel) >= 3:
                    keys.add(f"upiskel:{skel}")
        for pkey in record.context.persons:
            keys.add(f"ctx:{pkey}")
        return keys

    if record.entity_type == EntityType.VEHICLE:
        compact = re.sub(r"[\s-]+", "", clean.upper())
        if len(compact) >= 6:
            keys.add(f"veh_pre:{compact[:4]}")
            keys.add(f"veh_suf:{compact[-4:]}")
        for pkey in record.context.persons:
            keys.add(f"ctx:{pkey}")
        return keys

    for tok in re.split(r"[\s,_.-]+", clean.lower()):
        if len(tok) >= 4:
            keys.add(f"loc:{tok}")
    return keys


def detect_shared_or_reused_identifiers(
    entities_by_key: dict[str, EntityType],
    links: Sequence[tuple[str, str, datetime]],
) -> list[IdentifierCollisionAlert]:
    """Detect non-person identifiers linked to >=2 distinct PERSON entities as collision evidence."""
    asset_person_times: dict[str, dict[str, list[datetime]]] = defaultdict(lambda: defaultdict(list))
    asset_obs_count: dict[str, int] = defaultdict(int)
    asset_types = {EntityType.PHONE, EntityType.FINANCIAL_ACCOUNT, EntityType.VEHICLE}

    for src, tgt, occurred_at in links:
        st = entities_by_key.get(src)
        tt = entities_by_key.get(tgt)
        if st == EntityType.PERSON and tt in asset_types:
            asset_person_times[tgt][src].append(occurred_at)
            asset_obs_count[tgt] += 1
        elif tt == EntityType.PERSON and st in asset_types:
            asset_person_times[src][tgt].append(occurred_at)
            asset_obs_count[src] += 1

    alerts: list[IdentifierCollisionAlert] = []
    for asset_key in sorted(asset_person_times.keys()):
        person_map = asset_person_times[asset_key]
        if len(person_map) < 2:
            continue

        sorted_persons = tuple(sorted(person_map.keys()))
        ranges = [(min(ts), max(ts)) for ts in person_map.values()]
        ranges_sorted = sorted(ranges, key=lambda r: (r[0], r[1]))

        # Check whether usage windows across actors are temporally disjoint (reused identifier)
        disjoint = all(
            (ranges_sorted[i + 1][0] - ranges_sorted[i][1]).total_seconds() > 86_400
            for i in range(len(ranges_sorted) - 1)
        )
        if disjoint:
            kind = "REUSED_IDENTIFIER_DISJOINT_WINDOWS"
            detail = (
                f"Identifier '{asset_key}' is linked to {len(sorted_persons)} distinct person records "
                "across non-overlapping >24h intervals; suggests SIM/vehicle reassignment or rotation, "
                "NOT automatic proof of shared identity."
            )
        elif len(sorted_persons) >= 3:
            kind = "HIGH_DEGREE_SHARED_INFRASTRUCTURE"
            detail = (
                f"Identifier '{asset_key}' is shared by {len(sorted_persons)} person records; "
                "high collision risk (commercial fleet/merchant hub), NOT automatic identity equivalence."
            )
        else:
            kind = "SHARED_IDENTIFIER_COLLISION"
            detail = (
                f"Identifier '{asset_key}' co-occurs with {len(sorted_persons)} person records; "
                "requires ownership/KYC check before assuming single identity."
            )

        alerts.append(
            IdentifierCollisionAlert(
                identifier_key=asset_key,
                entity_type=entities_by_key[asset_key],
                linked_person_keys=sorted_persons,
                collision_kind=kind,
                observation_count=asset_obs_count[asset_key],
                explanation=detail,
            )
        )

    return alerts


def resolve_entity_candidates_with_blocking(
    records: Sequence[EntityRecordForResolution],
    *,
    links_for_collision: Sequence[tuple[str, str, datetime]] = (),
    scorer_fn: Any | None = None,
) -> BlockedResolutionOutput:
    """Run blocked, contextual, non-merging candidate resolution across unlabelled entities."""
    active_scorer = scorer_fn or compute_candidate_match
    by_type: dict[EntityType, list[EntityRecordForResolution]] = defaultdict(list)
    entities_by_key: dict[str, EntityType] = {}
    for rec in records:
        by_type[rec.entity_type].append(rec)
        entities_by_key[rec.surface_key] = rec.entity_type

    unblocked_total = sum((len(items) * (len(items) - 1)) // 2 for items in by_type.values())
    candidate_pairs_seen: set[tuple[str, str]] = set()
    candidates: list[tuple[str, str, CandidateMatchResult]] = []
    comparisons = 0

    for etype, items in by_type.items():
        items_sorted = sorted(items, key=lambda r: r.surface_key)
        buckets: dict[str, list[EntityRecordForResolution]] = defaultdict(list)
        for rec in items_sorted:
            for bkey in generate_blocking_keys(rec):
                buckets[bkey].append(rec)

        for bucket_items in buckets.values():
            if len(bucket_items) < 2 or len(bucket_items) > 120:
                continue
            for i in range(len(bucket_items)):
                a = bucket_items[i]
                for j in range(i + 1, len(bucket_items)):
                    b = bucket_items[j]
                    pkey = (a.surface_key, b.surface_key) if a.surface_key <= b.surface_key else (b.surface_key, a.surface_key)
                    if pkey in candidate_pairs_seen:
                        continue
                    candidate_pairs_seen.add(pkey)
                    comparisons += 1
                    match = active_scorer(
                        etype,
                        label_a=a.display_label,
                        canonical_a=a.surface_key,
                        label_b=b.display_label,
                        canonical_b=b.surface_key,
                        context_a=a.context,
                        context_b=b.context,
                    )
                    if match is not None:
                        candidates.append((pkey[0], pkey[1], match))

    collisions = (
        detect_shared_or_reused_identifiers(entities_by_key, links_for_collision)
        if links_for_collision
        else []
    )

    reduction = 1.0 - (comparisons / unblocked_total) if unblocked_total > 0 else 0.0
    return BlockedResolutionOutput(
        candidates=candidates,
        collisions=collisions,
        comparisons_executed=comparisons,
        unblocked_pair_space=unblocked_total,
        blocking_reduction_ratio=round(max(0.0, reduction), 6),
    )
