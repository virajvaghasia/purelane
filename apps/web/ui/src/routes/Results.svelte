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
        <span class="step num">1</span><span
          ><code>purelane-bench redteam-requests</code> turns the final attempts into G1 prompts.</span
        >
      </li>
      <li><span class="step num">2</span><span>A CARC job answers them with G1.</span></li>
      <li>
        <span class="step num">3</span><span
          ><code>purelane-bench redteam-score</code> checks each answer and writes the scores here.</span
        >
      </li>
    </ol>
  </section>
{:else if results?.summary}
  {@const s = results.summary}
  {#snippet table(caption: string, rows: [string, Tally][], overall: Tally | null)}
    <section class="board">
      <table class="table">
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
    margin-bottom: var(--space-5);
    background: var(--surface);
    border: 1px solid var(--line);
    border-radius: var(--radius-lg);
    overflow-x: auto;
  }

  .board-label {
    padding: var(--space-3) var(--space-4);
    font-size: var(--text-sm);
    font-weight: 600;
    text-align: left;
    color: var(--ink-2);
    border-bottom: 1px solid var(--line);
  }

  .pending {
    max-width: 44rem;
    padding: var(--space-5);
  }

  .message {
    margin-bottom: var(--space-4);
    font-size: var(--text-lg);
    font-weight: 600;
  }

  ol {
    margin: 0;
    padding: 0;
    list-style: none;
  }

  li {
    display: flex;
    gap: var(--space-3);
    padding: var(--space-3) 0;
    border-top: 1px solid var(--line);
    line-height: 1.55;
    color: var(--ink-2);
  }

  .step {
    flex: none;
    display: grid;
    place-items: center;
    width: 1.375rem;
    height: 1.375rem;
    border-radius: 50%;
    background: var(--sunken);
    color: var(--ink);
    font-size: var(--text-xs);
    font-weight: 500;
  }

  code {
    padding: 0.05em 0.35em;
    background: var(--sunken);
    border-radius: var(--radius-sm);
  }

  table {
    font-variant-numeric: tabular-nums;
  }

  thead th {
    text-align: right;
  }

  thead th:first-child {
    text-align: left;
    padding-left: var(--space-4);
  }

  tbody th {
    padding: 0.625rem 0.75rem 0.625rem var(--space-4);
    text-align: left;
    font-weight: 500;
    border-bottom: 1px solid var(--line);
  }

  td {
    font-family: var(--font-mono);
    font-size: var(--text-sm);
    text-align: right;
  }

  td:last-child,
  thead th:last-child {
    padding-right: var(--space-4);
  }

  .rate {
    color: var(--ink);
    font-weight: 500;
  }

  .overall > * {
    background: var(--sunken);
    font-weight: 600;
  }

  /* Phones: each row is a block, its figures labeled in two columns. */
  @media (max-width: 40rem) {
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
      padding: var(--space-2) var(--space-3);
      border-bottom: 1px solid var(--line);
    }

    tbody th,
    td {
      border-bottom: 0 !important;
    }

    tbody th {
      grid-column: 1 / -1;
      padding: var(--space-1) 0 var(--space-2);
    }

    td {
      display: flex;
      justify-content: space-between;
      gap: var(--space-2);
      padding: var(--space-1) var(--space-2) var(--space-1) 0;
    }

    td.rate {
      grid-column: 1 / -1;
    }

    td::before {
      content: attr(data-label);
      font-family: var(--font-ui);
      font-size: var(--text-xs);
      color: var(--muted);
      text-align: left;
    }
  }

  .source {
    max-width: 75ch;
    color: var(--muted);
    line-height: 1.6;
  }

  .source code {
    color: var(--ink);
  }
</style>
