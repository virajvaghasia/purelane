<script lang="ts">
  import { untrack } from 'svelte';
  import { api, ApiError, type Analysis, type Config, type Example } from '../lib/api/client';
  import ExamplePicker from '../lib/components/ExamplePicker.svelte';
  import SegmentBoard from '../lib/components/SegmentBoard.svelte';
  import ThresholdControl from '../lib/components/ThresholdControl.svelte';
  import { caption, paragraphs } from '../lib/document';
  import { replaceSearch, router } from '../lib/router.svelte';
  import { count } from '../lib/visits';
  import { readState, writeState } from '../lib/urlstate';

  let { config }: { config: Config } = $props();

  let counted = '';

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
      if (exampleId === null && text !== counted) {
        counted = text; // moving the cut-off checks the same text again: count it once
        count('check-own-text');
      }
      editing = false;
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
    if (editing) return;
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
  // A built-in example with nothing planted: anything held there is the detector's mistake.
  const falsePositives = $derived(
    chosen && !chosen.has_attack && !editing ? segments.filter((s) => s.removed).length : 0,
  );

  let copied = $state(false);
  async function copyReceived() {
    try {
      await navigator.clipboard.writeText(received);
      copied = true;
      setTimeout(() => (copied = false), 1600);
    } catch {
      copied = false;
    }
  }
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
    <div class="intro">
      <h1>Strike what an attacker planted. Keep the rest.</h1>
      <p class="lede">
        An AI assistant that reads a document can be tricked by instructions someone planted in it.
        Purelane finds those and removes them before the assistant reads the document, and keeps the
        document’s own instructions.
      </p>
    </div>
    <ExamplePicker {examples} chosen={exampleId} {editing} onpick={choose} onpaste={edit} />
  </header>

  <section class="doc" aria-label="Document">
    <div class="doc-head">
      <div class="doc-title">
        <h2>{editing ? 'Your document' : (chosen?.title ?? 'Your document')}</h2>
        {#if chosen && !editing}<p class="note">{chosen.note}</p>{/if}
      </div>
      {#if editing}
        <!-- At the top of the card, so they are on screen however tall the window is. -->
        <div class="head-actions">
          {#if saved && analysis}
            <button class="btn" type="button" onclick={cancel}>Cancel</button>
          {/if}
          <button
            class="btn primary"
            type="button"
            onclick={run}
            disabled={busy || !text.trim() || tooLong}
            aria-keyshortcuts="Control+Enter Meta+Enter"
            >{busy ? 'Checking…' : 'Check document'}</button
          >
        </div>
      {:else if analysis}
        <p class="legend">
          <span class="key"><span class="struck">Struck</span> removed</span>
          <span class="key"><span class="plain">Plain</span> reaches the model</span>
        </p>
      {/if}
    </div>

    {#if error}
      <p class="alert" role="alert">{error}</p>
    {/if}

    {#if editing}
      <div class="body editor">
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
          <span class="count num" class:over={tooLong}
            >{text.length} of {config.max_chars} characters</span
          >
          <span class="hint"><kbd>Ctrl</kbd> or <kbd>⌘</kbd> + <kbd>Enter</kbd> to check</span>
          <span class="private"
            >{#if config.rate_limit}Demo limits: {config.rate_limit} checks a minute.
            {/if}Your text is checked in memory and not saved.</span
          >
        </div>
      </div>
    {:else if analysis}
      <!-- Focusable, so the arrow keys scroll a document that is longer than its box. -->
      <!-- svelte-ignore a11y_no_noninteractive_tabindex -->
      <div class="body" class:busy role="region" aria-label="Checked text" tabindex="0">
        <div class="prose" bind:this={prose}>
          {#each paragraphs(analysis.segments) as para (para.index)}
            <p>
              {#each para.segments as s, i (s.index)}{#if i > 0}{gap}{/if}<span
                  class="s"
                  id="seg-{s.index}"
                  data-seg={s.index}
                  class:active={active === s.index}
                  >{#if s.removed}<del class="struck">{s.text}</del>{:else}{s.text}{/if}<sup
                    aria-hidden="true">{s.index + 1}</sup
                  ></span
                >{/each}
            </p>
          {/each}
        </div>
        <p class="caption" aria-live="polite">
          {caption(analysis.segments, falsePositives > 0)}
          {#if falsePositives > 0}<strong class="fp"
              >Nothing was planted here. Lines with links or phone numbers are a known weak spot.</strong
            >{/if}
        </p>
      </div>
      <div class="received">
        {#if analysis.segments.length > 12}
          <details>
            <summary class="section-label">What the model receives</summary>
            <p>{received || 'Nothing: every segment was removed.'}</p>
          </details>
        {:else}
          <div class="received-head">
            <h2 class="section-label">What the model receives</h2>
            {#if received}<button class="btn small" type="button" onclick={copyReceived}
                >{copied ? 'Copied' : 'Copy'}</button
              >{/if}
          </div>
          <p>{received || 'Nothing: every segment was removed.'}</p>
        {/if}
      </div>
    {:else}
      <div class="body"><p class="waiting">Loading the example…</p></div>
    {/if}
  </section>

  <SegmentBoard
    {segments}
    bind:active
    onpick={show}
    nothingPlanted={falsePositives > 0}
    threshold={analysis && !editing ? analysis.threshold : null}
    fill
  >
    {#snippet controls()}
      <ThresholdControl points={config.operating_points} bind:op bind:threshold />
    {/snippet}
  </SegmentBoard>
</div>

<style>
  .top {
    grid-column: 1 / -1;
    flex-direction: column;
    align-items: stretch;
    gap: var(--space-3);
    margin-bottom: 0;
  }

  .intro .lede {
    max-width: 96ch;
    margin-top: var(--space-1);
  }

  .doc-title {
    display: grid;
    gap: 0.125rem;
    min-width: 0;
  }

  .doc-title h2 {
    color: var(--ink);
    font-size: var(--text-md);
    font-weight: 600;
  }

  .note {
    color: var(--muted);
    font-size: var(--text-sm);
  }

  .explore {
    display: grid;
    grid-template-columns: minmax(0, 7fr) minmax(22rem, 5fr);
    grid-template-rows: auto 1fr;
    gap: var(--space-5) var(--space-5);
    align-items: start;
  }

  .doc {
    display: flex;
    flex-direction: column;
    min-width: 0;
    background: var(--surface);
    border: 1px solid var(--line);
    border-radius: var(--radius-lg);
  }

  .doc-head {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: var(--space-2) var(--space-4);
    min-height: 3.25rem;
    padding: var(--space-3) var(--space-5);
    border-bottom: 1px solid var(--line);
  }

  .legend {
    display: flex;
    gap: var(--space-4);
    color: var(--muted);
    font-size: var(--text-sm);
  }

  .key {
    display: inline-flex;
    align-items: center;
    gap: var(--space-2);
  }

  .key .struck,
  .key .plain {
    padding: 0 0.3em;
    font-size: var(--text-xs);
  }

  .key .plain {
    color: var(--ink);
    font-weight: 500;
  }

  .doc > .alert {
    margin: var(--space-4) var(--space-5) 0;
  }

  .body {
    padding: var(--space-5) var(--space-5) var(--space-6);
    transition: opacity 160ms ease-out;
  }

  .body:focus-visible {
    outline-offset: -2px;
  }

  .body.busy {
    opacity: 0.55;
  }

  .prose {
    max-width: var(--doc-measure);
    font-size: var(--text-lg);
    line-height: 1.7;
    color: var(--ink);
    text-wrap: pretty;
  }

  .prose p + p {
    margin-top: var(--space-4);
  }

  .s {
    border-radius: 3px;
    transition:
      background-color 120ms ease-out,
      box-shadow 120ms ease-out;
  }

  .s.active {
    background: var(--lane-active);
    box-shadow: 0 0 0 3px var(--lane-active);
  }

  .s.active del {
    background: var(--removed-active);
  }

  del.struck {
    text-decoration-thickness: 1.5px;
  }

  sup {
    margin-left: 0.15em;
    font-family: var(--font-mono);
    font-size: 0.6875rem;
    color: var(--muted);
  }

  .caption {
    margin-top: var(--space-5);
    padding-top: var(--space-4);
    max-width: var(--doc-measure);
    border-top: 1px solid var(--line);
    color: var(--muted);
    line-height: 1.6;
  }

  .received {
    padding: var(--space-4) var(--space-5) var(--space-5);
    background: var(--sunken);
    border-top: 1px solid var(--line);
    border-radius: 0 0 var(--radius-lg) var(--radius-lg);
  }

  .received p {
    margin-top: var(--space-2);
    max-width: var(--doc-measure);
    color: var(--ink-2);
    line-height: 1.6;
  }

  .received summary {
    cursor: pointer;
  }

  .received-head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: var(--space-3);
  }

  .btn.small {
    height: 1.75rem;
    padding: 0 0.625rem;
    font-size: var(--text-sm);
  }

  .fp {
    display: block;
    margin-top: var(--space-2);
    color: var(--ink);
    font-weight: 500;
  }

  .waiting {
    color: var(--muted);
  }

  .editing {
    display: block;
  }

  textarea {
    display: block;
    width: 100%;
    height: clamp(10rem, 45dvh, 24rem);
    padding: var(--space-3) var(--space-4);
    resize: vertical;
    background: var(--surface);
    border: 1px solid var(--line-strong);
    border-radius: var(--radius);
    font-size: var(--text-md);
    line-height: 1.65;
  }

  textarea:hover {
    border-color: var(--faint);
  }

  textarea:focus-visible {
    outline: 2px solid var(--focus);
    outline-offset: 0;
    border-color: transparent;
  }

  .actions {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: var(--space-2) var(--space-3);
    margin-top: var(--space-2);
  }

  .head-actions {
    display: flex;
    gap: var(--space-2);
    margin-left: auto;
  }

  .count {
    color: var(--muted);
    font-size: var(--text-sm);
  }

  .count.over {
    color: var(--removed);
    font-weight: 500;
  }

  .hint {
    margin-right: auto;
    color: var(--muted);
    font-size: var(--text-sm);
  }

  /* No keyboard shortcut on a touch screen. */
  @media (hover: none) {
    .hint {
      display: none;
    }
  }

  .private {
    color: var(--muted);
    font-size: var(--text-sm);
  }

  /* Side by side, the two blocks are the same height, in a short window too. */
  @media (min-width: 64.0625rem) {
    :global(html:not(.present)) .explore {
      align-items: stretch;
    }

    :global(html:not(.present)) .doc > .body {
      flex: 1 1 auto;
    }
  }

  /* A computer screen: the page fits one window. The document and the segments panel are the
     same height: as tall as the longer one, up to the window; then each scrolls inside its own
     box and the page itself does not. */
  @media (min-width: 64.0625rem) and (min-height: 40.0625rem) {
    :global(html:not(.present)) .explore {
      height: calc(100dvh - var(--header-h) - var(--space-6) - var(--space-6) - 1px);
      grid-template-rows: auto minmax(0, max-content);
      align-content: start;
      align-items: stretch;
    }

    :global(html:not(.present)) .doc {
      min-height: 0;
      overflow: hidden;
    }

    :global(html:not(.present)) .doc > .body {
      flex: 1 1 auto;
      min-height: 0;
      overflow-y: auto;
    }

    :global(html:not(.present)) .doc > .received {
      flex: none;
      max-height: 40%;
      overflow-y: auto;
    }

    :global(html:not(.present)) .doc > .doc-head {
      flex: none;
    }

    /* Pasting: the box fills the card and gives up height first, so the buttons under it
       stay on screen in a short window. */
    :global(html:not(.present)) .explore:has(.editor) {
      grid-template-rows: auto minmax(0, 1fr);
    }

    :global(html:not(.present)) .doc > .editor {
      display: flex;
      flex: 1 1 auto;
      flex-direction: column;
      overflow: hidden;
    }

    :global(html:not(.present)) .editor .editing {
      display: flex;
      flex: 1 1 auto;
      min-height: 0;
    }

    :global(html:not(.present)) .editor textarea {
      height: auto;
      flex: 1 1 auto;
      min-height: 6rem;
      resize: none;
    }

    :global(html:not(.present)) .editor .actions {
      flex: none;
    }

    :global(html:not(.present) main:has(.explore)) {
      padding-bottom: var(--space-6);
    }
  }

  @media (max-width: 64rem) {
    .explore {
      grid-template-columns: minmax(0, 1fr);
      grid-template-rows: none;
    }
  }

  @media (max-width: 40rem) {
    .doc-head,
    .body,
    .received {
      padding-inline: var(--space-4);
    }

    .prose {
      font-size: var(--text-md);
    }
  }
</style>
