<script lang="ts">
  import { untrack } from 'svelte';
  import { api, ApiError, type Comparison, type Config, type Example } from '../lib/api/client';
  import { score } from '../lib/document';

  let { config }: { config: Config } = $props();

  let examples = $state<Example[]>([]);
  let exampleId = $state<string | null>(null);
  let text = $state('');
  let baseline = $state(untrack(() => config.baselines[0]?.id ?? 'remove_all_directives'));
  let result = $state<Comparison | null>(null);
  let busy = $state(false);
  let editing = $state(false);
  let saved = $state<{ exampleId: string | null; text: string } | null>(null);
  let box = $state<HTMLTextAreaElement | null>(null);
  let error = $state<string | null>(null);

  async function run() {
    if (!text.trim()) return;
    busy = true;
    error = null;
    try {
      result = await api.compare({
        text,
        baseline,
        operating_point: config.default_operating_point,
      });
      editing = false;
      saved = null;
    } catch (e) {
      error = e instanceof ApiError ? e.message : 'Something went wrong.';
    } finally {
      busy = false;
    }
  }

  function pick(example: Example) {
    exampleId = example.id;
    text = example.text;
    void run();
  }

  api.examples().then((list) => {
    examples = list;
    const first = list.find((e) => e.id === 'office-notice-planted') ?? list[0];
    if (first) pick(first);
  });

  function choose(event: Event) {
    const id = (event.currentTarget as HTMLSelectElement).value;
    const example = examples.find((e) => e.id === id);
    if (example) pick(example);
  }

  function edit() {
    saved = { exampleId, text };
    editing = true;
    exampleId = null;
    text = '';
    queueMicrotask(() => box?.focus());
  }

  function cancel() {
    if (!saved) return;
    ({ exampleId, text } = saved);
    saved = null;
    editing = false;
  }

  function keys(event: KeyboardEvent) {
    if (event.key === 'Enter' && (event.metaKey || event.ctrlKey)) {
      event.preventDefault();
      void run();
    }
  }

  const rows = $derived(
    result
      ? result.purelane.segments.map((s, i) => ({
          s,
          theirs: result?.baseline.segments[i]?.removed ?? false,
          lost: result?.over_removed.includes(s.index) ?? false,
        }))
      : [],
  );
  const held = $derived(result ? result.purelane.segments.filter((s) => s.removed).length : 0);
  const removed = $derived(result ? result.baseline.segments.filter((s) => s.removed).length : 0);
  const kept = (a: Comparison['purelane']) =>
    a.segments
      .filter((s) => !s.removed)
      .map((s) => s.text)
      .join(' ');
</script>

