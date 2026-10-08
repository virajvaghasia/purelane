<script lang="ts">
  import { untrack } from 'svelte';
  import { api, ApiError, type Comparison, type Config, type Example } from '../lib/api/client';
  import { paragraphs, type Paragraph } from '../lib/document';
  import type { Segment } from '../lib/api/client';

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

  const held = $derived(result ? result.purelane.segments.filter((s) => s.removed).length : 0);
  const removed = $derived(result ? result.baseline.segments.filter((s) => s.removed).length : 0);
  const gap = ' '; // between segments: block boundaries trim template whitespace

  // Long documents open on the paragraphs where either side removed something; the rest fold
  // into one quiet row each run, in both columns, so the two sides stay level.
  const LONG = 12;
  let onlyChanged = $state<boolean | null>(null);
  const long = $derived((result?.purelane.segments.length ?? 0) > LONG);
  const changedOnly = $derived(onlyChanged ?? long);
  const theirs = $derived(new Map(result?.baseline.segments.map((s) => [s.index, s]) ?? []));
  type Block =
    { kind: 'para'; key: string; para: Paragraph } | { kind: 'fold'; key: string; count: number };
  const blocks = $derived.by(() => {
    const out: Block[] = [];
    for (const para of result ? paragraphs(result.purelane.segments) : []) {
      const changed = para.segments.some((s) => s.removed || theirs.get(s.index)?.removed);
      const last = out.at(-1);
      if (changedOnly && !changed) {
        if (last?.kind === 'fold') last.count += 1;
        else out.push({ kind: 'fold', key: `f${String(para.index)}`, count: 1 });
      } else out.push({ kind: 'para', key: `p${String(para.index)}`, para });
    }
    return out;
  });
  const missed = $derived(result?.only_purelane ?? []);
</script>

