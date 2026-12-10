# ADR-0041: The web app's look is a plain developer playground

- **Status:** Accepted (2026-12-08)
- **Date:** 2026-12-08
- **Supersedes:** [ADR-0015](0015-web-ui-board.md) (the departures board); the rest of
  [ADR-0013](0013-web-ui.md) stands

## Context

Reviewing the demo with the trained detector running, the owner judged the departures-board
look ugly: a dark board beside a beige page, yellow and red both meaning "removed", half-empty
screens. A new direction round was offered (a UV-lamp concept, a score rail, a saliency figure,
and the category standard); the owner asked for "the best thing out there" with no AI-generated
look. A public demo is read by people who use developer tools daily, so the look they trust is
the one those tools set: quiet, aligned, colour only where it means something.

The board also hid a real usability problem: the trained detector's thresholds sit near 0.001,
so a linear 0 to 1 slider and two-decimal scores showed every threshold as "0.00".

## Decision

1. **The category standard, done properly.** White work panels on a cool neutral ground, ink
   text and primary buttons, 1px hairlines, no drop shadows on panels, no gradients, glass,
   kickers, stat tiles or emoji. Tokens, layouts and rules are in
   [the brief](../design/brief.md).
2. **Colour has one meaning each.** Red: held text and Held pills. Amber: a document's own
   instruction that a baseline removed (Compare). Green: the brand mark, focus and the running
   model. Kept is neutral.
3. **Thresholds on a log scale.** The slider runs from 0.0001 to 1 on log10, with ticks at the
   operating points; scores under 0.01 show two significant digits ("0.0014"), under 0.0001 as
   "<0.0001". The API and the operating points are unchanged.
4. **Fonts.** Geist Sans for everything and Geist Mono for numbers and code, both OFL and
   self-hosted. Atkinson Hyperlegible Next and Martian Mono are no longer shipped.
5. **Status words.** Held and Kept as pills (the same words as before, in sentence case).

## Consequences

- No API, routing or red-team behavior changed; only the frontend's look, the score format, the
  slider scale and their tests.
- `docs/design/screens/` is refreshed from the new screens.
- The quality bar stays: WCAG AA, keyboard use, axe in the end-to-end suite, and no requests to
  other hosts.
