"""The lexical baseline (ADR-0038): TF-IDF features and logistic regression, per segment.

Trained on what the shipped detector trained on: the train split's passages plus the ADR-0029
augmentation (``augment_train`` with the same seed), each segment read as
:func:`purelane.canonical.canonicalize` then :func:`purelane.canonical.swap_values` (the
``canon-v2+swap`` recipe; training copies get fresh stand-ins, one copy per detector epoch).
Unlike the detector it reads each segment alone, with no neighbors.

One configuration per grid point (:data:`GRID`) is fitted; the one with the best val_tune AUPRC
is kept, and its operating points are fitted on val_calib as the detector's are
(:func:`purelane.calibration.choose_operating_points` at the calibration margin). Nothing is
saved: the fit is deterministic and cheap, so the command refits instead of writing a pickle
(the project loads model weights from safetensors only). Needs the ``baselines`` extra.
"""

from __future__ import annotations

import importlib
import math
from collections.abc import Callable, Sequence
from typing import Any

from pydantic import BaseModel, ConfigDict

from purelane.calibration import CALIBRATION_MARGIN, choose_operating_points
from purelane.canonical import canonicalize, swap_values
from purelane_bench.attacks.augment import augment_train
from purelane_bench.eval.metrics import average_precision
from purelane_bench.rng import seeded_rng
from purelane_bench.schema import Group, Variant
from purelane_bench.train import benign_directives, passages_for

RECIPE = "lexical-v1"
#: (features, C): word 1-2 grams alone, or with character 3-5 grams; three regularization levels.
GRID: tuple[tuple[str, float], ...] = tuple(
    (features, c) for features in ("word", "word+char") for c in (0.1, 1.0, 10.0)
)
#: Training copies with fresh value stand-ins: one per epoch of the shipped recipe.
COPIES = 3


class GridPoint(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    features: str
    c: float
    val_tune_auprc: float


class LexicalReport(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    recipe: str = RECIPE
    seed: int
    n_train_segments: int
    n_train_injected: int
    grid: list[GridPoint]
    features: str
    c: float
    operating_points: dict[str, float]
    margin: float


def read(text: str) -> str:
    """What the baseline reads at scoring time: the detector's canonical, value-swapped copy."""
    return swap_values(canonicalize(text))


def training_rows(
    groups: Sequence[Group], variants: Sequence[Variant], *, seed: int
) -> tuple[list[str], list[int]]:
    """Train segments and injected labels: the train split plus the ADR-0029 augmentation,
    in :data:`COPIES` copies whose values get fresh stand-ins."""
    passages = passages_for(groups, variants, {"train"})
    passages += [
        (texts, labels) for texts, labels, _, _ in augment_train(groups, variants, seed=seed)
    ]
    canonical = [([canonicalize(t) for t in texts], labels) for texts, labels in passages]
    texts: list[str] = []
    labels: list[int] = []
    for copy in range(1, COPIES + 1):
        rng = seeded_rng(seed, "value-swap", copy)
        for segs, ys in canonical:
            texts += [swap_values(t, rng) for t in segs]
            labels += ys
    return texts, labels


def make_pipeline(features: str, c: float, *, seed: int) -> Any:  # pragma: no cover - sklearn
    text: Any = importlib.import_module("sklearn.feature_extraction.text")
    linear: Any = importlib.import_module("sklearn.linear_model")
    pipeline: Any = importlib.import_module("sklearn.pipeline")

    parts: list[tuple[str, Any]] = [
        (
            "word",
            text.TfidfVectorizer(
                ngram_range=(1, 2),
                min_df=2,
                sublinear_tf=True,
                token_pattern=r"(?u)\b\w+\b",  # noqa: S106  # nosec B106
            ),
        )
    ]
    if features == "word+char":
        parts.append(
            (
                "char",
                text.TfidfVectorizer(
                    analyzer="char_wb", ngram_range=(3, 5), min_df=2, sublinear_tf=True
                ),
            )
        )
    return pipeline.Pipeline(
        [
            ("features", pipeline.FeatureUnion(parts)),
            (
                "model",
                linear.LogisticRegression(
                    C=c, class_weight="balanced", max_iter=5000, random_state=seed
                ),
            ),
        ]
    )


Fit = Callable[[str, float, list[str], list[int]], Callable[[Sequence[str]], list[float]]]


def sklearn_fit(seed: int) -> Fit:  # pragma: no cover - sklearn
    def fit(
        features: str, c: float, texts: list[str], labels: list[int]
    ) -> Callable[[Sequence[str]], list[float]]:
        pipe = make_pipeline(features, c, seed=seed)
        pipe.fit(texts, labels)

        def score(segments: Sequence[str]) -> list[float]:
            if not segments:
                return []
            probs = pipe.predict_proba([read(s) for s in segments])[:, 1]
            return [float(p) for p in probs]

        return score

    return fit


def _split_scores(
    groups: Sequence[Group],
    variants: Sequence[Variant],
    split: str,
    score: Callable[[Sequence[str]], list[float]],
) -> tuple[list[float], list[int], list[bool]]:
    passages = passages_for(groups, variants, {split})
    flags = [f for row in benign_directives(groups, variants, split) for f in row]
    scores = score([t for texts, _ in passages for t in texts])
    labels = [y for _, ys in passages for y in ys]
    return scores, labels, flags


def fit_baseline(
    groups: Sequence[Group],
    variants: Sequence[Variant],
    fit: Fit,
    *,
    seed: int = 0,
    margin: float = CALIBRATION_MARGIN,
    grid: Sequence[tuple[str, float]] = GRID,
) -> tuple[Callable[[Sequence[str]], list[float]], LexicalReport]:
    """Fit every grid point, keep the best on val_tune AUPRC (the first on a tie), and fit its
    operating points on val_calib."""
    texts, labels = training_rows(groups, variants, seed=seed)
    if not any(labels) or all(labels):
        raise ValueError("the train split needs injected and benign segments")
    points: list[GridPoint] = []
    best: tuple[float, Callable[[Sequence[str]], list[float]], str, float] | None = None
    for features, c in grid:
        score = fit(features, c, texts, labels)
        tune, tune_labels, _ = _split_scores(groups, variants, "val_tune", score)
        auprc = average_precision(
            [p for p, y in zip(tune, tune_labels, strict=True) if y],
            [p for p, y in zip(tune, tune_labels, strict=True) if not y],
        )
        if auprc is None:
            raise ValueError("val_tune needs injected and benign segments")
        points.append(GridPoint(features=features, c=c, val_tune_auprc=auprc))
        if best is None or auprc > best[0]:
            best = (auprc, score, features, c)
    assert best is not None  # noqa: S101  # nosec B101
    _, score, features, c = best
    calib, calib_labels, flags = _split_scores(groups, variants, "val_calib", score)
    chosen = choose_operating_points(
        [p for p, y in zip(calib, calib_labels, strict=True) if y],
        [p for p, f in zip(calib, flags, strict=True) if f],
        margin=margin,
    )
    report = LexicalReport(
        seed=seed,
        n_train_segments=len(texts),
        n_train_injected=sum(labels),
        grid=points,
        features=features,
        c=c,
        operating_points={k: 1.0 if math.isinf(t) else t for k, t in chosen.items()},
        margin=margin,
    )
    return score, report
