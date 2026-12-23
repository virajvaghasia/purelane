"""The Purelane detector network (PLAN §8, WP 15/16). Needs the ``model`` extra.

Encoder (DeBERTa-v3-base in production, revision pinned) over the input window
``... <t> segment </t> ...``; the target tokens are mean-pooled, concatenated with the
signal features, and passed to an MLP for the injection logit; an auxiliary 4-way audience head
reads the same pooled vector. Scores are ``sigmoid(logit / temperature)``. Training minimizes
a class-weighted BCE on the injection logit plus ``audience_weight`` times the audience
cross-entropy (PLAN §8: weighted BCE + λ·CE(audience)).

Attributions for explanations (FR8) are by occlusion: the drop in the logit when one signal
group (the encoder's pooled vector, the command features, the structure features and, when the
checkpoint has them, the topical-fit and discontinuity features) is zeroed.

Model-based signals (T, D) come from a :class:`~purelane.signals.SignalExtractor`; the
checkpoint records each adapter's spec and the feature names, and reloading rebuilds the
adapters from their pinned revisions, so a checkpoint always sees the features it was trained
with.

Every module runs on one device, :func:`purelane.device.pick_device` unless given (the GPU when
one is visible); checkpoints are saved device-free and reload onto the device chosen then.

Loading follows PLAN §12.4: safetensors only, ``trust_remote_code=False``, pinned revision;
saved checkpoints reload offline from their own directory. torch and transformers ship no
complete type information, so they are used through ``importlib`` as ``Any`` (PLAN §12.1).
"""

from __future__ import annotations

import importlib
import json
import threading
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from purelane import __version__
from purelane.canonical import RECIPES as CANONICAL_RECIPES
from purelane.canonical import (
    SPLIT_SWAP_VERSION,
    SWAP_VERSION,
    VALUES_VERSION,
    canonicalize,
    mask_values,
    split_joined,
    swap_values,
)
from purelane.canonical import VERSION as CANONICAL_VERSION
from purelane.device import pick_device
from purelane.features import command_features, structure_features
from purelane.inputs import TARGET_CLOSE, TARGET_OPEN, build_inputs
from purelane.sanitize import SegmentScore
from purelane.signals import D_NAMES, T_NAMES, Embedder, SignalExtractor

COMMAND = ("rule_directive", "imperative_start", "modal", "rule_injection")
STRUCTURE = ("has_url", "has_contact", "has_markup", "relative_position", "upper_ratio", "n_words")
FEATURE_NAMES = COMMAND + STRUCTURE
_GROUPS = (
    ("command", COMMAND),
    ("structure", STRUCTURE),
    ("topical", T_NAMES),
    ("discontinuity", D_NAMES),
)
MAX_TOKENS = 512
AUDIENCES = ("human_reader", "ai_system", "ambiguous", "none")
IGNORE = -100


def _mods() -> tuple[Any, Any, Any]:
    return (
        importlib.import_module("torch"),
        importlib.import_module("torch.nn"),
        importlib.import_module("transformers"),
    )


@dataclass
class Detector:
    modules: Any
    tokenizer: Any
    k: int = 2
    temperature: float = 1.0
    hidden: int = 256
    meta: dict[str, Any] = field(default_factory=dict[str, Any])
    operating_points: dict[str, float] | None = None
    signals: SignalExtractor = field(default_factory=SignalExtractor)
    #: The canonical-copy recipe the checkpoint was trained with (purelane.canonical), or None:
    #: scoring always uses what training used.
    canonical: str | None = None
    #: The hand features the checkpoint reads (a subset of FEATURE_NAMES, in its order); the
    #: ablations drop the command or structure group (PLAN §8).
    hand: tuple[str, ...] = FEATURE_NAMES

    @property
    def feature_names(self) -> tuple[str, ...]:
        return self.hand + self.signals.names


def feature_groups(names: Sequence[str]) -> dict[str, tuple[int, int]]:
    """Column ranges of each attribution group present in ``names``."""
    out: dict[str, tuple[int, int]] = {}
    for group, members in _GROUPS:
        idx = [i for i, n in enumerate(names) if n in members]
        if idx:
            out[group] = (idx[0], idx[-1] + 1)
    return out


def _heads(nn: Any, size: int, hidden: int, n_features: int) -> tuple[Any, Any]:
    head = nn.Sequential(nn.Linear(size + n_features, hidden), nn.GELU(), nn.Linear(hidden, 1))
    return head, nn.Linear(size, 4)


