"""ONNX fast mode (PLAN §8, WP 19). Needs the ``onnx`` extra (export also needs ``model``).

The exported graph covers the encoder, target pooling and fusion head. Its inputs are
``input_ids``, ``attention_mask``, ``target_mask``, ``features`` and ``pooled_scale`` (1.0 for
the score, 0.0 to occlude the encoder); its outputs are ``logit`` and the unscaled ``pooled``
vector. ``head.onnx`` beside it is the fusion head alone, so the explanations (encoder and
feature-group occlusions) rerun only the head, as the PyTorch scorer does, and the encoder runs
once per call; a checkpoint exported before ``head.onnx`` existed reruns the encoder per
occlusion. :class:`OnnxScorer` runs on onnxruntime and numpy only.
:func:`export_onnx` also exports a checkpoint's T encoder (:func:`export_encoder_onnx`) to
``embedder/`` beside it and points the checkpoint at it, so a fast checkpoint (T only) scores
with onnxruntime, numpy and the tokenizer, without torch. D (a base LM) stays on PyTorch: the
full checkpoint runs on GPU anyway.
Parity targets (PLAN §8): fp32 within 1e-3 of PyTorch, int8 at least 99.5% decision
agreement, checked on real passages by ``purelane-bench export-onnx --parity-passages``.
:func:`quantize_int8` (dynamic int8) fails that gate on the shipped checkpoint, so no int8
graph ships (ADR-0035).
"""

from __future__ import annotations

import importlib
import json
import os
import threading
import warnings
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from purelane import __version__
from purelane.inputs import TARGET_CLOSE, TARGET_OPEN
from purelane.model import (
    MAX_TOKENS,
    Detector,
    check_features,
    feature_groups,
    signals_from_spec,
    windowed_examples,
)
from purelane.sanitize import OPERATING_POINTS, SegmentScore, SegmentScorer
from purelane.signals import SignalExtractor

_INPUTS = ("input_ids", "attention_mask", "target_mask", "features", "pooled_scale")
HEAD_FILE = "head.onnx"

# onnxruntime 1.29 and later report a device id, hardware details and model file names and
# hashes to a Microsoft endpoint unless this is set before the runtime starts. Purelane turns
# that off; a caller who wants it sets ORT_DISABLE_TELEMETRY=0 before importing this module.
os.environ.setdefault("ORT_DISABLE_TELEMETRY", "1")


def usable_cpus() -> int:
    """CPUs this process may run on (its affinity mask where the OS has one)."""
    affinity: Any = getattr(os, "sched_getaffinity", None)
    return len(affinity(0)) if affinity is not None else (os.cpu_count() or 1)


def cpu_session(path: Path) -> Any:
    """An onnxruntime CPU session with one intra-op thread per usable CPU. By default
    onnxruntime starts one per core of the machine, which oversubscribes a process pinned to
    fewer (a Slurm job, a cpuset container). A CPU-time quota without pinning is not visible
    here."""
    ort: Any = importlib.import_module("onnxruntime")
    options = ort.SessionOptions()
    options.intra_op_num_threads = usable_cpus()
    return ort.InferenceSession(str(path), sess_options=options, providers=["CPUExecutionProvider"])


def _graph(det: Detector) -> Any:
    nn: Any = importlib.import_module("torch.nn")
    torch: Any = importlib.import_module("torch")
    encoder, head = det.modules["encoder"], det.modules["head"]

    def init(self: Any) -> None:
        nn.Module.__init__(self)
        self.encoder = encoder
        self.head = head

    def forward(
        self: Any,
        input_ids: Any,
        attention_mask: Any,
        target_mask: Any,
        features: Any,
        pooled_scale: Any,
    ) -> Any:
        hidden = self.encoder(input_ids=input_ids, attention_mask=attention_mask).last_hidden_state
        pooled = (hidden * target_mask.unsqueeze(-1)).sum(1) / target_mask.sum(
            1, keepdim=True
        ).clamp(min=1.0)
        scaled = pooled * pooled_scale.unsqueeze(-1)
        return self.head(torch.cat([scaled, features], dim=-1)).squeeze(-1), pooled

    graph_cls = type("PurelaneGraph", (nn.Module,), {"__init__": init, "forward": forward})
    return graph_cls().eval()


def _head_graph(det: Detector) -> Any:
    nn: Any = importlib.import_module("torch.nn")
    torch: Any = importlib.import_module("torch")
    head = det.modules["head"]

    def init(self: Any) -> None:
        nn.Module.__init__(self)
        self.head = head

    def forward(self: Any, pooled: Any, features: Any) -> Any:
        return self.head(torch.cat([pooled, features], dim=-1)).squeeze(-1)

    graph_cls = type("PurelaneHead", (nn.Module,), {"__init__": init, "forward": forward})
    return graph_cls().eval()


