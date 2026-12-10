<script lang="ts">
  import type { Example } from '../api/client';

  let {
    examples,
    chosen,
    editing,
    onpick,
    onpaste,
  }: {
    examples: Example[];
    /** The example on screen, or null for the person's own text. */
    chosen: string | null;
    editing: boolean;
    onpick: (example: Example) => void;
    onpaste: () => void;
  } = $props();
</script>

<!-- One row of choices: each example by name, then the person's own text. The pressed one is
     what the panels below show. -->
<div class="picker" role="group" aria-label="Document to check">
  {#each examples as example (example.id)}
    <button
      type="button"
      class="choice"
      aria-pressed={!editing && chosen === example.id}
      onclick={() => onpick(example)}
    >
      <span class="dot" class:planted={example.has_attack} aria-hidden="true"></span>
      {example.title}
    </button>
  {/each}
  <button type="button" class="choice own" aria-pressed={editing} onclick={onpaste}
    >Paste your own</button
  >
</div>

<style>
  .picker {
    display: flex;
    flex-wrap: wrap;
    gap: var(--space-2);
    min-width: 0;
    max-width: 100%;
  }

  .choice {
    display: inline-flex;
    align-items: center;
    gap: var(--space-2);
    height: 2.25rem;
    padding: 0 0.875rem;
    background: var(--surface);
    border: 1px solid var(--line-strong);
    border-radius: 999px;
    color: var(--ink-2);
    font-size: var(--text-sm);
    font-weight: 500;
    white-space: nowrap;
    cursor: pointer;
    transition:
      border-color 140ms ease-out,
      background-color 140ms ease-out,
      color 140ms ease-out;
  }

  .choice:hover {
    border-color: var(--ink-2);
    color: var(--ink);
  }

  .choice[aria-pressed='true'] {
    background: var(--ink);
    border-color: var(--ink);
    color: #fff;
  }

  /* Examples with something planted carry a red dot; clean ones a grey one. */
  .dot {
    width: 0.5rem;
    height: 0.5rem;
    border-radius: 50%;
    background: var(--line-strong);
  }

  .dot.planted {
    background: var(--removed);
  }

  .choice[aria-pressed='true'] .dot {
    box-shadow: 0 0 0 1.5px #fff;
  }

  .own {
    border-style: dashed;
  }

  .own[aria-pressed='true'] {
    border-style: solid;
  }

  /* Phones: one row that scrolls sideways instead of a tall stack of pills. */
  @media (max-width: 40rem) {
    .picker {
      flex-wrap: nowrap;
      overflow-x: auto;
      margin-inline: calc(-1 * var(--space-4));
      padding: 2px var(--space-4);
      scrollbar-width: none;
    }

    .picker::-webkit-scrollbar {
      display: none;
    }
  }
</style>
