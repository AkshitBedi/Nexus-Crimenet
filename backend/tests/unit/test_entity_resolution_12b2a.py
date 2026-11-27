"""Unit tests for Phase 12B2A / 12B2A.1 Entity Resolution Intelligence improvements."""

from datetime import UTC, datetime, timedelta

from app.benchmark.er_compare import run_er_comparison_benchmark
from app.domain.entity_resolution import (
    EntityRecordForResolution,
    EntityResolutionContext,
    compute_candidate_match,
    compute_candidate_match_baseline,
    detect_shared_or_reused_identifiers,
    resolve_entity_candidates_with_blocking,
)
from app.domain.enums import EntityType


def test_typo_reordered_and_initial_variants_match_with_context() -> None:
    # 1. Single-char surname typo
    m_typo = compute_candidate_match(
        EntityType.PERSON,
        label_a="Arjun Mehta",
        canonical_a="person:arjun_mehta",
        label_b="Arjun Mehtaa",
        canonical_b="person:arjun_mehtaa",
    )
    assert m_typo is not None and m_typo.similarity_score >= 0.65

    # 2. Symmetric 2-token reordered name ("Zoya Bansal" vs "Bansal Zoya")
    m_sym_swap = compute_candidate_match(
        EntityType.PERSON,
        label_a="Zoya Bansal",
        canonical_a="person:zoya_bansal",
        label_b="Bansal Zoya",
        canonical_b="person:bansal_zoya",
    )
    assert m_sym_swap is not None
    assert m_sym_swap.feature_breakdown["swapped_token_order"] is True

    # 3. Ambiguous 2-token vs 3-token swapped name: rejected without context, matched WITH shared context
    m_ambig_no_ctx = compute_candidate_match(
        EntityType.PERSON,
        label_a="Zoya N Bansal",
        canonical_a="person:zoya_n_bansal",
        label_b="Bansal Zoya",
        canonical_b="person:bansal_zoya",
    )
    assert m_ambig_no_ctx is None

    shared_ctx = EntityResolutionContext(phones=frozenset({"phone:+919811055555"}))
    m_ambig_with_ctx = compute_candidate_match(
        EntityType.PERSON,
        label_a="Zoya N Bansal",
        canonical_a="person:zoya_n_bansal",
        label_b="Bansal Zoya",
        canonical_b="person:bansal_zoya",
        context_a=shared_ctx,
        context_b=shared_ctx,
    )
    assert m_ambig_with_ctx is not None and m_ambig_with_ctx.similarity_score >= 0.70

    # 4. Initial abbreviation ("A. Kapoor" vs "Anirudh S Kapoor") with shared context
    m_init = compute_candidate_match(
        EntityType.PERSON,
        label_a="Anirudh S Kapoor",
        canonical_a="person:anirudh_s_kapoor",
        label_b="A. Kapoor",
        canonical_b="person:a_kapoor",
        context_a=shared_ctx,
        context_b=shared_ctx,
    )
    assert m_init is not None
    assert m_init.feature_breakdown["first_initial_match"] is True


def test_12b2a1_precision_correction_blocks_two_vs_three_token_lookalikes_and_different_surnames() -> None:
    # 1. Exact case from Phase 12B2A error analysis: 'Kapoor Rakesh' vs 'Rakesh Px Kapoor'
    disjoint_a = EntityResolutionContext(phones=frozenset({"phone:+919811011111"}), upis=frozenset({"upi:rakesh.k@okicici"}))
    disjoint_b = EntityResolutionContext(phones=frozenset({"phone:+919811022222"}), upis=frozenset({"upi:rakesh.px@okhdfc"}))
    assert (
        compute_candidate_match(
            EntityType.PERSON,
            label_a="Kapoor Rakesh",
            canonical_a="person:kapoor_rakesh",
            label_b="Rakesh Px Kapoor",
            canonical_b="person:rakesh_px_kapoor",
            context_a=disjoint_a,
            context_b=disjoint_b,
        )
        is None
    )

    # 2. Initial vs unrelated 3-token lookalike ('A. Kapoor' vs 'Aarav M Kapoor') without shared context
    assert (
        compute_candidate_match(
            EntityType.PERSON,
            label_a="A. Kapoor",
            canonical_a="person:a_kapoor",
            label_b="Aarav M Kapoor",
            canonical_b="person:aarav_m_kapoor",
            context_a=disjoint_a,
            context_b=disjoint_b,
        )
        is None
    )

    # 3. Different surnames ('Alok B Sahrma' vs 'Alok B Vamra') rejected
    assert (
        compute_candidate_match(
            EntityType.PERSON,
            label_a="Alok B Sahrma",
            canonical_a="person:alok_b_sahrma",
            label_b="Alok B Vamra",
            canonical_b="person:alok_b_vamra",
            context_a=disjoint_a,
            context_b=disjoint_b,
        )
        is None
    )

    # 4. Sequential & prefix-sharing distinct phones without shared owner context rejected cleanly
    assert (
        compute_candidate_match(
            EntityType.PHONE,
            label_a="+91 98200 13129",
            canonical_a="phone:+919820013129",
            label_b="+91 98200 13432",
            canonical_b="phone:+919820013432",
        )
        is None
    )
    assert (
        compute_candidate_match_baseline(
            EntityType.PHONE,
            label_a="+91 98200 13129",
            canonical_a="phone:+919820013129",
            label_b="+91 98200 13130",
            canonical_b="phone:+919820013130",
        )
        is not None
    )