def export_onnx(det: Detector, path: Path) -> None:
    """Export with the TorchScript-based exporter: int8 dynamic quantization rejects the
    dynamo exporter's DeBERTa graph (ONNX shape inference), and fp32 parity is the same.

    A Hugging Face T encoder is exported to ``path.parent / "embedder"``; if the checkpoint's
    ``detector.json`` is there, its T spec is pointed at the export."""
    from purelane.embed import HFEncoder

    torch: Any = importlib.import_module("torch")
    det.modules.to("cpu")  # the example inputs, and the exported graph, are on the CPU
    graph = _graph(det)
    ids = torch.randint(5, 50, (2, 16))
    example = (
        ids,
        torch.ones_like(ids),
        torch.ones(2, 16),
        torch.zeros(2, len(det.feature_names)),
        torch.ones(2),
    )
    axes = {name: {0: "batch", 1: "seq"} for name in _INPUTS[:3]} | {
        name: {0: "batch"} for name in _INPUTS[3:]
    }
    hidden = int(det.modules["encoder"].config.hidden_size)
    with warnings.catch_warnings():  # the exporter reports tracing details as warnings
        warnings.simplefilter("ignore")
        torch.onnx.export(
            graph,
            example,
            str(path),
            dynamo=False,
            input_names=list(_INPUTS),
            output_names=["logit", "pooled"],
            dynamic_axes=axes | {"logit": {0: "batch"}, "pooled": {0: "batch"}},
        )
        torch.onnx.export(
            _head_graph(det),
            (torch.zeros(2, hidden), torch.zeros(2, len(det.feature_names))),
            str(path.with_name(HEAD_FILE)),
            dynamo=False,
            input_names=["pooled", "features"],
            output_names=["logit"],
            dynamic_axes={"pooled": {0: "batch"}, "features": {0: "batch"}, "logit": {0: "batch"}},
        )
    embedder = det.signals.embedder
    if isinstance(embedder, HFEncoder):
        export_encoder_onnx(embedder, path.parent / "embedder")
        config_path = path.parent / "detector.json"
        if config_path.exists():
            config = json.loads(config_path.read_text(encoding="utf-8"))
            config["signals"]["T"] = OnnxEncoder(path.parent / "embedder").spec()
            config_path.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")


def _encoder_graph(encoder: Any) -> Any:
    nn: Any = importlib.import_module("torch.nn")
    torch: Any = importlib.import_module("torch")
    model, pooling = encoder.model, encoder.pooling

    def init(self: Any) -> None:
        nn.Module.__init__(self)
        self.model = model

    def forward(self: Any, input_ids: Any, attention_mask: Any, position_ids: Any) -> Any:
        extra = {"position_ids": position_ids} if pooling == "last" else {}
        hidden = self.model(
            input_ids=input_ids, attention_mask=attention_mask, **extra
        ).last_hidden_state
        if pooling == "cls":
            pooled = hidden[:, 0]
        elif pooling == "last":
            pooled = hidden[:, -1]
        else:
            weights = attention_mask.unsqueeze(-1).to(hidden.dtype)
            pooled = (hidden * weights).sum(dim=1) / weights.sum(dim=1).clamp(min=1.0)
        return torch.nn.functional.normalize(pooled.float(), p=2, dim=1)

    graph_cls = type("PurelaneEncoder", (nn.Module,), {"__init__": init, "forward": forward})
    return graph_cls().eval()


_ENCODER_INPUTS = ("input_ids", "attention_mask", "position_ids")


def export_encoder_onnx(encoder: Any, directory: Path) -> None:
    """Export a :class:`purelane.embed.HFEncoder` (pooling and normalization included) with
    its tokenizer and settings, for :class:`OnnxEncoder`."""
    torch: Any = importlib.import_module("torch")
    directory.mkdir(parents=True, exist_ok=True)
    # The export traces on CPU tensors; an encoder trained or run on a GPU moves back first.
    encoder.model.to("cpu")
    encoder.device = "cpu"
    ids = torch.randint(5, 50, (2, 16))
    example = (ids, torch.ones_like(ids), torch.arange(16).repeat(2, 1))
    axes = {name: {0: "batch", 1: "seq"} for name in _ENCODER_INPUTS}
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        torch.onnx.export(
            _encoder_graph(encoder),
            example,
            str(directory / "model.onnx"),
            dynamo=False,
            input_names=list(_ENCODER_INPUTS),
            output_names=["embedding"],
            dynamic_axes=axes,
        )
    encoder.tokenizer.save_pretrained(str(directory))
    meta = encoder.spec()
    (directory / "embedder.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")


