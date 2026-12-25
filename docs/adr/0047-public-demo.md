# ADR-0047: A public demo, launched with the code

- **Status:** Proposed (2026-12-25)
- **Date:** 2026-12-25
- **Amends:** ADR-0046 item 3 (the demo stays private; a public demo is a later decision)
  and the timing in ADR-0046 items 1-2 (the code goes public on the same day as the demo)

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
The history scrub that must come before a public repository ran on 2026-10-24 (ADR-0026 item 8),
and a sweep of every blob of every ref on 2026-12-15 found no leftover names.

A demo whose visitors cannot see the code asks them to take the evaluation on trust, and a
repository without a demo is harder to try. The page that names the author also points visitors
somewhere: to the code, the model card and the measured results.

## Decision

1. **The demo becomes public and findable** once the launch checklist below is complete and
   the owner confirms: the password and the `X-Robots-Tag: noindex` header are removed from
   `infra/vm/Caddyfile`.
2. **Limits on the public demo:** 20 checks a minute per visitor, 4 checks at once (more get a
   typed "busy"), 4,000 characters per document, 256 KB per request.
3. **Text is not kept.** Documents are scored in memory and discarded; the score cache keeps
   a one-way fingerprint and scores, and the rate limit keeps each visitor's address for a
   minute, both in memory only. Caddy writes no access log. The pages say so.
4. **The code repository goes public on the same day as the demo.** On launch day, in this
   order, each step confirmed by the owner: make `github.com/virajvaghasia/purelane` public;
   check it from a signed-out browser; then remove the demo's password. The About page then
   links to the repository and to `docs/model_card.md` in it, and drops the "not public yet"
   sentence. If the repository cannot go public that day, the demo stays private too.
5. **The model repository and the packages follow the release steps** (`RELEASING.md`):
   making `VirajVaghasia/purelane-detector` public and publishing to PyPI are separate steps the
   owner confirms, on launch day or after it. Until then the README and About say the trained
   model is not downloadable yet. The demo keeps pinning the model by commit, so a later change
   to the model repository does not change what the demo runs.
6. **Monitoring:** an outside uptime check polls `/readyz`, the one path left open without the
   password, and emails the owner when the demo is down.

## Launch checklist

1. The full test suite passes on CARC on the deployed commit, and the commits are pushed.
2. The browser tests (Playwright, desktop and phone, with accessibility checks) pass.
3. The smoke test passes through an SSH tunnel with the same decisions as the reference.
4. The uptime check is set up and has sent a test alert.
5. The owner has read every page as a first-time visitor.
6. The repository is ready to be read by strangers: the README shows what the project is and
   where its numbers come from (registry entries, no hand-typed numbers), the model card and
   `SECURITY.md` are current, the CHANGELOG has the release entry, a scrub sweep over the
   current tree and the full history is clean, and gitleaks finds nothing.
7. CI is turned back on for the public repository (free for public repositories) and passes
   on the release commit.
8. After the repository is public and the password is removed: the repository is checked from
   a signed-out browser, and the pages, the limits and the headers are checked again from
   outside. The demo's About links to the repository and the model card resolve.

## Consequences

- Anyone can use the demo as an oracle to search for attacks that slip past the detector.
  The model will be published with the release anyway, so this changes when such searches
  become possible, not whether; the known weak spots are listed in the model card and, in short,
  on the About page.
- Making the repository public cannot be undone in practice: forks and caches keep what was
  published. This is why the history scrub and the sweep come first.
- Strangers can open issues and send security reports; `SECURITY.md` says how to report
  privately, and reports of attacks that get past the detector are welcome.
- The demo is one small machine: a burst of visitors gets "busy" or "rate limited" answers
  rather than slow ones.
- The VM stays within Oracle's Always Free limits; a compartment quota caps compute at the
  free shape and a $1 budget alert is in place.
