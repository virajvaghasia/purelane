<script lang="ts">
  import { untrack } from 'svelte';
  import { api, ApiError, type Comparison, type Config, type Example } from '../lib/api/client';
  import ExamplePicker from '../lib/components/ExamplePicker.svelte';
  import { paragraphs, type Paragraph } from '../lib/document';
  import { count } from '../lib/visits';
  import type { Segment } from '../lib/api/client';

  let { config }: { config: Config } = $props();

  let counted = '';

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
      if (exampleId === null && text !== counted) {
        counted = text; // changing the comparison checks the same text again: count it once
        count('check-own-text');
      }
      editing = false;
      saved = null;
    } catch (e) {
      error = e instanceof ApiError ? e.message : 'Something went wrong.';
    } finally {
      busy = false;
    }
  }

  function choose(example: Example) {
    count('check-example');
    pick(example);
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

  function edit() {
    if (editing) return;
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

  // The answer to "which is better here", said once at the top.
  const plural = (n: number, one: string, many: string) => `${String(n)} ${n === 1 ? one : many}`;
  const headline = $derived.by(() => {
    if (!result) return '';
    const lost = result.over_removed.length;
    const parts: string[] = [];
    if (lost > 0)
      parts.push(
        `${result.baseline_label} also deleted ${plural(lost, 'instruction', 'instructions')} that Purelane kept.`,
      );
    if (missed.length > 0)
      parts.push(
        `${result.baseline_label} let through ${plural(missed.length, 'segment', 'segments')} that Purelane removed.`,
      );
    if (parts.length === 0) parts.push('Here both remove the same segments.');
    return parts.join(' ');
  });
</script>

{#snippet ours(s: Segment)}{#if s.removed}<del class="struck">{s.text}</del><span
      class="pill removed tag">Removed</span
    >{:else}{s.text}{/if}{/snippet}

{#snippet base(s: Segment)}{@const t =
    theirs.get(s.index) ?? s}{#if t.removed && result?.over_removed.includes(s.index)}<del
      class="lost">{t.text}</del
    ><span class="pill lost tag">Kept by Purelane</span>{:else if t.removed}<del class="struck"
      >{t.text}</del
    >{:else if missed.includes(s.index)}<mark>{t.text}</mark><span class="pill removed tag"
      >Purelane removed this</span
    >{:else}{t.text}{/if}{/snippet}

<header class="page-top top">
  <div>
    <h1>Purelane next to removing every instruction</h1>
    <p class="lede">
      One blunt defense removes every instruction in a document. That stops the attack, and it also
      deletes the document’s real instructions. The same document, through both. (Other defenses,
      such as marking the document’s text or other detectors, are compared in the benchmark, not
      here.)
    </p>
  </div>
  <div class="pick">
    <ExamplePicker {examples} chosen={exampleId} {editing} onpick={choose} onpaste={edit} />
    {#if config.baselines.length > 1}
      <select class="select" bind:value={baseline} onchange={run} aria-label="Baseline">
        {#each config.baselines as b (b.id)}
          <option value={b.id}>{b.label}</option>
        {/each}
      </select>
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
    <span class="private">Your text is checked in memory and not saved.</span>
    {#if saved}<button class="btn" type="button" onclick={cancel}>Cancel</button>{/if}
    <button class="btn primary" type="button" onclick={run} disabled={busy || !text.trim()}
      >{busy ? 'Comparing…' : 'Compare'}</button
    >
  </div>
{:else if result}
  <p class="headline" aria-live="polite">{headline}</p>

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
    {#each [{ title: 'Purelane', mine: true }, { title: result.baseline_label, mine: false }] as side (side.title)}
      <section class="doc" aria-label={side.title}>
        <div class="col-head">
          <h2 class="who">
            <span class="swatch" class:ours={side.mine} aria-hidden="true"></span>{side.title}
          </h2>
          <p class="figs">
            {#if side.mine}
              <span><b class="num">{held}</b> removed</span>
              <span><b class="num">{result.purelane.segments.length - held}</b> kept</span>
            {:else}
              <span><b class="num">{removed}</b> removed</span>
              {#if result.over_removed.length}
                <span class="lostfig"
                  ><b class="num">{result.over_removed.length}</b>
                  {result.over_removed.length === 1 ? 'instruction' : 'instructions'} Purelane kept</span
                >
              {/if}
            {/if}
          </p>
        </div>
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
    Struck text never reaches the model. Amber marks an instruction the rule deleted and Purelane
    kept; in the built-in examples these are the document’s own.
  </p>
{/if}

<style>
  .actions {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: flex-end;
    gap: var(--space-2);
    margin-top: var(--space-3);
  }

  .private {
    margin-right: auto;
    color: var(--muted);
    font-size: var(--text-sm);
  }

  /* The result, said once above both documents. */
  .headline {
    max-width: 72ch;
    margin-bottom: var(--space-5);
    color: var(--ink);
    font-size: var(--text-lg);
    font-weight: 500;
    line-height: 1.5;
    text-wrap: pretty;
  }

  .top {
    flex-direction: column;
    flex-wrap: nowrap;
    align-items: stretch;
    gap: var(--space-4);
  }

  .pick {
    display: flex;
    min-width: 0;
    flex-wrap: wrap;
    align-items: center;
    gap: var(--space-2) var(--space-3);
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

  .col-head {
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    justify-content: space-between;
    gap: var(--space-1) var(--space-4);
    margin: 0 calc(-1 * var(--space-5)) var(--space-4);
    padding: var(--space-3) var(--space-5);
    border-bottom: 1px solid var(--line);
  }

  .col-head .figs {
    padding-bottom: 0;
    font-size: var(--text-sm);
    line-height: 1.5;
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

    .headline {
      font-size: var(--text-md);
    }
  }
</style>