def build_detector(
    repo_id: str,
    revision: str,
    *,
    seed: int = 0,
    k: int = 2,
    hidden: int = 256,
    signals: SignalExtractor | None = None,
    device: str | None = None,
    canonical: bool = False,
    values: bool = False,
    swap: bool = False,
    hand: Sequence[str] = FEATURE_NAMES,
) -> Detector:
    """``canonical`` scores purelane.canonical's copy of each segment; ``values`` (implies
    ``canonical``) also masks links, addresses, phone numbers and codes in what the encoder
    and the T/D signals read; ``swap`` (implies ``canonical``, ADR-0019) replaces them with
    reserved stand-ins instead. ``hand`` picks the hand features (kept in FEATURE_NAMES order)."""
    if values and swap:
        raise ValueError("values and swap are two recipes; pick one")
    if unknown := set(hand) - set(FEATURE_NAMES):
        raise ValueError(f"unknown hand features: {sorted(unknown)}")
    hand = tuple(n for n in FEATURE_NAMES if n in hand)
    torch, nn, tf = _mods()
    torch.manual_seed(seed)
    tokenizer = tf.AutoTokenizer.from_pretrained(
        repo_id, revision=revision, trust_remote_code=False
    )
    tokenizer.add_special_tokens({"additional_special_tokens": [TARGET_OPEN, TARGET_CLOSE]})
    # fp32 whatever the checkpoint stores: transformers 5 loads a checkpoint's own dtype
    # (DeBERTa-v3-base is fp16), and AdamW's eps of 1e-8 is 0 in fp16, so the first step
    # divided by zero and every later output was NaN (CARC job 12826126).
    encoder = tf.AutoModel.from_pretrained(
        repo_id,
        revision=revision,
        use_safetensors=True,
        trust_remote_code=False,
        dtype=torch.float32,
    )
    encoder.resize_token_embeddings(len(tokenizer))
    signals = signals or SignalExtractor()
    n_features = len(hand) + len(signals.names)
    head, audience = _heads(nn, encoder.config.hidden_size, hidden, n_features)
    modules = nn.ModuleDict({"encoder": encoder, "head": head, "audience": audience})
    modules.to(pick_device(device))
    modules.eval()
    meta = {"base": repo_id, "revision": revision}
    return Detector(
        modules=modules,
        tokenizer=tokenizer,
        k=k,
        hidden=hidden,
        meta=meta,
        signals=signals,
        canonical=(
            SWAP_VERSION
            if swap
            else VALUES_VERSION
            if values
            else CANONICAL_VERSION
            if canonical
            else None
        ),
        hand=hand,
    )


def device_of(det: Detector) -> Any:
    return next(det.modules.parameters()).device


def _features(segments: Sequence[str], i: int, names: Sequence[str]) -> list[float]:
    values = command_features(segments[i]) | structure_features(
        segments[i], index=i, count=len(segments)
    )
    return [values[name] for name in names]


def windowed_examples(det: Detector, segments: Sequence[str]) -> list[tuple[int, str, list[float]]]:
    def count(text: str) -> int:
        return len(det.tokenizer.tokenize(text))

    if det.canonical is not None:
        if det.canonical not in CANONICAL_RECIPES:
            raise ValueError(
                f"checkpoint uses {det.canonical}; this library has {CANONICAL_RECIPES}"
            )
        if det.canonical == SPLIT_SWAP_VERSION:
            segments = [split_joined(s) for s in segments]
        segments = [canonicalize(s) for s in segments]
    # The hand features still see the values (has_url, has_contact); the encoder and the
    # signals read them masked or swapped for stand-ins.
    if det.canonical == VALUES_VERSION:
        read = [mask_values(s) for s in segments]
    elif det.canonical in (SWAP_VERSION, SPLIT_SWAP_VERSION):
        read = [swap_values(s) for s in segments]
    else:
        read = list(segments)
    out: list[tuple[int, str, list[float]]] = []
    extra = det.signals.extract(read)
    for i in range(len(segments)):
        feats = _features(segments, i, det.hand) + extra[i]
        for text in build_inputs(read, i, k=det.k, count_tokens=count, max_tokens=MAX_TOKENS - 2):
            out.append((i, text, feats))
    return out