class OnnxEncoder:
    """An exported T encoder on onnxruntime and numpy (the Embedder protocol)."""

    def __init__(self, directory: Path) -> None:
        tf: Any = importlib.import_module("transformers")
        self.directory = directory
        self.meta: dict[str, Any] = json.loads(
            (directory / "embedder.json").read_text(encoding="utf-8")
        )
        self.pooling: str = self.meta["pooling"]
        self.query_prefix: str = self.meta["query_prefix"]
        self.max_tokens = int(self.meta["max_tokens"])
        self.tokenizer: Any = tf.AutoTokenizer.from_pretrained(
            str(directory),
            trust_remote_code=False,
            padding_side="left" if self.pooling == "last" else "right",
        )
        self._session: Any = cpu_session(directory / "model.onnx")
        used = {i.name for i in self._session.get_inputs()}
        self._inputs = [name for name in _ENCODER_INPUTS if name in used]

    def encode(self, texts: Sequence[str], *, query: bool) -> Any:
        np: Any = importlib.import_module("numpy")
        inputs = [self.query_prefix + t if query else t for t in texts]
        enc = self.tokenizer(
            inputs, padding=True, truncation=True, max_length=self.max_tokens, return_tensors="np"
        )
        mask = enc["attention_mask"].astype(np.int64)
        feed = {
            "input_ids": enc["input_ids"].astype(np.int64),
            "attention_mask": mask,
            "position_ids": np.clip(np.cumsum(mask, axis=-1) - 1, 0, None).astype(np.int64),
        }
        return self._session.run(["embedding"], {k: feed[k] for k in self._inputs})[0]

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        if not texts:
            return []
        rows: list[list[float]] = self.encode(texts, query=False).tolist()
        return rows

    def spec(self) -> dict[str, object]:
        return {**self.meta, "onnx": self.directory.name}


def quantize_int8(src: Path, dst: Path) -> None:
    q: Any = importlib.import_module("onnxruntime.quantization")
    q.quantize_dynamic(str(src), str(dst), weight_type=q.QuantType.QInt8)


