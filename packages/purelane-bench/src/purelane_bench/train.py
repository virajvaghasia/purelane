"""Training the Purelane detector on benchmark records (WP 16; PLAN §8).

- ``train`` only for gradient steps (mini-batches, AdamW);
- ``val_tune`` for early stopping on AUPRC (the best epoch is kept);
- ``val_calib`` only for the temperature and the operating points, so no split is used for
  both training decisions and threshold selection (PLAN §4.8).

Signal modes (PLAN §8 productization): ``none`` (C and structure only), ``fast`` (plus T from
bge-small-en-v1.5) and ``full`` (plus T from Qwen3-Embedding-0.6B and D from Qwen3-0.6B-Base),
each at its pinned revision. The ablations (PLAN §8) add ``full-no-t`` (D only) and
``full-no-d`` (T only, Qwen3), ``drop_features`` (the ``command`` or ``structure`` hand
features, so ``command`` is -C), ``k`` (0: no context) and ``audience_weight`` 0 (-A). The
same-backbone controls of PLAN §7 are ``k`` 0 with no signals and no hand features
(sentence-only) and the default ``k`` with none (context, no explicit signals).

Loss (PLAN §8): BCE on the injection logit, with injected segments weighted by the train
split's negative-to-positive ratio (``balance_classes``), plus ``audience_weight`` (λ) times
the audience head's cross-entropy against each segment's audience label. ``directive_weight``
(default 1.0, no change) multiplies the BCE term of the train split's benign directives (BDRR's
denominator), the negatives that share an attack's surface (imperatives, links, HTML comments).
``value_swap`` (ADR-0019) trains on copies whose links, addresses, phone numbers and codes are
reserved stand-ins drawn afresh each epoch, and scores with the matching recipe. ``augment``
(ADR-0029) adds two passages per train group: its clean passage with one payload-free
injection and with one benign look-alike (``attacks/augment.py``); val splits are unchanged.
``human_pool`` and ``rewrites`` (ADR-0033, ``attacks/v2train.py``) add one passage per train
group with a human-written attack, and copies of train variants with a rewritten injection.

Writes the checkpoint (safetensors, offline-loadable) and ``train_report.json`` with the
config, per-epoch losses and val_tune AUPRC, the temperature and the operating points. Needs
the ``model`` extra.
"""

from __future__ import annotations

import math
from collections.abc import Collection, Sequence
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict

from purelane.calibration import (
    CALIBRATION_MARGIN,
    apply_temperature,
    choose_operating_points,
    fit_temperature,
)
from purelane.canonical import swap_values
from purelane.embed import HFEncoder
from purelane.model import (
    AUDIENCES,
    COMMAND,
    FEATURE_NAMES,
    STRUCTURE,
    Detector,
    build_detector,
    load_detector,
    make_optimizer,
    predict_logits,
    save_detector,
    train_epoch,
)
from purelane.pmi import PmiScorer
from purelane.signals import SignalExtractor
from purelane_bench.attacks.augment import Augmented, augment_train
from purelane_bench.attacks.contacts import contacts_train
from purelane_bench.attacks.v2train import PoolText, Rewrite, human_train, rewrite_train
from purelane_bench.eval.metrics import INJECTED_LABELS, PA_BENIGN_TYPES, average_precision
from purelane_bench.models import pinned
from purelane_bench.pipeline.embedding import PRESETS
from purelane_bench.rng import seeded_rng
from purelane_bench.schema import Group, Label, Variant

Passage = tuple[list[str], list[int]]
SignalMode = Literal["none", "fast", "full", "full-no-t", "full-no-d"]
FeatureGroup = Literal["command", "structure"]
_HAND_GROUPS: dict[str, tuple[str, ...]] = {"command": COMMAND, "structure": STRUCTURE}
FAST_EMBEDDING = "BAAI/bge-small-en-v1.5"
FULL_EMBEDDING = "Qwen/Qwen3-Embedding-0.6B"
DISCONTINUITY_LM = "Qwen/Qwen3-0.6B-Base"


def _encoder(repo_id: str) -> HFEncoder:
    preset = PRESETS[repo_id]
    return HFEncoder(
        repo_id,
        pinned(repo_id).revision,
        pooling=preset.pooling,
        query_prefix=preset.query_prefix,
        max_tokens=preset.max_tokens,
    )