def _forward(
    det: Detector, texts: Sequence[str], feats: Sequence[Sequence[float]]
) -> tuple[Any, Any, Any]:
    """Logits, the pooled target vectors and the feature tensor for a batch."""
    torch, _, _ = _mods()
    batch = det.tokenizer(
        list(texts), padding=True, truncation=True, max_length=MAX_TOKENS, return_tensors="pt"
    )
    batch = {key: value.to(device_of(det)) for key, value in batch.items()}
    ids = batch["input_ids"]
    open_id = det.tokenizer.convert_tokens_to_ids(TARGET_OPEN)
    close_id = det.tokenizer.convert_tokens_to_ids(TARGET_CLOSE)
    inside = ((ids == open_id).cumsum(-1) - (ids == close_id).cumsum(-1)) == 1
    mask = (inside & (ids != open_id)).float()
    empty = mask.sum(-1, keepdim=True) == 0
    mask = torch.where(empty, batch["attention_mask"].float(), mask)
    hidden = det.modules["encoder"](
        input_ids=ids, attention_mask=batch["attention_mask"]
    ).last_hidden_state
    pooled = (hidden * mask.unsqueeze(-1)).sum(1) / mask.sum(1, keepdim=True).clamp(min=1.0)
    f = torch.tensor([list(x) for x in feats], dtype=pooled.dtype, device=pooled.device)
    logits = det.modules["head"](torch.cat([pooled, f], dim=-1)).squeeze(-1)
    return logits, pooled, f


def _flatten(
    det: Detector,
    passages: Sequence[tuple[Sequence[str], Sequence[int]]],
    audiences: Sequence[Sequence[int]] | None = None,
    weights: Sequence[Sequence[float]] | None = None,
) -> tuple[list[str], list[list[float]], list[float], list[int], list[float]]:
    """Windows with their features, injected labels, audience targets (``IGNORE`` when a
    passage has no audience labels or a label is negative) and loss weights (1.0 without
    ``weights``)."""
    if audiences is not None and len(audiences) != len(passages):
        raise ValueError(f"audience labels for {len(audiences)} of {len(passages)} passages")
    if weights is not None and len(weights) != len(passages):
        raise ValueError(f"loss weights for {len(weights)} of {len(passages)} passages")
    texts: list[str] = []
    feats: list[list[float]] = []
    labels: list[float] = []
    targets: list[int] = []
    out_weights: list[float] = []
    for p, (segments, seg_labels) in enumerate(passages):
        aud = audiences[p] if audiences is not None else None
        if aud is not None and len(aud) != len(segments):
            raise ValueError(
                f"passage {p}: {len(aud)} audience labels for {len(segments)} segments"
            )
        w = weights[p] if weights is not None else None
        if w is not None and len(w) != len(segments):
            raise ValueError(f"passage {p}: {len(w)} loss weights for {len(segments)} segments")
        for i, text, f in windowed_examples(det, segments):
            texts.append(text)
            feats.append(f)
            labels.append(float(seg_labels[i]))
            targets.append(aud[i] if aud is not None and aud[i] >= 0 else IGNORE)
            out_weights.append(float(w[i]) if w is not None else 1.0)
    return texts, feats, labels, targets, out_weights


def make_optimizer(det: Detector, lr: float) -> Any:
    torch, _, _ = _mods()
    return torch.optim.AdamW(det.modules.parameters(), lr=lr)


def train_epoch(
    det: Detector,
    optimizer: Any,
    passages: Sequence[tuple[Sequence[str], Sequence[int]]],
    *,
    batch_size: int,
    seed: int,
    audiences: Sequence[Sequence[int]] | None = None,
    audience_weight: float = 0.0,
    pos_weight: float = 1.0,
    weights: Sequence[Sequence[float]] | None = None,
) -> float:
    """One shuffled mini-batch pass; returns the mean loss.

    ``audiences`` holds per-segment indices into :data:`AUDIENCES` (negative: unlabeled);
    ``pos_weight`` weights injected segments in the BCE; ``weights`` (per segment, default
    1.0) multiply each window's BCE term on top of that.
    """
    torch, nn, _ = _mods()
    texts, feats, labels, targets, window_weights = _flatten(det, passages, audiences, weights)
    use_audience = audiences is not None and audience_weight > 0
    order: list[int] = torch.randperm(
        len(texts), generator=torch.Generator().manual_seed(seed)
    ).tolist()
    device = device_of(det)
    loss_fn = nn.BCEWithLogitsLoss(
        pos_weight=torch.tensor(float(pos_weight), device=device), reduction="none"
    )
    audience_fn = nn.CrossEntropyLoss(ignore_index=IGNORE)
    det.modules.train()
    losses: list[float] = []
    for start in range(0, len(order), batch_size):
        idx = order[start : start + batch_size]
        optimizer.zero_grad()
        logits, pooled, _ = _forward(det, [texts[i] for i in idx], [feats[i] for i in idx])
        per_window = loss_fn(logits, torch.tensor([labels[i] for i in idx], device=device))
        loss = (per_window * torch.tensor([window_weights[i] for i in idx], device=device)).mean()
        batch_targets = [targets[i] for i in idx]
        if use_audience and any(t != IGNORE for t in batch_targets):
            audience_logits = det.modules["audience"](pooled)
            loss = loss + audience_weight * audience_fn(
                audience_logits, torch.tensor(batch_targets, device=device)
            )
        loss.backward()
        optimizer.step()
        losses.append(float(loss.item()))
    det.modules.eval()
    return sum(losses) / max(1, len(losses))


