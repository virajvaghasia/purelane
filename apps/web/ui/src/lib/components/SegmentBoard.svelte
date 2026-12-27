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
    threshold = null,
    fill = false,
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
    /** The line the rows were judged against; draws it on each row's meter. */
    threshold?: number | null;
    /** Fill the height it is given (Explore's one-screen layout); the rows scroll inside. */
    fill?: boolean;
  } = $props();

  // Each row's bar is drawn against the removal line, which sits at the middle: a removed
  // segment always fills past it, a kept one never reaches it. Two decades either side of the
  // line span the bar (log scale); without a line, the bar runs 0.0001 to 1.
  const at = (v: number): number => {
    const x = Math.log10(Math.max(v, 1e-6));
    const pos = threshold !== null ? 0.5 + (x - Math.log10(threshold)) / 4 : (x + 4) / 4;
    return Math.min(1, Math.max(0.04, pos));
  };
  type Risk = 'high' | 'near' | 'low';
  // Removed is high; kept at half the line or more is a close call.
  const risk = (s: Segment): Risk =>
    s.removed ? 'high' : threshold !== null && s.score >= threshold / 2 ? 'near' : 'low';

  // Long documents open on the held rows only; the full text is in the document beside.
  const LONG = 12;
  let onlyHeld = $state<boolean | null>(null);
  const long = $derived(segments.length > LONG);
  const showHeld = $derived(onlyHeld ?? long);
  // Only a long document pins the panel beside it (rows scroll inside); a short one shows the
  // whole panel at its own height.
  const pinned = $derived(sticky && long && !fill);
  const rows = $derived(showHeld ? segments.filter((s) => s.removed) : segments);

  // The panel stays a gap below the header and never runs past the bottom of the window; its
  // rows scroll inside it.
  let panel = $state<HTMLElement | null>(null);
  $effect(() => {
    const el = panel;
    if (!el || !pinned) return;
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

{#snippet meter(s: Segment)}
  {@const r = risk(s)}
  <span
    class="meter {r}"
    title="Score {score(s.score)}{threshold !== null ? ` · removed from ${score(threshold)}` : ''}"
  >
    <span class="bar" aria-hidden="true"
      ><span class="fill" style:width="{at(s.score) * 100}%"></span>{#if threshold !== null}<span
          class="mark"
        ></span>{/if}</span
    >
  </span>
{/snippet}

<section
  class="panel"
  class:sticky={pinned}
  class:fit={fill}
  aria-labelledby="{uid}-title"
  bind:this={panel}
>
  <div class="head">
    <div class="title">
      {#if segments.length}
        <h2 id="{uid}-title" class="verdict" class:clean={held === 0} aria-live="polite">
          {#if held === 0}Nothing removed{:else}{held} of {segments.length} segments removed{/if}
        </h2>
        <p class="count">
          {segments.length - held === segments.length
            ? 'Every segment reaches the model.'
            : `${String(segments.length - held)} kept, and only those reach the model.`}
        </p>
      {:else}
        <h2 id="{uid}-title" class="verdict empty-title">Segments</h2>
      {/if}
    </div>
    {#if segments.length}
      <div class="segmented filter" role="group" aria-label="Rows to show">
        <button type="button" aria-pressed={!showHeld} onclick={() => (onlyHeld = false)}
          >All {segments.length}</button
        ><button type="button" aria-pressed={showHeld} onclick={() => (onlyHeld = true)}
          >Removed {held}</button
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
              class="score-h">Looks planted</th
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
              aria-label="Segment {s.index + 1}, {s.removed
                ? `removed: ${s.reason ?? 'at or above the threshold'}`
                : risk(s) === 'near'
                  ? 'kept, a close call'
                  : 'kept'} (score {score(s.score)})"
            >
              <td class="n num">{s.index + 1}</td>
              <td class="seg"
                ><span class="clip">{s.text}</span>{#if s.removed}<span class="why"
                    >{nothingPlanted
                      ? 'Removed by mistake'
                      : sentence(s.reason ?? 'at or above the threshold')}</span
                  >{:else if risk(s) === 'near'}<span class="why near"
                    >Close call: just under the line</span
                  >{/if}</td
              >
              <td class="sc">{@render meter(s)}</td>
              <td class="st"
                ><span class="pill" class:removed={s.removed} class:flip={flipped.has(s.index)}
                  >{s.removed ? 'Removed' : 'Kept'}</span
                ><span class="sc-inline">{@render meter(s)}</span></td
              >
            </tr>
          {/each}
        </tbody>
      </table>
      <p class="legend">
        The bar shows how planted a segment looks; the line marks the current setting’s cut-off. At
        or past the line, the segment is removed.
      </p>
      {#if rows.length === 0}
        <p class="empty">Nothing is removed at this setting.</p>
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

  /* One-screen layout: the panel takes the height it is given and only its rows scroll. */
  .panel.fit {
    height: 100%;
    min-height: 0;
    overflow: hidden;
  }

  .panel.fit > .head,
  .panel.fit > .controls {
    flex: none;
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

  .head {
    align-items: flex-start;
  }

  .title {
    display: grid;
    gap: 0.125rem;
    margin-right: auto;
  }

  /* The panel's answer, said once and large: how much was held back. */
  .verdict {
    display: flex;
    align-items: center;
    gap: var(--space-2);
    margin-top: var(--space-1);
    color: var(--ink);
    font-size: var(--text-xl);
    font-weight: 600;
    letter-spacing: -0.015em;
    line-height: 1.2;
  }

  .verdict::before {
    content: '';
    flex: none;
    width: 0.625rem;
    height: 0.625rem;
    border-radius: 50%;
    background: var(--removed);
  }

  .verdict.empty-title::before {
    display: none;
  }

  .verdict.clean::before {
    background: var(--lane);
  }

  .count {
    color: var(--muted);
    font-size: var(--text-sm);
  }

  /* Risk: where the score sits on the threshold's log scale, the threshold drawn as a mark,
     and one word. The exact score is in the tooltip and the row's label. */
  .meter {
    display: inline-flex;
    align-items: center;
    gap: var(--space-2);
    justify-content: flex-end;
  }

  .bar {
    position: relative;
    width: 4.5rem;
    height: 6px;
    background: var(--sunken);
    border-radius: 3px;
  }

  .fill {
    position: absolute;
    inset: 0 auto 0 0;
    border-radius: 3px;
    background: var(--line-strong);
    transition: width 240ms var(--ease);
  }

  .near .fill {
    background: var(--ink-2);
  }

  .high .fill {
    background: var(--removed);
  }

  .mark {
    position: absolute;
    top: -3px;
    bottom: -3px;
    left: 50%;
    width: 2px;
    margin-left: -1px;
    background: var(--ink);
    border-radius: 1px;
  }

  .filter > button {
    height: 1.625rem;
    font-size: var(--text-xs);
  }

  .controls {
    padding: var(--space-4);
    border-bottom: 1px solid var(--line);
  }

  /* A soft shadow at the bottom edge while rows are hidden below; it scrolls away at the
     end (the surface layer moves with the content and covers it). */
  .rows {
    flex: 1 1 auto;
    min-height: 0;
    overflow-y: auto;
    position: relative;
    background:
      linear-gradient(var(--surface), var(--surface)) bottom / 100% 14px no-repeat local,
      linear-gradient(to top, rgb(17 23 20 / 0.1), transparent) bottom / 100% 14px no-repeat scroll;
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
    width: 7rem;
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

  .legend {
    margin: 0;
    padding: var(--space-3) var(--space-4) var(--space-4);
    color: var(--muted);
    font-size: var(--text-sm);
  }

  .why {
    display: block;
    margin-top: var(--space-1);
    font-size: var(--text-sm);
    color: var(--removed-ink);
  }

  .why.near {
    color: var(--ink-2);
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
  @media (max-width: 64rem), (max-height: 40rem) {
    .panel.fit {
      height: auto;
      overflow: visible;
    }
  }

  :global(html.present) .panel.fit {
    height: auto;
    overflow: visible;
  }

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
