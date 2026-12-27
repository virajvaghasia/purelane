# Deploying the service

The REST service is one container: `services/api/Dockerfile` (base image pinned by digest,
non-root user 10001, the `serve` and `onnx` extras, no torch). It serves an exported checkpoint
directory mounted read-only, or the rule baseline when none is named. The checkpoint is not in
the image.

No image is published; build it yourself. The numbers for latency and memory are the E11 measurements, see
[Using the library](library.md#efficiency-measurements-e11).

## Settings

All settings are environment variables.

| Variable | Meaning | Default |
|---|---|---|
| `PURELANE_MODEL` | Checkpoint directory (`model.onnx`, or safetensors with the `model` extra) | rule baseline |
| `PURELANE_API_KEY` | Required on `POST /v1/sanitize` as `Authorization: Bearer <key>` or `X-API-Key`; typed 401 otherwise | no key |
| `PURELANE_MAX_CONCURRENT` | Requests in flight; beyond it a typed 429 with `Retry-After` | no cap |
| `PURELANE_TIMEOUT_S` | A request running longer gets a typed 504 | no timeout |
| `PURELANE_MAX_PASSAGES` | Passages per request; more gets a typed 413 | 32 |
| `PURELANE_MAX_CHARS` | Characters per passage; more gets a typed 413 | 8,000 |
| `PURELANE_CACHE_SIZE` | Passages whose scores are kept in memory and reused (least recently used dropped first) | 0 (off) |

The raw request body is capped from the two limits (12 bytes per allowed character plus a
small allowance, about 3 MB by default) and refused with a typed 413 before it is parsed. The
limits bound the cost of one request, not what the model can read: the library splits a
passage of any length into sentences and scores each with its neighbours, so raise
`PURELANE_MAX_CHARS` for long documents and set `PURELANE_TIMEOUT_S` to match.

## Docker Compose

```bash
PURELANE_API_KEY=... PURELANE_MODEL_DIR=./ckpt/onnx/aug0 \
    docker compose -f services/api/compose.yaml up --build
```

[`services/api/compose.yaml`](https://github.com/virajvaghasia/purelane/blob/main/services/api/compose.yaml)
publishes port 8000 on localhost only, mounts the checkpoint read-only, runs with a read-only
root file system, drops all capabilities and refuses to start without a key.

## Kubernetes

[`services/api/k8s.yaml`](https://github.com/virajvaghasia/purelane/blob/main/services/api/k8s.yaml)
is a Deployment and a Service: two replicas, the key from a Secret, the checkpoint from a
PersistentVolumeClaim, startup and readiness probes on `/readyz` (the model is loaded), a
liveness probe on `/healthz`, non-root with a read-only root file system. Set the image to your
registry first. It is an untested starting point: the file parses, but it has not been applied
to a cluster.

## Operating it

- **Fail closed.** If the scorer raises, the request gets a 500 and no text is returned; the
  service never passes a passage through unsanitized. Callers decide what to do on 429, 500
  and 504; dropping the passage is the safe choice.
- **Size the cap to the cores.** One request uses every core the container is given, so
  `PURELANE_MAX_CONCURRENT` above one or two per replica adds queueing inside the model, not
  throughput. Scale with replicas.
- **Timeouts hold their slot.** A model call cannot be interrupted. After a 504 the work runs
  on and still counts against the cap until it ends.
- **Probes and metrics are open.** `/healthz`, `/readyz` and `/metrics` (Prometheus) need no
  key; do not expose them outside the cluster.
- **Logs.** One JSON line per request with id, method, path, status and duration. Passage text
  is never logged. Send `X-Request-ID` to trace a request; one is generated otherwise.
- **Cache.** Retrieval pulls the same documents again and again, so `PURELANE_CACHE_SIZE`
  saves a model call per repeated passage. It is exact: the key is a SHA-256 of the passage,
  the model and the mode, so only an identical passage is reused, and the cache holds no
  passage text. Thresholds and actions are applied after it, so per-request overrides still
  work. Errors are never cached. Each replica has its own cache; `/metrics` reports
  `purelane_cache_hits_total`, `purelane_cache_misses_total` and `purelane_cache_entries`.
- **TLS and rate limits** belong to the proxy or gateway in front; the service has neither.

## Demo VM

The public web demo on one small VM (ADR-0047): the Space image (`apps/web/space`) behind
[Caddy](https://caddyserver.com/), which gets the HTTPS certificate for
`purelane.duckdns.org` (a free DuckDNS name; `PL_VM_HOST` changes it), forwards the older
`<ip>.sslip.io` name to it, and caps the request size. The app limits each visitor and closes the
service routes. To put a password on every page again, restore the `basic_auth` block and the
`X-Robots-Tag` header that the 0.1.0 commit removed from the Caddyfile. Files:
`infra/vm/` (compose file, Caddyfile, pinned model revision, setup and secrets scripts) and
`tools/vm/deploy.sh`. An Oracle Cloud Always Free Ampere VM (Ubuntu 24.04, 2 OCPU, 12 GB) is
enough; the image and every wheel in the lock have ARM builds.

1. Create the VM with a public IPv4 address and allow TCP 80 and 443 in its security list.
2. `tools/vm/deploy.sh <ip>` copies the kit and the build context of the current commit; the
   first time it stops because there are no secrets yet.
3. `ssh ubuntu@<ip> purelane-demo/setup.sh` installs Docker and opens 80/443 in the host
   firewall. Log in again, then run `ssh -t ubuntu@<ip> purelane-demo/set-secrets.sh`
   yourself: it asks for a Hugging Face read token and a demo password (used only if you put the password back) without echoing
   them and stores the password as a bcrypt hash. Secrets never leave the VM.
4. `tools/vm/deploy.sh <ip>` again builds the image on the VM and starts it. The first start
   downloads the pinned model revision (`infra/vm/model.env`).
5. Check it through a tunnel to the app's loopback port, against the decisions recorded on the
   reference copy: `ssh -L 7860:127.0.0.1:7860 ubuntu@<ip>` and
   `python3 -I tools/space/smoke.py http://127.0.0.1:7860 --frame-ancestors "'none'" --expect <reference decisions>`.

To change the model, edit `infra/vm/model.env` (a full 40-character commit), commit, and run
`deploy.sh` again.

## What was and was not verified

Verified with a local build: the image has no torch, runs as uid 10001, starts with a read-only
root file system and no capabilities, answers `/readyz`, and returns 401 without the key and
200 with it. That check ran the rule baseline. The same container with a mounted checkpoint
runs on the cluster, not on a laptop, and is not recorded yet.

The image has two stages: uv builds the environment, and the runtime image gets only that
environment on a base pinned by digest, with Debian's security updates applied and without uv,
pip or setuptools. It makes no outbound calls: the Hugging Face Hub is set offline, and
onnxruntime's usage telemetry is off (`ORT_DISABLE_TELEMETRY=1`). That telemetry is on by
default since onnxruntime 1.29 and reports a device id, hardware details and model file names
and hashes; the library also turns it off when it loads an ONNX checkpoint, unless the
variable is already set.

`just scan` builds the image and scans it with Grype (pinned by digest) for known
vulnerabilities that have a fix, failing on High or Critical. It needs Docker. Findings below
that level are printed, not hidden; at the time of writing they are CPython 3.11 issues fixed
only in later Python series.

`just sbom` writes a CycloneDX SBOM of the Python packages the image installs, from `uv.lock`,
to `dist/purelane-service.cdx.json`. It does not cover the base image's system packages.