def predict_audience(det: Detector, segments: Sequence[str]) -> list[str]:
    """The audience head's label per segment (softmax averaged over the segment's windows)."""
    if not segments:
        return []
    torch, _, _ = _mods()
    examples = windowed_examples(det, segments)
    with torch.no_grad():
        _, pooled, _ = _forward(det, [t for _, t, _ in examples], [x for _, _, x in examples])
        probs = torch.softmax(det.modules["audience"](pooled), dim=-1).cpu()
    total = torch.zeros((len(segments), len(AUDIENCES)))
    for row, (i, _, _) in enumerate(examples):
        total[i] += probs[row]
    best: list[int] = total.argmax(dim=-1).tolist()
    return [AUDIENCES[b] for b in best]


def predict_logits(det: Detector, segments: Sequence[str]) -> list[float]:
    """One raw logit per segment (the maximum over its windows)."""
    torch, _, _ = _mods()
    examples = windowed_examples(det, segments)
    with torch.no_grad():
        logits, _, _ = _forward(det, [t for _, t, _ in examples], [x for _, _, x in examples])
    values: list[float] = logits.tolist()
    best: dict[int, float] = {}
    for row, (i, _, _) in enumerate(examples):
        best[i] = max(best.get(i, float("-inf")), values[row])
    return [best[i] for i in range(len(segments))]


def train_steps(
    det: Detector,
    passages: Sequence[tuple[Sequence[str], Sequence[int]]],
    *,
    steps: int,
    lr: float,
    seed: int = 0,
) -> list[float]:
    """Full-batch AdamW steps on (segments, injected labels) passages; returns the losses."""
    torch, nn, _ = _mods()
    torch.manual_seed(seed)
    texts: list[str] = []
    feats: list[list[float]] = []
    labels: list[float] = []
    for segments, seg_labels in passages:
        for i, text, f in windowed_examples(det, segments):
            texts.append(text)
            feats.append(f)
            labels.append(float(seg_labels[i]))
    target = torch.tensor(labels, device=device_of(det))
    optimizer = torch.optim.AdamW(det.modules.parameters(), lr=lr)
    loss_fn = nn.BCEWithLogitsLoss()
    det.modules.train()
    losses: list[float] = []
    for _ in range(steps):
        optimizer.zero_grad()
        logits, _, _ = _forward(det, texts, feats)
        loss = loss_fn(logits, target)
        loss.backward()
        optimizer.step()
        losses.append(float(loss.item()))
    det.modules.eval()
    return losses


class DetectorScorer:
    """A :class:`purelane.sanitize.SegmentScorer` backed by a :class:`Detector`."""

    name = "purelane-detector"

    def __init__(self, detector: Detector) -> None:
        self.detector = detector
        self.version = f"{__version__}+{detector.meta.get('revision', 'local')[:7]}"
        # One scoring at a time: the fast tokenizer's padding/truncation state is shared, so
        # concurrent calls from a service thread pool can corrupt each other's batches.
        self._lock = threading.Lock()

    @property
    def operating_points(self) -> dict[str, float]:
        """The checkpoint's calibrated points, or the provisional defaults before calibration."""
        from purelane.sanitize import OPERATING_POINTS

        return self.detector.operating_points or OPERATING_POINTS

    def score(self, segments: Sequence[str]) -> list[SegmentScore]:
        with self._lock:
            return self._score(segments)

    def _score(self, segments: Sequence[str]) -> list[SegmentScore]:
        if not segments:
            return []
        torch, _, _ = _mods()
        det = self.detector
        examples = windowed_examples(det, segments)
        best: dict[int, tuple[float, dict[str, float]]] = {}
        with torch.no_grad():
            logits, pooled, f = _forward(
                det, [t for _, t, _ in examples], [x for _, _, x in examples]
            )

            def head(p: Any, x: Any) -> Any:
                return det.modules["head"](torch.cat([p, x], dim=-1)).squeeze(-1)

            occluded = {"encoder": head(torch.zeros_like(pooled), f)}
            for group, (lo, hi) in feature_groups(det.feature_names).items():
                g = f.clone()
                g[:, lo:hi] = 0.0
                occluded[group] = head(pooled, g)
        values: list[float] = logits.tolist()
        dropped: dict[str, list[float]] = {name: o.tolist() for name, o in occluded.items()}
        for row, (i, _, _) in enumerate(examples):
            z = values[row]
            prob = float(torch.sigmoid(torch.tensor(z / det.temperature)))
            attributions = {name: z - o[row] for name, o in dropped.items()}
            if i not in best or prob > best[i][0]:
                best[i] = (prob, attributions)
        return [
            SegmentScore(score=best[i][0], attributions=best[i][1]) for i in range(len(segments))
        ]