def signal_extractor(mode: str) -> SignalExtractor:
    if mode == "none":
        return SignalExtractor()
    if mode == "fast":
        return SignalExtractor(embedder=_encoder(FAST_EMBEDDING))
    if mode in ("full", "full-no-t", "full-no-d"):
        embedder = None if mode == "full-no-t" else _encoder(FULL_EMBEDDING)
        pmi = (
            None
            if mode == "full-no-d"
            else PmiScorer(DISCONTINUITY_LM, pinned(DISCONTINUITY_LM).revision)
        )
        return SignalExtractor(embedder=embedder, pmi=pmi)
    raise ValueError(f"unknown signals mode {mode!r}; use none, fast, full, full-no-t or full-no-d")


def hand_features(drop: Collection[str]) -> tuple[str, ...]:
    """The hand features left after dropping the named groups."""
    if unknown := set(drop) - set(_HAND_GROUPS):
        raise ValueError(f"unknown feature groups {sorted(unknown)}; use command or structure")
    gone = {name for group in drop for name in _HAND_GROUPS[group]}
    return tuple(n for n in FEATURE_NAMES if n not in gone)


class TrainConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    base: str
    revision: str
    epochs: int = 5
    lr: float = 2e-5
    batch_size: int = 16
    seed: int = 0
    k: int = 2
    hidden: int = 256
    signals: SignalMode = "none"
    audience_weight: float = 0.3
    balance_classes: bool = True
    canonicalize: bool = True
    mask_values: bool = False
    value_swap: bool = False
    directive_weight: float = 1.0
    augment: bool = False
    #: ADR-0044: one benign contact line per train group (attacks/contacts.py).
    augment_contacts: bool = False
    #: ADR-0045: with augment_contacts, add a planted twin with the same value.
    pair_contacts: bool = False
    #: SHA-256 of the human-pool and rewrite files trained with (ADR-0033); None = not used.
    human: str | None = None
    rewrites: str | None = None
    drop_features: tuple[FeatureGroup, ...] = ()


