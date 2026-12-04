"""Latency, throughput and memory of a sanitizer (PLAN §2 NFR1-NFR3, E11, WP 22).

NFR1 is stated per request of 5 passages (at most 1,500 tokens): fast mode p95 <= 1 s on CPU,
full mode p95 <= 150 ms on a GPU. :func:`measure` times each request after ``warmup``
untimed ones, reports nearest-rank percentiles, throughput in passages per second over the
timed requests, and the process's peak resident memory. Requests are built from real passages
by :func:`batches`, cycling through them in order, so a run is reproducible.

With a score cache on the sanitizer, the cache is emptied after the warmup, so only repeats
within the timed requests are served from it; the report then counts hits and misses.
"""

from __future__ import annotations

import math
import resource
import sys
import time
from collections.abc import Callable, Sequence

from pydantic import BaseModel, ConfigDict

from purelane.sanitize import Sanitizer


class LatencyReport(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    n_requests: int
    passages_per_request: int
    mean_ms: float
    p50_ms: float
    p95_ms: float
    p99_ms: float
    passages_per_s: float
    peak_rss_mb: float
    model: str
    mode: str
    cache_size: int | None = None
    cache_hits: int | None = None
    cache_misses: int | None = None


def percentile(values: Sequence[float], p: float) -> float:
    """Nearest-rank percentile."""
    if not values:
        raise ValueError("percentile of an empty sequence")
    ordered = sorted(values)
    k = max(1, math.ceil(p / 100 * len(ordered)))
    return ordered[min(k, len(ordered)) - 1]


def batches(passages: Sequence[str], *, per_request: int, n_requests: int) -> list[list[str]]:
    flat = [passages[i % len(passages)] for i in range(per_request * n_requests)]
    return [flat[i : i + per_request] for i in range(0, len(flat), per_request)]


def _peak_rss_mb() -> float:
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    # ru_maxrss is in bytes on macOS and in kilobytes on Linux.
    return peak / (1 << 20) if sys.platform == "darwin" else peak / (1 << 10)


def measure(
    sanitizer: Sanitizer,
    requests: Sequence[Sequence[str]],
    *,
    warmup: int,
    clock: Callable[[], float] = time.perf_counter,
) -> LatencyReport:
    for i in range(warmup):
        sanitizer.sanitize(list(requests[i % len(requests)]))
    cache = sanitizer.cache
    if cache is not None:
        cache.clear()
    latencies: list[float] = []
    model = mode = ""
    for request in requests:
        start = clock()
        results = sanitizer.sanitize(list(request))
        latencies.append(clock() - start)
        if results:
            model, mode = results[0].model, results[0].mode
    total = sum(latencies)
    n_passages = sum(len(r) for r in requests)
    return LatencyReport(
        n_requests=len(requests),
        passages_per_request=len(requests[0]) if requests else 0,
        mean_ms=1000 * total / len(latencies),
        p50_ms=1000 * percentile(latencies, 50),
        p95_ms=1000 * percentile(latencies, 95),
        p99_ms=1000 * percentile(latencies, 99),
        passages_per_s=n_passages / total if total else 0.0,
        peak_rss_mb=_peak_rss_mb(),
        model=model,
        mode=mode,
        cache_size=None if cache is None else cache.max_entries,
        cache_hits=None if cache is None else cache.hits,
        cache_misses=None if cache is None else cache.misses,
    )
