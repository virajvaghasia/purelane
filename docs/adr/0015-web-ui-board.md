# ADR-0015: The web app's look is a departures board

- **Status:** Superseded by [ADR-0041](0041-web-ui-playground.md) (2026-12-08)
- **Date:** 2026-10-08
- **Supersedes:** item 5 of [ADR-0013](0013-web-ui.md) (the "lanes" look); the rest of 0013 stands

## Context

ADR-0013 fixed the web app's look as a paper document with a "held lane" beside it. Testing the
built app, the owner judged it generic and hard to read at a glance. Three working mockups of
the Explore screen, each a different direction and each running on the real example and its
real scores, were compared: race lanes, a research-paper saliency figure, and a departures
board.

## Decision

1. **The board.** Each segment is a row with its number, text, score and status (KEPT or HELD).
   A row whose status changes turns over once, like a flip on a departures board. The document
   stays beside it as prose, held text struck through. The tokens, layouts and rules are in
   [the brief](../design/brief.md).
2. **The same world on every screen.** Compare shows a scoreboard strip and the document twice,
   as Purelane and the baseline pass it on (amended Oct 8: a two-verdict table read poorly); Red team shows the goal as a ticket and the verdict as a board;
   Results are boards of figures; About is a reading page.
3. **Long documents are first-class.** The board stays beside the document within the window,
   opens on the held rows for documents over 12 segments, and is linked to the document (point,
   click, `j` / `k`).
4. **Fonts.** Atkinson Hyperlegible Next for prose and interface; Martian Mono (OFL) for the
   board's figures and status words. Literata is no longer shipped.

## Consequences

- No API, routing or red-team behavior changed; only the frontend's look and its tests.
- `docs/design/screens/` is refreshed from the new screens.
- The quality bar stays: WCAG AA, keyboard use, axe in the end-to-end suite, and no requests to
  other hosts.