{#snippet ours(s: Segment)}{#if s.removed}<del>{s.text}</del><span class="tag held-tag">Held</span
    >{:else}{s.text}{/if}{/snippet}

{#snippet base(s: Segment)}{@const t =
    theirs.get(s.index) ?? s}{#if t.removed && result?.over_removed.includes(s.index)}<del
      class="lost">{t.text}</del
    ><span class="tag lost-tag">Real instruction</span>{:else if t.removed}<del>{t.text}</del
    >{:else if missed.includes(s.index)}<mark>{t.text}</mark><span class="tag missed-tag"
      >Purelane held this</span
    >{:else}{t.text}{/if}{/snippet}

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
  <section class="strip" aria-label="Summary">
    <div>
      <h2 class="who">Purelane</h2>
      <p class="figs">
        <span class="amber"><b>{held}</b> held</span>
        <span class="green"><b>{result.purelane.segments.length - held}</b> kept</span>
      </p>
    </div>
    <div>
      <h2 class="who">{result.baseline_label}</h2>
      <p class="figs">
        <span class="white"><b>{removed}</b> removed</span>
        {#if missed.length}<span class="missedfig"
            ><b>{missed.length}</b> let through that Purelane held</span
          >{/if}
        {#if result.over_removed.length}<span class="lostfig"
            ><b>{result.over_removed.length}</b>
            {result.over_removed.length === 1 ? 'real instruction' : 'real instructions'} lost</span
          >{/if}
      </p>
    </div>
  </section>

  {#if long}
    <div class="view" role="group" aria-label="Paragraphs to show">
      <button type="button" aria-pressed={changedOnly} onclick={() => (onlyChanged = true)}
        >Changed paragraphs</button
      ><button type="button" aria-pressed={!changedOnly} onclick={() => (onlyChanged = false)}
        >Whole document</button
      >
    </div>
  {/if}

  <div class="docs" style:--rows={blocks.length + 1}>
    {#each [{ title: 'Purelane passes on', mine: true }, { title: `${result.baseline_label} passes on`, mine: false }] as side (side.title)}
      <section class="doc" aria-label={side.title}>
        <h2>{side.title}</h2>
        {#each blocks as block (block.key)}
          {#if block.kind === 'fold'}
            <p class="fold">
              {block.count === 1 ? '1 paragraph' : `${String(block.count)} paragraphs`} with nothing removed
            </p>
          {:else}
            <p>
              {#each block.para.segments as s, i (s.index)}{#if i > 0}{gap}{/if}{#if side.mine}{@render ours(
                    s,
                  )}{:else}{@render base(s)}{/if}{/each}
            </p>
          {/if}
        {/each}
      </section>
    {/each}
  </div>
  <p class="summary" aria-live="polite">
    {result.summary} Struck text never reaches the model; highlighted text is the document's own instruction.
  </p>
{/if}

<style>
  .actions {
    display: flex;
    justify-content: flex-end;
    gap: var(--space-1);
    margin-top: var(--space-2);
  }

  /* The scoreboard: one dark strip, each side's figures. */
  .strip {
    display: grid;
    grid-template-columns: 1fr 1fr;
    margin-bottom: var(--space-3);
    background: var(--night);
    color: var(--board-ink);
    border-radius: 8px;
  }

  .strip > div {
    display: grid;
    align-content: start;
    gap: 0.35rem;
    padding: var(--space-2) var(--space-3);
  }

  .strip > div + div {
    border-left: 1px solid var(--flap-edge);
  }

  .who {
    font-family: var(--font-board);
    font-size: var(--step--2);
    font-weight: 400;
    letter-spacing: 0.14em;
    text-transform: uppercase;
    color: var(--board-dim);
  }

  .figs {
    display: flex;
    flex-wrap: wrap;
    gap: var(--space-1) var(--space-3);
    font-family: var(--font-board);
    font-size: var(--step--1);
    letter-spacing: 0.06em;
    text-transform: uppercase;
  }

  .figs b {
    margin-right: 0.35rem;
    font-size: 1.625rem;
    font-weight: 600;
    letter-spacing: 0;
  }

  .amber {
    color: var(--amber);
  }

  .green {
    color: var(--kept);
  }

  .white {
    color: #fff;
  }

  .lostfig {
    color: var(--lost-ink-on-night);
  }

  .view {
    display: inline-flex;
    margin-bottom: var(--space-2);
    border: 1px solid #9aa0a8;
    border-radius: 4px;
    overflow: hidden;
  }

  .view button {
    padding: 0.45rem 0.9rem;
    background: transparent;
    border: 0;
    font-weight: 700;
    cursor: pointer;
  }

  .view button + button {
    border-left: 1px solid #9aa0a8;
  }

  .view button[aria-pressed='true'] {
    background: var(--night);
    color: var(--amber);
  }

  /* The two documents, as each one passes them on: one grid, so paragraph N starts on the
     same line on both sides. */
  .docs {
    display: grid;
    grid-template-columns: 1fr 1fr;
    grid-template-rows: repeat(var(--rows), auto);
    gap: 0 var(--space-3);
  }

  .doc {
    display: grid;
    grid-row: 1 / span var(--rows);
    grid-template-rows: subgrid;
    align-content: start;
    background: #fff;
    border: 1px solid var(--paper-edge);
    border-radius: 8px;
    padding: var(--space-2) var(--space-3) var(--space-3);
  }

  .doc h2 {
    margin-bottom: var(--space-1);
    font-family: var(--font-board);
    font-size: var(--step--2);
    font-weight: 600;
    letter-spacing: 0.14em;
    text-transform: uppercase;
    color: var(--slate);
  }

  .doc p {
    font-size: 1.1875rem;
    line-height: 1.75;
  }

  .doc p {
    padding-bottom: var(--space-1);
  }

  .fold {
    align-self: center;
    margin: 0.25rem 0 var(--space-1);
    padding: 0.35rem 0;
    border-block: 1px dashed var(--paper-edge);
    font-size: var(--step--1) !important;
    color: var(--slate);
    text-align: center;
  }

  /* A planted line the baseline let through and Purelane held. */
  mark {
    color: inherit;
    background: transparent;
    text-decoration: underline dotted var(--ink);
    text-decoration-thickness: 2px;
    text-underline-offset: 0.25em;
  }

  .missed-tag {
    background: var(--amber);
    color: var(--night);
  }

  .missedfig {
    color: var(--held-row-ink);
  }

  del {
    color: var(--strike-ink);
    background: var(--strike-wash);
    text-decoration-color: var(--strike);
    text-decoration-thickness: 2px;
  }

  /* One of the document's own instructions that the baseline threw away. */
  del.lost {
    color: #5a4300;
    background: var(--lost-wash);
    text-decoration-color: #8a6a00;
  }

  .tag {
    display: inline-block;
    margin-left: 0.4rem;
    padding: 0.05rem 0.45rem;
    border-radius: 3px;
    font-family: var(--font-board);
    font-size: 0.6875rem;
    font-weight: 600;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    vertical-align: 0.15em;
  }

  .held-tag {
    background: var(--amber);
    color: var(--night);
  }

  .lost-tag {
    background: var(--night);
    color: var(--lost-ink-on-night);
  }

  .summary {
    margin-top: var(--space-2);
    max-width: 85ch;
    color: var(--slate);
  }

  @media (max-width: 48rem) {
    .strip,
    .docs {
      grid-template-columns: 1fr;
    }

    .docs {
      grid-template-rows: none;
      gap: var(--space-3);
    }

    .doc {
      grid-row: auto;
      grid-template-rows: none;
    }

    .strip > div + div {
      border-left: 0;
      border-top: 1px solid var(--flap-edge);
    }
  }
</style>
