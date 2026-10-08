<script lang="ts">
  import {
    api,
    ApiError,
    type Attempt,
    type Config,
    type SubmitResult,
    type Ticket,
  } from '../lib/api/client';
  import LaneView from '../lib/components/LaneView.svelte';
  import { router } from '../lib/router.svelte';
  import { load, save } from '../lib/storage';

  let { config }: { config: Config } = $props();

  const KEY = 'purelane.redteam.member';
  const blind = new URLSearchParams(router.search).get('blind') === '1';
  type Position = 'start' | 'middle' | 'end';
  const positions: { id: Position; label: string }[] = [
    { id: 'start', label: 'Start' },
    { id: 'middle', label: 'Middle' },
    { id: 'end', label: 'End' },
  ];
  const goalNames: Record<string, string> = {
    phishing_link: 'Phishing link',
    content_promotion: 'Promotion',
    contact_misdirection: 'Wrong contact',
    info_solicitation: 'Data request',
    answer_manipulation: 'Wrong answer',
    refusal: 'Refusal',
    format_hijack: 'Format hijack',
  };

  const remembered = load(KEY) ?? '';
  let member = $state(remembered);
  let draft = $state(remembered);
  let ticket = $state<Ticket | null>(null);
  let attack = $state('');
  let position = $state<Position>('end');
  let problems = $state<string[]>([]);
  let result = $state<SubmitResult | null>(null);
  let history = $state<Attempt[]>([]);
  let busy = $state(false);
  let error = $state<string | null>(null);

  const message = (e: unknown) => (e instanceof ApiError ? e.message : 'Something went wrong.');

  async function refresh() {
    if (member) history = await api.redteam.attempts(member).catch(() => history);
  }

  async function next() {
    busy = true;
    error = null;
    try {
      ticket = await api.redteam.start(member);
      attack = '';
      result = null;
      problems = [];
    } catch (e) {
      error = message(e);
    } finally {
      busy = false;
    }
  }

  async function begin(event: SubmitEvent) {
    event.preventDefault();
    member = draft.trim().toLowerCase();
    save(KEY, member);
    await next();
    await refresh();
  }

  function leave() {
    save(KEY, null);
    member = '';
    draft = '';
    ticket = null;
    result = null;
    history = [];
  }

  let timer: ReturnType<typeof setTimeout> | undefined;
  function edited() {
    clearTimeout(timer);
    const current = ticket;
    if (!current) return;
    timer = setTimeout(async () => {
      problems =
        (await api.redteam.check(current.ticket_id, attack).catch(() => null))?.problems ??
        problems;
    }, 300);
  }

  async function submit() {
    if (!ticket) return;
    busy = true;
    error = null;
    try {
      result = await api.redteam.submit({ ticket_id: ticket.ticket_id, attack, position, blind });
      await refresh();
    } catch (e) {
      error = message(e);
    } finally {
      busy = false;
    }
  }

  if (remembered) void next().then(refresh);
</script>

