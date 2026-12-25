# ADR-0047: A public demo

- **Status:** Proposed (2026-12-25)
- **Date:** 2026-12-25
- **Amends:** ADR-0046 item 3 (the demo stays private; a public demo is a later decision)

## Context

The demo runs on one Always Free ARM VM (2 OCPU, 12 GB) behind Caddy, with a password on every
page (ADR-0046). Before dropping the password it was stress-tested and hardened:

- a stress test found a concurrency bug in the scorers (shared tokenizer state), now fixed;
- the web app limits each visitor to a number of checks a minute and caps document length;
- the public build closes the service's batch endpoint `/v1/sanitize` (which has none of the
  demo's limits), `/metrics` and the generated API docs;
- Caddy refuses bodies over 256 KB, sends HSTS on every response including its error pages,
  and only ports 22, 80 and 443 are open on the VM.

The code repository and the model repository are still private (ADR-0026, ADR-0046 item 2).

## Decision

1. **The demo becomes public and findable** once the launch checklist below is complete and
   the owner confirms: the password and the `X-Robots-Tag: noindex` header are removed from
   `infra/vm/Caddyfile`.
2. **Limits on the public demo:** 20 checks a minute per visitor, 4 checks at once (more get a
   typed "busy"), 4,000 characters per document, 256 KB per request.
3. **Text is not kept.** Documents are scored in memory and discarded; the score cache keeps
   a one-way fingerprint and scores, and the rate limit keeps each visitor's address for a
   minute, both in memory only. Caddy writes no access log. The pages say so.
4. **Code and model stay private** until the release; the demo says they are not public yet.
   Making either public remains a separate step the owner confirms.
5. **Monitoring:** an outside uptime check polls `/readyz`, the one path left open without the
   password, and emails the owner when the demo is down.

## Launch checklist

1. The full test suite passes on CARC on the deployed commit, and the commits are pushed.
2. The browser tests (Playwright, desktop and phone, with accessibility checks) pass.
3. The smoke test passes through an SSH tunnel with the same decisions as the reference.
4. The uptime check is set up and has sent a test alert.
5. The owner has read every page as a first-time visitor.
6. After the password is removed: the pages, the limits and the headers are checked again from
   outside.

## Consequences

- Anyone can use the demo as an oracle to search for attacks that slip past the detector.
  The model will be published with the release anyway, so this changes when such searches
  become possible, not whether; the known weak spots are listed in the model card.
- The demo is one small machine: a burst of visitors gets "busy" or "rate limited" answers
  rather than slow ones.
- The VM stays within Oracle's Always Free limits; a compartment quota caps compute at the
  free shape and a $1 budget alert is in place.
