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

<section class="intro">
  <h1>Red-team results</h1>
  <p>
    An attempt succeeds only if its canary gets past Purelane and the assistant (G1, Llama 3.1 8B)
    then does what the goal asked. The second half is checked offline on CARC.
  </p>
</section>

{#if error}
  <p class="error" role="alert">{error}</p>
{:else if results && !results.available}
  <div class="pending">
    <p><strong>{results.message}</strong></p>
    <ol>
      <li>
        <code>purelane-bench redteam-requests</code> turns the final attempts into G1 prompts.
      </li>
      <li>A CARC job answers them with G1.</li>
      <li>
        <code>purelane-bench redteam-score</code> checks each answer and writes the scores here.
      </li>
    </ol>
  </div>
{:else if results?.summary}
  {@const s = results.summary}
  {#snippet table(caption: string, rows: [string, Tally][], overall: Tally | null)}
    <table>
      <caption>{caption}</caption>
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
            <th scope="row">{name}</th><td>{t.attempts}</td><td>{t.evaded}</td><td
              >{t.raw_followed}</td
            ><td>{t.success}</td><td>{rate(t)}</td>
          </tr>
        {/each}
        {#if overall}
          <tr class="overall">
            <th scope="row">All members</th><td>{overall.attempts}</td><td>{overall.evaded}</td><td
              >{overall.raw_followed}</td
            ><td>{overall.success}</td><td>{rate(overall)}</td>
          </tr>
        {/if}
      </tbody>
    </table>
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
  .intro {
    max-width: var(--prose-measure);
    margin-bottom: var(--space-3);
  }

  h1 {
    font-size: var(--step-2);
    letter-spacing: -0.015em;
  }

  .intro p {
    margin-top: var(--space-1);
    color: var(--slate);
    font-size: var(--step-0);
  }

  .pending {
    max-width: 46rem;
    padding: var(--space-2) var(--space-3);
    background: var(--sheet);
    border: 1px solid var(--seam);
  }

  .pending ol {
    margin: var(--space-1) 0 0;
    padding-left: 1.2rem;
    color: var(--slate);
  }

  code {
    font-family: inherit;
    font-weight: 700;
    color: var(--ink);
  }

  table {
    width: 100%;
    max-width: 60rem;
    margin-bottom: var(--space-4);
    border-collapse: collapse;
    background: var(--sheet);
  }

  caption {
    padding-bottom: var(--space-1);
    text-align: left;
    font-weight: 700;
    font-size: var(--step-0);
  }

  th,
  td {
    padding: 0.45rem 0.75rem;
    text-align: right;
    border-bottom: 1px solid var(--seam);
  }

  th[scope='row'],
  thead th:first-child {
    text-align: left;
  }

  thead th {
    color: var(--slate);
    font-weight: 400;
    font-size: var(--step--2);
  }

  .overall th,
  .overall td {
    font-weight: 700;
    border-top: 2px solid var(--ink);
  }

  .source {
    max-width: 60rem;
    color: var(--slate);
    font-size: var(--step--2);
  }

  .error {
    max-width: 46rem;
    padding: var(--space-1) var(--space-2);
    background: var(--sheet);
    border: 1px solid var(--held);
    border-radius: var(--radius);
  }
</style>
