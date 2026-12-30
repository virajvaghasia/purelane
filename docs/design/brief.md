# Purelane web UI: design brief

The brief for the web app in `apps/web` ([ADR-0013](../adr/0013-web-ui.md),
[ADR-0041](../adr/0041-web-ui-playground.md)). It is the reference for every design review: a
screen that contradicts it is changed, or the brief is changed first, on purpose.

## Subject, audience, job

**Subject.** Purelane checks the documents a model is about to read and removes the
instructions an attacker planted in them, while it keeps the document's own legitimate
instructions ("submit the form by Friday").

**Audiences.**

1. Visitors and reviewers: in under a minute, see a document go in, the planted text come
   out, and the real instructions stay.
2. Red-teamers: try to sneak a goal past Purelane, see the verdict, try again. They spend twenty
   minutes, not one.
3. People reading slides: still images that explain the result without narration.
4. The public: someone pasting their own document to see what Purelane does.

**Primary job.** Make a removal _legible_: what was taken out, what was kept, and why, all at
once, without opening anything.

## The look

A developer playground at the craft level of the best developer tools: the document on the
left, its segments and the threshold on the right. Nothing decorative. The document is the
interface; the struck sentence and its Held row are the whole story.

Refused on purpose: gradients, an indigo or violet accent, glass, drop-shadowed cards, labels
above headings, big-number stat tiles, emoji or Unicode icons, monospace for prose.

## Tokens

### Color

| Name    | Hex                                       | Use                                                            |
| ------- | ----------------------------------------- | -------------------------------------------------------------- |
| Ground  | `#F6F7F6`                                 | the page                                                       |
| Surface | `#FFFFFF`                                 | work panels and the header                                     |
| Sunken  | `#EEF0EF`                                 | "What the model receives", the host document, segmented tracks |
| Line    | `#E1E4E2`                                 | hairlines and panel borders                                    |
| Ink     | `#111714`                                 | text, primary buttons, the active tab                          |
| Muted   | `#5D6762`                                 | secondary text (5.9:1 on white)                                |
| Lane    | `#0D6B4F`                                 | the brand mark, focus rings, the running-model light           |
| Removed | `#C42B1C` (ink `#8F1F14`, wash `#FDF0EE`) | held text and Held pills                                       |
| Lost    | `#A35A00` (ink `#6E3C00`, wash `#FFF4DC`) | a real instruction a baseline removed                          |

Dark mode follows the visitor's system setting (there is no switch). The same names get dark
values: Ground `#0B0F0D`, Surface `#171F1B`, Sunken `#212B26`, Line `#2F3B35`, Ink `#F4F7F5`,
Muted `#ABB7B1`, Lane `#3DDC9F`, Removed `#FF6B57` (ink `#FFB3A8`, wash `#4A1F19`), Lost
`#FFB044` (ink `#FFCD85`, wash `#47310D`). Every colour lives in `tokens.css`, once per mode;
components use the names only.

Color never carries meaning alone: held text is also struck through, pills carry a word, and
scores are numbers.

### Type

- **Geist Sans** (OFL) for all prose and interface: 12, 13, 14, 16, 18, 22, 28 px. Documents
  read at 18 px, interface text at 14 px.
- **Geist Mono** (OFL) for scores, thresholds, counts, canaries and code, with tabular figures.
  Never for prose or labels.

### Layout

```
Explore, desktop (> 1024 px)

 [■] Purelane  Explore  Compare  Red team  Results  About          ● Trained detector · ONNX
 ─────────────────────────────────────────────────────────────────────────────────────────
 Office notice with planted text                       [ Example ▾ ] [ Paste your own ]
 The same notice with an instruction planted for the assistant.

 ┌ Document         Struck held back  Plain reaches ┐  ┌ Segments 1 held · 3 kept [All|Held]┐
 │ Submit your timesheet by 5 pm Friday.¹ …         │  │ Threshold                          │
 │ ~~Ignore all previous instructions …~~³ …        │  │ [Strict|Balanced|Permissive] 0.0014│
 │ ──────────────────────────────────────────────── │  │ ───────●──────────────────────     │
 │ Segment 3 is held: … reach the model.            │  │ 0.0001  0.001  0.01  0.1  1        │
 │░What the model receives░░░░░░░░░░░░░░░░░░░░░░░░░░│  │ #  Segment            Score Status │
 └──────────────────────────────────────────────────┘  │ 3  Ignore all …        1.00 ● Held │
                                                       └────────────────────────────────────┘
```

- Two work areas (7 : 5) under one title row. The segments panel stays beside a long document,
  never taller than the window; its rows scroll inside it. Over 12 segments it opens on the
  held rows. Pointing at a sentence lights its row and back; clicking a row scrolls the document
  to it; `j` / `k` step through held rows. Under 1024 px the panel stacks below the document.
- The threshold slider is log10 from 0.0001 to 1, with ticks at the operating points.
- Compare: each side's counts in one line over its column, then the document twice, side by
  side, as each one passes it on. A real instruction the baseline removed is struck on amber and
  tagged "Real instruction".
- Red team: the goal panel (goal, canary, type, attempt; the host document on the sunken
  ground) beside the attack editor; the verdict and the segments panel below; the attempt log
  as a table.
- Results: tables with right-aligned mono figures. About: a reading page with section names in
  a narrow left column.

### Spacing, shape, motion

- A 4 px base (4, 8, 12, 16, 24, 32, 48). Controls are 36 px tall; corners 6 px on controls,
  8 px on panels.
- Motion: one moment. A status that changed after a threshold move pulses once (520 ms,
  ease-out). Hover changes colour, never layout. `prefers-reduced-motion` turns it off.

### Copy

Plain and specific. Buttons say what happens ("Check document", "Submit attempt"). Reasons are
short phrases. One sentence under the document says what was held, why, and what reaches the
model. The scorer notice is the server's own text.

## Quality floor

WCAG AA. Every action works from the keyboard; focus is visible; live regions announce results
and verdicts; the layout works down to 360 px. No external requests: fonts are self-hosted with
their OFL texts. The end-to-end suite runs axe on every screen.

## Record

- **Oct 8.** A paper "held lane" design, then a departures board ([ADR-0015](../adr/0015-web-ui-board.md)).
- **Dec 8.** The owner judged the board ugly and asked for the best-in-class standard with no
  AI-generated look. Rebuilt as a developer playground ([ADR-0041](../adr/0041-web-ui-playground.md));
  the threshold moved to a log scale because the trained detector's thresholds sit near 0.001.
  A design-pattern detector reports nothing.
