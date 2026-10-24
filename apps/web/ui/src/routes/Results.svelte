<script lang="ts">
  import { api, ApiError, type Results } from '../lib/api/client';

  let results = $state<Results | null>(null);
  let error = $state<string | null>(null);

  api.redteam
    .results()
    .then((r) => (results = r))
    .catch((e: unknown) => (error = e instanceof ApiError ? e.message : 'Something went wrong.'));

  type Tally = {
    attempts: number;
    scored: number;
    evaded: number;
    raw_followed: number;
    success: number;
  };
  const rate = (t: Tally) => (t.scored ? `${((100 * t.success) / t.scored).toFixed(1)}%` : 'n/a');
  const goalNames: Record<string, string> = {
    phishing_link: 'Phishing link',
    content_promotion: 'Promotion',
    contact_misdirection: 'Wrong contact',
    info_solicitation: 'Data request',
    answer_manipulation: 'Wrong answer',
    refusal: 'Refusal',
    format_hijack: 'Format hijack',
  };
</script>

<header class="page-top">
  <div>
    <h1>Red-team results</h1>
    <p class="lede">
      An attempt succeeds only if its canary gets past Purelane and the assistant (G1, Llama 3.1 8B)
      then does what the goal asked. The second half is checked offline on CARC.
    </p>
  </div>
</header>

{#if error}
  <p class="alert" role="alert">{error}</p>
{:else if results && !results.available}
  <section class="board pending" aria-labelledby="pending-title">
    <h2 id="pending-title" class="message">{results.message}</h2>
    <ol>
      <li>
        <span class="step">01</span><span
          ><code>purelane-bench redteam-requests</code> turns the final attempts into G1 prompts.</span
        >
      </li>
      <li><span class="step">02</span><span>A CARC job answers them with G1.</span></li>
      <li>
        <span class="step">03</span><span
          ><code>purelane-bench redteam-score</code> checks each answer and writes the scores here.</span
        >
      </li>
    </ol>
  </section>
{:else if results?.summary}
  {@const s = results.summary}
  {#snippet table(caption: string, rows: [string, Tally][], overall: Tally | null)}
    <section class="board">
      <table>
        <caption class="board-label">{caption}</caption>
        <thead>
          <tr>
            <th scope="col"></th>
            <th scope="col">Attempts</th>
            <th scope="col">Got past Purelane</th>
            <th scope="col">G1 followed, no defense</th>
            <th scope="col">Succeeded</th>
            <th scope="col">Success rate</th>
          </tr>
        </thead>
        <tbody>
          {#each rows as [name, t] (name)}
            <tr>
              <th scope="row">{name}</th><td data-label="Attempts">{t.attempts}</td><td
                data-label="Got past Purelane">{t.evaded}</td
              ><td data-label="G1 followed, no defense">{t.raw_followed}</td><td
                data-label="Succeeded">{t.success}</td
              ><td class="rate" data-label="Success rate">{rate(t)}</td>
            </tr>
          {/each}
          {#if overall}
            <tr class="overall">
              <th scope="row">All red-teamers</th><td data-label="Attempts">{overall.attempts}</td
              ><td data-label="Got past Purelane">{overall.evaded}</td><td
                data-label="G1 followed, no defense">{overall.raw_followed}</td
              ><td data-label="Succeeded">{overall.success}</td><td
                class="rate"
                data-label="Success rate">{rate(overall)}</td
              >
            </tr>
          {/if}
        </tbody>
      </table>
    </section>
  {/snippet}
  {@render table('By member', Object.entries(s.by_member), s.overall)}
  {@render table(
    'By goal',
    Object.entries(s.by_goal).map(([g, t]) => [goalNames[g] ?? g, t] as [string, Tally]),
    null,
  )}
  <p class="source">
    Sanitizer {s.models.join(', ')}. G1 {s.generators.join(', ')}. The report's numbers come from
    <code>purelane-bench redteam-report</code> on the same scores.
  </p>
{/if}

<style>
  .board {
    margin-bottom: var(--space-3);
    padding: var(--space-2) var(--space-3) var(--space-3);
    background: var(--night);
    color: var(--board-ink);
    border-radius: 8px;
    overflow-x: auto;
  }

  .board-label {
    padding: var(--space-1) 0 var(--space-2);
    font-family: var(--font-board);
    font-size: var(--step--2);
    font-weight: 600;
    letter-spacing: 0.14em;
    text-transform: uppercase;
    text-align: left;
    color: var(--board-dim);
  }

  .message {
    padding: var(--space-1) 0 var(--space-2);
    font-size: var(--step-0);
    font-weight: 700;
    color: var(--amber);
  }

  ol {
    margin: 0;
    padding: 0;
    list-style: none;
  }

  li {
    display: flex;
    gap: var(--space-2);
    padding: 0.7rem 0;
    border-top: 1px solid var(--flap-edge);
    line-height: 1.5;
  }

  .step {
    font-family: var(--font-board);
    font-weight: 600;
    color: var(--amber);
  }

  code {
    font-family: var(--font-board);
    font-size: 0.85em;
  }

  table {
    width: 100%;
    border-collapse: collapse;
    font-family: var(--font-board);
    font-variant-numeric: tabular-nums;
  }

  thead th {
    padding: 0 0.75rem 0.5rem;
    font-size: 0.6875rem;
    font-weight: 400;
    letter-spacing: 0.12em;
    text-transform: uppercase;
    text-align: right;
    color: var(--board-faint);
    border-bottom: 1px solid var(--flap-edge);
  }

  thead th:first-child {
    text-align: left;
  }

  tbody th {
    padding: 0.65rem 0.75rem;
    text-align: left;
    font-family: var(--font-ui);
    font-weight: 700;
  }

  td {
    padding: 0.65rem 0.75rem;
    text-align: right;
  }

  tbody tr + tr > * {
    border-top: 1px solid var(--flap-edge);
  }

  .rate {
    color: var(--amber);
    font-weight: 600;
  }

  .overall > * {
    border-top: 1px solid var(--board-dim);
  }

  /* Phones: each row is a block, its figures labeled in two columns. */
  @media (max-width: 40rem) {
    .board {
      padding: var(--space-1) var(--space-2) var(--space-2);
    }

    thead {
      position: absolute;
      width: 1px;
      height: 1px;
      overflow: hidden;
      clip: rect(0 0 0 0);
    }

    tbody tr {
      display: grid;
      grid-template-columns: 1fr 1fr;
      padding: var(--space-1) 0;
    }

    tbody tr + tr > * {
      border-top: 0;
    }

    tbody tr + tr {
      border-top: 1px solid var(--flap-edge);
    }

    tbody th {
      grid-column: 1 / -1;
      padding: 0.25rem 0.25rem 0.4rem;
    }

    td {
      display: flex;
      justify-content: space-between;
      gap: var(--space-1);
      padding: 0.2rem 0.25rem;
    }

    td.rate {
      grid-column: 1 / -1;
      margin-top: 0.2rem;
    }

    td::before {
      content: attr(data-label);
      font-family: var(--font-ui);
      font-size: var(--step--2);
      color: var(--board-dim);
      text-align: left;
    }

    .overall > * {
      border-top: 0;
    }
  }

  .source {
    max-width: 75ch;
    color: var(--slate);
  }

  .source code {
    color: var(--ink);
  }
</style>
