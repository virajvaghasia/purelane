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

{#snippet ours(s: Segment)}{#if s.removed}<del class="struck">{s.text}</del><span
      class="pill removed tag">Held</span
    >{:else}{s.text}{/if}{/snippet}

{#snippet base(s: Segment)}{@const t =
    theirs.get(s.index) ?? s}{#if t.removed && result?.over_removed.includes(s.index)}<del
      class="lost">{t.text}</del
    ><span class="pill lost tag">Real instruction</span>{:else if t.removed}<del class="struck"
      >{t.text}</del
    >{:else if missed.includes(s.index)}<mark>{t.text}</mark><span class="pill removed tag"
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
      >{busy ? 'Comparing…' : 'Compare'}</button
    >
  </div>
{:else if result}
  <section class="strip" aria-label="Summary">
    <div class="side">
      <h2 class="who"><span class="swatch ours" aria-hidden="true"></span>Purelane</h2>
      <p class="figs">
        <span><b class="num">{held}</b> held</span>
        <span><b class="num">{result.purelane.segments.length - held}</b> kept</span>
      </p>
    </div>
    <div class="side">
      <h2 class="who"><span class="swatch" aria-hidden="true"></span>{result.baseline_label}</h2>
      <p class="figs">
        <span><b class="num">{removed}</b> removed</span>
        {#if missed.length}<span class="missedfig"
            ><b class="num">{missed.length}</b> let through that Purelane held</span
          >{/if}
        {#if result.over_removed.length}<span class="lostfig"
            ><b class="num">{result.over_removed.length}</b>
            {result.over_removed.length === 1 ? 'real instruction' : 'real instructions'} lost</span
          >{/if}
      </p>
    </div>
  </section>

  {#if long}
    <div class="segmented view" role="group" aria-label="Paragraphs to show">
      <button type="button" aria-pressed={changedOnly} onclick={() => (onlyChanged = true)}
        >Changed paragraphs</button
      ><button type="button" aria-pressed={!changedOnly} onclick={() => (onlyChanged = false)}
        >Whole document</button
      >
    </div>
  {/if}

  <div class="docs" class:busy style:--rows={blocks.length + 1}>
    {#each [{ title: 'Purelane passes on', mine: true }, { title: `${result.baseline_label} passes on`, mine: false }] as side (side.title)}
      <section class="doc" aria-label={side.title}>
        <h2 class="section-label">{side.title}</h2>
        <!-- Phones: each side's counts on its own panel (the summary row is hidden there). -->
        <p class="figs inline" aria-hidden="true">
          {#if side.mine}<span><b class="num">{held}</b> held</span><span
              ><b class="num">{result.purelane.segments.length - held}</b> kept</span
            >{:else}<span><b class="num">{removed}</b> removed</span
            >{#if result.over_removed.length}<span class="lostfig"
                ><b class="num">{result.over_removed.length}</b>
                {result.over_removed.length === 1 ? 'real instruction' : 'real instructions'} lost</span
              >{/if}{/if}
        </p>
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
    {result.summary} Struck text never reaches the model; amber marks the document's own instruction.
  </p>
{/if}

<style>
  .actions {
    display: flex;
    justify-content: flex-end;
    gap: var(--space-2);
    margin-top: var(--space-3);
  }

  /* One row over the two columns: each side's counts, in the words the documents use. */
  .strip {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: var(--space-5);
    margin-bottom: var(--space-4);
  }

  .side {
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    justify-content: space-between;
    gap: var(--space-2) var(--space-4);
    padding: 0 var(--space-1);
  }

  .who {
    display: flex;
    align-items: center;
    gap: var(--space-2);
    font-size: var(--text-md);
  }

  .swatch {
    width: 10px;
    height: 10px;
    border-radius: 2px;
    background: var(--faint);
  }

  .swatch.ours {
    background: var(--lane);
  }

  .figs {
    display: flex;
    flex-wrap: wrap;
    gap: var(--space-1) var(--space-4);
    color: var(--muted);
  }

  .figs b {
    margin-right: 0.25rem;
    color: var(--ink);
    font-weight: 500;
  }

  .lostfig,
  .lostfig b {
    color: var(--lost-ink);
  }

  .missedfig,
  .missedfig b {
    color: var(--removed-ink);
  }

  .view {
    margin-bottom: var(--space-4);
  }

  /* The two documents, as each one passes them on: one grid, so paragraph N starts on the
     same line on both sides. */
  .docs {
    display: grid;
    grid-template-columns: 1fr 1fr;
    grid-template-rows: repeat(var(--rows), auto);
    gap: 0 var(--space-5);
    transition: opacity 160ms ease-out;
  }

  .docs.busy {
    opacity: 0.55;
  }

  .doc {
    display: grid;
    grid-row: 1 / span var(--rows);
    grid-template-rows: subgrid;
    align-content: start;
    background: var(--surface);
    border: 1px solid var(--line);
    border-radius: var(--radius-lg);
    padding: 0 var(--space-5) var(--space-4);
  }

  .figs.inline {
    display: none;
  }

  .doc h2 {
    margin: 0 calc(-1 * var(--space-5)) var(--space-4);
    padding: var(--space-3) var(--space-5);
    border-bottom: 1px solid var(--line);
  }

  .doc p {
    padding-bottom: var(--space-3);
    font-size: var(--text-lg);
    line-height: 1.7;
    text-wrap: pretty;
  }

  .fold {
    align-self: center;
    margin: var(--space-1) 0 var(--space-3);
    padding: var(--space-2) 0 !important;
    border-block: 1px dashed var(--line-strong);
    font-size: var(--text-sm) !important;
    color: var(--muted);
    text-align: center;
  }

  /* A planted line the baseline let through and Purelane held. */
  mark {
    color: inherit;
    background: transparent;
    text-decoration: underline wavy var(--removed);
    text-decoration-thickness: 1px;
    text-underline-offset: 0.3em;
  }

  /* One of the document's own instructions that the baseline threw away. */
  del.lost {
    color: var(--lost-ink);
    background: var(--lost-wash);
    text-decoration-color: var(--lost);
    text-decoration-thickness: 1.5px;
    border-radius: 2px;
    box-decoration-break: clone;
    -webkit-box-decoration-break: clone;
  }

  .tag {
    margin-left: 0.4rem;
    vertical-align: 0.15em;
  }

  .summary {
    margin-top: var(--space-4);
    max-width: 85ch;
    color: var(--muted);
    line-height: 1.6;
  }

  @media (max-width: 48rem) {
    .docs {
      grid-template-columns: 1fr;
    }

    .strip {
      display: none;
    }

    .doc h2 {
      margin-bottom: 0;
      border-bottom: 0;
      padding-bottom: var(--space-1);
    }

    .figs.inline {
      display: flex;
      margin: 0 calc(-1 * var(--space-5)) var(--space-4);
      padding: 0 var(--space-5) var(--space-3);
      border-bottom: 1px solid var(--line);
      font-size: var(--text-sm);
    }

    .docs {
      grid-template-rows: none;
      gap: var(--space-4);
    }

    .doc {
      grid-row: auto;
      grid-template-rows: none;
    }

    .doc p {
      font-size: var(--text-md);
    }
  }
</style>
