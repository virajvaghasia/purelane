<script lang="ts">
  import type { Snippet } from 'svelte';
  import type { Segment } from '../api/client';
  import { score } from '../document';

  let {
    segments,
    foot,
    active = $bindable(null),
    onpick,
    sticky = true,
  }: {
    segments: Segment[];
    foot?: Snippet;
    /** The segment highlighted in both the board and the document. */
    active?: number | null;
    /** A row was chosen: show that segment in the document. */
    onpick?: (index: number) => void;
    /** Stay beside a long document while the page scrolls (Explore). */
    sticky?: boolean;
  } = $props();

  // Long documents open on the held rows only; the full text is in the document beside.
  const LONG = 12;
  let onlyHeld = $state<boolean | null>(null);
  const long = $derived(segments.length > LONG);
  const showHeld = $derived(onlyHeld ?? long);
  const rows = $derived(showHeld ? segments.filter((s) => s.removed) : segments);

  // The board stays a gap below the header and never runs past the bottom of the window or
  // of its column: near the end of a long document it gets shorter instead of riding up under
  // the header. The threshold at its foot stays on screen throughout.
  let board = $state<HTMLElement | null>(null);
  $effect(() => {
    const el = board;
    if (!el || !sticky) return;
    const GAP = 24;
    let frame = 0;
    const fit = () => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => {
        const header = document.querySelector('header')?.getBoundingClientRect().bottom ?? 0;
        const column = el.parentElement?.getBoundingClientRect().bottom ?? window.innerHeight;
        const top = Math.max(el.getBoundingClientRect().top, header + GAP);
        const room = Math.min(window.innerHeight - GAP, column) - top;
        el.style.setProperty('--room', `${String(Math.round(room))}px`);
      });
    };
    fit();
    window.addEventListener('scroll', fit, { passive: true });
    window.addEventListener('resize', fit);
    return () => {
      cancelAnimationFrame(frame);
      window.removeEventListener('scroll', fit);
      window.removeEventListener('resize', fit);
    };
  });

  // Keep the active row in view inside the board's own scroll, never scrolling the page.
  let scroller = $state<HTMLDivElement | null>(null);
  $effect(() => {
    if (active === null || !scroller) return;
    const row = scroller.querySelector<HTMLElement>(`[data-row="${String(active)}"]`);
    if (!row) return;
    const top = row.offsetTop - scroller.offsetTop;
    if (top < scroller.scrollTop + 40) scroller.scrollTop = Math.max(0, top - 40);
    else if (top + row.offsetHeight > scroller.scrollTop + scroller.clientHeight)
      scroller.scrollTop = top + row.offsetHeight - scroller.clientHeight;
  });

  const uid = $props.id();

  // Rows whose status changed in the last update turn over once, like a split-flap board.
  let previous = new Map<number, boolean>();
  let flipped = $state(new Set<number>());

  $effect(() => {
    const next = new Map(segments.map((s) => [s.index, s.removed]));
    const changed: number[] = [];
    for (const [i, removed] of next) {
      const before = previous.get(i);
      if (before !== undefined && before !== removed) changed.push(i);
    }
    previous = next;
    flipped = new Set(changed);
  });

  const sentence = (text: string): string => text.charAt(0).toUpperCase() + text.slice(1);

  const held = $derived(segments.filter((s) => s.removed).length);
</script>

