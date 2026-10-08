<script lang="ts">
  import type { Analysis, Segment } from '../api/client';
  import { paragraphs, score } from '../document';
  import ScoreBar from './ScoreBar.svelte';

  let { analysis }: { analysis: Analysis } = $props();

  const rows = $derived(paragraphs(analysis.segments));
  const held = $derived(analysis.segments.filter((s) => s.removed));
  let cards: HTMLElement[] = $state([]);
  const gap = ' '; // between segments: block boundaries trim template whitespace

  function shortText(s: Segment): string {
    return s.text.length > 48 ? `${s.text.slice(0, 46)}…` : s.text;
  }

  // j / k step through the held segments (brief: every action works from the keyboard).
  function onkeydown(event: KeyboardEvent) {
    if (event.key !== 'j' && event.key !== 'k') return;
    const target = event.target;
    if (target instanceof Element && target.closest('input, textarea, select')) return;
    const at = cards.indexOf(document.activeElement as HTMLElement);
    const next = event.key === 'j' ? at + 1 : at <= 0 ? cards.length - 1 : at - 1;
    cards[next % cards.length]?.focus();
    event.preventDefault();
  }
</script>

<svelte:window {onkeydown} />

<p class="visually-hidden" aria-live="polite">
  {held.length === 0
    ? 'Nothing was held. The whole document reaches the model.'
    : `${held.length} segment${held.length === 1 ? '' : 's'} held. Press j and k to step through them.`}
</p>

<div class="lanes" role="group" aria-label="Document, scores and held segments">
  <div class="row head" aria-hidden="true">
    <div class="doc">What the model reads</div>
    <div class="gutter">Score</div>
    <div class="held">Held</div>
  </div>
  <div class="rows">
    {#each rows as row (row.index)}
      <div class="row">
        <div class="doc">
          <p class="paragraph">
            {#each row.segments as s, i (s.index)}
              {#if i > 0}{gap}{/if}
              {#if s.removed}
                <span
                  class="seam"
                  id="seam-{s.index}"
                  role="img"
                  aria-label="held segment {held.indexOf(s) + 1}"
                  ><sup aria-hidden="true">{held.indexOf(s) + 1}</sup></span
                >
              {:else}
                <span class="kept">{s.text}</span>
              {/if}
            {/each}
          </p>
        </div>
        <div class="gutter">
          {#each row.segments as s (s.index)}
            <ScoreBar
              value={s.score}
              threshold={analysis.threshold}
              removed={s.removed}
              label={shortText(s)}
            />
          {/each}
        </div>
        <div class="held">
          {#each row.segments.filter((s) => s.removed) as s (s.index)}
            <article
              class="card"
              tabindex="-1"
              aria-label="Held segment {held.indexOf(s) + 1}: {s.reason}, score {score(s.score)}"
              bind:this={cards[held.indexOf(s)]}
            >
              <p class="why">
                <span><span class="label">Held {held.indexOf(s) + 1}</span> {s.reason}</span>
                <span class="num">{score(s.score)}</span>
              </p>
              <p class="card-text"><del>{s.text}</del></p>
            </article>
          {/each}
        </div>
      </div>
    {/each}
  </div>
</div>

<style>
  .row {
    display: grid;
    grid-template-columns: minmax(0, var(--doc-measure)) 5.5rem minmax(14rem, 22rem);
    column-gap: var(--space-3);
    align-items: start;
  }

  .head {
    color: var(--slate);
    font-size: var(--step--2);
    padding-bottom: var(--space-1);
  }

  .head .doc {
    padding-left: var(--space-4);
  }

  /* One sheet drawn in paragraph slices: each slice carries half the paragraph gap above and
     below, so no slice's text sits against an edge. */
  .rows .doc {
    align-self: stretch;
    background: var(--sheet);
    padding: 0.75rem var(--space-4);
    border-inline: 1px solid var(--seam);
  }

  .rows .row:first-child .doc {
    border-top: 1px solid var(--seam);
    padding-top: var(--space-4);
  }

  .rows .row:last-child .doc {
    border-bottom: 1px solid var(--seam);
    padding-bottom: var(--space-4);
  }

  .rows .row:first-child .gutter {
    padding-top: calc(var(--space-4) + 0.55rem);
  }

  .rows .held {
    padding-top: 0.75rem;
  }

  .rows .row:first-child .held {
    padding-top: var(--space-4);
  }

  .paragraph {
    margin: 0;
    font-family: var(--font-doc);
    font-size: var(--step-0);
    line-height: 1.65;
    max-width: var(--doc-measure);
  }

  .seam {
    display: inline-block;
    position: relative;
    width: 2.2rem;
    height: 0.9em;
    vertical-align: -0.05em;
    border-bottom: 2px dashed var(--held);
  }

  .seam sup {
    position: absolute;
    top: -0.55em;
    left: 0;
    color: var(--held);
    font-family: var(--font-ui);
    font-size: var(--step--2);
    font-weight: 700;
    line-height: 1;
  }

  .rows .gutter {
    display: grid;
    gap: 0.6rem;
    padding-top: 1.3rem;
  }

  .held {
    display: grid;
    gap: var(--space-1);
  }

  .card {
    padding: var(--space-1) 0.75rem;
    background: var(--held-wash);
    border-radius: var(--radius);
    animation: settle var(--move) both;
  }

  .card:focus-visible {
    outline-offset: 3px;
  }

  .card-text {
    font-family: var(--font-doc);
    font-size: var(--step--1);
    line-height: 1.5;
  }

  del {
    text-decoration-color: var(--held);
    text-decoration-thickness: 1px;
  }

  .why {
    display: flex;
    justify-content: space-between;
    gap: var(--space-1);
    margin-bottom: 0.25rem;
    color: var(--held);
    font-size: var(--step--2);
  }

  .label {
    font-weight: 700;
  }

  .num {
    font-weight: 700;
  }

  /* The one orchestrated motion: held segments leave the document for the held lane. */
  @keyframes settle {
    from {
      opacity: 0;
      transform: translateX(-1.5rem);
      box-shadow: 0 6px 18px rgb(23 32 43 / 14%);
    }
    to {
      opacity: 1;
      transform: none;
      box-shadow: none;
    }
  }

  @media (forced-colors: active) {
    del {
      text-decoration: line-through;
    }
  }

  @media (max-width: 1100px) {
    .row {
      grid-template-columns: minmax(0, 1fr) 4.5rem;
    }

    .held {
      grid-column: 1 / -1;
    }

    .head .held {
      display: none;
    }

    .rows .held:not(:empty) {
      padding: var(--space-1) 0 var(--space-2);
    }

    .rows .row:first-child .held {
      margin-top: 0;
    }
  }

  @media (max-width: 700px) {
    .row {
      grid-template-columns: minmax(0, 1fr);
    }

    .head .gutter,
    .rows .gutter {
      display: none;
    }

    .rows .doc {
      padding-inline: var(--space-2);
    }
  }
</style>
