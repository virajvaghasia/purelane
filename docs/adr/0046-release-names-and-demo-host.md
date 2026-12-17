# ADR-0046: Release names and the demo host

- **Status:** Accepted (2026-12-16)
- **Date:** 2026-12-16
- **Amends:** PLAN §0.2 (names), the demo Space in PLAN and `docs/web.md`

## Context

PLAN §0.2 planned a GitHub org and a Hugging Face org named `purelane`, two released
checkpoints (`purelane-deberta-v3-base` and `-fast`) and a free Hugging Face Space for the demo.
Three of those no longer hold:

1. The GitHub org `purelane` was registered on 2026-12-15 by an unrelated product.
2. ADR-0032 ships one model, the fp32 ONNX export of `ckpt/aug/0` (ADR-0035), not two.
3. Hugging Face now refuses Docker Spaces on free hardware without a paid plan, and the project
   spends nothing (PLAN hard rule 4).

## Decision

1. **Code:** the repository stays `github.com/virajvaghasia/purelane`. Links in the docs point
   there.
2. **Model:** one model repo, `VirajVaghasia/purelane-detector`, holding the fp32 ONNX export
   of `ckpt/aug/0` with its `parity.json`. It stays private until the release; making it public
   is a separate step the owner confirms. The private rehearsal repo used before this decision
   is deleted once the demo runs from the new repo.
3. **Demo:** the same web image (`apps/web/space/`) runs on one Always Free ARM VM behind Caddy,
   with HTTPS and a password on every page (`docs/deployment.md`, "Private VM"). It is not
   announced or indexed. A public demo is a later decision.
4. The Hugging Face user `VirajVaghasia` hosts the model; a `purelane` Hugging Face org is not
   needed for v1.

## Consequences

- No hosting cost. The VM has to be kept patched (unattended upgrades are on) and the demo is
  limited to one small machine.
- `Sanitizer.from_pretrained` still takes only a local directory (ADR-0032); the model repo is
  downloaded first, as the demo's start script does.