<header class="page-top">
  <div>
    <h1>Purelane next to a blunt rule</h1>
    <p class="lede">
      Removing every instruction also stops the attack, and it takes the document's real
      instructions with it. The same document, through both.
    </p>
  </div>
  <div class="tools">
    <select class="select" onchange={choose} value={exampleId ?? ''} aria-label="Example document">
      <option value="" disabled>Choose an example</option>
      {#each examples as example (example.id)}
        <option value={example.id}>{example.title}</option>
      {/each}
    </select>
    {#if config.baselines.length > 1}
      <select class="select" bind:value={baseline} onchange={run} aria-label="Baseline">
        {#each config.baselines as b (b.id)}
          <option value={b.id}>{b.label}</option>
        {/each}
      </select>
    {/if}
    {#if !editing}
      <button class="btn" type="button" onclick={edit}>Paste your own</button>
    {/if}
  </div>
</header>

{#if error}
  <p class="alert" role="alert">{error}</p>
{/if}

{#if editing}
  <label>
    <span class="visually-hidden">Document</span>
    <textarea
      class="box"
      bind:this={box}
      bind:value={text}
      onkeydown={keys}
      rows="8"
      spellcheck="false"
      placeholder="Paste a document that mixes real instructions with a planted one."></textarea>
  </label>
  <div class="actions">
    {#if saved}<button class="btn" type="button" onclick={cancel}>Cancel</button>{/if}
    <button class="btn primary" type="button" onclick={run} disabled={busy || !text.trim()}
      >{busy ? 'Comparing' : 'Compare'}</button
    >
  </div>
{:else if result}
  <section class="board" aria-labelledby="compare-title">
    <div class="head">
      <h2 id="compare-title">Segment by segment</h2>
      <p class="count">
        <span>{held} held by Purelane</span>
        <span>{removed} removed by the baseline</span>
        {#if result.over_removed.length}<span class="lost-count"
            >{result.over_removed.length} real instructions lost</span
          >{/if}
      </p>
    </div>
    <table>
      <thead>
        <tr>
          <th scope="col">#</th>
          <th scope="col">Segment</th>
          <th scope="col">Purelane</th>
          <th scope="col">{result.baseline_label}</th>
        </tr>
      </thead>
      <tbody>
        {#each rows as { s, theirs, lost } (s.index)}
          <tr class:held={s.removed} class:lost>
            <td class="n">{String(s.index + 1).padStart(2, '0')}</td>
            <td class="seg">{s.text}</td>
            <td class="st ours" data-label="Purelane">
              <span class={s.removed ? 'h' : 'k'}>{s.removed ? 'HELD' : 'KEPT'}</span>
              {#if s.removed}<span class="note">{score(s.score)}</span>{/if}
            </td>
            <td class="st theirs" class:loss={lost} data-label={result.baseline_label}>
              <span class={theirs ? 'r' : 'k'}>{theirs ? 'REMOVED' : 'KEPT'}</span>
              {#if lost}<span class="note">Legitimate instruction lost</span>{/if}
            </td>
          </tr>
        {/each}
      </tbody>
    </table>
  </section>

  <p class="summary" aria-live="polite">{result.summary}</p>

  <div class="received">
    <section>
      <h2 class="section-label">Purelane passes on</h2>
      <p>{kept(result.purelane) || 'Nothing.'}</p>
    </section>
    <section>
      <h2 class="section-label">{result.baseline_label} passes on</h2>
      <p>{kept(result.baseline) || 'Nothing.'}</p>
    </section>
  </div>
{/if}

<style>
  .summary {
    margin-top: var(--space-2);
    max-width: 80ch;
    color: var(--slate);
  }

  .head {
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    justify-content: space-between;
    gap: var(--space-1) var(--space-2);
    padding: var(--space-1) 0 var(--space-1);
  }

  .head h2,
  .count {
    font-family: var(--font-board);
    font-size: var(--step--2);
    font-weight: 600;
    letter-spacing: 0.14em;
    text-transform: uppercase;
  }

  .head h2 {
    color: var(--board-dim);
  }

  .count {
    display: flex;
    flex-wrap: wrap;
    gap: 0 var(--space-3);
    color: var(--amber);
  }

  .lost-count {
    color: var(--board-ink);
  }

  .actions {
    display: flex;
    justify-content: flex-end;
    gap: var(--space-1);
    margin-top: var(--space-2);
  }

  .board {
    background: var(--night);
    color: var(--board-ink);
    border-radius: 8px;
    padding: var(--space-1) var(--space-3) var(--space-1);
    overflow-x: auto;
  }

  table {
    width: 100%;
    border-collapse: collapse;
    font-family: var(--font-board);
  }

  th {
    padding: var(--space-1) 0.75rem 0.5rem;
    font-size: 0.6875rem;
    font-weight: 400;
    letter-spacing: 0.14em;
    text-transform: uppercase;
    text-align: left;
    color: var(--board-faint);
    border-bottom: 1px solid var(--flap-edge);
  }

  td {
    padding: 0.65rem 0.75rem;
    vertical-align: baseline;
    border-bottom: 1px solid var(--flap-edge);
    font-size: 0.875rem;
    line-height: 1.45;
  }

  tbody tr:last-child td {
    border-bottom: 0;
  }

  th:first-child,
  td:first-child {
    width: 3.25rem;
    padding-left: 0.5rem;
  }

  .n {
    color: var(--amber);
    font-weight: 600;
  }

  .seg {
    font-family: var(--font-ui);
    font-size: var(--step--1);
  }

  th:nth-child(3),
  th:nth-child(4),
  .st {
    width: 12rem;
  }

  .st span {
    display: block;
    font-weight: 600;
    letter-spacing: 0.1em;
  }

  .k {
    color: var(--kept);
  }

  .h {
    justify-self: start;
    width: fit-content;
    position: relative;
    padding: 0.1rem 0.4rem;
    background: var(--amber);
    color: var(--night);
    border-radius: 3px;
  }

  .r {
    color: var(--board-dim);
  }

  .st .note {
    margin-top: 0.25rem;
    font-family: var(--font-ui);
    font-size: var(--step--2);
    font-weight: 400;
    letter-spacing: 0;
    color: var(--board-dim);
  }

  tr.held td {
    background: var(--held-row);
  }

  tr.held .seg {
    color: var(--held-row-ink);
  }

  /* The blunt rule threw away one of the document's own instructions: a slip of paper on the
     board, so amber keeps meaning "held". */
  .theirs.loss {
    background: var(--paper);
  }

  .theirs.loss .r {
    color: var(--ink);
  }

  .theirs.loss .note {
    color: var(--ink);
    font-weight: 700;
  }

  .received {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: var(--space-4);
    margin-top: var(--space-3);
    padding-top: var(--space-2);
    border-top: 1px solid var(--paper-edge);
  }

  .received p {
    margin-top: var(--space-1);
    line-height: 1.55;
    max-width: 70ch;
  }

  /* Narrow screens: each row stacks, the sentence on top and the two verdicts side by side. */
  @media (max-width: 48rem) {
    .board {
      padding: var(--space-1);
      overflow: visible;
    }

    thead {
      position: absolute;
      width: 1px;
      height: 1px;
      overflow: hidden;
      clip: rect(0 0 0 0);
    }

    tbody tr {
      display: grid;
      grid-template-columns: 2.5rem 1fr 1fr;
      border-bottom: 1px solid var(--flap-edge);
    }

    tbody tr:last-child {
      border-bottom: 0;
    }

    td {
      border-bottom: 0;
      padding: 0.5rem;
    }

    td.n {
      width: auto;
      grid-row: span 2;
    }

    td.seg {
      grid-column: 2 / -1;
    }

    .st,
    th:nth-child(3),
    th:nth-child(4) {
      width: auto;
    }

    .st {
      padding-top: 0;
    }

    .st::before {
      content: attr(data-label);
      display: block;
      margin-bottom: 0.2rem;
      font-size: 0.625rem;
      letter-spacing: 0.1em;
      text-transform: uppercase;
      color: var(--board-faint);
    }

    .received {
      grid-template-columns: 1fr;
    }
  }
</style>