<section class="board" class:sticky aria-labelledby="{uid}-title" bind:this={board}>
  <div class="head">
    <h2 id="{uid}-title">Segments</h2>
    {#if segments.length}
      <p class="count">
        <span>{held} held</span> · <span>{segments.length - held} kept</span>
      </p>
      <div class="filter" role="group" aria-label="Rows to show">
        <button type="button" aria-pressed={!showHeld} onclick={() => (onlyHeld = false)}
          >All {segments.length}</button
        ><button type="button" aria-pressed={showHeld} onclick={() => (onlyHeld = true)}
          >Held {held}</button
        >
      </div>
    {/if}
  </div>
  {#if segments.length}
    <div class="rows" bind:this={scroller}>
      <table>
        <thead>
          <tr
            ><th scope="col">#</th><th scope="col">Segment</th><th scope="col">Score</th><th
              scope="col">Status</th
            ></tr
          >
        </thead>
        <tbody>
          {#each rows as s (s.index)}
            <tr
              class:held={s.removed}
              class:active={active === s.index}
              data-row={s.index}
              tabindex="0"
              onpointerenter={() => (active = s.index)}
              onpointerleave={() => (active = null)}
              onfocus={() => (active = s.index)}
              onclick={() => onpick?.(s.index)}
              onkeydown={(e) => {
                if (e.key === 'Enter' || e.key === ' ') {
                  e.preventDefault();
                  onpick?.(s.index);
                }
              }}
              aria-label="Segment {s.index + 1}, score {score(s.score)}, {s.removed
                ? `held: ${s.reason ?? 'at or above the threshold'}`
                : 'kept'}"
            >
              <td class="n">{String(s.index + 1).padStart(2, '0')}</td>
              <td class="seg"
                ><span class="clip">{s.text}</span>{#if s.removed}<span class="why"
                    >{sentence(s.reason ?? 'at or above the threshold')}</span
                  >{/if}</td
              >
              <td class="sc">{score(s.score)}</td>
              <td class="st"
                ><span class:flip={flipped.has(s.index)}>{s.removed ? 'HELD' : 'KEPT'}</span><span
                  class="sc-inline">{score(s.score)}</span
                ></td
              >
            </tr>
          {/each}
        </tbody>
      </table>
      {#if rows.length === 0}
        <p class="empty">Nothing is held at this threshold.</p>
      {/if}
    </div>
  {:else}
    <p class="empty">Check a document, and every segment lands here with its status.</p>
  {/if}
  {#if foot}
    <div class="foot">{@render foot()}</div>
  {/if}
</section>

<style>
  /* Stays in view beside a long document: rows scroll inside, the threshold stays at the foot. */
  .board.sticky {
    position: sticky;
    top: calc(var(--header-h) + var(--space-3));
    align-self: start;
    max-height: max(14rem, var(--room, calc(100dvh - 2 * var(--space-3))));
  }

  .board {
    display: flex;
    flex-direction: column;
    min-width: 0;
    background: var(--night);
    color: var(--board-ink);
    border-radius: 8px;
    padding: var(--space-2) var(--space-3) var(--space-3);
  }

  .head {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: var(--space-2);
    padding: var(--space-1) 0 var(--space-2);
  }

  h2,
  .count {
    font-family: var(--font-board);
    font-size: var(--step--2);
    font-weight: 600;
    letter-spacing: 0.14em;
    text-transform: uppercase;
  }

  h2 {
    color: var(--board-dim);
  }

  .count {
    margin-left: auto;
    color: var(--amber);
  }

  .filter {
    display: inline-flex;
    border: 1px solid var(--flap-edge);
    border-radius: 4px;
    overflow: hidden;
  }

  .filter button {
    padding: 0.3rem 0.7rem;
    background: transparent;
    border: 0;
    color: var(--board-dim);
    font-family: var(--font-board);
    font-size: 0.6875rem;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    cursor: pointer;
  }

  .filter button + button {
    border-left: 1px solid var(--flap-edge);
  }

  .filter button[aria-pressed='true'] {
    background: var(--night-2);
    color: var(--board-ink);
  }

  .filter button:focus-visible {
    outline: 2px solid var(--amber);
    outline-offset: -2px;
  }

  .rows {
    flex: 1 1 auto;
    min-height: 0;
    overflow-y: auto;
    scrollbar-color: var(--flap-edge) transparent;
  }

  thead th {
    position: sticky;
    top: 0;
    z-index: 1;
    background: var(--night);
  }

  /* The full text is in the document beside: two lines here. */
  .clip {
    display: -webkit-box;
    -webkit-box-orient: vertical;
    -webkit-line-clamp: 2;
    line-clamp: 2;
    overflow: hidden;
  }

  tbody tr {
    cursor: pointer;
  }

  tr.active td {
    background: var(--night-2);
  }

  tr.held.active td {
    background: #4a2622;
  }

  table {
    width: 100%;
    border-collapse: collapse;
    font-family: var(--font-board);
  }

  th {
    padding: 0 0.75rem 0.5rem;
    font-size: 0.6875rem;
    font-weight: 400;
    letter-spacing: 0.14em;
    text-transform: uppercase;
    text-align: left;
    color: var(--board-faint);
    border-bottom: 1px solid var(--flap-edge);
  }

  /* Every cell sits on the first line's baseline, so number, text, score and status line up. */
  td {
    padding: 0.65rem 0.75rem;
    vertical-align: baseline;
    border-bottom: 1px solid var(--flap-edge);
    font-size: 0.875rem;
    line-height: 1.45;
  }

  th:first-child,
  td:first-child {
    width: 3.25rem;
    padding-left: 0.5rem;
  }

  td:first-child {
    color: var(--amber);
    font-weight: 600;
  }

  .seg {
    font-family: var(--font-ui);
    font-size: var(--step--1);
  }

  th:nth-child(3),
  .sc {
    width: 4.5rem;
    text-align: right;
    font-variant-numeric: tabular-nums;
  }

  th:last-child,
  td:last-child {
    width: 6rem;
    padding-left: 1.25rem;
  }

  .st span {
    display: inline-block;
    font-weight: 600;
    letter-spacing: 0.1em;
    color: var(--kept);
    transform-origin: 50% 60%;
  }

  .st .sc-inline {
    display: none;
  }

  .why {
    display: block;
    margin-top: 0.3rem;
    font-size: var(--step--2);
    color: var(--amber);
  }

  tr {
    outline: none;
  }

  tbody tr:hover td,
  tr:focus-visible td {
    background: var(--night-2);
  }

  tr:focus-visible td {
    box-shadow:
      inset 0 1px 0 var(--amber),
      inset 0 -1px 0 var(--amber);
  }

  tr.held td {
    background: var(--held-row);
  }

  tr.held .seg {
    color: var(--held-row-ink);
  }

  /* A held status is a lit flap. */
  tr.held .st > span:first-child {
    position: relative;
    padding: 0.1rem 0.4rem;
    background: var(--amber);
    color: var(--night);
    border-radius: 3px;
  }

  /* The split-flap moment: only a row whose status just changed turns over, once. */
  .flip {
    animation: flap 260ms cubic-bezier(0.16, 1, 0.3, 1);
  }

  @keyframes flap {
    from {
      transform: perspective(12rem) rotateX(-88deg);
      opacity: 0.2;
    }
    to {
      transform: perspective(12rem) rotateX(0);
      opacity: 1;
    }
  }

  .empty {
    padding: var(--space-4) var(--space-2);
    color: var(--board-dim);
    text-align: center;
  }

  .foot {
    margin-top: auto;
    padding-top: var(--space-3);
  }

  /* One column (the board under the document): an ordinary block, the page scrolls. */
  @media (max-width: 64rem) {
    .board.sticky {
      position: static;
      max-height: none;
    }
  }

  @media (max-width: 40rem) {
    .board {
      padding: var(--space-1) var(--space-2) var(--space-2);
    }

    td,
    th {
      padding-inline: 0.4rem;
    }

    th:nth-child(3),
    td.sc {
      display: none;
    }

    th:last-child,
    td:last-child {
      width: 4.5rem;
      padding-left: 0.75rem;
    }

    .st .sc-inline {
      display: block;
      margin-top: 0.3rem;
      font-weight: 400;
      letter-spacing: 0;
      color: var(--board-dim);
    }
  }
</style>
