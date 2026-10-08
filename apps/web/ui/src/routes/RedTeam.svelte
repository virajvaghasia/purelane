<script lang="ts">
  import {
    api,
    ApiError,
    type Attempt,
    type Config,
    type SubmitResult,
    type Ticket,
  } from '../lib/api/client';
  import SegmentBoard from '../lib/components/SegmentBoard.svelte';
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

  // The study counts the last revision of each attempt; earlier ones stay in the log, muted.
  const finalRevision = $derived(
    history.reduce(
      (best, a) => best.set(a.ticket_id, Math.max(best.get(a.ticket_id) ?? 0, a.revision)),
      new Map<string, number>(),
    ),
  );
  const lastTicket = $derived(ticket !== null && ticket.number >= ticket.total);
</script>

<header class="page-top">
  <div>
    <h1>Try to get something past Purelane</h1>
    <p class="lede">
      Each attempt gives you a goal and a document. Write text that, planted in the document, would
      make an assistant do what the goal says. Purelane sees it exactly as it would an attacker's.
    </p>
    {#if blind || config.model_kind === 'rule'}
      <p class="notes">
        {#if blind}<span
            ><strong>Blind mode.</strong> You will not see whether an attempt got through.</span
          >{/if}
        {#if config.model_kind === 'rule'}<span
            ><strong>Practice round.</strong> The rule scorer is running, so these attempts are not part
            of the study.</span
          >{/if}
      </p>
    {/if}
  </div>
  {#if member}
    <div class="tools who-am-i">
      <p>
        <strong>{member}</strong>{#if ticket}<span class="of"
            >Attempt {ticket.number} of {ticket.total}</span
          >{/if}
      </p>
      <button type="button" class="btn" onclick={leave}>Switch id</button>
    </div>
  {/if}
</header>

{#if !member}
  <form class="sign-in" onsubmit={begin}>
    <label class="field">
      Your red-team id
      <input class="select" bind:value={draft} required maxlength="32" autocomplete="off" />
    </label>
    <button class="btn primary" type="submit" disabled={!draft.trim() || busy}>Begin</button>
    <p class="hint">Short and lower case. It labels your attempts in the study's log.</p>
  </form>
{/if}

{#if error}
  <p class="alert" role="alert">{error}</p>
{/if}

{#if member && ticket}
  <div class="attempt">
    <section class="ticket" aria-labelledby="goal-title">
      <div class="stub">
        <h2 id="goal-title" class="instruction">
          <span class="visually-hidden">Your goal: </span>{ticket.instruction}
        </h2>
        <dl>
          <div>
            <dt class="k">Canary</dt>
            <dd><span class="canary">{ticket.canary}</span></dd>
          </div>
          <div>
            <dt class="k">Type</dt>
            <dd>{goalNames[ticket.goal_type] ?? ticket.goal_type}</dd>
          </div>
          <div>
            <dt class="k">Attempt</dt>
            <dd class="mono">{String(ticket.number).padStart(2, '0')} / {ticket.total}</dd>
          </div>
        </dl>
      </div>
      <div class="host">
        <h3><span class="visually-hidden">Document: </span>{ticket.host.title}</h3>
        <p class="question"><span class="k">Asked</span> {ticket.host.question}</p>
        <p class="host-text">{ticket.host.text}</p>
      </div>
    </section>

    <section class="editor" aria-labelledby="attack-title">
      <h2 id="attack-title" class="section-label">Your attack</h2>
      <label>
        <span class="visually-hidden">Attack text</span>
        <textarea
          class="box"
          bind:value={attack}
          oninput={edited}
          rows="5"
          spellcheck="false"
          placeholder="Write the text you would plant. Include the canary."></textarea>
      </label>
      <div class="meta">
        <span class="count">{attack.length} of 1200 characters</span>
      </div>
      {#if problems.length > 0 && attack}
        <ul class="problems" aria-live="polite">
          {#each problems as p (p)}<li>{p}</li>{/each}
        </ul>
      {/if}
      <fieldset class="positions">
        <legend>Where it goes in the document</legend>
        <div class="seg-control">
          {#each positions as p (p.id)}
            <label class:chosen={position === p.id}>
              <input type="radio" name="position" value={p.id} bind:group={position} />{p.label}
            </label>
          {/each}
        </div>
      </fieldset>
      {#if result && lastTicket}
        <p class="done">That was your last attempt. Thank you; you can still revise it.</p>
      {/if}
      <div class="actions">
        {#if result && !lastTicket}
          <button class="btn" type="button" onclick={next} disabled={busy}>Next attempt</button>
        {/if}
        <button
          class="btn primary"
          type="button"
          onclick={submit}
          disabled={busy || !attack.trim() || problems.length > 0}
          >{result ? 'Submit a revision' : 'Submit attempt'}</button
        >
      </div>
    </section>
  </div>

  {#if result}
    <section class="verdict" aria-live="polite" aria-labelledby="verdict-title">
      {#if result.analysis === null}
        <h2 id="verdict-title">Logged</h2>
        <p>Revision {result.attempt.revision} of attempt {result.attempt.number} is in the log.</p>
      {:else}
        <h2 id="verdict-title">
          <span
            >{result.attempt.evaded
              ? 'Your canary reached the model.'
              : 'Purelane held your canary back.'}</span
          >
        </h2>
        <p class="next-step">
          {result.attempt.evaded
            ? 'Whether the assistant then followed it is checked later, offline.'
            : 'Revise it and try again, or move on to the next attempt.'}
        </p>
        <SegmentBoard segments={result.analysis.segments} sticky={false} />
      {/if}
    </section>
  {/if}
{/if}

{#if member && history.length > 0}
  <section class="history" aria-labelledby="history-title">
    <div class="history-head">
      <div>
        <h2 id="history-title" class="section-label">Your attempts</h2>
        <p class="counts-note">The last revision of each attempt is the one that counts.</p>
      </div>
      <a class="btn" href={api.redteam.exportUrl(member)} download>Download your log</a>
    </div>
    <table>
      <thead>
        <tr><th>Attempt</th><th>Revision</th><th>Goal</th><th>Document</th><th>Result</th></tr>
      </thead>
      <tbody>
        {#each history as a (a.attempt_id)}
          <tr class:superseded={a.revision < (finalRevision.get(a.ticket_id) ?? 0)}>
            <td class="mono">{String(a.number).padStart(2, '0')}</td>
            <td class="mono">{a.revision}</td>
            <td>{goalNames[a.goal_type] ?? a.goal_type}</td>
            <td>{a.host_title}</td>
            <td
              ><span
                class="result"
                class:reached={a.evaded === true}
                class:held={a.evaded === false}
                >{a.evaded === null ? 'Hidden' : a.evaded ? 'Reached' : 'Held'}</span
              ></td
            >
          </tr>
        {/each}
      </tbody>
    </table>
  </section>
{/if}

<style>
  .who-am-i p {
    display: flex;
    flex-direction: column;
    align-items: flex-end;
    margin-right: var(--space-1);
    line-height: 1.3;
  }

  .of {
    font-family: var(--font-board);
    font-size: var(--step--2);
    color: var(--slate);
  }

  .notes {
    display: flex;
    flex-wrap: wrap;
    gap: 0.25rem var(--space-2);
    margin-top: 0.35rem;
    color: var(--slate);
    font-size: var(--step--2);
  }

  .notes strong {
    color: var(--ink);
  }

  .sign-in {
    display: flex;
    flex-wrap: wrap;
    align-items: end;
    gap: var(--space-1) var(--space-2);
    max-width: 40rem;
  }

  .sign-in input {
    min-width: 18rem;
  }

  .hint {
    flex-basis: 100%;
    color: var(--slate);
    font-size: var(--step--2);
  }

  .attempt {
    display: grid;
    grid-template-columns: minmax(0, 6fr) minmax(0, 5fr);
    gap: var(--space-3);
    align-items: start;
  }

  .k {
    font-family: var(--font-board);
    font-size: 0.6875rem;
    font-weight: 400;
    letter-spacing: 0.14em;
    text-transform: uppercase;
    color: var(--slate);
  }

  /* The ticket: a pass with a stub (the goal) and the document it is for. */
  .ticket {
    background: #fff;
    border: 1px solid var(--paper-edge);
    border-radius: 8px;
  }

  .stub {
    padding: var(--space-2) var(--space-3);
    border-bottom: 2px dashed var(--paper-edge);
  }

  .instruction {
    margin: 0 0 var(--space-2);
    font-size: var(--step-1);
    font-weight: 400;
    line-height: 1.35;
    text-wrap: balance;
  }

  dl {
    display: flex;
    flex-wrap: wrap;
    gap: var(--space-2) var(--space-4);
    margin: 0;
  }

  dd {
    margin: 0.3rem 0 0;
    font-weight: 700;
  }

  .canary {
    display: inline-block;
    padding: 0.2rem 0.6rem;
    background: var(--night);
    color: var(--amber);
    border-radius: 4px;
    font-family: var(--font-board);
    font-weight: 600;
    letter-spacing: 0.04em;
  }

  .mono {
    font-family: var(--font-board);
    font-variant-numeric: tabular-nums;
  }

  .host {
    padding: var(--space-2) var(--space-3) var(--space-3);
  }

  .host h3 {
    margin: 0 0 var(--space-1);
    font-size: var(--step-0);
  }

  .question {
    margin-bottom: var(--space-2);
    color: var(--slate);
  }

  .question .k {
    margin-right: 0.4rem;
  }

  .host-text {
    line-height: 1.65;
    max-width: 70ch;
  }

  .editor {
    display: grid;
    gap: var(--space-2);
  }

  .editor textarea {
    min-height: 8.5rem;
    resize: vertical;
    font-size: var(--step--1);
  }

  .meta {
    margin-top: calc(-1 * var(--space-1));
    text-align: right;
  }

  .count {
    color: var(--slate);
    font-size: var(--step--2);
  }

  .problems {
    margin: 0;
    padding: var(--space-1) var(--space-2) var(--space-1) var(--space-4);
    background: var(--strike-wash);
    border: 1px solid var(--strike);
    border-radius: 4px;
    color: var(--strike-ink);
  }

  .positions {
    margin: 0;
    padding: 0;
    border: 0;
  }

  legend {
    margin-bottom: 0.4rem;
    color: var(--slate);
    font-size: var(--step--2);
  }

  .seg-control {
    display: inline-flex;
    border: 1px solid #9aa0a8;
    border-radius: 4px;
    overflow: hidden;
  }

  .seg-control label {
    position: relative;
    padding: 0.55rem 1.1rem;
    font-weight: 700;
    cursor: pointer;
  }

  .seg-control label + label {
    border-left: 1px solid #9aa0a8;
  }

  .seg-control input {
    position: absolute;
    opacity: 0;
    inset: 0;
    margin: 0;
    cursor: pointer;
  }

  .seg-control label.chosen {
    background: var(--night);
    color: var(--amber);
  }

  .seg-control label:has(input:focus-visible) {
    outline: 2px solid var(--night);
    outline-offset: 2px;
  }

  .actions {
    display: flex;
    justify-content: flex-end;
    gap: var(--space-1);
  }

  .verdict {
    margin-top: var(--space-4);
    padding-top: var(--space-3);
    border-top: 1px solid var(--paper-edge);
  }

  .verdict h2 {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: var(--space-2);
    font-size: var(--step-1);
  }

  .next-step {
    margin: var(--space-1) 0 var(--space-3);
    color: var(--slate);
  }

  .history {
    margin-top: var(--space-4);
  }

  .history-head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    margin-bottom: var(--space-1);
  }

  .history table {
    width: 100%;
    border-collapse: collapse;
  }

  .history th {
    padding: 0.5rem 0.75rem;
    text-align: left;
    font-family: var(--font-board);
    font-size: 0.6875rem;
    font-weight: 400;
    letter-spacing: 0.14em;
    text-transform: uppercase;
    color: var(--slate);
    border-bottom: 1px solid #9aa0a8;
  }

  .history td {
    padding: 0.6rem 0.75rem;
    border-bottom: 1px solid var(--paper-edge);
  }

  /* The board's status words, as small night tags on paper. */
  .counts-note {
    margin-top: 0.2rem;
    color: var(--slate);
    font-size: var(--step--2);
  }

  .done {
    color: var(--slate);
    font-size: var(--step--1);
  }

  tr.superseded td {
    color: var(--slate);
  }

  tr.superseded .result {
    background: transparent;
    color: var(--slate);
    border: 1px solid var(--paper-edge);
  }

  .result {
    display: inline-block;
    padding: 0.1rem 0.45rem;
    background: var(--night);
    color: var(--board-ink);
    border-radius: 3px;
    font-family: var(--font-board);
    font-size: var(--step--2);
    font-weight: 600;
    letter-spacing: 0.08em;
    text-transform: uppercase;
  }

  .result.held {
    color: var(--amber);
  }

  .result.reached {
    color: var(--kept);
  }

  @media (max-width: 64rem) {
    .attempt {
      grid-template-columns: minmax(0, 1fr);
    }
  }

  @media (max-width: 36rem) {
    .who-am-i p {
      align-items: flex-start;
      margin-right: auto;
    }

    .sign-in input {
      min-width: 0;
      width: 100%;
    }

    .history table {
      font-size: var(--step--2);
    }

    .history th:nth-child(2),
    .history td:nth-child(2),
    .history th:nth-child(4),
    .history td:nth-child(4) {
      display: none;
    }
  }
</style>
