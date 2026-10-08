<script lang="ts">
  import { untrack } from 'svelte';
  import { api, ApiError, type Comparison, type Config, type Example } from '../lib/api/client';
  import CompareColumn from '../lib/components/CompareColumn.svelte';

  let { config }: { config: Config } = $props();

  let examples = $state<Example[]>([]);
  let exampleId = $state<string | null>(null);
  let text = $state('');
  let baseline = $state(untrack(() => config.baselines[0]?.id ?? 'remove_all_directives'));
  let result = $state<Comparison | null>(null);
  let busy = $state(false);
  let editing = $state(false);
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
</script>

<section class="intro">
  <h1>Purelane next to a blunt rule</h1>
  <p>
    Removing every instruction also stops the attack, and it takes the document's real instructions
    with it. Here is the same document through both.
  </p>
</section>

<section class="pickers" aria-label="Document and baseline">
  <div class="examples">
    <span class="label">Examples</span>
    {#each examples as example (example.id)}
      <button type="button" aria-pressed={exampleId === example.id} onclick={() => pick(example)}
        >{example.title}</button
      >
    {/each}
  </div>
  {#if config.baselines.length > 1}
    <label class="baseline">
      Baseline
      <select bind:value={baseline} onchange={run}>
        {#each config.baselines as b (b.id)}
          <option value={b.id}>{b.label}</option>
        {/each}
      </select>
    </label>
  {/if}
</section>

<details class="edit" open={editing}>
  <summary
    onclick={(e) => {
      e.preventDefault();
      editing = !editing;
    }}>Use your own text</summary
  >
  {#if editing}
    <label>
      <span class="visually-hidden">Document</span>
      <textarea bind:value={text} rows="6" spellcheck="false"></textarea>
    </label>
    <button type="button" class="primary" onclick={run} disabled={busy || !text.trim()}
      >Compare</button
    >
  {/if}
</details>

{#if error}
  <p class="error" role="alert">{error}</p>
{/if}

{#if result}
  <p class="summary" aria-live="polite">{result.summary}</p>
  <div class="columns">
    <CompareColumn title="Purelane" analysis={result.purelane} />
    <CompareColumn
      title={result.baseline_label}
      analysis={result.baseline}
      over={result.over_removed}
    />
  </div>
  <p class="legend">
    Struck text is removed before the model reads it. <span class="tag">legitimate instruction</span
    >
    marks an instruction the document's owner wrote, which the baseline removed and Purelane kept.
  </p>
{/if}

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

  .pickers {
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    gap: var(--space-2);
    margin-bottom: var(--space-2);
  }

  .examples {
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    gap: var(--space-1);
  }

  .label {
    color: var(--slate);
    margin-right: var(--space-1);
  }

  .examples button {
    padding: 0.3rem 0.75rem;
    background: var(--sheet);
    border: 1px solid var(--seam);
    border-radius: var(--radius);
    cursor: pointer;
  }

  .examples button[aria-pressed='true'] {
    border-color: var(--lane);
    box-shadow: inset 0 -2px 0 var(--lane);
  }

  .baseline {
    display: grid;
    gap: 0.2rem;
    color: var(--slate);
    font-size: var(--step--2);
  }

  select {
    padding: 0.35rem 0.5rem;
    background: var(--sheet);
    border: 1px solid var(--seam);
    border-radius: var(--radius);
  }

  .edit {
    max-width: 44rem;
    margin-bottom: var(--space-3);
  }

  .edit summary {
    cursor: pointer;
    color: var(--lane);
  }

  .edit textarea {
    display: block;
    width: 100%;
    margin: var(--space-1) 0;
    padding: var(--space-2);
    background: var(--sheet);
    border: 1px solid var(--seam);
    font-family: var(--font-doc);
    font-size: var(--step-0);
    line-height: 1.6;
  }

  .primary {
    padding: 0.5rem 1.2rem;
    background: var(--ink);
    color: var(--sheet);
    border: 1px solid var(--ink);
    border-radius: var(--radius);
    font-weight: 700;
    cursor: pointer;
  }

  .primary:disabled {
    opacity: 0.45;
  }

  .summary {
    max-width: 52rem;
    margin-bottom: var(--space-2);
    font-size: var(--step-0);
  }

  .columns {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: var(--space-3);
  }

  .legend {
    max-width: 52rem;
    margin-top: var(--space-2);
    color: var(--slate);
  }

  .tag {
    padding: 0 0.3rem;
    color: var(--held);
    font-size: var(--step--2);
    font-weight: 700;
    border: 1px solid var(--held);
    border-radius: var(--radius);
  }

  .error {
    max-width: 44rem;
    margin-bottom: var(--space-2);
    padding: var(--space-1) var(--space-2);
    background: var(--sheet);
    border: 1px solid var(--held);
    border-radius: var(--radius);
  }

  @media (max-width: 800px) {
    .columns {
      grid-template-columns: minmax(0, 1fr);
    }
  }
</style>
