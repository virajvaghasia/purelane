<script lang="ts">
  import { api, type Config } from './lib/api/client';
  import SiteHeader from './lib/components/SiteHeader.svelte';
  import { router, showHomeInAddress } from './lib/router.svelte';
  import { count, startCounting } from './lib/visits';
  import About from './routes/About.svelte';
  import Compare from './routes/Compare.svelte';
  import Explore from './routes/Explore.svelte';
  import RedTeam from './routes/RedTeam.svelte';
  import Results from './routes/Results.svelte';

  let config = $state<Config | null>(null);
  let failed = $state<string | null>(null);

  // ?present=1: larger type for the talk (brief: present mode).
  $effect(() => {
    const present = new URLSearchParams(router.search).get('present') === '1';
    document.documentElement.classList.toggle('present', present);
  });

  // A page this build does not have (an unknown path, or the red-team pages without red-team
  // mode) shows Explore; the address bar says so too.
  $effect(() => {
    if (!config) return;
    const hidden =
      (router.route === '/redteam' || router.route === '/results') && !config.redteam_enabled;
    const known = window.location.pathname.replace(/\/+$/, '') === router.route;
    if (hidden || (router.route === '/' && !known)) showHomeInAddress();
  });

  // One count per page shown (only where a visit counter is configured, ADR-0049).
  const page = $derived(
    router.route === '/compare' || router.route === '/about' ? router.route : '/',
  );
  $effect(() => {
    if (config) count(page);
  });

  // The demo may be served from a small host that cold-starts, so the first request can be
  // slow or fail; Try again re-fetches without a reload.
  function load() {
    failed = null;
    api
      .config()
      .then((c) => {
        startCounting(c.counter_url);
        config = c;
      })
      .catch((e: Error) => (failed = e.message));
  }
  load();
</script>

<SiteHeader {config} />

<main id="main">
  {#if failed}
    <div class="failed" role="alert">
      <p class="failed-msg">{failed}</p>
      <p class="failed-hint">
        The demo server didn't answer. It may still be starting up — wait a moment, then try again.
      </p>
      <button class="btn" type="button" onclick={load}>Try again</button>
    </div>
  {:else if config}
    {#if router.route === '/compare'}
      <Compare {config} />
    {:else if router.route === '/redteam' && config.redteam_enabled}
      <RedTeam {config} />
    {:else if router.route === '/results' && config.redteam_enabled}
      <Results />
    {:else if router.route === '/about'}
      <About {config} />
    {:else}
      <Explore {config} />
    {/if}
  {:else}
    <p class="loading" role="status">Starting the demo…</p>
  {/if}
</main>

<style>
  main {
    max-width: var(--page-max);
    margin: 0 auto;
    padding: var(--space-6) var(--space-6) var(--space-8);
  }

  @media (max-width: 52rem) {
    main {
      padding: var(--space-5) var(--space-4) var(--space-6);
    }
  }

  .failed {
    max-width: 36rem;
    display: flex;
    flex-direction: column;
    align-items: flex-start;
    gap: var(--space-3);
    padding: var(--space-5);
    background: var(--surface);
    border: 1px solid var(--line);
    border-radius: var(--radius-lg);
  }

  .failed-msg {
    font-weight: 600;
    color: var(--removed-ink);
  }

  .failed-hint {
    color: var(--muted);
    line-height: 1.6;
  }

  /* A quiet placeholder while /api/config loads: a cold host can take a few seconds. */
  .loading {
    display: flex;
    align-items: center;
    gap: var(--space-3);
    padding: var(--space-8) 0;
    color: var(--muted);
  }

  .loading::before {
    content: '';
    width: 14px;
    height: 14px;
    border: 2px solid var(--line-strong);
    border-top-color: var(--ink);
    border-radius: 50%;
    animation: spin 800ms linear infinite;
  }

  @keyframes spin {
    to {
      transform: rotate(360deg);
    }
  }
</style>