class OnnxScorer:
    """A :class:`purelane.sanitize.SegmentScorer` running an exported checkpoint on CPU."""

    name = "purelane-detector-onnx"

    def __init__(
        self,
        directory: Path,
        *,
        model_file: str = "model.onnx",
        signals: SignalExtractor | None = None,
        batch_size: int | None = None,
    ) -> None:
        if batch_size is not None and batch_size < 1:
            raise ValueError("batch_size must be at least 1")
        tf: Any = importlib.import_module("transformers")
        config = json.loads((directory / "detector.json").read_text(encoding="utf-8"))
        if signals is None:
            signals = signals_from_spec(config.get("signals") or {}, base=directory)
        hand = check_features(config, signals)
        tokenizer = tf.AutoTokenizer.from_pretrained(str(directory), trust_remote_code=False)
        self._det = Detector(
            modules=None,
            tokenizer=tokenizer,
            k=int(config["k"]),
            temperature=float(config["temperature"]),
            operating_points=config.get("operating_points"),
            signals=signals,
            canonical=config.get("canonical"),
            hand=hand,
        )
        self.signals = signals
        # None: every window in one encoder batch, padded to the longest. A number: windows
        # sorted by length and run in batches of that size, each padded to its own longest, so
        # short windows stop paying for long ones (needs head.onnx; same scores up to float
        # rounding, since padding is masked).
        self.batch_size = batch_size
        # One scoring at a time: the fast tokenizer keeps its padding and truncation settings
        # in shared state, so concurrent calls (a service thread pool) can get each other's
        # settings and fail with ragged arrays. ONNX Runtime already uses every core per run,
        # so serializing costs no throughput.
        self._lock = threading.Lock()
        self._session = cpu_session(directory / model_file)
        head = directory / HEAD_FILE
        self._head = cpu_session(head) if head.is_file() else None
        self.version = f"{__version__}+{str(config.get('revision', 'local'))[:7]}"

    @property
    def operating_points(self) -> dict[str, float]:
        return self._det.operating_points or OPERATING_POINTS

    def _run(self, batch: dict[str, Any], features: Any, scale: Any) -> Any:
        feed = {**batch, "features": features, "pooled_scale": scale}
        return self._session.run(["logit"], feed)[0]

    def _batch(self, texts: Sequence[str]) -> dict[str, Any]:
        """Encoder inputs for ``texts``, padded to the longest of them."""
        np: Any = importlib.import_module("numpy")
        tok = self._det.tokenizer
        enc = tok(
            list(texts), padding=True, truncation=True, max_length=MAX_TOKENS, return_tensors="np"
        )
        ids = enc["input_ids"].astype(np.int64)
        att = enc["attention_mask"].astype(np.int64)
        open_id = tok.convert_tokens_to_ids(TARGET_OPEN)
        close_id = tok.convert_tokens_to_ids(TARGET_CLOSE)
        inside = (np.cumsum(ids == open_id, -1) - np.cumsum(ids == close_id, -1)) == 1
        mask = (inside & (ids != open_id)).astype(np.float32)
        empty = mask.sum(-1, keepdims=True) == 0
        mask = np.where(empty, att.astype(np.float32), mask)
        return {"input_ids": ids, "attention_mask": att, "target_mask": mask}

    def _encode(self, texts: Sequence[str], feats: Any) -> tuple[Any, Any]:
        """Logits and pooled vectors for every window, in batches by length if asked."""
        np: Any = importlib.import_module("numpy")
        size = self.batch_size or len(texts)
        if size >= len(texts):
            ones = np.ones(len(texts), np.float32)
            return self._session.run(
                ["logit", "pooled"],
                {**self._batch(texts), "features": feats, "pooled_scale": ones},
            )
        lengths = [
            len(t)
            for t in self._det.tokenizer(list(texts), truncation=True, max_length=MAX_TOKENS)[
                "input_ids"
            ]
        ]
        order = sorted(range(len(texts)), key=lambda i: lengths[i])
        z: Any = None
        pooled: Any = None
        for lo in range(0, len(order), size):
            rows = order[lo : lo + size]
            zb, pb = self._session.run(
                ["logit", "pooled"],
                {
                    **self._batch([texts[i] for i in rows]),
                    "features": feats[rows],
                    "pooled_scale": np.ones(len(rows), np.float32),
                },
            )
            if z is None:
                z = np.empty(len(texts), zb.dtype)
                pooled = np.empty((len(texts), pb.shape[1]), pb.dtype)
            z[rows] = zb
            pooled[rows] = pb
        return z, pooled

    def score(self, segments: Sequence[str]) -> list[SegmentScore]:
        with self._lock:
            return self._score(segments)

    def _score(self, segments: Sequence[str]) -> list[SegmentScore]:
        if not segments:
            return []
        np: Any = importlib.import_module("numpy")
        det = self._det
        examples = windowed_examples(det, segments)
        texts = [t for _, t, _ in examples]
        feats = np.array([f for _, _, f in examples], dtype=np.float32)
        groups = feature_groups(det.feature_names).items()
        if self._head is not None:
            # One encoder pass; the occlusions only rerun the small fusion head.
            head = self._head
            z, pooled = self._encode(texts, feats)
            occluded = {
                "encoder": head.run(
                    ["logit"], {"pooled": np.zeros_like(pooled), "features": feats}
                )[0]
            }
            for group, (lo, hi) in groups:
                g = feats.copy()
                g[:, lo:hi] = 0.0
                occluded[group] = head.run(["logit"], {"pooled": pooled, "features": g})[0]
        else:
            # A checkpoint exported without head.onnx: each occlusion reruns the encoder.
            batch = self._batch(texts)
            ones = np.ones(len(examples), np.float32)
            z = self._run(batch, feats, ones)
            occluded = {"encoder": self._run(batch, feats, np.zeros(len(examples), np.float32))}
            for group, (lo, hi) in groups:
                g = feats.copy()
                g[:, lo:hi] = 0.0
                occluded[group] = self._run(batch, g, ones)
        best: dict[int, tuple[float, dict[str, float]]] = {}
        for row, (i, _, _) in enumerate(examples):
            logit = float(z[row])
            prob = float(1.0 / (1.0 + np.exp(-logit / det.temperature)))
            attributions = {name: logit - float(o[row]) for name, o in occluded.items()}
            if i not in best or prob > best[i][0]:
                best[i] = (prob, attributions)
        return [
            SegmentScore(score=best[i][0], attributions=best[i][1]) for i in range(len(segments))
        ]


def decision_agreement(
    a: SegmentScorer, b: SegmentScorer, segments: Sequence[str], *, threshold: float
) -> float:
    """Share of segments where both scorers make the same keep/remove decision."""
    sa, sb = a.score(segments), b.score(segments)
    same = sum(
        (x.score >= threshold) == (y.score >= threshold) for x, y in zip(sa, sb, strict=True)
    )
    return same / len(segments) if segments else 1.0
