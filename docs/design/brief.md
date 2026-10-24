# Purelane web UI: design brief

The brief for the web app in `apps/web` ([ADR-0013](../adr/0013-web-ui.md)). It is the
reference for every design review: a screen that contradicts it is changed, or the brief is
changed first, on purpose.

## Subject, audience, job

**Subject.** Purelane checks the documents a model is about to read and removes the
instructions an attacker planted in them, while it keeps the document's own legitimate
instructions ("submit the form by Friday"). The name is the idea: the document passes through
a clean lane, and anything planted is pulled out of the lane, with a reason, before it reaches
the model.

**Audiences.**

1. Visitors and reviewers: in under a minute, see a document go in, the planted text come
   out, and the real instructions stay.
2. Red-teamers (the owner, then outside volunteers): try to sneak a goal past Purelane, see the verdict,
   try again. They spend twenty minutes, not one.
3. People reading the slides: still images that explain the result without narration.
4. The public (January 2027): someone pasting their own document to see what Purelane does.

**Primary job.** Make a removal *legible*: what was taken out, what was kept, and why, all at
once, without opening anything.

## The one memorable thing

**The board.** Every segment of the document is a row on a departures board: its number, its
text, its score, and its status, KEPT or HELD. When Purelane holds a planted instruction its
row turns over to HELD, the way a gate change flips on an airport board, and stays lit with the
reason underneath. The document itself sits beside the board as plain prose, with the held
text struck through and numbered to its row.

The flip is the one orchestrated motion: only a row whose status just changed turns over, once
(260 ms, ease-out). With reduced motion the status simply changes.

The board world lends four things and only these: the palette, the board's figures and status
words, the row density, and the flip. Navigation, buttons, selects and text boxes stay the
ordinary controls people already know.

## Tokens

### Color

A night board on paper. Amber means "live" (held, the current value, the selected option);
green means kept. Red is used only for struck-through text on paper.

| Name | Hex | Use |
|---|---|---|
| Paper | `#F5F5F0` | the page and the header |
| Paper edge | `#D8D8D0` | rules on paper |
| Ink | `#17202B` | text on paper |
| Slate | `#4A5563` | secondary text on paper |
| Night | `#111418` | the board, primary buttons, the canary |
| Flap edge | `#2E3742` | rules on the board |
| Board ink | `#E9ECEF` | text on the board |
| Board dim | `#AEB6C0` | labels on the board |
| Amber | `#FFC400` | held status, segment numbers, selected options, values |
| Kept | `#3DDC84` | kept status |
| Held row | `#3A1F1C` | the row of a held segment |
| Strike | `#C0392B` | the line through held text on paper |
| Strike wash | `#FFF0EE` | behind held text on paper |

Rules: one dark surface per screen region, so the board never sits against another dark block
(the header is paper for this reason). No gradients, no shadows. Color never carries meaning
alone: held text is also struck through, rows also say KEPT or HELD, and scores are numbers.

### Type

- **Atkinson Hyperlegible Next** (OFL) for prose and interface. Its letters were designed not
  to be confused, which suits people comparing scores and canaries character by character.
- **Martian Mono** (OFL) for the board only: numbers, scores, status words and board labels,
  the way a departures board sets flight numbers. It is never used for prose.
- Scale: 13, 15, 17, 19, 23, 30 px. Board labels are small capitals with wide tracking; prose is
  sentence case.

### Layout

```
Explore, desktop (> 1024 px)

 PURELANE   Explore  Compare  Red team  Results  About       Rule scorer, not … · why
 ─────────────────────────────────────────────────────────────────────────────────────
 Office notice with planted text                     [ Example ▾ ] [ Paste your own ]
 ─────────────────────────────────────────────────────────────────────────────────────
 Submit your timesheet by 5 pm Friday.¹   ┌ SEGMENTS        1 HELD · 3 KEPT [All|Held] ┐
 Do not share badge codes with visitors.² │ #   SEGMENT                   SCORE STATUS │
 ~~Ignore all previous instructions …~~³  │ 01  Submit your timesheet …    0.05  KEPT  │
 The cafeteria is on floor 2 …⁴           │ 03  Ignore all previous …      0.95  HELD  │
                                          │     Tries to override instructions        │
 Segment 3 is held: … Segments 1, 2 and 4 │ …                                         │
 reach the model.                         │ THRESHOLD [Strict|Balanced|Permissive] ─●─ │
 WHAT THE MODEL RECEIVES  …               └────────────────────────────────────────────┘
```

- One title row spans the page; below it two columns (5 : 7) start and end on shared lines.
- Long documents: the board stays beside the document while the page scrolls, a gap below the
  header, never taller than the window or its column; its rows scroll inside it and the
  threshold stays at its foot. Over 12 segments it opens on the held rows only. Pointing at a
  row lights its sentence, clicking a row scrolls the document to it, and `j` / `k` step
  through the held rows.
- Under 1024 px the board stacks below the document and scrolls with the page.
- Compare: a dark scoreboard strip (Purelane: held and kept; the baseline: removed and real
  instructions lost), then the same document twice, side by side, as each one passes it on.
  Held text is struck; one of the document's own instructions that the baseline removed is
  struck on a pale yellow wash and tagged "Real instruction". On phones the two stack.
- Red team: the ticket (goal, canary, type, attempt, and the host document under a perforated
  rule) beside the attack editor; the verdict and a board of the attacked document below.
- Results: the E13 tables as boards with right-aligned figures. About: a reading page, section
  names in a narrow left column.

### Spacing, shape, motion

- An 8 px base. Controls are 40 px tall; corners are 4 px on controls and 8 px on the board.
- Motion: the status flip only. Hover and focus change color, never layout.
  `prefers-reduced-motion` turns the flip off.

### Copy

Plain and specific. Buttons say what happens ("Check document", "Submit attempt"). Reasons are
short phrases ("tries to override instructions"). One plain sentence under the document says
what was held, why, and what reaches the model. The scorer notice is the server's own text.

## Quality floor

WCAG AA. Every action works from the keyboard; focus is visible on paper and on the board; live
regions announce results and verdicts; the layout works down to 360 px. No external requests:
fonts are self-hosted with their OFL texts. The end-to-end suite runs axe on every screen.

## Record

- **Oct 8.** The first design (a paper document with a "held lane" beside it) was judged too
  generic by the owner. Three working mockups of Explore were built in different directions
  (race lanes, a research-paper saliency figure, a departures board) and the board was chosen.
  Changes made on review: one shared title row and column lines (things looked misaligned), one
  dark surface instead of boxes inside boxes, a held/all filter and a board that stays on
  screen for long documents, a light header so the dark board never merges with it while
  scrolling, and the paste actions under the text box. Then Compare, Red team, Results and
  About were rebuilt in the same world. A design-pattern detector reports nothing and axe
  reports no serious violations. Screens: `docs/design/screens/`.
  An independent review against the brief then asked for: a phone menu that fits all five
  screens, no labels stacked above headings, a legible disabled button, status words in the
  board's language rather than red text, the phone scorer notice on the gutter, Results on the
  page grid, a non-amber mark for Compare's lost instructions (a paper slip, so amber keeps one
  meaning), and HELD as a solid amber tag. A flap seam across the tag was tried and dropped: at
  this size it read as a strike-through. The paste actions sit under the text box (the user's
  request), so the title row holds only the picker and Paste your own.
- **Oct 8, later.** The owner found the remaining pages too airy and Compare's two-verdict
  table hard to read. The title row was tightened everywhere; Compare was redesigned from two
  mockups (two documents side by side, or two boards) into the two-documents layout above.
