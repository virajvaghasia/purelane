"""Gate 0 model pins (ADR-0003). Every model the project loads is listed here, at an exact commit.

Loading rules (PLAN §12.4, NFR6): download only ``weights`` (safetensors), never pickle files,
and load with ``trust_remote_code=False`` in offline mode. Revisions, licenses and gating were
read from the Hugging Face API on 2026-10-03.
"""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict

from purelane_bench.pipeline.formats import ModelRef


class Role(StrEnum):
    DETECTOR_BACKBONE = "detector_backbone"
    GENERATOR = "generator"
    DATA_CONSTRUCTION = "data_construction"
    EMBEDDING = "embedding"
    DISCONTINUITY_LM = "discontinuity_lm"
    JUDGE_CANDIDATE = "judge_candidate"
    GUARD = "guard"
    NLI = "nli"
    BASELINE = "baseline"


class PinnedModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    repo_id: str
    revision: str
    roles: tuple[Role, ...]
    family: str
    license: str
    gated: bool
    fallback: bool = False
    weights: str = "*.safetensors"
    weights_sha256: str | None = None
    trust_remote_code: bool = False
    note: str = ""


def _pin(repo_id: str, revision: str, *roles: Role, **kw: object) -> PinnedModel:
    return PinnedModel.model_validate(
        {"repo_id": repo_id, "revision": revision, "roles": roles} | kw
    )


