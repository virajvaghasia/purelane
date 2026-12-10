<script lang="ts">
  import { score } from '../document';

  let {
    points,
    op = $bindable(),
    threshold = $bindable(),
  }: {
    points: Record<string, number>;
    op: string | null;
    threshold: number;
    /** Kept for callers of the old board; the control has one look now. */
    tone?: string;
  } = $props();

  const order = ['strict', 'balanced', 'permissive'];
  const names = $derived(Object.keys(points).sort((a, b) => order.indexOf(a) - order.indexOf(b)));
  const labels: Record<string, string> = {
    strict: 'Strict',
    balanced: 'Balanced',
    permissive: 'Permissive',
  };

  // The trained detector's thresholds sit between 0.0001 and 0.01, so the slider moves on a
  // log scale from 0.0001 to 1: every decade gets the same room.
  const LOW = -4;
  const toPos = (t: number) => Math.min(0, Math.max(LOW, Math.log10(Math.max(t, 10 ** LOW))));
  const fromPos = (p: number) => Number((10 ** p).toPrecision(2));

  function choose(name: string) {
    op = name;
    threshold = points[name] ?? threshold;
  }

  function slide(event: Event) {
    threshold = fromPos(Number((event.currentTarget as HTMLInputElement).value));
    op = names.find((n) => score(points[n] ?? -1) === score(threshold)) ?? null;
  }

  // Where each operating point sits on the track, as small ticks under it.
  const ticks = $derived(
    names.map((n) => ({
      n,
      letter: (labels[n] ?? n).charAt(0).toUpperCase(),
      at: (toPos(points[n] ?? 0) - LOW) / -LOW,
    })),
  );
</script>

<fieldset class="control">
  <legend class="section-label">Threshold</legend>
  <div class="row">
    <div class="segmented points">
      {#each names as name (name)}
        <button
          type="button"
          aria-pressed={op === name}
          onclick={() => choose(name)}
          title="Hold segments scoring {score(points[name] ?? 0)} or more"
          >{labels[name] ?? name}</button
        >
      {/each}
    </div>
    <output class="value num" aria-live="polite">{score(threshold)}</output>
  </div>
  <div class="track">
    <input
      type="range"
      aria-label="Threshold"
      aria-valuetext={score(threshold)}
      min={LOW}
      max="0"
      step="0.01"
      value={toPos(threshold)}
      oninput={slide}
    />
    <div class="ticks" aria-hidden="true">
      {#each ticks as t (t.n)}<span
          class="tick"
          class:on={op === t.n}
          style:left="{t.at * 100}%"
          title="{labels[t.n] ?? t.n}: {score(points[t.n] ?? 0)}">{t.letter}</span
        >{/each}
    </div>
    <div class="scale num" aria-hidden="true">
      <span>0.0001</span><span>0.001</span><span>0.01</span><span>0.1</span><span>1</span>
    </div>
  </div>
  <p class="help">Segments scoring at or above the threshold are held. Strict holds more.</p>
</fieldset>

<style>
  .control {
    display: grid;
    gap: var(--space-3);
    margin: 0;
    padding: 0;
    border: 0;
    min-width: 0;
  }

  legend {
    float: left;
    padding: 0;
  }

  .row {
    clear: both;
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: var(--space-2) var(--space-3);
  }

  .value {
    min-width: 4.5rem;
    padding: 0.25rem 0.5rem;
    background: var(--sunken);
    border-radius: var(--radius-sm);
    color: var(--ink);
    font-size: var(--text-sm);
    font-weight: 500;
    text-align: center;
  }

  .track {
    position: relative;
  }

  input[type='range'] {
    display: block;
    width: 100%;
    height: 1.25rem;
    margin: 0;
    background: transparent;
    appearance: none;
    cursor: pointer;
  }

  input[type='range']::-webkit-slider-runnable-track {
    height: 4px;
    background: var(--line);
    border-radius: 2px;
  }

  input[type='range']::-moz-range-track {
    height: 4px;
    background: var(--line);
    border-radius: 2px;
  }

  input[type='range']::-webkit-slider-thumb {
    appearance: none;
    width: 16px;
    height: 16px;
    margin-top: -6px;
    background: var(--surface);
    border: 1.5px solid var(--ink);
    border-radius: 50%;
    box-shadow: 0 1px 2px rgb(17 23 20 / 0.2);
  }

  input[type='range']::-moz-range-thumb {
    width: 14px;
    height: 14px;
    background: var(--surface);
    border: 1.5px solid var(--ink);
    border-radius: 50%;
  }

  input[type='range']:focus-visible {
    outline-offset: 4px;
  }

  /* The operating points under the track: a hairline and its initial. */
  .ticks {
    position: relative;
    height: 1.125rem;
    margin: 2px 8px 0;
  }

  .tick {
    position: absolute;
    top: 0;
    transform: translateX(-50%);
    padding-top: 7px;
    color: var(--muted);
    font-size: 0.625rem;
    font-weight: 600;
    line-height: 1;
  }

  .tick::before {
    content: '';
    position: absolute;
    top: 0;
    left: 50%;
    width: 1px;
    height: 5px;
    background: var(--muted);
  }

  .tick.on {
    color: var(--ink);
  }

  /* Narrow tracks: neighbouring points (Balanced and Permissive) would touch; only the chosen
     point keeps its letter. */
  @media (max-width: 40rem) {
    .tick:not(.on) {
      color: transparent;
    }
  }

  .scale {
    display: flex;
    justify-content: space-between;
    margin-top: var(--space-1);
    color: var(--muted);
    font-size: 0.6875rem;
  }

  .help {
    color: var(--muted);
    font-size: var(--text-sm);
  }
</style>
