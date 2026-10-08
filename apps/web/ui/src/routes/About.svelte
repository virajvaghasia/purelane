<script lang="ts">
  import type { Config } from '../lib/api/client';

  let { config }: { config: Config } = $props();

  const signals = [
    ['Wording', 'text that reads as planted rather than written for this document'],
    ['Command', 'instructions aimed at the reader or the assistant'],
    ['Structure', 'formatting that is out of place, such as chat markup or hidden carriers'],
    ['Topic', 'how far a segment drifts from what the rest of the document is about'],
    ['Flow', 'how sharply a segment breaks the document’s line of thought'],
  ];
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
      Model <strong>{config.model}</strong>, {config.mode} mode, threshold {config.threshold.toFixed(
        2,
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
      A personal project, licensed Apache-2.0. Text is set in Atkinson Hyperlegible Next and the
      board in Martian Mono, both under the SIL Open Font License (<a
        href="/licenses/atkinson-hyperlegible-next-OFL.txt">Atkinson Hyperlegible Next</a
      >,
      <a href="/licenses/martian-mono-OFL.txt">Martian Mono</a>). Library {config.library_version},
      web app {config.web_version}.
    </p>
  </section>
</article>

<style>
  .about {
    display: grid;
    grid-template-columns: 14rem minmax(0, 68ch);
    gap: 0 var(--space-6);
  }

  section {
    display: contents;
  }

  h2 {
    grid-column: 1;
    padding-top: var(--space-3);
    font-size: var(--step--2);
    font-weight: 700;
    letter-spacing: 0.04em;
    text-transform: uppercase;
    color: var(--slate);
    border-top: 1px solid var(--paper-edge);
  }

  p,
  dl {
    grid-column: 2;
    line-height: 1.65;
  }

  section > :nth-child(2) {
    padding-top: var(--space-3);
    border-top: 1px solid var(--paper-edge);
  }

  /* The title row's rule already opens the first section. */
  section:first-child > * {
    border-top: 0;
  }

  p + p,
  p + dl {
    margin-top: var(--space-2);
  }

  section:last-child > :last-child {
    padding-bottom: var(--space-4);
  }

  section > :last-child {
    margin-bottom: var(--space-4);
  }

  dl {
    display: grid;
    grid-template-columns: 7rem 1fr;
    gap: var(--space-1) var(--space-2);
  }

  dt {
    font-family: var(--font-board);
    font-size: var(--step--2);
    letter-spacing: 0.08em;
    text-transform: uppercase;
    padding-top: 0.2rem;
  }

  dd {
    margin: 0;
  }

  a {
    color: var(--ink);
    text-decoration-color: var(--amber);
    text-decoration-thickness: 2px;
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
      padding-top: var(--space-1);
      border-top: 0;
    }
  }
</style>
