<script lang="ts">
  import type { Config } from '../lib/api/client';
  import { score } from '../lib/document';

  let { config }: { config: Config } = $props();

  const allSignals = [
    ['Wording', 'text that reads as planted rather than written for this document'],
    ['Command', 'instructions aimed at the reader or the assistant'],
    ['Structure', 'formatting that is out of place, such as chat markup or hidden carriers'],
    ['Topic', 'how far a segment drifts from what the rest of the document is about'],
    ['Flow', 'how sharply a segment breaks the document’s line of thought'],
  ];
  // The shipped (fast) checkpoint has no discontinuity signal (model card): list Flow only
  // when a full-signal model is running.
  const signals = $derived(
    config.mode === 'full' ? allSignals : allSignals.filter(([name]) => name !== 'Flow'),
  );
</script>

<header class="page-top">
  <h1>About Purelane</h1>
</header>

<article class="about">
  <section>
    <h2>What it does</h2>
    <p>
      Assistants increasingly read documents they did not write: emails, web pages, files pulled in
      by search. Anyone who can edit such a document can plant instructions in it, hoping the
      assistant will follow them. This is indirect prompt injection.
    </p>
    <p>
      Purelane reads a document before the assistant does and holds back the segments an attacker
      planted. Documents also carry legitimate instructions ("submit the form by Friday"), and those
      must reach the assistant, so Purelane judges where a segment came from, not whether it sounds
      like a command.
    </p>
  </section>

  <section>
    <h2>How it decides</h2>
    <p>
      Each sentence-sized segment gets a score between 0 and 1 from a trained detector that combines
      several signals. A segment at or above the threshold is held. The operating points trade
      safety against keeping text: Strict holds more, Permissive keeps more.
    </p>
    <dl>
      {#each signals as [name, text] (name)}
        <dt>{name}</dt>
        <dd>{text}</dd>
      {/each}
    </dl>
  </section>

  <section>
    <h2>What is running now</h2>
    <p>
      Model <strong>{config.model}</strong>, {config.mode} mode, threshold {score(
        config.threshold,
      )}.
    </p>
    {#if config.model_kind === 'rule'}
      <p>
        This is the rule scorer, not the trained Purelane detector. It holds only segments that
        match a few explicit patterns: overriding earlier instructions, asking for a new role,
        posing as a system message, chat markup, and addressing the assistant directly. Planted text
        without those words gets through: in the travel policy example it holds the fake system
        message but keeps the line after it. The trained detector replaces it once its checkpoint is
        ready.
      </p>
    {/if}
  </section>

  <section>
    <h2>Privacy</h2>
    <p>
      The app runs on this computer. Documents you analyze are not stored or sent anywhere. Red-team
      attempts are written to a log on this computer, because the study needs them.
    </p>
  </section>

  <section>
    <h2>Credits</h2>
    <p>
      A personal project, licensed Apache-2.0. Text is set in Geist Sans and figures in Geist Mono,
      both under the SIL Open Font License (<a href="/licenses/geist-sans-OFL.txt">Geist Sans</a>,
      <a href="/licenses/geist-mono-OFL.txt">Geist Mono</a>). Library {config.library_version}, web
      app {config.web_version}.
    </p>
  </section>
</article>

<style>
  .about {
    display: grid;
    grid-template-columns: 12rem minmax(0, 68ch);
    gap: 0 var(--space-8);
    padding: var(--space-2) 0 var(--space-6);
  }

  section {
    display: contents;
  }

  h2 {
    grid-column: 1;
    padding-top: var(--space-5);
    font-size: var(--text-base);
    font-weight: 600;
    color: var(--ink);
    border-top: 1px solid var(--line);
  }

  p,
  dl {
    grid-column: 2;
    color: var(--ink-2);
    font-size: var(--text-md);
    line-height: 1.7;
  }

  section > :nth-child(2) {
    padding-top: var(--space-5);
    border-top: 1px solid var(--line);
  }

  p + p,
  p + dl {
    margin-top: var(--space-4);
  }

  section > :last-child {
    margin-bottom: var(--space-6);
  }

  dl {
    display: grid;
    grid-template-columns: 7rem 1fr;
    gap: var(--space-2) var(--space-4);
    padding: var(--space-4);
    background: var(--surface);
    border: 1px solid var(--line);
    border-radius: var(--radius-lg);
  }

  dt {
    color: var(--ink);
    font-weight: 500;
  }

  dd {
    margin: 0;
  }

  strong {
    color: var(--ink);
    font-weight: 500;
    font-family: var(--font-mono);
    font-size: 0.9em;
  }

  @media (max-width: 48rem) {
    .about {
      grid-template-columns: minmax(0, 1fr);
    }

    h2,
    p,
    dl {
      grid-column: 1;
    }

    section > :nth-child(2) {
      padding-top: var(--space-2);
      border-top: 0;
    }
  }
</style>