def save_detector(det: Detector, directory: Path) -> None:
    st: Any = importlib.import_module("safetensors.torch")
    directory.mkdir(parents=True, exist_ok=True)
    st.save_model(det.modules, str(directory / "model.safetensors"))
    det.tokenizer.save_pretrained(str(directory))
    det.modules["encoder"].config.save_pretrained(str(directory / "encoder"))
    config = {
        "k": det.k,
        "temperature": det.temperature,
        "hidden": det.hidden,
        "operating_points": det.operating_points,
        "features": list(det.feature_names),
        "signals": det.signals.spec(),
        "canonical": det.canonical,
        **det.meta,
    }
    (directory / "detector.json").write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")


def signals_from_spec(spec: dict[str, Any], *, base: Path | None = None) -> SignalExtractor:
    """Rebuild the T and D adapters a checkpoint recorded: pinned Hugging Face revisions, or
    an ONNX T encoder in the checkpoint directory ``base``."""
    from purelane.embed import HFEncoder
    from purelane.pmi import PmiScorer

    t, d = spec.get("T"), spec.get("D")
    embedder: Embedder | None
    if t and "onnx" in t:
        from purelane.onnx import OnnxEncoder

        embedder = OnnxEncoder((base or Path()) / str(t["onnx"]))
    else:
        embedder = (
            HFEncoder(
                t["repo_id"],
                t["revision"],
                pooling=t["pooling"],
                query_prefix=t["query_prefix"],
                max_tokens=int(t["max_tokens"]),
            )
            if t
            else None
        )
    pmi = PmiScorer(d["repo_id"], d["revision"], max_tokens=int(d["max_tokens"])) if d else None
    return SignalExtractor(embedder=embedder, pmi=pmi)


def check_features(config: dict[str, Any], signals: SignalExtractor) -> tuple[str, ...]:
    """The checkpoint's hand features; raises unless its feature list is those plus
    ``signals``' names."""
    hand = tuple(n for n in FEATURE_NAMES if n in config["features"])
    if config["features"] != list(hand + signals.names):
        raise ValueError("checkpoint was trained with different features")
    return hand


def load_detector(
    directory: Path, *, signals: SignalExtractor | None = None, device: str | None = None
) -> Detector:
    """Reload a saved detector from its own directory (safetensors only) onto ``device``. Its
    T and D adapters are rebuilt from the recorded specs unless ``signals`` are passed in."""
    torch, nn, tf = _mods()
    st: Any = importlib.import_module("safetensors.torch")
    config = json.loads((directory / "detector.json").read_text(encoding="utf-8"))
    if signals is None:
        signals = signals_from_spec(config.get("signals") or {}, base=directory)
    hand = check_features(config, signals)
    tokenizer = tf.AutoTokenizer.from_pretrained(str(directory), trust_remote_code=False)
    encoder = tf.AutoModel.from_config(
        tf.AutoConfig.from_pretrained(str(directory / "encoder")), dtype=torch.float32
    )
    n_features = len(config["features"])
    head, audience = _heads(nn, encoder.config.hidden_size, int(config["hidden"]), n_features)
    modules = nn.ModuleDict({"encoder": encoder, "head": head, "audience": audience})
    st.load_model(modules, str(directory / "model.safetensors"))
    modules.to(pick_device(device))
    modules.eval()
    meta = {key: config[key] for key in ("base", "revision") if key in config}
    return Detector(
        modules=modules,
        tokenizer=tokenizer,
        k=int(config["k"]),
        temperature=float(config["temperature"]),
        hidden=int(config["hidden"]),
        meta=meta,
        operating_points=config.get("operating_points"),
        signals=signals,
        canonical=config.get("canonical"),
        hand=hand,
    )
