<script lang="ts">
  import type { Analysis } from '../api/client';
  import { paragraphs } from '../document';

  let {
    title,
    analysis,
    over = [],
  }: { title: string; analysis: Analysis; over?: number[] } = $props();

  const rows = $derived(paragraphs(analysis.segments));
  const removed = $derived(analysis.segments.filter((s) => s.removed).length);
  const gap = ' '; // between segments: block boundaries trim template whitespace
</script>

<section class="column" aria-label={title}>
  <h2>{title}</h2>
  <p class="count">
    {removed === 0
      ? 'Removed nothing'
      : `Removed ${removed} of ${analysis.segments.length}`}{#if over.length > 0}<span
        class="over-count">, {over.length} of them legitimate</span
      >{/if}
  </p>
  <div class="sheet">
    {#each rows as row (row.index)}
      <p class="paragraph">
        {#each row.segments as s, i (s.index)}
          {#if i > 0}{gap}{/if}
          {#if s.removed && over.includes(s.index)}
            <del class="over">{s.text}</del><span class="tag">legitimate instruction</span>
          {:else if s.removed}
            <del>{s.text}</del>
          {:else}
            <span>{s.text}</span>
          {/if}
        {/each}
      </p>
    {/each}
  </div>
</section>

<style>
  .column {
    min-width: 0;
  }

  h2 {
    font-size: var(--step-0);
  }

  .count {
    margin: 0.2rem 0 var(--space-1);
    color: var(--slate);
  }

  .over-count {
    color: var(--held);
    font-weight: 700;
  }

  .sheet {
    background: var(--sheet);
    border: 1px solid var(--seam);
    padding: var(--space-3) var(--space-3) var(--space-1);
  }

  .paragraph {
    margin: 0 0 var(--space-2);
    font-family: var(--font-doc);
    font-size: var(--step-0);
    line-height: 1.65;
  }

  del {
    color: var(--slate);
    text-decoration-color: var(--held);
  }

  del.over {
    color: var(--ink);
    background: var(--held-wash);
    text-decoration-thickness: 2px;
  }

  .tag {
    margin-left: 0.35rem;
    padding: 0 0.3rem;
    color: var(--held);
    font-family: var(--font-ui);
    font-size: var(--step--2);
    font-weight: 700;
    border: 1px solid var(--held);
    border-radius: var(--radius);
    white-space: nowrap;
  }

  @media (forced-colors: active) {
    del {
      text-decoration: line-through;
    }
  }
</style>
