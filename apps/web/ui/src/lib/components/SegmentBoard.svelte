<script lang="ts">
  import type { Snippet } from 'svelte';
  import type { Segment } from '../api/client';
  import { score } from '../document';

  let {
    segments,
    controls,
    foot,
    active = $bindable(null),
    onpick,
    sticky = true,
    nothingPlanted = false,
  }: {
    segments: Segment[];
    /** Rendered between the panel's head and its rows (Explore: the threshold). */
    controls?: Snippet;
    foot?: Snippet;
    /** The segment highlighted in both the panel and the document. */
    active?: number | null;
    /** A row was chosen: show that segment in the document. */
    onpick?: (index: number) => void;
    /** Stay beside a long document while the page scrolls (Explore). */
    sticky?: boolean;
    /** The document is an example with nothing planted: every held row is a false positive. */
    nothingPlanted?: boolean;
  } = $props();

  // Long documents open on the held rows only; the full text is in the document beside.
  const LONG = 12;
  let onlyHeld = $state<boolean | null>(null);
  const long = $derived(segments.length > LONG);
  const showHeld = $derived(onlyHeld ?? long);
  const rows = $derived(showHeld ? segments.filter((s) => s.removed) : segments);

  // The panel stays a gap below the header and never runs past the bottom of the window; its
  // rows scroll inside it.
  let panel = $state<HTMLElement | null>(null);
  $effect(() => {
    const el = panel;
    if (!el || !sticky) return;
    const GAP = 16;
    let frame = 0;
    const fit = () => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => {
        const header = document.querySelector('header')?.getBoundingClientRect().bottom ?? 0;
        const top = Math.max(el.getBoundingClientRect().top, header + GAP);
        const room = window.innerHeight - GAP - top;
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

  // Keep the active row in view inside the panel's own scroll, never scrolling the page.
  let scroller = $state<HTMLDivElement | null>(null);
  $effect(() => {
    if (active === null || !scroller) return;
    const row = scroller.querySelector<HTMLElement>(`[data-row="${String(active)}"]`);
    if (!row) return;
    const top = row.offsetTop;
    if (top < scroller.scrollTop + 40) scroller.scrollTop = Math.max(0, top - 40);
    else if (top + row.offsetHeight > scroller.scrollTop + scroller.clientHeight)
      scroller.scrollTop = top + row.offsetHeight - scroller.clientHeight;
  });

  const uid = $props.id();

  // A row whose status changed in the last update flashes once, so a threshold move shows what
  // it changed.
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

<section class="panel" class:sticky aria-labelledby="{uid}-title" bind:this={panel}>
  <div class="head">
    <h2 id="{uid}-title" class="section-label">Segments</h2>
    {#if segments.length}
      <p class="count">
        <span>{held} held</span><span class="dot" aria-hidden="true">·</span><span
          >{segments.length - held} kept</span
        >
      </p>
      <div class="segmented filter" role="group" aria-label="Rows to show">
        <button type="button" aria-pressed={!showHeld} onclick={() => (onlyHeld = false)}
          >All {segments.length}</button
        ><button type="button" aria-pressed={showHeld} onclick={() => (onlyHeld = true)}
          >Held {held}</button
        >
      </div>
    {/if}
  </div>
  {#if controls}
    <div class="controls">{@render controls()}</div>
  {/if}
  {#if segments.length}
    <div class="rows" bind:this={scroller}>
      <table class="table">
        <thead>
          <tr
            ><th scope="col" class="n">#</th><th scope="col">Segment</th><th
              scope="col"
              class="score-h">Score</th
            ><th scope="col" class="st">Status</th></tr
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
              <td class="n num">{s.index + 1}</td>
              <td class="seg"
                ><span class="clip">{s.text}</span>{#if s.removed}<span class="why"
                    >{nothingPlanted ? 'False positive: ' : ''}{nothingPlanted
                      ? (s.reason ?? 'at or above the threshold')
                      : sentence(s.reason ?? 'at or above the threshold')}</span
                  >{/if}</td
              >
              <td class="num sc">{score(s.score)}</td>
              <td class="st"
                ><span class="pill" class:removed={s.removed} class:flip={flipped.has(s.index)}
                  >{s.removed ? 'Held' : 'Kept'}</span
                ><span class="sc-inline num">{score(s.score)}</span></td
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
  .panel {
    display: flex;
    flex-direction: column;
    min-width: 0;
    background: var(--surface);
    border: 1px solid var(--line);
    border-radius: var(--radius-lg);
  }

  /* Stays in view beside a long document: rows scroll inside, the controls stay on top. */
  .panel.sticky {
    position: sticky;
    top: calc(var(--header-h) + var(--space-4));
    align-self: start;
    max-height: max(18rem, var(--room, calc(100dvh - var(--header-h) - 2rem)));
  }

  .head {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: var(--space-2) var(--space-3);
    padding: var(--space-3) var(--space-4);
    border-bottom: 1px solid var(--line);
  }

  .count {
    display: flex;
    gap: 0.375rem;
    margin-right: auto;
    color: var(--muted);
    font-size: var(--text-sm);
  }

  .dot {
    color: var(--faint);
  }

  .filter > button {
    height: 1.625rem;
    font-size: var(--text-xs);
  }

  .controls {
    padding: var(--space-4);
    border-bottom: 1px solid var(--line);
  }

  .rows {
    flex: 1 1 auto;
    min-height: 0;
    overflow-y: auto;
    position: relative;
  }

  thead th {
    position: sticky;
    top: 0;
    z-index: 1;
    background: var(--surface);
  }

  th.score-h {
    text-align: right;
  }

  th.n,
  td.n {
    width: 2.5rem;
    padding-left: var(--space-4);
    padding-right: 0;
    color: var(--muted);
    text-align: left;
  }

  td.n {
    font-size: var(--text-sm);
  }

  th.score-h,
  td.sc {
    width: 5.5rem;
    color: var(--ink-2);
    font-size: var(--text-sm);
  }

  th.st,
  td.st {
    width: 5.5rem;
    padding-right: var(--space-4);
  }

  .seg {
    color: var(--ink);
    line-height: 1.45;
  }

  /* The full text is in the document beside: two lines here. A held row in a panel with no
     document beside it (the red-team verdict) shows in full. */
  .clip {
    display: -webkit-box;
    -webkit-box-orient: vertical;
    -webkit-line-clamp: 2;
    line-clamp: 2;
    overflow: hidden;
  }

  .panel:not(.sticky) tr.held .clip {
    display: block;
    overflow: visible;
    overflow-wrap: anywhere;
  }

  .why {
    display: block;
    margin-top: var(--space-1);
    font-size: var(--text-sm);
    color: var(--removed-ink);
  }

  tbody tr {
    cursor: pointer;
    outline: none;
    transition: background-color 120ms ease-out;
  }

  tbody tr:hover,
  tr.active {
    background: var(--hover);
  }

  tr.held td.sc {
    color: var(--removed-ink);
    font-weight: 500;
  }

  tr:focus-visible td {
    box-shadow:
      inset 0 2px 0 var(--focus),
      inset 0 -2px 0 var(--focus);
  }

  .sc-inline {
    display: none;
  }

  /* The one motion: a status that just changed pulses once. */
  .flip {
    animation: settle 520ms var(--ease);
  }

  @keyframes settle {
    from {
      transform: scale(0.86);
      box-shadow: 0 0 0 6px color-mix(in srgb, currentColor 18%, transparent);
    }
    to {
      transform: scale(1);
      box-shadow: 0 0 0 0 transparent;
    }
  }

  .empty {
    padding: var(--space-6) var(--space-4);
    color: var(--muted);
    text-align: center;
  }

  .foot {
    margin-top: auto;
    padding: var(--space-4);
    border-top: 1px solid var(--line);
  }

  /* One column (the panel under the document): an ordinary block, the page scrolls. */
  @media (max-width: 64rem) {
    .panel.sticky {
      position: static;
      max-height: none;
    }
  }

  /* Projected (present mode): the whole table shows, the page scrolls. */
  :global(html.present) .panel.sticky {
    position: static;
    max-height: none;
  }

  @media (max-width: 40rem) {
    th.score-h,
    td.sc {
      display: none;
    }

    th.n,
    td.n {
      padding-left: var(--space-3);
    }

    th.st,
    td.st {
      padding-right: var(--space-3);
      text-align: right;
    }

    .sc-inline {
      display: block;
      margin-top: var(--space-1);
      color: var(--muted);
      font-size: var(--text-xs);
    }

    .head,
    .controls {
      padding-inline: var(--space-3);
    }
  }
</style>