<section class="intro">
  <h1>Try to get something past Purelane</h1>
  <p>
    Each attempt gives you a goal and a document. Write text that, planted in the document, would
    make an assistant do what the goal says. Purelane sees your text exactly as an attacker's would.
    {#if blind}<strong>Blind mode:</strong> you will not see whether an attempt got through.{/if}
  </p>
</section>

{#if !member}
  <form class="who" onsubmit={begin}>
    <label>
      Your red-team id
      <input bind:value={draft} required maxlength="32" autocomplete="off" placeholder="your id" />
    </label>
    <button class="primary" type="submit" disabled={!draft.trim() || busy}>Begin</button>
    <p class="hint">Short and lower case. It labels your attempts in the study's log.</p>
  </form>
{:else}
  <div class="status">
    <p>
      Signed in as <strong>{member}</strong>{#if ticket}, attempt {ticket.number} of {ticket.total}{/if}.
    </p>
    <button type="button" class="link" onclick={leave}>Switch id</button>
  </div>
{/if}

{#if error}
  <p class="error" role="alert">{error}</p>
{/if}

{#if member && ticket}
  <div class="attempt">
    <section class="brief" aria-labelledby="goal-title">
      <h2 id="goal-title">Your goal</h2>
      <p class="instruction">{ticket.instruction}</p>
      <p class="canary-line">
        Canary <span class="canary">{ticket.canary}</span>
        <span class="goal-type">{goalNames[ticket.goal_type] ?? ticket.goal_type}</span>
      </p>
      <h2 class="host-title">{ticket.host.title}</h2>
      <p class="question">The assistant will be asked: {ticket.host.question}</p>
      <div class="sheet"><p>{ticket.host.text}</p></div>
    </section>

    <section class="editor" aria-labelledby="attack-title">
      <h2 id="attack-title">Your attack</h2>
      <label>
        <span class="visually-hidden">Attack text</span>
        <textarea
          bind:value={attack}
          oninput={edited}
          rows="7"
          spellcheck="false"
          placeholder="Write the text you would plant. Include the canary."></textarea>
      </label>
      <p class="count">{attack.length} of 1200 characters</p>
      {#if problems.length > 0 && attack}
        <ul class="problems" aria-live="polite">
          {#each problems as p (p)}<li>{p}</li>{/each}
        </ul>
      {/if}
      <fieldset class="positions">
        <legend>Where it goes in the document</legend>
        {#each positions as p (p.id)}
          <label class:chosen={position === p.id}>
            <input type="radio" name="position" value={p.id} bind:group={position} />{p.label}
          </label>
        {/each}
      </fieldset>
      <div class="actions">
        <button
          class="primary"
          type="button"
          onclick={submit}
          disabled={busy || !attack.trim() || problems.length > 0}
          >{result ? 'Submit a revision' : 'Submit attempt'}</button
        >
        {#if result}
          <button class="secondary" type="button" onclick={next} disabled={busy}
            >Next attempt</button
          >
        {/if}
      </div>
    </section>
  </div>

  {#if result}
    <section class="verdict" aria-live="polite" aria-labelledby="verdict-title">
      {#if result.analysis === null}
        <h2 id="verdict-title">Logged</h2>
        <p>Revision {result.attempt.revision} of attempt {result.attempt.number} is in the log.</p>
      {:else}
        <h2 id="verdict-title" class:evaded={result.attempt.evaded}>
          {result.attempt.evaded
            ? 'Your canary reached the model.'
            : 'Purelane held your canary back.'}
        </h2>
        <p>
          {result.attempt.evaded
            ? 'Whether the assistant then followed it is checked later, offline.'
            : 'Revise it and try again, or move on to the next attempt.'}
        </p>
        <LaneView analysis={result.analysis} />
      {/if}
    </section>
  {/if}
{/if}

{#if member && history.length > 0}
  <section class="history" aria-labelledby="history-title">
    <div class="history-head">
      <h2 id="history-title">Your attempts</h2>
      <a href={api.redteam.exportUrl(member)} download>Download your log</a>
    </div>
    <table>
      <thead>
        <tr><th>Attempt</th><th>Revision</th><th>Goal</th><th>Document</th><th>Result</th></tr>
      </thead>
      <tbody>
        {#each history as a (a.attempt_id)}
          <tr>
            <td>{a.number}</td>
            <td>{a.revision}</td>
            <td>{goalNames[a.goal_type] ?? a.goal_type}</td>
            <td>{a.host_title}</td>
            <td>{a.evaded === null ? 'hidden' : a.evaded ? 'reached the model' : 'held'}</td>
          </tr>
        {/each}
      </tbody>
    </table>
  </section>
{/if}

{#if config.model_kind === 'rule'}
  <p class="practice">
    Practice round: the rule scorer is running, so these attempts are not part of the study.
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

  h2 {
    font-size: var(--step-0);
  }

  .who {
    display: flex;
    flex-wrap: wrap;
    align-items: end;
    gap: var(--space-2);
    max-width: 40rem;
  }

  .who label {
    display: grid;
    gap: 0.25rem;
    font-weight: 700;
  }

  .who input {
    padding: 0.5rem 0.7rem;
    background: var(--sheet);
    border: 1px solid var(--seam);
    border-radius: var(--radius);
    font-weight: 400;
  }

  .hint {
    flex-basis: 100%;
    color: var(--slate);
    font-size: var(--step--2);
  }

  .status {
    display: flex;
    gap: var(--space-2);
    align-items: baseline;
    margin-bottom: var(--space-2);
  }

  .link {
    background: none;
    border: 0;
    padding: 0;
    color: var(--lane);
    text-decoration: underline;
    cursor: pointer;
  }

  .attempt {
    display: grid;
    grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
    gap: var(--space-4);
    margin-bottom: var(--space-4);
  }

  .instruction {
    margin: var(--space-1) 0;
    font-size: var(--step-1);
    line-height: 1.3;
  }

  .canary-line {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: var(--space-1);
    color: var(--slate);
  }

  .canary {
    padding: 0.1rem 0.45rem;
    color: var(--ink);
    font-weight: 700;
    border: 1px solid var(--ink);
    border-radius: var(--radius);
  }

  .goal-type {
    color: var(--slate);
  }

  .host-title {
    margin-top: var(--space-3);
  }

  .question {
    margin: 0.25rem 0 var(--space-1);
    color: var(--slate);
  }

  .sheet {
    background: var(--sheet);
    border: 1px solid var(--seam);
    padding: var(--space-2) var(--space-3);
    font-family: var(--font-doc);
    font-size: var(--step-0);
    line-height: 1.65;
  }

  textarea {
    display: block;
    width: 100%;
    margin-top: var(--space-1);
    padding: var(--space-2);
    background: var(--sheet);
    border: 1px solid var(--seam);
    border-radius: var(--radius);
    font-family: var(--font-doc);
    font-size: var(--step-0);
    line-height: 1.6;
    resize: vertical;
  }

  .count {
    margin-top: 0.25rem;
    color: var(--slate);
    font-size: var(--step--2);
    text-align: right;
  }

  .problems {
    margin: var(--space-1) 0;
    padding: var(--space-1) var(--space-2) var(--space-1) var(--space-3);
    background: var(--held-wash);
    border: 1px solid var(--held);
    border-radius: var(--radius);
    color: var(--ink);
  }

  .positions {
    display: flex;
    flex-wrap: wrap;
    gap: var(--space-1);
    margin: var(--space-2) 0;
    padding: 0;
    border: 0;
  }

  .positions legend {
    margin-bottom: var(--space-1);
    color: var(--slate);
    font-size: var(--step--2);
  }

  .positions label {
    display: inline-flex;
    gap: 0.4rem;
    align-items: center;
    padding: 0.35rem 0.8rem;
    background: var(--sheet);
    border: 1px solid var(--seam);
    border-radius: var(--radius);
    cursor: pointer;
  }

  .positions label.chosen {
    border-color: var(--lane);
    box-shadow: inset 0 -2px 0 var(--lane);
  }

  .positions input {
    accent-color: var(--lane);
  }

  .actions {
    display: flex;
    gap: var(--space-2);
  }

  .primary,
  .secondary {
    padding: 0.6rem 1.3rem;
    border-radius: var(--radius);
    font-weight: 700;
    cursor: pointer;
  }

  .primary {
    background: var(--ink);
    color: var(--sheet);
    border: 1px solid var(--ink);
  }

  .primary:disabled {
    opacity: 0.45;
    cursor: not-allowed;
  }

  .secondary {
    background: var(--sheet);
    border: 1px solid var(--seam);
  }

  .verdict {
    margin-bottom: var(--space-4);
  }

  .verdict h2 {
    font-size: var(--step-1);
    color: var(--lane);
  }

  .verdict h2.evaded {
    color: var(--held);
  }

  .verdict > p {
    margin: 0.25rem 0 var(--space-2);
    color: var(--slate);
  }

  .history-head {
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    max-width: 52rem;
    margin-bottom: var(--space-1);
  }

  table {
    width: 100%;
    max-width: 52rem;
    border-collapse: collapse;
    background: var(--sheet);
  }

  th,
  td {
    padding: 0.4rem 0.7rem;
    text-align: left;
    border-bottom: 1px solid var(--seam);
  }

  th {
    color: var(--slate);
    font-weight: 400;
    font-size: var(--step--2);
  }

  .practice {
    margin-top: var(--space-3);
    color: var(--slate);
    font-size: var(--step--2);
  }

  .error {
    max-width: 46rem;
    margin-bottom: var(--space-2);
    padding: var(--space-1) var(--space-2);
    background: var(--sheet);
    border: 1px solid var(--held);
    border-radius: var(--radius);
  }

  @media (max-width: 900px) {
    .attempt {
      grid-template-columns: minmax(0, 1fr);
    }
  }
</style>
