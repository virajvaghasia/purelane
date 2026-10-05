"""Load test for ``POST /v1/sanitize`` (PLAN §12 load row, E11; NFR1-NFR3).

Each simulated user sends 5-passage requests (NFR1's request shape) built from a JSONL file of
passages (rows with a ``text`` field), cycling through it in order:

    PURELANE_PASSAGES=data/selected.jsonl uv run --with locust==2.46.7 locust \\
        -f services/api/load/locustfile.py --host http://localhost:8000 \\
        --headless -u 10 -r 2 -t 2m --csv runs/e11/locust

Locust's CSV output (``*_stats.csv``) carries the latency percentiles; record them with the
git SHA, checkpoint and hardware, as for ``purelane-bench latency``.
"""

from __future__ import annotations

import itertools
import json
import os
from pathlib import Path

from locust import HttpUser, between, task

PER_REQUEST = 5
_PATH = Path(os.environ.get("PURELANE_PASSAGES", "data/selected.jsonl"))
_TEXTS = [
    str(json.loads(line)["text"])
    for line in _PATH.read_text(encoding="utf-8").splitlines()
    if line.strip()
]
_CYCLE = itertools.cycle(_TEXTS)


class SanitizeUser(HttpUser):
    wait_time = between(0.1, 0.5)

    @task
    def sanitize(self) -> None:
        passages = [next(_CYCLE) for _ in range(PER_REQUEST)]
        with self.client.post(
            "/v1/sanitize", json={"passages": passages}, catch_response=True
        ) as response:
            if response.status_code != 200 or len(response.json()["results"]) != PER_REQUEST:
                response.failure(f"bad response: {response.status_code}")
