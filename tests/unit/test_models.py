"""Gate 0 model pins (ADR-0003): every model is pinned to an exact commit and loads safely."""

from __future__ import annotations

import re

import pytest

from purelane_bench.models import PINS, Role, model_ref, pinned

SHA = re.compile(r"^[0-9a-f]{40}$")


def test_every_pin_is_an_exact_commit() -> None:
    assert all(SHA.match(p.revision) for p in PINS)


def test_repo_ids_are_unique() -> None:
    ids = [p.repo_id for p in PINS]
    assert len(ids) == len(set(ids))


def test_lineup_covers_every_role() -> None:
    roles = {r for p in PINS for r in p.roles}
    assert roles == set(Role)


def test_every_pin_loads_from_safetensors_without_remote_code() -> None:
    for p in PINS:
        assert p.weights.endswith(".safetensors"), p.repo_id
        assert p.trust_remote_code is False


def test_deberta_is_pinned_to_the_verified_safetensors_conversion() -> None:
    backbone = pinned("microsoft/deberta-v3-base")
    assert backbone.revision == "de19fe7db5162df5f3d8f0b41321c0267288fd74"
    assert backbone.weights_sha256 is not None
    for repo in ("microsoft/deberta-v3-small", "microsoft/deberta-v3-xsmall"):
        candidate = pinned(repo)
        assert candidate.fallback
        assert candidate.weights == "model.safetensors"
        assert candidate.weights_sha256 is not None


def test_piguard_is_pinned_to_the_reviewed_revision() -> None:
    assert pinned("leolee99/PIGuard").revision.startswith("dd78b24")


def test_data_construction_family_differs_from_every_consumer() -> None:
    """D must not share a family with the generators, the judge or the discontinuity LM."""
    d_families = {p.family for p in PINS if Role.DATA_CONSTRUCTION in p.roles}
    consumers = {Role.GENERATOR, Role.JUDGE_CANDIDATE, Role.DISCONTINUITY_LM}
    others = {p.family for p in PINS if consumers & set(p.roles)}
    assert d_families
    assert not d_families & others


def test_no_model_serves_two_separated_roles() -> None:
    separated = {
        Role.DATA_CONSTRUCTION,
        Role.GENERATOR,
        Role.JUDGE_CANDIDATE,
        Role.DISCONTINUITY_LM,
    }
    for p in PINS:
        assert len(separated & set(p.roles)) <= 1, p.repo_id


def test_no_llama_model_produces_training_data() -> None:
    for p in PINS:
        if p.license == "llama3.1":
            assert Role.DATA_CONSTRUCTION not in p.roles


def test_model_ref_matches_the_stage_record_format() -> None:
    ref = model_ref("meta-llama/Llama-3.1-8B-Instruct")
    assert ref.repo_id == "meta-llama/Llama-3.1-8B-Instruct"
    assert SHA.match(ref.revision)


def test_unknown_model_is_an_error() -> None:
    with pytest.raises(KeyError, match="not pinned"):
        pinned("someone/unpinned-model")