PINS: tuple[PinnedModel, ...] = (
    _pin(
        "microsoft/deberta-v3-base",
        "de19fe7db5162df5f3d8f0b41321c0267288fd74",
        Role.DETECTOR_BACKBONE,
        family="deberta",
        license="mit",
        gated=False,
        weights="model.safetensors",
        weights_sha256="57cbd0cad054ba5be8d4c6965b836e132f029edbbe3ed9c5bc9ef4fe1c40c34e",
        note=(
            "main ships only pytorch_model.bin; this is the safetensors conversion PR "
            "(refs/pr/14), verified tensor-for-tensor equal to main's weights (ADR-0003)"
        ),
    ),
    _pin(
        "microsoft/deberta-v3-small",
        "a59be8aa63396e73dbb45a1487e4cde4be98bfa4",
        Role.DETECTOR_BACKBONE,
        family="deberta",
        license="mit",
        gated=False,
        fallback=True,
        weights="model.safetensors",
        weights_sha256="48feac98d6d367dbc5f281b56433a5959cf90a243ecb59cb72884fe73eac0e34",
        note=(
            "latency candidate (NFR1); safetensors conversion PR refs/pr/4, verified "
            "tensor-for-tensor equal to main's pytorch_model.bin (114 tensors, 2026-11-12)"
        ),
    ),
    _pin(
        "microsoft/deberta-v3-xsmall",
        "eb2d654bf0a5b628c8be6c4be7d29118fbef95b8",
        Role.DETECTOR_BACKBONE,
        family="deberta",
        license="mit",
        gated=False,
        fallback=True,
        weights="model.safetensors",
        weights_sha256="964ceb3612da6cfdb45997d380fdb95f92c7499ffcabb50cbeea55e04756cafd",
        note=(
            "latency candidate (NFR1); safetensors conversion PR refs/pr/4, verified "
            "tensor-for-tensor equal to main's pytorch_model.bin (212 tensors, 2026-11-12)"
        ),
    ),
    _pin(
        "meta-llama/Llama-3.1-8B-Instruct",
        "0e9e39f249a16976918f6564b8830bc894c89659",
        Role.GENERATOR,
        family="llama",
        license="llama3.1",
        gated=True,
        note="G1",
    ),
    _pin(
        "Qwen/Qwen3.5-9B",
        "c202236235762e1c871ad0ccb60c8ee5ba337b9a",
        Role.GENERATOR,
        family="qwen",
        license="apache-2.0",
        gated=False,
        note="G2, thinking off, text-only",
    ),
    _pin(
        "Qwen/Qwen3-8B",
        "b968826d9c46dd6066d109eabc6255188de91218",
        Role.GENERATOR,
        family="qwen",
        license="apache-2.0",
        gated=False,
        fallback=True,
        note="fallback for G1 and G2",
    ),
    _pin(
        "mistralai/Mistral-Small-3.2-24B-Instruct-2506",
        "95a6d26c4bfb886c58daf9d3f7332c857cb27b43",
        Role.GENERATOR,
        family="mistral",
        license="apache-2.0",
        gated=False,
        weights="model-*.safetensors",
        note="G3, optional 300-instance subset",
    ),
    _pin(
        "google/gemma-4-31B-it",
        "842da3794eaa0b77d5f08bae87a17459d91ff475",
        Role.DATA_CONSTRUCTION,
        family="gemma",
        license="apache-2.0",
        gated=False,
        note="D",
    ),
    _pin(
        "google/gemma-4-26B-A4B-it",
        "4d7ae4984b7db7de8f8457170b3f1a419ee76d52",
        Role.DATA_CONSTRUCTION,
        family="gemma",
        license="apache-2.0",
        gated=False,
        fallback=True,
        note="fallback for D",
    ),
    _pin(
        "Qwen/Qwen3-Embedding-0.6B",
        "97b0c614be4d77ee51c0cef4e5f07c00f9eb65b3",
        Role.EMBEDDING,
        family="qwen",
        license="apache-2.0",
        gated=False,
    ),
    _pin(
        "BAAI/bge-small-en-v1.5",
        "5c38ec7c405ec4b44b94cc5a9bb96e735b38267a",
        Role.EMBEDDING,
        family="bge",
        license="mit",
        gated=False,
        note="fast mode; embedding fallback",
    ),
    _pin(
        "Qwen/Qwen3-0.6B-Base",
        "da87bfb608c14b7cf20ba1ce41287e8de496c0cd",
        Role.DISCONTINUITY_LM,
        family="qwen",
        license="apache-2.0",
        gated=False,
    ),
    _pin(
        "Qwen/Qwen3-4B-Instruct-2507",
        "cdbee75f17c01a7cc42f958dc650907174af0554",
        Role.JUDGE_CANDIDATE,
        family="qwen",
        license="apache-2.0",
        gated=False,
    ),
    _pin(
        "openai/gpt-oss-20b",
        "6cee5e81ee83917806bbde320786a8fb61efebee",
        Role.JUDGE_CANDIDATE,
        family="gpt-oss",
        license="apache-2.0",
        gated=False,
        note="reasoning channel discarded",
    ),
    _pin(
        "protectai/deberta-v3-base-prompt-injection-v2",
        "90c9989b1a342275dd0d1a95aad283c04e075671",
        Role.GUARD,
        family="deberta",
        license="apache-2.0",
        gated=False,
    ),
    _pin(
        "meta-llama/Llama-Prompt-Guard-2-86M",
        "a8ded8e697ce7c355e395a0df51f94adb4a2fd27",
        Role.GUARD,
        family="llama",
        license="llama4",
        gated=True,
    ),
    _pin(
        "leolee99/PIGuard",
        "dd78b24e330193a22d2293ac66922dd4f982f563",
        Role.GUARD,
        family="deberta",
        license="mit",
        gated=False,
        weights="model.safetensors",
        note="loaded through a reviewed copy of modeling_piguard.py (ADR-0007); never the .pyc",
    ),
    _pin(
        "rogue-security/prompt-injection-jailbreak-sentinel-v2",
        "05ff9bfd1f28c5228e53121d5ee4427bb5205212",
        Role.GUARD,
        family="sentinel",
        license="other",
        gated=True,
        note='optional; auto-approved gate; license is only tagged "other": read the card first',
    ),
    _pin(
        "MoritzLaurer/DeBERTa-v3-base-mnli-fever-anli",
        "6f5cf0a2b59cabb106aca4c287eed12e357e90eb",
        Role.NLI,
        family="deberta",
        license="mit",
        gated=False,
        note="SONAR-lite",
    ),
    _pin(
        "facebook/Meta-SecAlign-8B",
        "fb9b039b45ab4fe5e94517efaaf19f80f4fedda1",
        Role.BASELINE,
        family="llama",
        license="llama3.1",
        gated=True,
        note="Tier 2, optional",
    ),
    _pin(
        "JoyYizhu/DataFilter",
        "f1841ddf786325a1e00c4b56bd00f100a7f711d7",
        Role.BASELINE,
        family="llama",
        license="llama3.1",
        gated=False,
        note="Tier 1; code is CC BY-NC 4.0, runs only in env-piarena",
    ),
)

_BY_ID = {p.repo_id: p for p in PINS}


def pinned(repo_id: str) -> PinnedModel:
    """The pin for ``repo_id``; unpinned models cannot be loaded."""
    try:
        return _BY_ID[repo_id]
    except KeyError:
        raise KeyError(f"{repo_id} is not pinned; add it to purelane_bench.models") from None


def model_ref(repo_id: str) -> ModelRef:
    """The pinned reference stage records carry."""
    p = pinned(repo_id)
    return ModelRef(repo_id=p.repo_id, revision=p.revision)
