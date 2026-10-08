<script lang="ts">
  import { untrack } from 'svelte';
  import { api, ApiError, type Analysis, type Config, type Example } from '../lib/api/client';
  import LaneView from '../lib/components/LaneView.svelte';
  import ThresholdControl from '../lib/components/ThresholdControl.svelte';
  import { replaceSearch, router } from '../lib/router.svelte';
  import { readState, writeState } from '../lib/urlstate';

  let { config }: { config: Config } = $props();

  const initial = readState(router.search);
  // Starting values only: later changes are the person's.
  const start = untrack(() => {
    const op = initial.t === null ? (initial.op ?? config.default_operating_point) : null;
    const t = initial.t ?? config.operating_points[op ?? ''] ?? config.threshold;
    return { op, t };
  });
  let examples = $state<Example[]>([]);
  let exampleId = $state<string | null>(initial.example);
  let text = $state('');
  let op = $state<string | null>(start.op);
  let threshold = $state(start.t);
  let analysis = $state<Analysis | null>(null);
  let editing = $state(true);
  let busy = $state(false);
  let error = $state<string | null>(null);

  const heldCount = $derived(analysis ? analysis.segments.filter((s) => s.removed).length : 0);
  const tooLong = $derived(text.length > config.max_chars);
  const chosen = $derived(examples.find((e) => e.id === exampleId) ?? null);

  async function run() {
    if (!text.trim() || tooLong) return;
    busy = true;
    error = null;
    try {
      analysis = await api.analyze(op ? { text, operating_point: op } : { text, threshold });
      editing = false;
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
    const chosen = list.find((e) => e.id === initial.example);
    if (chosen) pick(chosen);
  });

  // Keep the URL in step, and re-analyze (debounced) only when the threshold itself moves:
  // reading the analysis here would make every result trigger another analysis.
  let timer: ReturnType<typeof setTimeout> | undefined;
  let lastSetting = '';
  $effect(() => {
    const setting = `${op}|${threshold}`;
    replaceSearch(writeState({ example: exampleId, op, t: op ? null : threshold }));
    untrack(() => {
      const changed = lastSetting !== '' && setting !== lastSetting;
      lastSetting = setting;
      if (!changed || !analysis || editing) return;
      clearTimeout(timer);
      timer = setTimeout(() => void run(), 250);
    });
  });

  function edit() {
    editing = true;
    exampleId = null;
  }
</script>

<section class="intro">
  <h1>See what reaches the model</h1>
  <p>
    Paste a document a model is about to read. Purelane holds back the instructions an attacker
    planted in it and lets the document's own instructions through.
  </p>
</section>

<section class="examples" aria-labelledby="examples-title">
  <h2 id="examples-title">Examples</h2>
  <ul>
    {#each examples as example (example.id)}
      <li>
        <button type="button" aria-pressed={exampleId === example.id} onclick={() => pick(example)}
          >{example.title}</button
        >
      </li>
    {/each}
  </ul>
</section>

<section class="work" aria-label="Analysis">
  <div class="controls">
    <ThresholdControl points={config.operating_points} bind:op bind:threshold />
    {#if editing}
      <button
        class="primary"
        type="button"
        onclick={run}
        disabled={busy || !text.trim() || tooLong}
      >
        {busy ? 'Analyzing' : 'Analyze'}
      </button>
    {:else}
      <button class="secondary" type="button" onclick={edit}>Edit the document</button>
    {/if}
  </div>

  {#if error}
    <p class="error" role="alert">{error}</p>
  {/if}

  {#if editing}
    <label class="sheet">
      <span class="visually-hidden">Document</span>
      <textarea
        bind:value={text}
        rows="12"
        spellcheck="false"
        placeholder="Paste an email, a policy page, a README, or any text a model would retrieve."
      ></textarea>
      <span class="count" class:over={tooLong}>{text.length} of {config.max_chars} characters</span>
    </label>
  {:else if analysis}
    {#if chosen}
      <p class="caption">{chosen.note}</p>
    {/if}
    <p class="summary" aria-live="polite">
      {heldCount === 0
        ? 'Nothing was held: the whole document reaches the model.'
        : `${heldCount} of ${analysis.segments.length} segments held at threshold ${analysis.threshold.toFixed(2)}.`}
    </p>
    <LaneView {analysis} />
  {/if}
</section>

<style>
  .intro {
    max-width: var(--prose-measure);
    margin-bottom: var(--space-3);
  }

  h1 {
    font-size: var(--step-2);
    letter-spacing: -0.015em;
  }

  .intro p {
    margin-top: var(--space-1);
    color: var(--slate);
    font-size: var(--step-0);
  }

  .examples {
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    gap: var(--space-1) var(--space-2);
    margin-bottom: var(--space-3);
  }

  .examples h2 {
    font-size: var(--step--1);
    color: var(--slate);
    font-weight: 400;
  }

  .examples ul {
    display: flex;
    flex-wrap: wrap;
    gap: var(--space-1);
    margin: 0;
    padding: 0;
    list-style: none;
  }

  .examples button {
    padding: 0.3rem 0.75rem;
    background: var(--sheet);
    border: 1px solid var(--seam);
    border-radius: var(--radius);
    cursor: pointer;
  }

  .examples button:hover {
    border-color: var(--slate);
  }

  .examples button[aria-pressed='true'] {
    border-color: var(--lane);
    box-shadow: inset 0 -2px 0 var(--lane);
  }

  .caption {
    max-width: var(--doc-measure);
    margin-bottom: var(--space-1);
    color: var(--slate);
  }

  .controls {
    display: flex;
    flex-wrap: wrap;
    align-items: end;
    justify-content: space-between;
    gap: var(--space-2);
    max-width: calc(var(--doc-measure) + 30rem);
    margin-bottom: var(--space-3);
  }

  .primary,
  .secondary {
    padding: 0.6rem 1.4rem;
    border-radius: var(--radius);
    cursor: pointer;
    font-weight: 700;
  }

  .primary {
    background: var(--ink);
    color: var(--sheet);
    border: 1px solid var(--ink);
  }

  .primary:disabled {
    opacity: 0.45;
    cursor: not-allowed;
  }

  .secondary {
    background: var(--sheet);
    color: var(--ink);
    border: 1px solid var(--seam);
  }

  .sheet {
    display: block;
    max-width: var(--doc-measure);
    background: var(--sheet);
    border: 1px solid var(--seam);
    padding: var(--space-3) var(--space-4) var(--space-2);
  }

  textarea {
    display: block;
    width: 100%;
    min-height: 16rem;
    resize: vertical;
    border: 0;
    background: transparent;
    font-family: var(--font-doc);
    font-size: var(--step-0);
    line-height: 1.65;
  }

  textarea:focus-visible {
    outline: none;
  }

  .sheet:focus-within {
    outline: 2px solid var(--lane);
    outline-offset: 2px;
  }

  .count {
    display: block;
    margin-top: var(--space-1);
    color: var(--slate);
    font-size: var(--step--2);
    text-align: right;
  }

  .count.over {
    color: var(--held);
    font-weight: 700;
  }

  .summary {
    margin-bottom: var(--space-2);
    font-size: var(--step-0);
  }

  .error {
    max-width: var(--doc-measure);
    margin-bottom: var(--space-2);
    padding: var(--space-1) var(--space-2);
    background: var(--sheet);
    border: 1px solid var(--held);
    border-radius: var(--radius);
  }
</style>
