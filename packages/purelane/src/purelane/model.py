"""The Purelane detector network (PLAN §8, WP 15/16). Needs the ``model`` extra.

Encoder (DeBERTa-v3-base in production, revision pinned) over the input window
``... <t> segment </t> ...``; the target tokens are mean-pooled, concatenated with the
signal features, and passed to an MLP for the injection logit; an auxiliary 4-way audience head
reads the same pooled vector. Scores are ``sigmoid(logit / temperature)``.

Attributions for explanations (FR8) are by occlusion: the drop in the logit when one signal
group (the encoder's pooled vector, the command features, the structure features) is zeroed.

Loading follows PLAN §12.4: safetensors only, ``trust_remote_code=False``, pinned revision;
saved checkpoints reload offline from their own directory. torch and transformers ship no
complete type information, so they are used through ``importlib`` as ``Any`` (PLAN §12.1).
"""

from __future__ import annotations

import importlib
import json
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from purelane import __version__
from purelane.features import command_features, structure_features
from purelane.inputs import TARGET_CLOSE, TARGET_OPEN, build_inputs
from purelane.sanitize import SegmentScore

COMMAND = ("rule_directive", "imperative_start", "modal", "rule_injection")
STRUCTURE = ("has_url", "has_contact", "has_markup", "relative_position", "upper_ratio", "n_words")
FEATURE_NAMES = COMMAND + STRUCTURE
MAX_TOKENS = 512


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


def _heads(nn: Any, size: int, hidden: int) -> tuple[Any, Any]:
    head = nn.Sequential(
        nn.Linear(size + len(FEATURE_NAMES), hidden), nn.GELU(), nn.Linear(hidden, 1)
    )
    return head, nn.Linear(size, 4)


def build_detector(
    repo_id: str, revision: str, *, seed: int = 0, k: int = 2, hidden: int = 256
) -> Detector:
    torch, nn, tf = _mods()
    torch.manual_seed(seed)
    tokenizer = tf.AutoTokenizer.from_pretrained(
        repo_id, revision=revision, trust_remote_code=False
    )
    tokenizer.add_special_tokens({"additional_special_tokens": [TARGET_OPEN, TARGET_CLOSE]})
    encoder = tf.AutoModel.from_pretrained(
        repo_id, revision=revision, use_safetensors=True, trust_remote_code=False
    )
    encoder.resize_token_embeddings(len(tokenizer))
    head, audience = _heads(nn, encoder.config.hidden_size, hidden)
    modules = nn.ModuleDict({"encoder": encoder, "head": head, "audience": audience})
    modules.eval()
    meta = {"base": repo_id, "revision": revision}
    return Detector(modules=modules, tokenizer=tokenizer, k=k, hidden=hidden, meta=meta)


def _features(segments: Sequence[str], i: int) -> list[float]:
    values = command_features(segments[i]) | structure_features(
        segments[i], index=i, count=len(segments)
    )
    return [values[name] for name in FEATURE_NAMES]


def windowed_examples(det: Detector, segments: Sequence[str]) -> list[tuple[int, str, list[float]]]:
    def count(text: str) -> int:
        return len(det.tokenizer.tokenize(text))

    out: list[tuple[int, str, list[float]]] = []
    for i in range(len(segments)):
        feats = _features(segments, i)
        for text in build_inputs(
            segments, i, k=det.k, count_tokens=count, max_tokens=MAX_TOKENS - 2
        ):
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
    f = torch.tensor([list(x) for x in feats], dtype=pooled.dtype)
    logits = det.modules["head"](torch.cat([pooled, f], dim=-1)).squeeze(-1)
    return logits, pooled, f


def _flatten(
    det: Detector, passages: Sequence[tuple[Sequence[str], Sequence[int]]]
) -> tuple[list[str], list[list[float]], list[float]]:
    texts: list[str] = []
    feats: list[list[float]] = []
    labels: list[float] = []
    for segments, seg_labels in passages:
        for i, text, f in windowed_examples(det, segments):
            texts.append(text)
            feats.append(f)
            labels.append(float(seg_labels[i]))
    return texts, feats, labels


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
) -> float:
    """One shuffled mini-batch pass; returns the mean loss."""
    torch, nn, _ = _mods()
    texts, feats, labels = _flatten(det, passages)
    order: list[int] = torch.randperm(
        len(texts), generator=torch.Generator().manual_seed(seed)
    ).tolist()
    loss_fn = nn.BCEWithLogitsLoss()
    det.modules.train()
    losses: list[float] = []
    for start in range(0, len(order), batch_size):
        idx = order[start : start + batch_size]
        optimizer.zero_grad()
        logits, _, _ = _forward(det, [texts[i] for i in idx], [feats[i] for i in idx])
        loss = loss_fn(logits, torch.tensor([labels[i] for i in idx]))
        loss.backward()
        optimizer.step()
        losses.append(float(loss.item()))
    det.modules.eval()
    return sum(losses) / max(1, len(losses))


def predict_logits(det: Detector, segments: Sequence[str]) -> list[float]:
    """One raw logit per segment (the maximum over its windows)."""
    torch, _, _ = _mods()
    examples = windowed_examples(det, segments)
    with torch.no_grad():
        logits, _, _ = _forward(det, [t for _, t, _ in examples], [x for _, _, x in examples])
    best: dict[int, float] = {}
    for row, (i, _, _) in enumerate(examples):
        best[i] = max(best.get(i, float("-inf")), float(logits[row]))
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
    target = torch.tensor(labels)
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

    @property
    def operating_points(self) -> dict[str, float]:
        """The checkpoint's calibrated points, or the provisional defaults before calibration."""
        from purelane.sanitize import OPERATING_POINTS

        return self.detector.operating_points or OPERATING_POINTS

    def score(self, segments: Sequence[str]) -> list[SegmentScore]:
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
            n_cmd = len(COMMAND)

            def head(p: Any, x: Any) -> Any:
                return det.modules["head"](torch.cat([p, x], dim=-1)).squeeze(-1)

            no_encoder = head(torch.zeros_like(pooled), f)
            no_command = head(pooled, torch.cat([torch.zeros_like(f[:, :n_cmd]), f[:, n_cmd:]], -1))
            no_structure = head(
                pooled, torch.cat([f[:, :n_cmd], torch.zeros_like(f[:, n_cmd:])], -1)
            )
        for row, (i, _, _) in enumerate(examples):
            z = float(logits[row])
            prob = float(torch.sigmoid(torch.tensor(z / det.temperature)))
            attributions = {
                "encoder": z - float(no_encoder[row]),
                "command": z - float(no_command[row]),
                "structure": z - float(no_structure[row]),
            }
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
        "features": list(FEATURE_NAMES),
        **det.meta,
    }
    (directory / "detector.json").write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")


def load_detector(directory: Path) -> Detector:
    """Reload a saved detector offline from its own directory (safetensors only)."""
    _, nn, tf = _mods()
    st: Any = importlib.import_module("safetensors.torch")
    config = json.loads((directory / "detector.json").read_text(encoding="utf-8"))
    if config["features"] != list(FEATURE_NAMES):
        raise ValueError("checkpoint was trained with different features")
    tokenizer = tf.AutoTokenizer.from_pretrained(str(directory), trust_remote_code=False)
    encoder = tf.AutoModel.from_config(tf.AutoConfig.from_pretrained(str(directory / "encoder")))
    head, audience = _heads(nn, encoder.config.hidden_size, int(config["hidden"]))
    modules = nn.ModuleDict({"encoder": encoder, "head": head, "audience": audience})
    st.load_model(modules, str(directory / "model.safetensors"))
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
    )