def test_shared_and_reused_identifiers_flagged_as_collision_not_identity() -> None:
    t0 = datetime(2026, 2, 1, 10, 0, tzinfo=UTC)
    entities_by_key = {
        "person:actor_a": EntityType.PERSON,
        "person:actor_b": EntityType.PERSON,
        "person:actor_c": EntityType.PERSON,
        "phone:+919870001111": EntityType.PHONE,
        "upi:retail.mart@okicici": EntityType.FINANCIAL_ACCOUNT,
    }
    links = [
        ("person:actor_a", "phone:+919870001111", t0),
        ("person:actor_b", "phone:+919870001111", t0 + timedelta(days=5)),
        ("person:actor_a", "upi:retail.mart@okicici", t0 + timedelta(hours=1)),
        ("person:actor_b", "upi:retail.mart@okicici", t0 + timedelta(hours=2)),
        ("person:actor_c", "upi:retail.mart@okicici", t0 + timedelta(hours=3)),
    ]
    alerts = detect_shared_or_reused_identifiers(entities_by_key, links)
    by_id = {a.identifier_key: a for a in alerts}
    assert by_id["phone:+919870001111"].collision_kind == "REUSED_IDENTIFIER_DISJOINT_WINDOWS"
    assert "NOT automatic proof" in by_id["phone:+919870001111"].explanation
    assert by_id["upi:retail.mart@okicici"].collision_kind == "HIGH_DEGREE_SHARED_INFRASTRUCTURE"

    records = [
        EntityRecordForResolution("person:arjun_mehta", EntityType.PERSON, "Arjun Mehta", EntityResolutionContext(phones=frozenset({"phone:+919811023451"}))),
        EntityRecordForResolution("person:a_mehta", EntityType.PERSON, "A. Mehta", EntityResolutionContext(phones=frozenset({"phone:+919811023451"}))),
        EntityRecordForResolution("person:zoya_bansal", EntityType.PERSON, "Zoya Bansal"),
        EntityRecordForResolution("person:farhan_ali", EntityType.PERSON, "Farhan Ali"),
    ]
    blocked = resolve_entity_candidates_with_blocking(records)
    assert blocked.comparisons_executed < blocked.unblocked_pair_space
    assert len(blocked.candidates) == 1
    assert blocked.candidates[0][:2] == ("person:a_mehta", "person:arjun_mehta")


def test_three_way_er_comparison_improves_precision_over_12b1_and_12b2a() -> None:
    report = run_er_comparison_benchmark(seeds=(42,), target_entities=120, target_observations=360)
    res = report.per_seed[0]
    assert res.b2a1_corrected.metrics.precision > res.b2a_initial.metrics.precision
    assert res.b2a1_corrected.metrics.precision > res.b1_baseline.metrics.precision
    assert res.b2a1_corrected.metrics.f1_score > res.b2a_initial.metrics.f1_score
    assert res.b2a1_corrected.fp_reconciliation.two_vs_three_token_lookalikes == 0
    assert res.b2a1_corrected.fp_reconciliation.other_phone_prefix_fps == 0
