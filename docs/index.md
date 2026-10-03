# Purelane

**Purelane gives your documents a clean lane to your LLM.** It removes instructions an attacker
*planted* in retrieved documents (indirect prompt injection) while keeping the document's own
legitimate instructions.

- **`purelane`** is the sanitizer: a library, CLI and REST service that sit between retrieval
  and generation.
- **`purelane-bench`** is Purelane-Bench and its evaluation harness. It scores the removal of a
  document's own legitimate directives separately from missed injections.

The project is pre-alpha. Start with the [project plan](PLAN.md), then the
[positioning](positioning.md) against the closest prior work and the
[architecture decision records](adr/index.md).
