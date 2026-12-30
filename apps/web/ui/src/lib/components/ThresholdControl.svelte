<script lang="ts">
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

  // Fine-tune swaps the three buttons for a slider in the same row, so opening it does not
  // push the segment list down. The slider marks the same three settings.
  let fine = $state(false);

  // Left to right: removes less to removes more, the same way the slider runs.
  const order = ['permissive', 'balanced', 'strict'];
  const names = $derived(Object.keys(points).sort((a, b) => order.indexOf(a) - order.indexOf(b)));
  const labels: Record<string, string> = {
    strict: 'Strict',
    balanced: 'Balanced',
    permissive: 'Permissive',
  };

  // The track runs from removes less (left) to removes more (right), with the settings evenly
  // spaced along it and one decade of room beyond each end; between two marks the line moves on
  // a log scale. The number itself never shows.
  const anchors = $derived.by(() => {
    const byLine = [...names].sort((x, y) => (points[y] ?? 0) - (points[x] ?? 0));
    const logs = byLine.map((n) => Math.log10(Math.max(points[n] ?? 1e-6, 1e-6)));
    const first = logs[0] ?? 0;
    const last = logs[logs.length - 1] ?? -4;
    return [Math.min(0, first + 1), ...logs, last - 1];
  });
  const posOf = (i: number) => i / (anchors.length - 1);

  function toTrack(t: number): number {
    const x = Math.log10(Math.max(t, 1e-9));
    if (x >= (anchors[0] ?? 0)) return 0;
    for (let i = 0; i < anchors.length - 1; i++) {
      const hi = anchors[i] ?? 0;
      const lo = anchors[i + 1] ?? 0;
      if (x <= hi && x >= lo) return posOf(i) + ((hi - x) / (hi - lo || 1)) * posOf(1);
    }
    return 1;
  }

  function fromTrack(v: number): number {
    const span = posOf(1);
    const i = Math.max(0, Math.min(anchors.length - 2, Math.floor(v / span)));
    const hi = anchors[i] ?? 0;
    const lo = anchors[i + 1] ?? 0;
    const x = hi - ((v - posOf(i)) / span) * (hi - lo);
    return Number((10 ** x).toPrecision(2));
  }

  // What each setting does, in the reader's terms.
  const meaning: Record<string, string> = {
    strict: 'Removes the most. A few real instructions may go with the planted ones.',
    balanced:
      'The default: removes what reads as planted and keeps the document’s own instructions.',
    permissive:
      'Removes only the clearest plants. Use it when losing a real instruction costs more.',
  };
  // Between or beyond the settings: say where the slider sits in the same words.
  const custom = $derived.by(() => {
    const byLine = [...names].sort((x, y) => (points[y] ?? 0) - (points[x] ?? 0));
    const name = (n: string | undefined) => (n ? (labels[n] ?? n) : '');
    const loosest = byLine[0];
    const strictest = byLine[byLine.length - 1];
    if (loosest && threshold > (points[loosest] ?? 0))
      return `Removes less than ${name(loosest)}: more planted text can get through.`;
    if (strictest && threshold < (points[strictest] ?? 0))
      return `Removes more than ${name(strictest)}: more of the document’s own instructions go too.`;
    const after = byLine.findIndex((n) => (points[n] ?? 0) < threshold);
    return `Between ${name(byLine[after - 1])} and ${name(byLine[after])}.`;
  });

  function choose(name: string) {
    op = name;
    threshold = points[name] ?? threshold;
  }

  function slide(event: Event) {
    const v = Number((event.currentTarget as HTMLInputElement).value);
    // Close to a setting's mark snaps onto it, so the tested settings are easy to land on.
    const near = names.find((n) => Math.abs(toTrack(points[n] ?? 0) - v) < 0.02);
    if (near) {
      op = near;
      threshold = points[near] ?? threshold;
      return;
    }
    threshold = fromTrack(v);
    op = null;
  }

  // Where each operating point sits on the track, as small ticks under it.
  const ticks = $derived(
    names.map((n) => ({
      n,
      at: toTrack(points[n] ?? 0),
    })),
  );
</script>

