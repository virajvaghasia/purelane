<script lang="ts">
  import { api, type Config } from './lib/api/client';
  import SiteHeader from './lib/components/SiteHeader.svelte';
  import { router } from './lib/router.svelte';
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

  // The demo may be served from a small host that cold-starts, so the first request can be
  // slow or fail; Try again re-fetches without a reload.
  function load() {
    failed = null;
    api
      .config()
      .then((c) => (config = c))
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
        The demo server didn't answer. It may still be starting up — wait a moment, then try
        again.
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
    max-width: 90rem;
    margin: 0 auto;
    padding: var(--space-4) var(--space-4) var(--space-6);
  }

  @media (max-width: 52rem) {
    main {
      padding: var(--space-3) var(--space-2) var(--space-4);
    }
  }

  .failed {
    max-width: var(--doc-measure);
    display: flex;
    flex-direction: column;
    align-items: flex-start;
    gap: var(--space-2);
    padding: var(--space-3);
    background: var(--strike-wash);
    border: 1px solid var(--strike);
    border-radius: 4px;
  }

  .failed-msg {
    font-weight: 700;
    color: var(--strike-ink);
  }

  .failed-hint {
    color: var(--slate);
  }

  /* A quiet placeholder while /api/config loads: a cold host can take a few seconds. */
  .loading {
    padding: var(--space-6) 0;
    color: var(--slate);
    font-family: var(--font-board);
    font-size: var(--step--2);
    letter-spacing: 0.08em;
    text-transform: uppercase;
  }
</style>
