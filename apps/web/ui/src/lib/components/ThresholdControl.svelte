<script lang="ts">
  import { score } from '../document';

  let {
    points,
    op = $bindable(),
    threshold = $bindable(),
  }: { points: Record<string, number>; op: string | null; threshold: number } = $props();

  const order = ['strict', 'balanced', 'permissive'];
  const names = $derived(Object.keys(points).sort((a, b) => order.indexOf(a) - order.indexOf(b)));
  const labels: Record<string, string> = {
    strict: 'Strict',
    balanced: 'Balanced',
    permissive: 'Permissive',
  };

  function choose(name: string) {
    op = name;
    threshold = points[name] ?? threshold;
  }

  function slide(event: Event) {
    threshold = Number((event.currentTarget as HTMLInputElement).value);
    op = names.find((n) => points[n] === threshold) ?? null;
  }
</script>

<fieldset class="control">
  <legend>Operating point</legend>
  <div class="points">
    {#each names as name (name)}
      <button
        type="button"
        aria-pressed={op === name}
        onclick={() => choose(name)}
        title="Remove segments scoring {score(points[name] ?? 0)} or more"
        >{labels[name] ?? name}</button
      >
    {/each}
  </div>
  <label class="slider">
    <span>Threshold <output>{score(threshold)}</output></span>
    <input type="range" min="0" max="1" step="0.01" value={threshold} oninput={slide} />
  </label>
</fieldset>

<style>
  .control {
    display: flex;
    flex-wrap: wrap;
    align-items: end;
    gap: var(--space-2) var(--space-3);
    margin: 0;
    padding: 0;
    border: 0;
  }

  legend {
    padding: 0;
    margin-bottom: var(--space-1);
    color: var(--slate);
    font-size: var(--step--2);
  }

  .points {
    display: inline-flex;
    border: 1px solid var(--seam);
    border-radius: var(--radius);
  }

  .points button {
    padding: 0.45rem 0.9rem;
    background: var(--sheet);
    border: 0;
    border-right: 1px solid var(--seam);
    cursor: pointer;
  }

  .points button:last-child {
    border-right: 0;
  }

  .points button[aria-pressed='true'] {
    background: var(--ink);
    color: var(--sheet);
  }

  .slider {
    display: grid;
    gap: 0.25rem;
    min-width: 14rem;
    color: var(--slate);
    font-size: var(--step--2);
  }

  output {
    color: var(--ink);
    font-weight: 700;
  }

  input[type='range'] {
    accent-color: var(--lane);
    width: 100%;
  }
</style>
