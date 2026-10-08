<script lang="ts">
  import { untrack } from 'svelte';
  import { api, ApiError, type Analysis, type Config, type Example } from '../lib/api/client';
  import SegmentBoard from '../lib/components/SegmentBoard.svelte';
  import ThresholdControl from '../lib/components/ThresholdControl.svelte';
  import { caption, paragraphs } from '../lib/document';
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

  // Open on a document with something planted in it, so the board shows its point at once.
  api.examples().then((list) => {
    examples = list;
    const first = initial.example === null ? list.find((e) => e.has_attack) : undefined;
    const chosen = list.find((e) => e.id === initial.example) ?? first;
    if (chosen) pick(chosen);
  });

  // Keep the URL in step, and re-analyze (debounced) only when the threshold itself moves:
  // reading the analysis here would make every result trigger another analysis.
  let timer: ReturnType<typeof setTimeout> | undefined;
  let lastSetting = '';
  $effect(() => {
    const setting = `${op}|${threshold}`;
    replaceSearch(
      writeState({ example: exampleId, op, t: op ? null : threshold }, window.location.search),
    );
    untrack(() => {
      const changed = lastSetting !== '' && setting !== lastSetting;
      lastSetting = setting;
      if (!changed || !analysis || editing) return;
      clearTimeout(timer);
      timer = setTimeout(() => void run(), 250);
    });
  });

  // Paste your own: an empty box, focused; Cancel brings back what was on screen.
  let saved = $state<{ exampleId: string | null; text: string } | null>(null);
  let box = $state<HTMLTextAreaElement | null>(null);

  function edit() {
    saved = { exampleId, text };
    editing = true;
    exampleId = null;
    text = '';
    queueMicrotask(() => box?.focus());
  }

  function cancel() {
    if (!saved || !analysis) return;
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

  function choose(event: Event) {
    const id = (event.currentTarget as HTMLSelectElement).value;
    const example = examples.find((e) => e.id === id);
    if (example) pick(example);
  }

  const gap = ' '; // between segments: block boundaries trim template whitespace

  // The segment highlighted in both the document and the board.
  let active = $state<number | null>(null);

  // Pointing at a sentence lights its row (the keyboard path is the board's rows).
  let prose = $state<HTMLDivElement | null>(null);
  $effect(() => {
    const el = prose;
    if (!el) return;
    // Touch screens have no hover: a tap would leave a sentence lit with no way to clear it.
    if (typeof matchMedia === 'function' && !matchMedia('(hover: hover)').matches) return;
    const over = (e: PointerEvent) => {
      const seg = (e.target as Element).closest<HTMLElement>('[data-seg]');
      active = seg ? Number(seg.dataset.seg) : null;
    };
    const leave = () => (active = null);
    el.addEventListener('pointerover', over);
    el.addEventListener('pointerleave', leave);
    return () => {
      el.removeEventListener('pointerover', over);
      el.removeEventListener('pointerleave', leave);
    };
  });

  // j and k step through the held rows (not while typing), showing each in the document.
  function step(event: KeyboardEvent) {
    if (event.key !== 'j' && event.key !== 'k') return;
    const target = event.target;
    if (target instanceof Element && target.closest('input, textarea, select, [contenteditable]'))
      return;
    const rows = [...document.querySelectorAll<HTMLElement>('tr.held[data-row]')];
    if (rows.length === 0) return;
    const at = rows.indexOf(document.activeElement as HTMLElement);
    const next = event.key === 'j' ? (at + 1) % rows.length : at <= 0 ? rows.length - 1 : at - 1;
    const row = rows[next];
    if (!row) return;
    row.focus();
    show(Number(row.dataset.row));
  }

  function show(index: number) {
    const reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;
    document
      .getElementById(`seg-${String(index)}`)
      ?.scrollIntoView({ block: 'center', behavior: reduce ? 'auto' : 'smooth' });
  }

  const segments = $derived(analysis && !editing ? analysis.segments : []);
  const received = $derived(
    analysis
      ? analysis.segments
          .filter((s) => !s.removed)
          .map((s) => s.text)
          .join(' ')
      : '',
  );
</script>

<svelte:window onkeydown={step} />

<div class="explore">
  <header class="top page-top">
    <div>
      <h1>{editing ? 'Your document' : (chosen?.title ?? 'Your document')}</h1>
      {#if chosen && !editing}<p class="lede">{chosen.note}</p>{/if}
    </div>
    <div class="tools">
      <select
        class="select"
        onchange={choose}
        value={exampleId ?? ''}
        aria-label="Example document"
      >
        <option value="" disabled>Choose an example</option>
        {#each examples as example (example.id)}
          <option value={example.id}>{example.title}</option>
        {/each}
      </select>
      {#if !editing}
        <button class="btn" type="button" onclick={edit}>Paste your own</button>
      {/if}
    </div>
  </header>

  <section class="doc" aria-label="Document">
    {#if error}
      <p class="alert" role="alert">{error}</p>
    {/if}

    {#if editing}
      <label class="editing">
        <span class="visually-hidden">Document</span>
        <textarea
          bind:this={box}
          bind:value={text}
          onkeydown={keys}
          rows="12"
          spellcheck="false"
          placeholder="Paste an email, a policy page, a README, or any text a model would retrieve."
        ></textarea>
      </label>
      <div class="actions">
        <span class="count" class:over={tooLong}
          >{text.length} of {config.max_chars} characters</span
        >
        {#if saved && analysis}
          <button class="btn" type="button" onclick={cancel}>Cancel</button>
        {/if}
        <button
          class="btn primary"
          type="button"
          onclick={run}
          disabled={busy || !text.trim() || tooLong}
          aria-keyshortcuts="Control+Enter Meta+Enter"
          >{busy ? 'Checking' : 'Check document'}</button
        >
      </div>
      <p class="hint">Ctrl or ⌘ + Enter also checks it.</p>
    {:else if analysis}
      <div class="prose" bind:this={prose}>
        {#each paragraphs(analysis.segments) as para (para.index)}
          <p>
            {#each para.segments as s, i (s.index)}{#if i > 0}{gap}{/if}<span
                class="s"
                id="seg-{s.index}"
                data-seg={s.index}
                class:active={active === s.index}
                >{#if s.removed}<del>{s.text}</del>{:else}{s.text}{/if}<sup aria-hidden="true"
                  >{s.index + 1}</sup
                ></span
              >{/each}
          </p>
        {/each}
      </div>
      <p class="caption" aria-live="polite">{caption(analysis.segments)}</p>
      {#if analysis.segments.length > 12}
        <details class="received">
          <summary>What the model receives</summary>
          <p>{received || 'Nothing: every segment is held.'}</p>
        </details>
      {:else}
        <div class="received">
          <h2>What the model receives</h2>
          <p>{received || 'Nothing: every segment is held.'}</p>
        </div>
      {/if}
    {/if}
  </section>

  <SegmentBoard {segments} bind:active onpick={show}>
    {#snippet foot()}
      <ThresholdControl points={config.operating_points} bind:op bind:threshold tone="night" />
    {/snippet}
  </SegmentBoard>
</div>

<style>
  /* One title row across both columns; below it, two columns that share a top and a bottom. */
  .top {
    grid-column: 1 / -1;
    margin-bottom: 0;
  }

  .explore {
    display: grid;
    grid-template-columns: minmax(0, 5fr) minmax(0, 7fr);
    grid-template-rows: auto 1fr;
    gap: var(--space-3) var(--space-6);
    align-items: stretch;
  }

  .doc {
    display: flex;
    flex-direction: column;
    min-width: 0;
  }

  .prose {
    font-size: 1.1875rem;
    line-height: 1.6;
    max-width: var(--doc-measure);
  }

  .prose p + p {
    margin-top: var(--space-2);
  }

  .s {
    border-radius: 2px;
    transition: background-color 120ms ease-out;
  }

  .s.active {
    background: #fff3c4;
    box-shadow: 0 0 0 2px #fff3c4;
  }

  del {
    color: var(--strike-ink);
    background: var(--strike-wash);
    text-decoration-color: var(--strike);
    text-decoration-thickness: 2px;
  }

  sup {
    margin-left: 0.1em;
    font-family: var(--font-board);
    font-size: 0.625rem;
    color: var(--slate);
  }

  .caption {
    margin-top: var(--space-3);
    max-width: var(--doc-measure);
    color: var(--slate);
    line-height: 1.55;
  }

  /* Pinned to the column's foot, level with the threshold control on the board. */
  .received {
    margin-top: auto;
    padding-top: var(--space-4);
  }

  .received summary {
    padding-top: var(--space-2);
    border-top: 1px solid var(--paper-edge);
    font-size: var(--step--2);
    font-weight: 700;
    letter-spacing: 0.04em;
    text-transform: uppercase;
    color: var(--slate);
    cursor: pointer;
  }

  .received summary + p {
    margin-top: var(--space-1);
  }

  .received h2 {
    padding-top: var(--space-2);
    margin-bottom: var(--space-1);
    border-top: 1px solid var(--paper-edge);
    font-size: var(--step--2);
    font-weight: 700;
    letter-spacing: 0.04em;
    text-transform: uppercase;
    color: var(--slate);
  }

  .received p {
    max-width: var(--doc-measure);
    line-height: 1.55;
  }

  .editing {
    display: block;
    background: #fff;
    border: 1px solid #9aa0a8;
    border-radius: 6px;
    padding: var(--space-2) var(--space-3);
  }

  .editing:focus-within {
    outline: 2px solid var(--night);
    outline-offset: 2px;
  }

  textarea {
    display: block;
    width: 100%;
    min-height: 16rem;
    resize: vertical;
    border: 0;
    background: transparent;
    font-size: var(--step-0);
    line-height: 1.65;
  }

  textarea:focus-visible {
    outline: none;
  }

  .actions {
    display: flex;
    align-items: center;
    gap: var(--space-1);
    margin-top: var(--space-2);
  }

  .count {
    margin-right: auto;
    color: var(--slate);
    font-size: var(--step--2);
  }

  .hint {
    margin-top: var(--space-1);
    color: var(--slate);
    font-size: var(--step--2);
    text-align: right;
  }

  .count.over {
    color: var(--strike);
    font-weight: 700;
  }

  @media (max-width: 64rem) {
    .explore {
      grid-template-columns: minmax(0, 1fr);
      grid-template-rows: none;
    }
  }
</style>