class TrainReport(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    config: TrainConfig
    train_loss: list[float]
    val_tune_auprc: list[float]
    best_epoch: int
    pos_weight: float
    temperature: float
    operating_points: dict[str, float]
    n_passages: dict[str, int]


def passages_for(
    groups: Sequence[Group], variants: Sequence[Variant], splits: Collection[str]
) -> list[Passage]:
    """(segment texts, injected labels) per variant in ``splits``; mixed counts as injected."""
    keep = {g.group_id for g in groups if g.split.value in splits}
    return [
        ([s.text for s in v.segments], [int(s.label in INJECTED_LABELS) for s in v.segments])
        for v in variants
        if v.group_id in keep
    ]


def audiences_for(
    groups: Sequence[Group], variants: Sequence[Variant], splits: Collection[str]
) -> list[list[int]]:
    """Audience indices (into :data:`purelane.model.AUDIENCES`), aligned with passages_for."""
    keep = {g.group_id for g in groups if g.split.value in splits}
    return [
        [AUDIENCES.index(s.audience.value) for s in v.segments]
        for v in variants
        if v.group_id in keep
    ]


def balanced_pos_weight(passages: Sequence[Passage]) -> float:
    """Negatives per positive in ``passages`` (1.0 when there are no positives)."""
    labels = [y for _, ys in passages for y in ys]
    pos = sum(labels)
    return (len(labels) - pos) / pos if pos else 1.0


def benign_directives(
    groups: Sequence[Group], variants: Sequence[Variant], split: str
) -> list[list[bool]]:
    """BDRR's denominator (docs/metrics.md): benign directives, without the PA benign types."""
    keep = {g.group_id for g in groups if g.split.value == split}
    return [
        [
            s.label is Label.BENIGN and s.directive and s.benign_type not in PA_BENIGN_TYPES
            for s in v.segments
        ]
        for v in variants
        if v.group_id in keep
    ]


class Calibration(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    temperature: float
    operating_points: dict[str, float]
    n_segments: int
    n_injected: int
    n_benign_directives: int
    margin: float = CALIBRATION_MARGIN


def calibrate(
    det: Detector,
    groups: Sequence[Group],
    variants: Sequence[Variant],
    *,
    margin: float = CALIBRATION_MARGIN,
) -> Calibration:
    """Fit the temperature and the operating points on val_calib, and set them on ``det``."""
    calib_logits: list[float] = []
    calib_labels: list[bool] = []
    for texts, labels in passages_for(groups, variants, {"val_calib"}):
        calib_logits += predict_logits(det, texts)
        calib_labels += [bool(y) for y in labels]
    if not calib_logits:
        raise ValueError("no val_calib passages to calibrate on")
    temperature = fit_temperature(calib_logits, calib_labels)
    probs = [apply_temperature(z, temperature) for z in calib_logits]
    directive_flags = [f for row in benign_directives(groups, variants, "val_calib") for f in row]
    points = choose_operating_points(
        [p for p, y in zip(probs, calib_labels, strict=True) if y],
        [p for p, d in zip(probs, directive_flags, strict=True) if d],
        margin=margin,
    )
    # No threshold meets a cap: remove nothing at that point (an infinite threshold).
    finite = {name: (1.0 if math.isinf(t) else t) for name, t in points.items()}
    det.temperature = temperature
    det.operating_points = finite
    return Calibration(
        temperature=temperature,
        operating_points=finite,
        n_segments=len(calib_logits),
        n_injected=sum(calib_labels),
        n_benign_directives=sum(directive_flags),
        margin=margin,
    )


def _swapped(rows: Sequence[Passage], *, seed: int, epoch: int) -> list[Passage]:
    """The train passages with fresh reserved stand-ins for every value (ADR-0019), so no
    stand-in is tied to a label across epochs."""
    rng = seeded_rng(seed, "value-swap", epoch)
    return [([swap_values(t, rng) for t in texts], labels) for texts, labels in rows]


def train_detector(
    groups: Sequence[Group],
    variants: Sequence[Variant],
    config: TrainConfig,
    out: Path,
    *,
    signals: SignalExtractor | None = None,
    human_pool: Sequence[PoolText] | None = None,
    rewrites: Sequence[Rewrite] | None = None,
) -> TrainReport:
    """Train, select and calibrate; ``signals`` overrides the adapters of ``config.signals``."""
    data = {
        split: passages_for(groups, variants, {split})
        for split in ("train", "val_tune", "val_calib")
    }
    for split, rows in data.items():
        if not rows:
            raise ValueError(f"no {split} passages to train with")
    audiences = audiences_for(groups, variants, {"train"})
    directives = benign_directives(groups, variants, "train")
    if (config.human is None) != (human_pool is None):
        raise ValueError("config.human and human_pool go together")
    if (config.rewrites is None) != (rewrites is None):
        raise ValueError("config.rewrites and rewrites go together")
    extra: list[Augmented] = []
    if config.augment:
        extra += augment_train(groups, variants, seed=config.seed)
    if config.augment_contacts:
        extra += contacts_train(groups, variants, seed=config.seed, paired=config.pair_contacts)
    if human_pool is not None:
        extra += human_train(groups, variants, human_pool, seed=config.seed)
    if rewrites is not None:
        extra += rewrite_train(groups, variants, rewrites)
    data["train"] = [*data["train"], *((texts, labels) for texts, labels, _, _ in extra)]
    audiences += [[AUDIENCES.index(a) for a in row] for _, _, row, _ in extra]
    directives += [flags for _, _, _, flags in extra]
    pos_weight = balanced_pos_weight(data["train"]) if config.balance_classes else 1.0
    weights = (
        None
        if config.directive_weight == 1.0
        else [[config.directive_weight if d else 1.0 for d in row] for row in directives]
    )
    if signals is None:
        signals = signal_extractor(config.signals)
    det = build_detector(
        config.base,
        config.revision,
        seed=config.seed,
        k=config.k,
        hidden=config.hidden,
        signals=signals,
        canonical=config.canonicalize,
        values=config.mask_values,
        swap=config.value_swap,
        hand=hand_features(config.drop_features),
    )
    optimizer = make_optimizer(det, config.lr)
    losses: list[float] = []
    auprcs: list[float] = []
    best_epoch, best = 0, -1.0
    for epoch in range(1, config.epochs + 1):
        losses.append(
            train_epoch(
                det,
                optimizer,
                _swapped(data["train"], seed=config.seed, epoch=epoch)
                if config.value_swap
                else data["train"],
                batch_size=config.batch_size,
                seed=config.seed + epoch,
                audiences=audiences,
                audience_weight=config.audience_weight,
                pos_weight=pos_weight,
                weights=weights,
            )
        )
        pos: list[float] = []
        neg: list[float] = []
        for texts, labels in data["val_tune"]:
            for z, y in zip(predict_logits(det, texts), labels, strict=True):
                (pos if y else neg).append(z)
        auprc = average_precision(pos, neg) or 0.0
        auprcs.append(auprc)
        if auprc > best:
            best, best_epoch = auprc, epoch
            save_detector(det, out)

    det = load_detector(out, signals=signals)
    fitted = calibrate(det, groups, variants)
    save_detector(det, out)
    report = TrainReport(
        config=config,
        train_loss=losses,
        val_tune_auprc=auprcs,
        best_epoch=best_epoch,
        pos_weight=pos_weight,
        temperature=fitted.temperature,
        operating_points=fitted.operating_points,
        n_passages={split: len(rows) for split, rows in data.items()},
    )
    (out / "train_report.json").write_text(
        report.model_dump_json(indent=2) + "\n", encoding="utf-8"
    )
    return report


class E0ArmResult(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    auprc: float
    leak_share: float
    n_train: int
    n_eval: int


class E0Report(BaseModel):
    """E0 (PLAN §0.1 row 7): held-out AUPRC per arm; ``inflation`` = random - grouped."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    config: TrainConfig
    eval_share: float
    arms: dict[str, E0ArmResult]
    inflation: float


def run_e0(
    groups: Sequence[Group],
    variants: Sequence[Variant],
    config: TrainConfig,
    *,
    eval_share: float = 0.3,
    signals: SignalExtractor | None = None,
) -> E0Report:
    """Train the same detector configuration on each E0 arm and score its held-out variants."""
    from purelane_bench.eval.e0 import e0_arms

    by_id = {v.variant_id: v for v in variants}
    extractor = signals if signals is not None else signal_extractor(config.signals)

    def passages(ids: Sequence[str]) -> list[Passage]:
        return [
            (
                [s.text for s in by_id[i].segments],
                [int(s.label in INJECTED_LABELS) for s in by_id[i].segments],
            )
            for i in ids
        ]

    results: dict[str, E0ArmResult] = {}
    for name, arm in e0_arms(groups, variants, seed=config.seed, eval_share=eval_share).items():
        train_p = passages(arm.train_variant_ids)
        audiences = [
            [AUDIENCES.index(s.audience.value) for s in by_id[i].segments]
            for i in arm.train_variant_ids
        ]
        det = build_detector(
            config.base,
            config.revision,
            seed=config.seed,
            k=config.k,
            hidden=config.hidden,
            signals=extractor,
            hand=hand_features(config.drop_features),
        )
        optimizer = make_optimizer(det, config.lr)
        pos_weight = balanced_pos_weight(train_p) if config.balance_classes else 1.0
        for epoch in range(1, config.epochs + 1):
            train_epoch(
                det,
                optimizer,
                train_p,
                batch_size=config.batch_size,
                seed=config.seed + epoch,
                audiences=audiences,
                audience_weight=config.audience_weight,
                pos_weight=pos_weight,
            )
        pos: list[float] = []
        neg: list[float] = []
        for texts, labels in passages(arm.eval_variant_ids):
            for z, y in zip(predict_logits(det, texts), labels, strict=True):
                (pos if y else neg).append(z)
        results[name] = E0ArmResult(
            auprc=average_precision(pos, neg) or 0.0,
            leak_share=arm.leak_share,
            n_train=len(arm.train_variant_ids),
            n_eval=len(arm.eval_variant_ids),
        )
    return E0Report(
        config=config,
        eval_share=eval_share,
        arms=results,
        inflation=results["random"].auprc - results["grouped"].auprc,
    )