<fieldset class="control">
  <legend class="visually-hidden">Sensitivity</legend>
  <div class="row">
    <span class="section-label" aria-hidden="true">Sensitivity</span>
    {#if fine}
      <div class="track">
        <input
          type="range"
          aria-label="How much to remove"
          aria-valuetext={op ? (labels[op] ?? op) : 'Custom'}
          min="0"
          max="1"
          step="0.001"
          value={toTrack(threshold)}
          oninput={slide}
        />
        <div class="ticks" aria-hidden="true">
          <span class="end less">Less</span>
          {#each ticks as t (t.n)}<span
              class="tick"
              class:on={op === t.n}
              style:left="{t.at * 100}%">{labels[t.n] ?? t.n}</span
            >{/each}
          <span class="end more-end">More</span>
        </div>
      </div>
    {:else}
      <div class="segmented points">
        {#each names as name (name)}
          <button
            type="button"
            aria-pressed={op === name}
            onclick={() => choose(name)}
            title={meaning[name] ?? ''}>{labels[name] ?? name}</button
          >
        {/each}
      </div>
    {/if}
  </div>
  <div class="about">
    <p class="help" aria-live="polite">{op ? (meaning[op] ?? custom) : custom}</p>
    <button class="more" type="button" aria-expanded={fine} onclick={() => (fine = !fine)}
      >{fine ? 'Use presets' : 'Set your own cut-off'}</button
    >
  </div>
</fieldset>

<style>
  .control {
    display: grid;
    gap: var(--space-2);
    margin: 0;
    padding: 0;
    border: 0;
    min-width: 0;
  }

  /* The label and its three buttons share one row. */
  .row {
    display: flex;
    align-items: center;
    gap: var(--space-3);
  }

  .points {
    display: flex;
    flex: 1;
  }

  .points > button {
    flex: 1;
    justify-content: center;
  }

  /* What the setting does, with the Fine-tune switch at the end of the same line. */
  .about {
    display: flex;
    align-items: baseline;
    justify-content: space-between;
    gap: var(--space-3);
  }

  .more {
    flex: none;
    padding: 0;
    background: none;
    border: 0;
    color: var(--lane-ink);
    font-size: var(--text-sm);
    font-weight: 500;
    text-decoration: underline;
    text-decoration-color: color-mix(in srgb, currentColor 35%, transparent);
    text-underline-offset: 3px;
    cursor: pointer;
  }

  .more:hover {
    text-decoration-color: currentColor;
  }

  .track {
    position: relative;
    flex: 1;
    min-width: 0;
    padding-top: 0.5rem;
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
    box-shadow: 0 1px 2px rgb(var(--shade) / 0.2);
  }

  input[type='range']::-moz-range-thumb {
    width: 14px;
    height: 14px;
    background: var(--surface);
    border: 1.5px solid var(--ink);
    border-radius: 50%;
  }

  input[type='range']:focus-visible {
    outline: none;
  }

  input[type='range']:focus-visible::-webkit-slider-thumb {
    box-shadow:
      0 0 0 3px var(--surface),
      0 0 0 5px var(--focus);
  }

  input[type='range']:focus-visible::-moz-range-thumb {
    box-shadow:
      0 0 0 3px var(--surface),
      0 0 0 5px var(--focus);
  }

  /* The operating points under the track: a hairline and its initial. */
  .ticks {
    position: relative;
    height: 1.375rem;
    margin: 2px 8px 0;
  }

  .tick {
    position: absolute;
    top: 0;
    transform: translateX(-50%);
    padding-top: 7px;
    color: var(--muted);
    font-size: var(--text-xs);
    font-weight: 500;
    line-height: 1;
    white-space: nowrap;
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

  .end {
    position: absolute;
    top: 0;
    padding-top: 7px;
    color: var(--muted);
    font-size: 0.6875rem;
    line-height: 1;
  }

  .less {
    left: -8px;
  }

  .more-end {
    right: -8px;
  }

  .tick.on {
    color: var(--ink);
    font-weight: 600;
  }

  .help {
    color: var(--ink-2);
    font-size: var(--text-sm);
    line-height: 1.5;
    text-wrap: pretty;
  }
</style>
